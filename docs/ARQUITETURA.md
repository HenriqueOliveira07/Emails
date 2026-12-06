# Arquitetura e Fluxograma Operacional

## Visão corporativa

```mermaid
flowchart LR
    subgraph Microsoft365[Microsoft 365]
        OUT[Caixa Outlook]
    end
    subgraph Plataforma[Plataforma Email Monitor - Docker]
        NGX[Nginx :80] --> FE[Next.js Dashboard]
        NGX --> API[FastAPI /api<br/>X-API-Key]
        BEAT[Celery Beat<br/>a cada 60s] --> RQ[(Redis<br/>fila)]
        RQ --> WK[Celery Workers]
        WK --> PG[(PostgreSQL<br/>e-mails, anexos, logs)]
        API --> PG
        API --> RQ
        WK --> FS[/Volume<br/>Emails_Importantes/AAAA/MM/DD/Remetente/]
    end
    OUT -- Microsoft Graph API --> WK
    WK -- Claude API --> AI[Classificação + resumo]
    WK -- Twilio ou Meta Cloud API --> WA[WhatsApp do usuário]
```

| Camada | Responsabilidade |
|---|---|
| Nginx | TLS/terminação, roteamento `/` → frontend e `/api` → backend |
| FastAPI | API REST protegida por `X-API-Key`; consultas do painel, reclassificação, disparos manuais |
| Celery Beat | Agenda: verificação de e-mails (60s), reenvio de falhas, resumo diário, limpeza de logs |
| Celery Workers | Pipeline de processamento (escala horizontal: `--scale celery-worker=N`) |
| Redis | Broker e backend de resultados do Celery |
| PostgreSQL | Registros de e-mails, anexos, notificações e logs de processamento (auditoria) |
| Claude API | Prioridade (CRÍTICO/ALTO/MÉDIO/BAIXO), categoria, spam, resumo, extração de boletos/NF |

## Fluxograma operacional

```mermaid
flowchart TD
    A[Beat dispara check_new_emails] --> B[Graph API: busca não lidos]
    B -->|falha| E1[Log erro de integração] --> Z[Fim do ciclo]
    B --> C{Já processado?<br/>message_id no banco}
    C -->|sim| Z
    C -->|não| D[Claude classifica<br/>prioridade, spam, resumo]
    D -->|API indisponível| D2[Fallback por palavras-chave<br/>palavra inteira]
    D --> F{Spam/newsletter?}
    D2 --> F
    F -->|sim| G[Registra como ignorado] --> Z
    F -->|não| H{Possui anexos?}
    H -->|sim| I[Bloqueia extensões perigosas e tamanho excessivo<br/>salva em AAAA/MM/DD/Remetente<br/>renomeia duplicados]
    I --> J[PDF: resumo IA · Imagem: OCR]
    H -->|não| K
    J --> K{Prioridade CRÍTICO ou ALTO?}
    K -->|sim| L[Envia WhatsApp formatado]
    L -->|falha| M[Notificação FAILED<br/>retry_failed_notifications]
    K -->|não| N[Somente registro]
    L --> O[Grava e-mail, anexos, notificação<br/>e tempo de processamento]
    M --> O
    N --> O
    O --> Z
```

## Segurança

- **Acesso à API**: header `X-API-Key` comparado em tempo constante; em produção, sem `API_ACCESS_KEY` configurada a API recusa as requisições (fail-closed). `/api/health` é público para health checks.
- **Credenciais**: somente via variáveis de ambiente / `.env` (fora do Git); utilitário Fernet em `app/utils/crypto.py` para segredos persistidos.
- **Anexos**: bloqueio de executáveis/scripts, limite de tamanho, nomes de pasta e arquivo sanitizados (sem path traversal).
- **LGPD**: retenção de logs configurável (`LOG_RETENTION_DAYS`), corpo de e-mail truncado antes de enviar à IA, dados apenas no ambiente da empresa.
