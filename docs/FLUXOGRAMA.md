# Fluxograma Operacional

Fluxo de cada ciclo de `check_new_emails` (Celery Beat, a cada `CHECK_INTERVAL_SECONDS`).

```mermaid
flowchart TD
    A[Celery Beat<br/>a cada 60s] --> B[check_new_emails]
    B --> C{Graph API:<br/>e-mails não lidos}
    C -- erro --> C1[Log de erro de integração<br/>fim do ciclo]
    C -- ok --> D[Para cada e-mail<br/>abre SAVEPOINT]
    D --> E{Já existe no banco?<br/>message_id}
    E -- sim --> Z[Próximo e-mail]
    E -- não --> F[Classificação IA<br/>Claude / fallback por palavras-chave]
    F --> G{Spam / newsletter?}
    G -- sim --> G1[Log: e-mail ignorado<br/>marca como lido] --> Z
    G -- não --> H{Possui anexos?}
    H -- sim --> H1[Valida extensão e tamanho<br/>salva em /Emails_Importantes/AAAA/MM/DD/Remetente/<br/>renomeia duplicados, OCR/PDF]
    H -- não --> I
    H1 --> I[Grava EmailRecord + anexos]
    I --> J{Prioridade<br/>CRÍTICO ou ALTO?}
    J -- sim --> K[Envia WhatsApp<br/>Twilio ou Meta] --> K1[Grava NotificationLog<br/>SENT ou FAILED]
    J -- não --> L
    K1 --> L[Log: e-mail processado<br/>+ tempo de processamento]
    L --> M[COMMIT do savepoint<br/>marca como lido no Outlook] --> Z
    D -. exceção .-> X[ROLLBACK só deste e-mail<br/>continua NÃO lido<br/>reprocessado no próximo ciclo] --> Z
    Z --> N[Fim do lote: log do ciclo<br/>estatísticas]

    R[Beat: a cada 5 min] --> R1[retry_failed_notifications<br/>até 3 tentativas]
    S[Beat: 08:00] --> S1[send_daily_summary<br/>resumo do dia no WhatsApp]
    T[Beat: domingo 02:00] --> T1[cleanup_old_logs<br/>LOG_RETENTION_DAYS]
```

## Garantias do ciclo

| Situação | Comportamento |
|---|---|
| Falha ao processar um e-mail | Rollback apenas daquele e-mail; os demais do lote são gravados normalmente. O e-mail permanece **não lido** e é tentado de novo no próximo ciclo. |
| E-mail já processado | Ignorado pela verificação de `message_id` (idempotente). |
| Falha no envio do WhatsApp | Registrado como `FAILED` e reenviado pela tarefa de retry (até 3 vezes). |
| Anexo com extensão perigosa ou fora da lista permitida | Não é salvo; evento registrado em log. |
| Horário na mensagem | Convertido para `TIMEZONE` (padrão `America/Sao_Paulo`). |
