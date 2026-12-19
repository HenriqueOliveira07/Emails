# Arquitetura Corporativa e Fluxograma Operacional

## 1. Visão de componentes

```mermaid
flowchart LR
    subgraph Fontes["Fontes de e-mail"]
        O365[Outlook 365 / Microsoft Graph]
    end
    subgraph Core["Plataforma (Docker Compose)"]
        NG[Nginx] --> FE[Next.js Dashboard]
        NG --> API[FastAPI REST]
        BEAT[Celery Beat<br/>a cada 60s] --> R[(Redis<br/>fila)]
        R --> W[Celery Workers]
        API --> PG[(PostgreSQL)]
        W --> PG
    end
    subgraph Externos["Serviços externos"]
        CL[Claude API]
        WA[WhatsApp API<br/>Meta / Twilio]
    end
    O365 --> W
    W --> CL
    W --> WA
    W --> FS[/Emails_Importantes/AAAA/MM/DD/Remetente/]
```

## 2. Fluxograma operacional

```mermaid
flowchart TD
    A[Celery Beat dispara check_new_emails] --> B[Busca e-mails não lidos via Graph API]
    B --> C{Já processado?<br/>message_id no PostgreSQL}
    C -- Sim --> Z[Ignora]
    C -- Não --> D[Sanitiza conteúdo / LGPD]
    D --> F[Filtro de palavras de spam + Claude classifica:<br/>CRÍTICO / ALTO / MÉDIO / BAIXO + resumo + is_spam]
    F --> E{Spam / newsletter?}
    E -- Sim --> L1[Log: ignorado] --> Z
    E -- Não --> G{Possui anexos?}
    G -- Sim --> H[Valida extensão e tamanho<br/>bloqueia executáveis/scripts]
    H --> I[Salva em /Emails_Importantes/AAAA/MM/DD/Remetente/<br/>renomeia evitando duplicidade]
    G -- Não --> J
    I --> J{Prioridade ≥ limiar?}
    J -- Sim --> K[Envia WhatsApp formatado<br/>com retry exponencial]
    J -- Não --> M
    K --> M[Grava EmailRecord, anexos,<br/>NotificationLog, ProcessingLog + tempo]
    M --> N[Dashboard atualiza a cada 30s]
```

## 3. Camadas

| Camada | Tecnologia | Responsabilidade |
|---|---|---|
| Ingestão | Microsoft Graph (MSAL, client credentials) | Leitura de assunto, remetente, destinatários, corpo, anexos, data/hora |
| Orquestração | Celery + Redis | Agendamento (60s), filas, retries, escalabilidade horizontal |
| Inteligência | Claude API | Classificação de prioridade, resumo, categoria, extração de dados |
| Notificação | WhatsApp Cloud API / Twilio | Mensagem no formato `[PRIORIDADE] ...` |
| Persistência | PostgreSQL | E-mails, anexos, notificações, logs auditáveis |
| Arquivos | Volume Docker | Anexos organizados por data/remetente |
| Apresentação | Next.js + Tailwind | Painel de controle |
| Borda | Nginx | Proxy reverso, TLS, rate limit |

## 4. Segurança

- Credenciais criptografadas (Fernet) e lidas apenas de variáveis de ambiente.
- Princípio do menor privilégio no App Registration (apenas `Mail.Read`/`Mail.ReadWrite`).
- Bloqueio de anexos executáveis/scripts (.exe, .bat, .ps1, .vbs...) por extensão.
- Logs auditáveis em tabela própria; mascaramento de dados pessoais (LGPD).
- Escalabilidade: `docker compose up -d --scale celery-worker=N`.
