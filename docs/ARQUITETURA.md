# Arquitetura corporativa e fluxograma operacional

## 1. Visão de componentes

```mermaid
flowchart LR
    subgraph Externos
        O365[(Outlook 365<br/>Microsoft Graph)]
        WA[(WhatsApp<br/>Twilio / Meta Cloud API)]
        CL[(Claude API)]
    end

    subgraph Plataforma["Docker Compose"]
        NG[Nginx :80]
        FE[Next.js Dashboard :3000]
        API[FastAPI :8000]
        BEAT[Celery Beat<br/>agendador]
        WK[Celery Workers<br/>filas high / low]
        RD[(Redis<br/>broker + cache)]
        PG[(PostgreSQL<br/>e-mails, anexos, logs)]
        FS[[Volume<br/>/Emails_Importantes]]
        FL[Flower :5555]
    end

    NG --> FE
    NG --> API
    FE -->|REST /api| API
    API --> PG
    API -->|trigger-check| RD
    BEAT -->|a cada 60s| RD
    RD --> WK
    WK -->|OAuth2 client credentials| O365
    WK -->|classificação + resumo| CL
    WK -->|notificação| WA
    WK --> PG
    WK --> FS
    FL --> RD
```

| Camada | Tecnologia | Responsabilidade |
|---|---|---|
| Ingestão | Microsoft Graph (`email_reader.py`) | Lê caixa do Outlook 365: assunto, remetente, destinatários, corpo, anexos, data/hora |
| Orquestração | Celery Beat + Redis | Ciclo a cada `CHECK_INTERVAL_SECONDS` (padrão 60s), retentativas, filas separadas |
| Inteligência | Claude (`ai_classifier.py`) | Prioridade CRÍTICO/ALTO/MÉDIO/BAIXO, categoria, resumo, detecção de spam. Fallback por palavras-chave se a API falhar |
| Notificação | `whatsapp_sender.py` | Mensagem estruturada para CRÍTICO/ALTO; reenvio automático de falhas a cada 5 min |
| Arquivos | `attachment_handler.py` | Salva em `/Emails_Importantes/AAAA/MM/DD/Remetente/`, sem sobrescrever, bloqueia tipos perigosos |
| Persistência | PostgreSQL | `email_records`, `email_attachments`, `notification_logs`, `processing_logs` (auditoria) |
| Apresentação | Next.js + Tailwind | Dashboard, E-mails, Notificações, Anexos, Logs, Configurações |

## 2. Fluxograma operacional (um ciclo)

```mermaid
flowchart TD
    A([Celery Beat dispara<br/>check_new_emails]) --> B[Buscar e-mails não lidos<br/>via Graph API]
    B -->|erro| B1[Log: erro de integração<br/>retry em 30s, máx. 3] --> Z
    B --> C{Há e-mails novos?}
    C -->|não| Z([Fim do ciclo<br/>log com tempo total])
    C -->|sim| D[Para cada e-mail]
    D --> E{message_id já<br/>processado?}
    E -->|sim| D
    E -->|não| F[Classificar com Claude<br/>remetente, conteúdo, palavras-chave,<br/>horário, anexos, recorrência]
    F -->|API indisponível| F1[Fallback por<br/>palavras-chave]
    F --> G{Spam / newsletter?}
    F1 --> G
    G -->|sim| H[Registrar como ignorado] --> D
    G -->|não| I{Tem anexos?}
    I -->|sim| J[Validar tipo e conteúdo<br/>bloquear executáveis]
    J --> K[Salvar em /Emails_Importantes/<br/>AAAA/MM/DD/Remetente/<br/>nome único]
    K --> K1[PDF: extrair texto · Imagem: OCR]
    I -->|não| L
    K1 --> L{Prioridade<br/>CRÍTICO ou ALTO?}
    L -->|sim| M[Enviar WhatsApp<br/>formato padrão]
    M -->|falha| M1[NotificationLog = falhou<br/>reenvio a cada 5 min]
    L -->|não| N
    M --> N[Gravar EmailRecord +<br/>ProcessingLog com duração]
    M1 --> N
    N --> D
```

## 3. Rotinas automatizadas

| Rotina | Frequência | Fila |
|---|---|---|
| `check_new_emails` | a cada 60s (`CHECK_INTERVAL_SECONDS`) | high |
| `retry_failed_notifications` | a cada 5 min | high |
| `send_daily_summary` | diariamente 08:00 (fuso `TIMEZONE`) | low |
| `cleanup_old_logs` | domingo 02:00 | low |

## 4. Segurança e LGPD

- Credenciais apenas via variáveis de ambiente / secrets; `utils/crypto.py` (Fernet) para segredos persistidos.
- Anexos: lista de extensões permitidas, bloqueio por assinatura binária (ex.: `.exe` renomeado para `.pdf`), limite de tamanho, nomes sanitizados (sem *path traversal*).
- Logs de processamento auditáveis com retenção configurável (`LOG_RETENTION_DAYS`).
- Dados pessoais restritos ao necessário: o WhatsApp recebe apenas resumo, não o corpo completo.
- Recomendações para produção: TLS no Nginx, autenticação no dashboard (SSO Azure AD), Postgres e volume de anexos criptografados em repouso, varredura antivírus (ClamAV) no volume de anexos.
