# Arquitetura corporativa e fluxograma operacional

## Visão de componentes

```mermaid
flowchart LR
    subgraph Fontes["Fontes de e-mail"]
        O365[Outlook 365<br/>Microsoft Graph API]
    end

    subgraph Plataforma["Plataforma (Docker Compose)"]
        NGINX[NGINX<br/>reverse proxy]
        FE[Next.js + Tailwind<br/>Dashboard]
        API[FastAPI<br/>API REST]
        BEAT[Celery Beat<br/>agendador 60s]
        WK[Celery Workers<br/>filas high / low]
        RD[(Redis<br/>broker + resultados)]
        PG[(PostgreSQL<br/>e-mails, anexos,<br/>notificações, logs)]
        FS[[Volume<br/>/Emails_Importantes]]
        FL[Flower<br/>monitor de filas]
    end

    subgraph Externos["Serviços externos"]
        CL[Claude API<br/>classificação + resumo]
        WA[WhatsApp<br/>Twilio ou Meta Cloud API]
    end

    NGINX --> FE
    NGINX --> API
    FE -->|/api| API
    API --> PG
    API -->|trigger manual| RD
    BEAT -->|agenda tarefas| RD
    RD --> WK
    WK -->|OAuth2 client credentials| O365
    WK --> CL
    WK --> WA
    WK --> PG
    WK --> FS
    FL --> RD
```

## Fluxograma operacional (ciclo de 1 minuto)

```mermaid
flowchart TD
    A([Celery Beat dispara check_new_emails]) --> B[Busca e-mails não lidos<br/>Graph API]
    B -->|falha| BX[Log de erro de integração<br/>ciclo encerrado] --> Z
    B --> C{Há e-mails?}
    C -->|não| Z([Log cycle_complete])
    C -->|sim| D[Abre savepoint por e-mail]
    D --> E{message_id já<br/>processado?}
    E -->|sim| N[Próximo e-mail]
    E -->|não| F[Classificação IA Claude<br/>prioridade, categoria, resumo, spam]
    F -->|API indisponível| F2[Fallback por palavras-chave] --> G
    F --> G{Spam / newsletter?}
    G -->|sim| H[Log e-mail ignorado<br/>marca como lido] --> N
    G -->|não| I[Baixa anexos]
    I --> J[Valida extensão, tamanho,<br/>conteúdo malicioso]
    J --> K[Salva em /Emails_Importantes/AAAA/MM/DD/Remetente/<br/>nome único sem duplicidade]
    K --> K2[OCR imagens / texto PDF /<br/>dados de boleto e NF]
    K2 --> L[Grava EmailRecord + anexos]
    L --> M{Prioridade CRÍTICO<br/>ou ALTO?}
    M -->|sim| W[Envia WhatsApp<br/>grava NotificationLog]
    M -->|não| P
    W --> P[Commit do savepoint<br/>marca e-mail como lido]
    P --> N
    D -. qualquer exceção .-> R[Rollback do savepoint<br/>e-mail continua não lido<br/>log de erro]
    R --> N
    N --> C
```

Garantias do ciclo:

- **Sem perda de e-mails**: o e-mail só é marcado como lido no Outlook depois que o registro, os anexos e a notificação foram gravados. Se algo falhar, o savepoint é desfeito e o e-mail é reprocessado no ciclo seguinte.
- **Sem notificação duplicada**: `message_id` é único no banco; e-mails já gravados são ignorados.
- **Isolamento de falhas**: um e-mail com erro não impede o processamento dos demais.

## Rotinas automatizadas (Celery Beat)

| Rotina | Frequência | Fila | O que faz |
|---|---|---|---|
| `check_new_emails` | a cada `CHECK_INTERVAL_SECONDS` (60 s) | high | ciclo completo acima |
| `retry_failed_notifications` | 5 min | high | reenvia WhatsApp com status FAILED |
| `send_daily_summary` | 08:00 (`TIMEZONE`) | low | resumo diário via WhatsApp |
| `cleanup_old_logs` | domingo 02:00 | low | remove logs com mais de `LOG_RETENTION_DAYS` |

## Modelo de dados

```mermaid
erDiagram
    email_records ||--o{ email_attachments : possui
    email_records ||--o{ notification_logs : gera
    email_records {
        int id PK
        string message_id UK
        string sender_email
        string subject
        enum priority
        string category
        text ai_summary
        bool is_spam
        bool whatsapp_sent
        datetime received_at
    }
    email_attachments {
        int id PK
        int email_id FK
        string file_path
        string file_type
        text ocr_text
        json invoice_data
    }
    notification_logs {
        int id PK
        int email_id FK
        enum channel
        enum status
        string external_id
    }
    processing_logs {
        int id PK
        string action
        json details
        float duration_ms
        bool success
    }
```

## Segurança e LGPD

- Credenciais apenas em variáveis de ambiente; segredos sensíveis podem ser cifrados com `app/utils/crypto.py` (Fernet, chave `ENCRYPTION_KEY`).
- Microsoft Graph com permissão de aplicação restrita à caixa monitorada (recomenda-se *Application Access Policy* no Exchange).
- Anexos: lista branca de extensões, limite de tamanho, bloqueio de executáveis/macros e nomes sanitizados contra *path traversal*.
- Logs auditáveis em `processing_logs` com retenção configurável; corpo completo dos e-mails pode ser omitido conforme política interna.
- NGINX como único ponto de entrada; PostgreSQL e Redis sem portas públicas em produção.
