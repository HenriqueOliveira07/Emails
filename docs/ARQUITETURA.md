# Arquitetura e Fluxograma Operacional

## Visão corporativa

```mermaid
flowchart LR
    subgraph Fontes["Fontes de e-mail"]
        O365[Outlook 365<br/>Microsoft Graph]
        GM[Gmail<br/>IMAP + senha de app]
        IMAP[IMAP genérico]
    end

    subgraph Core["Plataforma (Docker Compose)"]
        BEAT[Celery Beat<br/>a cada 60s] --> Q[(Redis<br/>fila)]
        Q --> W[Celery Workers]
        W --> READER{{get_email_reader<br/>EMAIL_PROVIDER}}
        W --> AI[AIClassifier<br/>Claude API + fallback por palavras-chave]
        W --> ATT[AttachmentHandler<br/>OCR / PDF / bloqueio de executáveis]
        W --> WA[WhatsAppSender<br/>Twilio ou Meta]
        W --> DB[(PostgreSQL<br/>e-mails, anexos, notificações, logs)]
        API[FastAPI REST] --> DB
        FE[Next.js Dashboard] --> NGINX[NGINX] --> API
    end

    O365 --> READER
    GM --> READER
    IMAP --> READER
    ATT --> FS[/Emails_Importantes/AAAA/MM/DD/Remetente/]
    WA --> PHONE[WhatsApp do usuário]
```

## Fluxograma de processamento de um e-mail

```mermaid
flowchart TD
    A[Ciclo iniciado pelo Beat] --> B[Buscar não lidos<br/>máx. MAX_EMAILS_PER_BATCH]
    B -->|falha| E1[Log de erro de integração<br/>ciclo encerrado]
    B --> C{Já existe no banco?}
    C -->|sim| C1[Marcar como lido e pular]
    C -->|não| D[Classificar com Claude<br/>prioridade, categoria, resumo, spam]
    D -->|API indisponível| D1[Fallback por palavras-chave]
    D1 --> F
    D --> F{Spam / newsletter?}
    F -->|sim| G[Log 'ignorado' → commit → marcar como lido]
    F -->|não| H[Salvar anexos<br/>renomeia duplicados]
    H --> I[Persistir e-mail + anexos]
    I --> J{CRÍTICO ou ALTO?}
    J -->|sim| K[Enviar WhatsApp<br/>registrar NotificationLog]
    J -->|não| L[Somente dashboard]
    K --> M[Log 'processado' + tempo]
    L --> M
    M --> N[Commit por e-mail]
    N --> O[Marcar como lido na origem]
    I -.erro.-> R[Rollback apenas deste e-mail<br/>permanece não lido → reprocessa no próximo ciclo]
```

## Garantias operacionais

| Garantia | Como |
|---|---|
| Nenhum e-mail perdido | Marca como lido **somente após** commit no banco; erros fazem rollback isolado e o e-mail é retentado no próximo ciclo |
| Sem duplicidade | `message_id` único no banco + verificação antes de processar |
| Falha de um e-mail não afeta o lote | Commit por e-mail |
| Notificações falhas | Tarefa `retry_failed_notifications` reenvia periodicamente |
| Anexos maliciosos | Extensões executáveis bloqueadas; limite de tamanho `MAX_ATTACHMENT_SIZE_MB` |
| IA indisponível | Classificação por palavras-chave configuráveis |
