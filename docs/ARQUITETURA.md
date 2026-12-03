# Arquitetura Corporativa e Fluxograma Operacional

## 1. Visão em camadas

```mermaid
flowchart TB
    subgraph Fontes["Fontes de e-mail"]
        O365[Outlook 365<br/>Microsoft Graph API]
    end

    subgraph Borda["Borda"]
        NGINX[Nginx<br/>reverse proxy / TLS]
    end

    subgraph App["Aplicação"]
        FE[Painel Next.js + Tailwind]
        API[FastAPI<br/>X-API-Key]
        BEAT[Celery Beat<br/>agendador 60s]
        WRK[Celery Workers<br/>filas high / low]
    end

    subgraph Dados["Dados"]
        PG[(PostgreSQL<br/>e-mails, anexos, logs)]
        RD[(Redis<br/>fila + resultados)]
        FS[/Volume /Emails_Importantes/]
    end

    subgraph Externos["Serviços externos"]
        CL[Claude API<br/>classificação + resumo]
        WA[WhatsApp<br/>Twilio / Meta Cloud API]
    end

    Usuario((Usuário)) --> NGINX --> FE
    NGINX --> API
    FE -->|REST| API
    API --> PG
    API -->|trigger manual| RD
    BEAT -->|enfileira check_new_emails| RD --> WRK
    WRK -->|OAuth2 client credentials| O365
    WRK --> CL
    WRK --> WA
    WRK --> PG
    WRK --> FS
```

| Componente | Responsabilidade | Escala |
|---|---|---|
| Celery Beat | Dispara `check_new_emails` a cada `CHECK_INTERVAL_SECONDS`, resumo diário, retentativas e limpeza de logs | 1 instância (singleton) |
| Celery Workers | Leitura Graph, classificação IA, anexos, WhatsApp | Horizontal: `docker compose up --scale celery-worker=N` |
| FastAPI | API REST do painel, disparos manuais, health check | Horizontal atrás do Nginx |
| PostgreSQL | Fonte da verdade: `email_records`, `email_attachments`, `notification_logs`, `processing_logs` | Réplica de leitura opcional |
| Redis | Broker e backend de resultados do Celery | Redis Sentinel em produção |

## 2. Fluxograma operacional (por ciclo)

```mermaid
flowchart TD
    A([Celery Beat - a cada 60s]) --> B[Obter token MSAL]
    B -->|falha| E1[Log erro de integração<br/>status Outlook = falha] --> Z
    B --> C[Graph: buscar e-mails não lidos]
    C --> D{Novos e-mails?}
    D -->|não| Z([Registrar ciclo e tempo de processamento])
    D -->|sim| F{message_id já processado?}
    F -->|sim| N[Ignorar duplicata] --> L
    F -->|não| G[Claude: prioridade, categoria,<br/>resumo, spam, ação]
    G -->|API indisponível| G2[Fallback por palavras-chave]
    G2 --> H
    G --> H{Spam / newsletter?}
    H -->|sim| I[Registrar como ignorado] --> L
    H -->|não| J{Possui anexos?}
    J -->|sim| K[Validar extensão, tamanho, ZIP<br/>salvar em /AAAA/MM/DD/Remetente/<br/>renomear duplicatas<br/>PDF → texto, imagem → OCR]
    J -->|não| M
    K --> M{Prioridade CRÍTICO ou ALTO?}
    M -->|sim| W[Enviar WhatsApp formatado]
    W -->|falha| W2[notification_logs status=failed<br/>retry_failed_notifications]
    W --> P
    W2 --> P
    M -->|não| P[Persistir no PostgreSQL]
    P --> Q[Marcar como lido no Outlook]
    Q --> L{Mais e-mails no lote?}
    L -->|sim| F
    L -->|não| Z
```

## 3. Matriz de prioridade

| Prioridade | Critério | Ação |
|---|---|---|
| CRÍTICO | Sistema parado, falha, erro, vencimento hoje, "urgente" | WhatsApp imediato |
| ALTO | Aprovação, contrato, assinatura, pagamento, auditoria | WhatsApp imediato |
| MÉDIO | Cliente, fornecedor, pendência, orçamento | Painel + resumo diário |
| BAIXO | Informativos, respostas automáticas | Apenas registro |

O Claude recebe remetente, assunto, corpo, importância do Outlook e presença de
anexos. Se a API falhar, o fallback por palavras-chave (`PRIORITY_*_KEYWORDS`)
garante que nenhum e-mail fique sem classificação.

## 4. Segurança e LGPD

- **Acesso**: `X-API-Key` em todas as rotas do painel; Nginx deve ficar atrás de VPN ou SSO corporativo.
- **Segredos**: somente via `.env`/secret manager; credenciais persistidas são cifradas com Fernet (`ENCRYPTION_KEY`).
- **Outlook**: permissão de aplicação `Mail.ReadWrite` restrita à caixa monitorada via
  *Application Access Policy* do Exchange Online.
- **Anexos**: allowlist de extensões, bloqueio de executáveis, macros, extensões duplas e ZIPs suspeitos; limite de tamanho.
- **LGPD**: minimização (apenas prévia do corpo enviada ao WhatsApp), retenção configurável (`LOG_RETENTION_DAYS`),
  trilha de auditoria em `processing_logs`.
