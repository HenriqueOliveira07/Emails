# Arquitetura Corporativa e Fluxograma Operacional

## Visão de componentes

```mermaid
flowchart LR
    subgraph Fontes["Fontes de e-mail"]
        O365[Outlook 365<br/>Microsoft Graph API]
    end
    subgraph Core["Plataforma (Docker Compose)"]
        BEAT[Celery Beat<br/>agenda a cada 60s] --> Q[(Redis<br/>fila)]
        Q --> W[Celery Workers]
        API[FastAPI<br/>API REST] --> DB[(PostgreSQL)]
        W --> DB
        FE[Next.js<br/>Dashboard] --> NGINX[NGINX] --> API
    end
    subgraph Externos["Serviços externos"]
        CLAUDE[Claude API<br/>classificação + resumo]
        WA[WhatsApp API<br/>Twilio / Meta]
    end
    O365 --> W
    W --> CLAUDE
    W --> WA
    W --> FS[/Emails_Importantes/AAAA/MM/DD/Remetente/]
```

## Fluxograma operacional (por e-mail)

```mermaid
flowchart TD
    A[Beat dispara check_new_emails] --> B[Busca e-mails novos no Graph API]
    B --> C{Já processado?<br/>message_id no banco}
    C -- Sim --> Z[Ignora]
    C -- Não --> D{Remetente em lista de spam<br/>ou filtro personalizado?}
    D -- Sim --> L1[Log: ignorado] --> Z
    D -- Não --> E[Claude classifica:<br/>prioridade, categoria, resumo, spam]
    E -- falha da API --> E2[Fallback por palavras-chave]
    E --> F{is_spam?}
    E2 --> F
    F -- Sim --> L1
    F -- Não --> G[Salva anexos permitidos<br/>renomeia sem duplicar<br/>bloqueia extensões perigosas]
    G --> H[PDF: extrai texto + resumo<br/>Imagem: OCR<br/>Boleto/NF: extrai dados]
    H --> I{Prioridade >= limiar<br/>CRÍTICO/ALTO}
    I -- Sim --> J[Envia WhatsApp<br/>com retry]
    J --> K[Log de notificação]
    I -- Não --> M[Somente registra]
    K --> N[Grava EmailRecord + ProcessingLog<br/>tempo de processamento]
    M --> N
    N --> P[Dashboard atualiza métricas]
```

## Decisões de arquitetura

| Tema | Decisão | Motivo |
|---|---|---|
| Ingestão | Polling de 60s via Celery Beat (Graph API) | Simples e robusto; webhooks do Graph exigem endpoint público e renovação de assinatura |
| Classificação | Claude com `tool_use` forçado (saída estruturada) + fallback por palavras-chave | Saída sempre parseável; sistema continua operando se a API cair |
| Fila | Redis + Celery, workers escaláveis horizontalmente | Isola latência da IA/WhatsApp da API REST |
| Persistência | PostgreSQL (SQLAlchemy async) + Alembic | Logs auditáveis e migrações versionadas |
| Fuso horário | `TIMEZONE` (padrão `America/Sao_Paulo`) em notificações e pastas | Evita que e-mails após 21h caiam na pasta do dia seguinte |
| Segurança | Credenciais criptografadas (Fernet), sanitização de nomes de arquivo, bloqueio de executáveis, limite de tamanho | LGPD e proteção contra anexos maliciosos |

## Migrações

```bash
docker compose exec backend alembic revision --autogenerate -m "schema inicial"
docker compose exec backend alembic upgrade head
```

## Testes

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q
```
