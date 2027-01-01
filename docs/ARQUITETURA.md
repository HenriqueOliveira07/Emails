# Arquitetura Corporativa e Fluxograma Operacional

Este documento descreve como o sistema de monitoramento de e-mails está organizado, como um
e-mail atravessa o pipeline e quais controles de segurança existem em cada etapa.
Os diagramas usam Mermaid e aparecem renderizados no GitHub.

## 1. Visão geral dos componentes

```mermaid
flowchart LR
    subgraph Externos
        O365[(Outlook 365<br/>Microsoft Graph)]
        CLAUDE[Claude API]
        WA[WhatsApp<br/>Twilio / Meta Cloud API]
    end

    subgraph Docker Compose
        NGINX[Nginx :80<br/>reverse proxy]
        FE[Next.js Dashboard :3000]
        API[FastAPI :8000<br/>API REST + token Bearer]
        BEAT[Celery Beat<br/>agenda a cada 60s]
        WORKER[Celery Workers<br/>pipeline de e-mails]
        FLOWER[Flower :5555]
        REDIS[(Redis<br/>fila + resultados)]
        PG[(PostgreSQL<br/>e-mails, anexos, notificações, logs)]
        FS[/Emails_Importantes/<br/>volume de anexos/]
    end

    USER((Usuário)) -->|HTTPS| NGINX
    NGINX --> FE
    NGINX -->|/api| API
    FE -->|/api + Bearer| API
    API --> PG
    API -->|trigger manual| REDIS
    BEAT -->|enfileira check_new_emails| REDIS
    REDIS --> WORKER
    WORKER -->|OAuth2 client credentials| O365
    WORKER -->|classificação, resumo, extração| CLAUDE
    WORKER -->|notificação| WA
    WORKER --> PG
    WORKER --> FS
    FLOWER --> REDIS
    WA -->|mensagem| PHONE((WhatsApp do usuário))
```

| Camada | Responsabilidade | Escala |
|--------|------------------|--------|
| Nginx | Entrada única, TLS (adicione o certificado), roteamento `/api` × dashboard | Horizontal |
| FastAPI | Consulta de dados, reclassificação, disparo manual, saúde das integrações | `--workers` / réplicas |
| Celery Beat | Relógio: dispara a verificação a cada `CHECK_INTERVAL_SECONDS`, resumo diário, retentativas e limpeza | Uma instância |
| Celery Worker | Todo o trabalho pesado: Graph, IA, anexos, WhatsApp | `--scale celery-worker=N` |
| PostgreSQL | Fonte da verdade e trilha de auditoria (`processing_logs`) | Réplica de leitura opcional |
| Redis | Fila de tarefas e backend de resultados | Sentinel/Cluster em produção |

## 2. Fluxograma operacional (um ciclo)

```mermaid
flowchart TD
    A([Celery Beat: a cada 60s]) --> B[Buscar até MAX_EMAILS_PER_BATCH<br/>não lidos na Inbox, mais antigos primeiro]
    B -->|falha Graph| BX[Log de erro de integração<br/>ciclo encerra; tenta no próximo]
    B --> C{Para cada e-mail}
    C --> D{message_id já<br/>está no banco?}
    D -->|sim| C
    D -->|não| E{Pré-filtro}
    E -->|remetente bloqueado<br/>List-Unsubscribe / Precedence: bulk<br/>Auto-Submitted: auto-replied| F[Registrar ignorado<br/>marcar como lido]
    F --> C
    E -->|passa ou VIP| G[Claude classifica:<br/>prioridade, categoria, resumo,<br/>palavras-chave, spam, ação]
    G -->|API indisponível| G2[Fallback por palavras-chave]
    G2 --> H
    G --> H[Regras corporativas<br/>VIP ≥ ALTO · importância alta ⇒ ALTO<br/>ação fora do expediente ⇒ CRÍTICO]
    H --> I{Spam?}
    I -->|sim| F
    I -->|não| J{Tem anexos?}
    J -->|sim| K[Validar: tamanho, lista de tipos,<br/>dupla extensão, macro, magic bytes]
    K --> L[Salvar em /Emails_Importantes/AAAA/MM/DD/Remetente/<br/>renomeando duplicados]
    L --> M[PDF: texto + resumo IA<br/>Imagem: OCR<br/>Boleto/NF: extração estruturada]
    M --> N
    J -->|não| N[Gravar e-mail + anexos no PostgreSQL]
    N --> O{Prioridade ≥<br/>NOTIFY_MIN_PRIORITY?}
    O -->|sim| P[Enviar WhatsApp formatado]
    P --> Q[Registrar notificação<br/>enviado ou falhou]
    Q --> R
    O -->|não| R[Commit da transação]
    R --> S[Marcar como lido no Outlook]
    S --> C
    C -->|fim do lote| T[Log do ciclo: processados, ignorados,<br/>anexos, notificações, duração]

    N -.->|exceção| X[Rollback deste e-mail<br/>log de erro; continua não lido<br/>e é reprocessado no próximo ciclo]
    X -.-> C
```

Rotinas agendadas adicionais:

| Tarefa | Quando | O que faz |
|--------|--------|-----------|
| `check_new_emails` | a cada `CHECK_INTERVAL_SECONDS` (60s) | ciclo acima |
| `retry_failed_notifications` | a cada 5 min | reenvia notificações com status falhou |
| `send_daily_summary` | diariamente às 08:00 | resumo das últimas 24 h por WhatsApp |
| `cleanup_old_logs` | domingos às 02:00 | remove logs além de `LOG_RETENTION_DAYS` (LGPD) |

## 3. Sequência de um e-mail crítico

```mermaid
sequenceDiagram
    autonumber
    participant B as Celery Beat
    participant W as Worker
    participant G as Graph API
    participant C as Claude
    participant FS as /Emails_Importantes
    participant DB as PostgreSQL
    participant WA as WhatsApp

    B->>W: check_new_emails
    W->>G: GET inbox/messages (isRead eq false)
    G-->>W: e-mail "Aprovação urgente de pagamento"
    W->>C: classificar_email (tool use)
    C-->>W: CRITICO · Pagamento · resumo
    W->>G: GET attachments
    W->>FS: boleto.pdf (validado)
    W->>C: extrair_dados_financeiros
    W->>DB: INSERT email_records, email_attachments
    W->>WA: [CRÍTICO] Novo e-mail importante...
    WA-->>W: id da mensagem
    W->>DB: INSERT notification_logs, processing_logs; COMMIT
    W->>G: PATCH isRead=true
```

## 4. Modelo de dados

```mermaid
erDiagram
    email_records ||--o{ email_attachments : possui
    email_records ||--o{ notification_logs : gera
    email_records {
        int id PK
        string message_id UK
        string subject
        string sender_email
        json recipients
        enum priority "CRITICO|ALTO|MEDIO|BAIXO"
        string category
        text ai_summary
        json keywords_found
        bool action_required
        bool is_spam
        bool whatsapp_sent
        float processing_time_ms
    }
    email_attachments {
        int id PK
        int email_id FK
        string filename
        string file_path
        int file_size
        text pdf_text
        text ocr_text
        json invoice_data
    }
    notification_logs {
        int id PK
        int email_id FK
        enum channel
        enum status "pendente|enviado|falhou|reenvio"
        text message_body
        string external_id
        text error_message
    }
    processing_logs {
        int id PK
        string action
        json details
        float duration_ms
        bool success
        string error_type
    }
```

O esquema é versionado com Alembic (`backend/alembic/versions`). O container do backend
executa `alembic upgrade head` ao iniciar.

## 5. Segurança e LGPD

| Risco | Controle implementado |
|-------|-----------------------|
| Acesso indevido ao painel/API | Token Bearer obrigatório (`API_TOKEN`), comparação em tempo constante, suporte a rotação (`API_TOKENS`). Sem token configurado a API recusa requisições, exceto em `ENVIRONMENT=development`. |
| Vazamento de credenciais | Segredos só por variável de ambiente; utilitário Fernet (`app/utils/crypto.py`) para cifrar credenciais persistidas. |
| Anexos maliciosos | Lista de extensões permitidas, bloqueio de executáveis/scripts/macros, detecção de dupla extensão e de conteúdo divergente da extensão (magic bytes), limite de tamanho. |
| Perda de e-mail por falha | O e-mail só é marcado como lido depois do commit; uma falha faz rollback daquele item e ele volta no próximo ciclo. |
| Notificação duplicada | Deduplicação por `message_id` (índice único). |
| Retenção de dados pessoais | `LOG_RETENTION_DAYS` com limpeza diária; anexos ficam num volume próprio para política de backup/expurgo. |
| Auditoria | Cada e-mail processado/ignorado, anexo salvo, WhatsApp enviado e erro gera linha em `processing_logs` e log JSON estruturado. |

Recomendações para produção: terminar TLS no Nginx, colocar o dashboard atrás da VPN ou SSO
corporativo, guardar os segredos num cofre (Azure Key Vault, Vault) e restringir a permissão
do App Registration a uma única caixa via *Application Access Policy* do Exchange.

## 6. Pontos de extensão

- **Outras caixas (Gmail, IMAP):** implemente um leitor com a mesma interface de
  `OutlookEmailReader` (`get_new_emails`, `get_attachments`, `mark_as_read`, `parse_email`).
- **Aprendizado contínuo:** hoje `POST /api/emails/{id}/reclassify` apenas roda a IA de novo.
  O próximo passo é aceitar a prioridade corrigida pelo usuário, guardá-la e usar esse histórico
  como exemplos no prompt do classificador.
- **Resposta automática:** adicione uma tarefa Celery que use `POST /users/{id}/messages/{id}/reply`
  da Graph API, acionada apenas para categorias aprovadas.
