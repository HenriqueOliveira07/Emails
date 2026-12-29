# Sistema de Monitoramento de E-mails com WhatsApp

Sistema corporativo automatizado para monitoramento inteligente de e-mails com classificação por IA (Claude) e notificações via WhatsApp.

## Arquitetura

```
┌─────────────────────────────────────────────────────────────────┐
│                         NGINX (porta 80)                        │
│                    Reverse Proxy / Load Balancer                │
└────────────────────┬───────────────────────┬────────────────────┘
                     │                       │
          ┌──────────▼──────────┐  ┌────────▼────────┐
          │   Frontend Next.js  │  │  Backend FastAPI │
          │     (porta 3000)    │  │   (porta 8000)   │
          └─────────────────────┘  └────────┬────────┘
                                            │
                     ┌──────────────────────┼──────────────────────┐
                     │                      │                      │
           ┌─────────▼──────┐    ┌──────────▼──────┐    ┌─────────▼──────┐
           │   PostgreSQL   │    │     Redis        │    │  Celery Beat   │
           │    (dados)     │    │  (fila/cache)    │    │  (agendador)   │
           └────────────────┘    └─────────────────┘    └────────────────┘
                                          │
                              ┌───────────▼───────────┐
                              │    Celery Workers      │
                              │  (processamento IA)    │
                              └───────────────────────┘
```

## Fluxo de Processamento

```
Celery Beat (60s)
      │
      ▼
check_new_emails()
      │
      ▼
OutlookEmailReader ──► Microsoft Graph API
      │
      ▼
Pré-filtro (bloqueados, List-Unsubscribe, Precedence: bulk) ──► ignorado sem custo de IA
      │
      ▼
AIClassifier (Claude) ──► Prioridade + Resumo
      │
      ▼
Regras corporativas (VIP ≥ ALTO, importância alta, ação fora do expediente ⇒ CRÍTICO)
      │
      ├── CRÍTICO/ALTO ──► WhatsAppSender ──► Notificação imediata
      │
      ├── AttachmentHandler ──► /Emails_Importantes/YYYY/MM/DD/Sender/
      │
      └── PostgreSQL ──► Registro completo + Logs
                  │
                  ▼
      Marca como lido no Outlook (só após persistir — falhas são reprocessadas)
```

Diagramas detalhados (arquitetura corporativa, fluxograma operacional e modelo de dados) em
[`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

## Pré-requisitos

- Docker e Docker Compose v2+
- Conta Microsoft Azure com App Registration configurado
- API do WhatsApp (Twilio ou Meta Business)
- Chave API da Anthropic (Claude)

## Instalação Rápida

```bash
# 1. Clone o repositório
git clone https://github.com/henriqueoliveira07/emails.git
cd emails

# 2. Configure as variáveis de ambiente
cp .env.example .env
nano .env  # Preencha todas as variáveis obrigatórias

# 3. Suba os serviços
docker compose up -d

# 4. Verifique os logs
docker compose logs -f backend
docker compose logs -f celery-worker
```

## Configuração do Azure AD

1. Acesse [portal.azure.com](https://portal.azure.com)
2. **Azure Active Directory** → **Registros de aplicativo** → **Novo registro**
3. Nome: `Email Monitor`, tipo: **Contas neste diretório organizacional**
4. Em **Permissões de API** adicione (tipo **Aplicativo**):
   - `Mail.Read`
   - `Mail.ReadWrite`
   - `User.Read.All`
5. **Conceder consentimento do administrador**
6. Em **Certificados e segredos** crie um novo segredo
7. Copie: Client ID, Client Secret, Tenant ID → `.env`

## Configuração WhatsApp

### Twilio (recomendado para testes)
1. Crie conta em [twilio.com](https://twilio.com)
2. Ative o WhatsApp Sandbox
3. Configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`
4. `WHATSAPP_PROVIDER=twilio`

### Meta Business API (produção)
1. Crie app em [developers.facebook.com](https://developers.facebook.com)
2. Adicione produto **WhatsApp**
3. Configure `META_WHATSAPP_PHONE_NUMBER_ID`, `META_WHATSAPP_ACCESS_TOKEN`
4. `WHATSAPP_PROVIDER=meta`

### Template de mensagem (obrigatório para uso real)

Fora da janela de 24 h desde a sua última mensagem ao número remetente, o WhatsApp só entrega
*templates* aprovados. Cadastre um template de categoria **Utility**, idioma `pt_BR`, com este corpo:

```
Novo e-mail importante recebido
Prioridade: {{1}}
Remetente: {{2}}
Assunto: {{3}}
Horário: {{4}}
Resumo: {{5}}
Anexos: {{6}}
Abra o Outlook para ver a mensagem completa.
```

- **Twilio:** crie em *Content Template Builder*, envie para aprovação e preencha `TWILIO_CONTENT_SID` (`HX...`).
- **Meta:** crie no *WhatsApp Manager* e preencha `META_WHATSAPP_TEMPLATE_NAME`.

Com o campo vazio, o sistema envia texto livre, o que serve para testes no Sandbox. O resumo diário
e as mensagens manuais são sempre texto livre e podem ser recusados fora da janela.

## Serviços e Portas

| Serviço | Porta | Descrição |
|---------|-------|-----------|
| Nginx | 80 | Proxy principal |
| Frontend | 3000 | Dashboard Next.js |
| Backend | 8000 | API FastAPI |
| Flower | 5555 | Monitor Celery |

## Dashboard

Acesse `http://localhost` após iniciar os serviços.

**Funcionalidades:**
- Estatísticas em tempo real (atualização a cada 30s)
- Gráfico de distribuição por prioridade
- Tabela de e-mails com detalhes expandíveis
- Log de notificações WhatsApp enviadas
- Indicador de status das integrações
- Botão "Verificar Agora" para disparo manual

## API REST

Documentação completa: `http://localhost:8000/api/docs`

Principais endpoints:

```
GET  /api/dashboard/stats          # Estatísticas do dia
GET  /api/dashboard/recent-emails  # E-mails recentes
GET  /api/emails                   # Lista com filtros
POST /api/emails/{id}/reclassify   # Re-classificar com IA
GET  /api/dashboard/health         # Status das integrações
POST /api/settings/trigger-check   # Disparar verificação manual
POST /api/settings/trigger-summary # Enviar resumo diário
```

## Organização de Anexos

Os anexos são gravados em `/Emails_Importantes/` dentro dos containers, montado no host em
`./Emails_Importantes` (altere com `ATTACHMENTS_HOST_DIR`). A data usada é a do fuso `TIMEZONE`.

```
Emails_Importantes/
└── 2026/
    └── 05/
        └── 26/
            └── Fornecedor X/
                ├── boleto_maio_2026.pdf
                ├── boleto_maio_2026_abc6f2.pdf   ← duplicado renomeado
                └── nf_12345.xml
```

Tipos aceitos: PDF, XLSX/XLS, DOCX/DOC, CSV, ZIP, imagens (JPG/PNG/GIF), XML e TXT.
São bloqueados: executáveis e scripts (inclusive dupla extensão como `fatura.pdf.exe`),
Office com macro (`.docm/.xlsm/.pptm`), arquivos cujo conteúdo não bate com a extensão
(ex.: executável renomeado para `.pdf`) e imagens inline de assinatura.

## Prioridades

| Nível | Cor | Exemplos | WhatsApp |
|-------|-----|----------|----------|
| CRÍTICO | 🔴 | Sistema parado, emergência, vencimento hoje | ✅ Imediato |
| ALTO | 🟠 | Aprovações, contratos, pagamentos, diretoria | ✅ Imediato |
| MÉDIO | 🟡 | Fornecedores, clientes, pendências | ❌ |
| BAIXO | 🟢 | Informativos, atualizações rotineiras | ❌ |

A prioridade mínima para notificar é ajustável com `NOTIFY_MIN_PRIORITY`.

### Filtros personalizados

| Variável | Efeito |
|----------|--------|
| `VIP_SENDERS` | Lista JSON de e-mails ou domínios (`@cliente.com.br`). Nunca são tratados como spam e recebem prioridade mínima ALTO. |
| `BLOCKED_SENDERS` | Lista JSON de e-mails/domínios sempre ignorados, sem chamar a IA. |
| `BUSINESS_HOURS_START` / `END` | Expediente (fuso `TIMEZONE`). E-mail ALTO que exige ação fora dele ou no fim de semana sobe para CRÍTICO. |

## Comandos Úteis

```bash
# Ver logs em tempo real
docker compose logs -f celery-worker

# Disparar verificação manual
docker compose exec backend python -c "
from app.workers.tasks import check_new_emails
check_new_emails.delay()
"

# Acessar banco de dados
docker compose exec postgres psql -U emails_user -d emails_db

# Escalar workers
docker compose up -d --scale celery-worker=3

# Ver tarefas no Flower
open http://localhost:5555

# Migrações do banco (rodam automaticamente ao subir o backend)
docker compose exec backend alembic upgrade head
docker compose exec backend alembic revision --autogenerate -m "descrição"
```

## Testes

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
pytest -q                                   # testes unitários

# Teste de ponta a ponta do ciclo do worker (precisa de um PostgreSQL vazio)
TEST_DATABASE_URL=postgresql+asyncpg://user:senha@localhost:5432/emails_test pytest -q
```

O teste de integração simula Outlook, Claude e WhatsApp e verifica: newsletters e remetentes
bloqueados ignorados sem chamar a IA, anexo salvo na pasta correta, WhatsApp enviado só para
CRÍTICO/ALTO, e-mails marcados como lidos e nenhuma duplicidade numa segunda execução.

## Segurança e LGPD

- API REST e dashboard protegidos por token Bearer (`API_TOKEN`, comparação em tempo constante;
  `API_TOKENS` permite rotação). O dashboard pede o token na primeira chamada e o guarda só na aba.
- Credenciais criptografadas com Fernet (AES-128-CBC + HMAC-SHA256)
- Lista de tipos permitidos, bloqueio de executáveis/macros e verificação de assinatura (magic bytes)
- Logs de auditoria completos com retenção configurável
- Sem armazenamento de senhas em texto plano
- Conexões PostgreSQL com pool e timeout

## Variáveis de Ambiente Obrigatórias

```
API_TOKEN                  # Token de acesso da API/dashboard (openssl rand -hex 32)
OUTLOOK_CLIENT_ID          # Azure App Registration
OUTLOOK_CLIENT_SECRET      # Azure App Secret
OUTLOOK_TENANT_ID          # Azure Tenant ID
OUTLOOK_EMAIL_ADDRESS      # E-mail a monitorar
ANTHROPIC_API_KEY          # Claude API
WHATSAPP_TO_NUMBER         # Seu número WhatsApp
TWILIO_ACCOUNT_SID         # Twilio Account SID
TWILIO_AUTH_TOKEN          # Twilio Auth Token
WHATSAPP_PHONE_NUMBER      # Número Twilio WhatsApp
```

## Tecnologias

| Categoria | Tecnologia |
|-----------|-----------|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2.0 |
| IA | Claude (Anthropic) claude-sonnet-5-5 (configurável em `CLAUDE_MODEL`) |
| Fila | Celery 5, Redis 7 |
| Banco | PostgreSQL 16 |
| Frontend | Next.js 14, TailwindCSS, Recharts |
| E-mail | Microsoft Graph API, MSAL |
| WhatsApp | Twilio / Meta Business API |
| Container | Docker, Docker Compose |
| Proxy | Nginx |

---

Desenvolvido para ambiente corporativo — escalável, seguro e pronto para produção.

## Antes de colocar em produção

- **O monitoramento roda no seu servidor** (`docker compose up -d`), não na Routine do Claude: a Routine não executa a cada minuto nem mantém o serviço no ar.
- **Confira se a IA está ativa:** se a Claude API falhar (chave inválida, sem crédito), o sistema continua por palavras-chave e registra `claude_classification_failed` no log do `celery-worker`.
- **E-mails processados são marcados como lidos** no Outlook, inclusive newsletters ignoradas. Só mensagens não lidas são analisadas.
- **Primeira execução:** só entram não lidos das últimas 24 h (`INITIAL_LOOKBACK_HOURS`); os mais antigos ficam intactos.
- **Leitura do Outlook parada** (ex.: segredo do Azure expirado): após 3 falhas seguidas chega um WhatsApp com o motivo, repetido a cada 24 h até voltar. Se o servidor inteiro cair, não há aviso; use um monitor externo.
- **Falha ao salvar anexo:** o WhatsApp avisa e o erro vai para os logs, mas o download não é refeito; abra o e-mail original.
- **WhatsApp:** configure o template aprovado (seção *Template de mensagem*); sem ele, alertas fora da janela de 24 h podem ser recusados. O motivo da recusa imediata aparece no histórico de notificações.
- **Ciclos não se sobrepõem:** uma trava no PostgreSQL garante um ciclo por vez.
