# 🤖 LicitaDocs

> Plataforma SaaS B2B/Concierge para gestão documental, habilitação licitatória, automação de certidões, consultoria com Inteligência Artificial e prospecção ativa via PNCP para o mercado público brasileiro.

---

## 📍 Visão Geral e Proposta de Valor

O **LicitaDocs** centraliza e automatiza a conformidade documental de empresas que participam de licitações públicas no Brasil. Evoluindo de um **Cofre Digital (Vault)** para um ecossistema completo de operação e inteligência comercial, a plataforma resolve três dores centrais:

1. **Conformidade Contínua (Cliente):** Organização centralizada de certidões e documentos societários, monitoramento de validades, exportação de kit completo em `.zip` e geração de declarações personalizadas (`.doc` e `.pdf`).
2. **Operação Concierge & Automação (Backoffice):** Gestão multi-tenant de empresas clientes, fila de solicitações e diretórios de emissão (Nacional, Estadual e Municipal), além de motor de crawlers para captura automatizada de certidões.
3. **Inteligência Aplicada & Prospecção (IA + PNCP):** Assistente virtual com RAG (*Retrieval-Augmented Generation*) focado no cofre da empresa e módulo administrativo de captação e abordagem de leads do **Portal Nacional de Contratações Públicas (PNCP)** com controle anti-SPAM.

---

## 🛠️ Arquitetura e Stack Tecnológica

O projeto segue uma arquitetura desacoplada entre API RESTful (Backend) e SPA (Frontend), com **PostgreSQL obrigatório em todos os ambientes** (desenvolvimento, testes e produção).

### Backend (`app/`)
* **Linguagem & Framework:** Python 3.12 (gerenciado com `uv`), FastAPI (`0.128.0`), Uvicorn e AnyIO.
* **Padrão Arquitetural:** MVC / Repository (`routers/` → `services/` → `repositories/` → `models/` + `schemas/`).
* **Banco de Dados & Migrações:** PostgreSQL 15+, SQLAlchemy (`2.0.45`) com *connection pool* configurado e *Soft Delete* (`SoftDeleteMixin`), Alembic (`1.18.3`) e integração com Supabase (`supabase`, `postgrest`, `storage3`).
* **Segurança & Middlewares:**
  * Autenticação JWT (`python-jose`, `PyJWT`, `bcrypt`/`passlib`) e RBAC (`admin` / `client`) com Multi-Tenancy (`MASTER` / `VIEWER`).
  * Rate Limiting global/por rota (`slowapi`).
  * Limite de tamanho de payload em uploads (`PayloadSizeLimitMiddleware` com máximo de 20 MB).
  * Trilha de auditoria sistêmica (`AuditMiddleware`) e rastreamento por `X-Request-ID` (`asgi-correlation-id`).
  * Documentação Swagger/ReDoc ocultada automaticamente quando `ENV=production`.
* **Automação & Crawlers:** Motor baseado em *Strategy Pattern* (`CrawlerFactory` e `BaseCrawler`) com `httpx` e `playwright` para emissão/consulta (`CartaoCNPJCrawler`, `FGTSCrawlerV1`, `TSTCrawlerV1`) e orquestração em `OrchestratorService` (APScheduler desativado/comentado no `main.py` atual; detalhes em [docs/architecture.md](docs/architecture.md)).
* **Inteligência Artificial:** SDK oficial do Google Gemini (`google-genai`, modelo `gemini-2.0-flash`) em `AIClient` + `AIService`, utilizando RAG sobre os documentos unificados do tenant e controle de cota diária (`DAILY_TOKEN_LIMIT = 30000`) via `AIQuotaRepository`.
* **Cache & Observabilidade:** Upstash Redis (`app/core/cache.py` via `rediss://` com TLS, inicialização *lazy*, timeout de 2s e fallback silencioso), Sentry (`app/core/sentry.py` com `sentry-sdk`, `send_default_pii=False` e sanitização de PII/tokens/CPF/CNPJ), `structlog`, envio de e-mails transacionais (`EmailService` via **Resend**, usando a chave legada `SMTP_PASSWORD`) e integração assíncrona com a API pública do PNCP (`PncpService`).

### Frontend (`frontend/`)
* **Core:** React 19 (`19.2.0`), TypeScript (`~5.9.3`), Vite (`7.2.4`).
* **Estilização & UI:** Tailwind CSS v4 (`@tailwindcss/vite`), Lucide React (`lucide-react`), Sonner (`sonner` para notificações).
* **Formulários, Roteamento & Dados:** React Router DOM (`^7.12.0`) com *lazy loading* de páginas, React Hook Form + Zod (`zod`), Axios (`axios`), `@supabase/supabase-js`.
* **Geração de Documentos & Analytics:** `@react-pdf/renderer`, `docx`, `file-saver`, `dompurify`, `posthog-js`, `@sentry/react`.
* **Padrão Arquitetural:** Orchestrator/Feature (`src/pages/` → `src/features/` → `src/services/` + `src/hooks/` + `src/types/`).
* **Testes:** Vitest (`^4.0.18`), React Testing Library e `jsdom`.

### Infraestrutura, Ambientes & CI/CD
* **Separação de Ambientes (`dev` vs `prd`):** O projeto opera exclusivamente com dois ambientes — **`dev`** (PostgreSQL **Neon**) e **`prd`** (PostgreSQL **Supabase**). **Não há ambiente `staging`** nem dependência de Docker local para desenvolvimento (incluindo banco e Redis).
* **Containers:** `Dockerfile` (Python `3.12-slim` + `uv` + Uvicorn) e `frontend/Dockerfile` (*multi-stage build* Node 22 Alpine → Nginx Alpine com [frontend/nginx.conf](frontend/nginx.conf) configurado para fallback SPA `try_files`).
* **Orquestração Local (Totalmente Opcional):** `docker-compose.yml` (PostgreSQL 15 local) e `docker-compose.test.yml` (PostgreSQL 15 em `tmpfs`), caso deseje subir um banco local em container — não é obrigatório para desenvolver nem para Redis.
* **Pipeline CI:** GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) executando testes em paralelo com `uv` (*matrix sharding*: 4 shards para `pytest` no backend com serviço `postgres:15` e 3 shards para `vitest` no frontend) em pushes de branches de trabalho e PRs para `main` e `develop`.

#### Serviços e Infraestrutura Gerenciada

| Serviço | Papel na Stack |
| :--- | :--- |
| **Render** (`licitadocs-api`) | Hospedagem do Backend FastAPI em produção (`prd`, via `Dockerfile` + `uv`); variáveis inseridas manualmente (sem sync automático do Doppler) |
| **Vercel** (`licitadocs-web`) | Build e deploy contínuo do Frontend React/Vite em produção (`prd`), com variáveis `VITE_*` em `visibility: config` |
| **Cloudflare** (`licitadocs.com.br`) | DNS e proteção de borda (Security.txt, Bot Fight Mode, TLS mínimo 1.2 e AI Labyrinth) |
| **Supabase** | PostgreSQL oficial de produção (`prd`) + Storage privado (`documentos-usuarios`, `cofre-digital`) |
| **Neon** | PostgreSQL serverless exclusivo para desenvolvimento local e testes (`dev`) |
| **Upstash Redis** | Cache gerenciado do backend via `rediss://` (TLS), sem dependência de Docker local |
| **Doppler** | Fonte única de verdade para variáveis de ambiente (projeto `licitadocs`: `dev` → Neon, `prd` → Supabase) |
| **Bitwarden** | Cofre de backup da equipe (e-mails donos das contas, logins, chaves mestras, 2FA e recovery codes — fora do Git) |
| **Resend** | E-mail transacional (`EmailService`, mantendo a chave legada `SMTP_PASSWORD`) |
| **Zoho Mail** | E-mail corporativo e caixas de entrada administrativas |
| **Sentry** | Captura de erros em tempo real no backend (`app/core/sentry.py`) e frontend (`frontend/src/lib/sentry.ts` + `ErrorBoundary`) |
| **PostHog** | Analytics de produto no frontend (`frontend/src/lib/posthog.ts` + `PostHogPageView.tsx`), ativo apenas em produção |

#### Observabilidade, Cache e Analytics (Guards e Segurança)
* **Sentry (`app/core/sentry.py` e `frontend/src/lib/sentry.ts` + `ErrorBoundary`):** Captura erros de backend e frontend com `send_default_pii=False`, sanitização de dados sensíveis (`before_send`/`beforeSend` mascarando Bearer tokens, headers sensíveis, CPF/CNPJ e PII do usuário) e *sample rate* conservador (`0.1` em produção). Permanece desabilitado automaticamente em `ENV == "test"` / `MODE === "test"` ou quando o DSN está ausente.
* **Upstash Redis (`app/core/cache.py`):** Cache via `rediss://` com TLS, inicialização *lazy*, timeout de 2s (`socket_connect_timeout` / `socket_timeout`) e fallback silencioso obrigatório quando ausente, em `ENV == "test"` ou em erro de rede/serialização. Usa namespace padronizado `licitadocs:{env}:{namespace}:{key}`, integrado em `GET /documents/types` (`catalog:document_types`, TTL padrão `300s`) com invalidação pós-`commit()` no repositório (`app/repositories/document_repository.py`).
* **PostHog (`frontend/src/lib/posthog.ts` e `frontend/src/components/PostHogPageView.tsx`):** Analytics de produto ativo apenas em produção (bloqueado em `MODE === "test"` e fora de `PROD` sem opt-in `VITE_POSTHOG_ENABLED=true`). Configurado para LGPD com `person_profiles: 'identified_only'`, `disable_session_recording: true`, pageviews explícitos via `<PostHogPageView />`, autocapture restrito a `a`/`button` com `mask_all_text: true` e `mask_all_element_attributes: true`, e helpers *no-op* seguros (`trackEvent`, `identifyUser`, `resetPostHog`).

---

## 🧩 Principais Módulos e Funcionalidades

### 1. Área do Cliente & Multi-Tenancy
* **Onboarding & Autenticação:** Cadastro completo, login, OAuth (Google/Azure via configuração), recuperação de senha, recuperação de e-mail por documento, verificação de e-mail, assinatura digital de contrato/procuração (`/contract-sign`, `/signature`) e checkout/pagamento (`/payment`).
* **Dashboard & Governança:** Funil de onboarding, gestão da empresa e equipe (`/company-settings`) com papéis corporativos (`MASTER` / `VIEWER`).
* **Modelos de Declarações (`/document-templates`):** Geração de documentos e declarações personalizadas com dados e logo da empresa, com exportação em `.doc` e `.pdf`.
* **Central de Ajuda (`/help-center`):** Comunicação direta com a equipe operacional via sistema de mensagens/tickets.

### 2. Cofre Digital & Emissão Automatizada
* **Gestão de Documentos (`/documents`):** Upload seguro, listagem unificada por categoria, visualização/download protegido contra IDOR/BOLA, versionamento e *Soft Delete*.
* **Exportação em Lote:** Geração em streaming de arquivo `.zip` (`stream-zip`) com os documentos válidos da empresa.
* **Diretórios & Fila de Emissão (`/emission-rules`):** Cadastro de regras e links de emissão por abrangência (Nacional, Estadual, Municipal) e fila de solicitações para emissão manual ou assistida.
* **Motor de Crawlers (`app/services/crawlers/`):** Estratégias modulares implementadas para Cartão CNPJ, FGTS e CNDT/TST.

### 3. Consultor IA (AI Concierge)
* **Chat Contextualizado (`ai_router.py`):** Responde dúvidas sobre a situação documental e de habilitação da empresa consultando em tempo real o status dos documentos no cofre (RAG).
* **Proteção contra Abuso:** Bloqueio automático ao atingir o limite diário de tokens por empresa (`AIQuotaRepository`).

### 4. Backoffice Administrativo (`/admin/*`)
* **Gestão Global:** Dashboard administrativo (`/admin/dashboard`), lista e detalhes de empresas (`/admin/companies`, `/admin/companies/:id`) com moderação de status e avisos.
* **Operação Documental:** Upload administrativo para clientes (`/admin/upload`), monitor de validades (`/admin/validity-monitor`), gestão de regras de emissão (`/admin/emission-rules`), emissão manual (`/admin/manual-emission/:ruleId`) e catálogo de tipos/categorias (`/admin/settings`).
* **Inbox Bilateral (`/admin/inbox`):** Central de atendimento para tickets e alertas entre clientes e administradores.

### 5. Prospecção PNCP & Controle Anti-SPAM (`/admin/leads`)
* **Captura & Sincronização (`pncp_lead_router.py` + `PncpService`):** Consulta assíncrona à API pública do PNCP por UF, modalidade e janela retroativa de dias, realizando *upsert* seguro de fornecedores (`PncpLead`).
* **CRM & Anti-SPAM:** Filtragem por texto, UF e status de elegibilidade (`all`, `ready`, `cooldown`, `never_contacted`), registro de contatos e janela de *cooldown* configurável (`cooldown_days`, padrão de 7 dias) para evitar abordagens repetitivas.

### 6. Auditoria & Segurança
* **Trilha de Auditoria (`/admin/audit-logs`):** Registro sistêmico via `AuditMiddleware` e `AuditLog` de ações críticas de negócio e requisições.
* **Integridade:** Validação matemática de CPF/CNPJ no backend e frontend, além de cabeçalhos de correlação (`X-Request-ID`).

---

## 📦 Estrutura do Projeto

```text
licitadocs/
├── .github/workflows/
│   └── ci.yml                      # Pipeline CI (Pytest em 4 shards + Vitest em 3 shards)
├── alembic/                        # Scripts e versões de migração do banco (Alembic)
├── app/                            # Backend FastAPI
│   ├── core/                       # Config (pydantic-settings), Database, AI Client, Rate Limit, Segurança
│   ├── middlewares/                # AuditMiddleware (trilha de auditoria sistêmica)
│   ├── models/                     # Entidades SQLAlchemy (Company, User, Document, Certificate, PncpLead, etc.)
│   ├── repositories/               # Camada de acesso a dados (BaseRepository e repositórios de domínio)
│   ├── routers/                    # Endpoints REST (auth, user, company, document, dashboard, message, emission_rule, ai, admin, pncp_lead)
│   ├── schemas/                    # Contratos Pydantic (validação e serialização)
│   ├── scripts/                    # Utilitários operacionais internos
│   ├── services/                   # Regras de negócio (AI, Email, Orchestrator, PNCP) e crawlers/
│   ├── templates/                  # Templates de documentos/e-mails
│   ├── tests/                      # Suíte de testes Pytest (unitários, integração e stress)
│   ├── utils/                      # Helpers (arquivos, validações, etc.)
│   ├── dependencies.py             # Injeção de dependências, auth JWT e RBAC
│   └── main.py                     # Entrypoint FastAPI, middlewares e registro de routers
├── docs/                           # Documentação técnica ativa (Docs-as-Code)
│   ├── adr/                        # Architecture Decision Records (ADRs)
│   ├── runbooks/                   # Runbooks operacionais (deploy, migrations, rotação)
│   ├── architecture.md             # Arquitetura técnica, camadas, integrações e regras imutáveis
│   ├── domain.md                   # Regras de negócio, entidades, RBAC e user stories ativas
│   └── historico/                  # Arquivo histórico (sprints, releases legadas e docs arquivados)
├── legal/                          # Documentos jurídicos (Contrato, Procuração, Termo de Aceite)
├── templates/                      # Minutas e modelos operacionais de comunicação
├── frontend/                       # Frontend React + TypeScript + Vite
│   ├── src/
│   │   ├── components/             # Componentes compartilhados e layouts (MainLayout, PublicLayout, ProtectedRoute)
│   │   ├── config/                 # Configurações da aplicação (app.config.ts)
│   │   ├── contexts/               # Contextos React (AuthContext)
│   │   ├── features/               # Módulos por domínio (Orchestrators, hooks e UI específica)
│   │   ├── hooks/                  # Hooks globais reutilizáveis
│   │   ├── lib/                    # Configurações de bibliotecas externas
│   │   ├── pages/                  # Páginas públicas, Client/ e Admin/
│   │   ├── schemas/                # Schemas Zod de validação
│   │   ├── services/               # Clientes HTTP (Axios) por domínio
│   │   ├── test/                   # Setup de testes Vitest
│   │   ├── types/                  # Interfaces e tipos centralizados (Single Source of Truth)
│   │   ├── utils/                  # Utilitários de formatação e validação
│   │   └── App.tsx                 # Roteamento principal e lazy loading
│   ├── Dockerfile                  # Build multi-stage (Node 22 + Nginx Alpine)
│   ├── nginx.conf                  # Configuração SPA e cache de estáticos
│   ├── package.json                # Scripts e dependências do frontend
│   └── README.md                   # Guia complementar específico do frontend
├── scripts/                        # Scripts de seed (reset_and_seed.py, seed_document_types.py)
├── .env.example                    # Catálogo de referência das variáveis (valores reais no Doppler)
├── .python-version                 # Versão Python fixada (3.12) para uv
├── AGENTS.md                       # Diretrizes arquiteturais e operacionais para agentes
├── CHANGELOG.md                    # Histórico oficial de versões (Keep a Changelog)
├── CONTRIBUTING.md                 # Fluxo de branches, commits e checklist de PR
├── alembic.ini                     # Configuração do Alembic
├── docker-compose.yml              # Banco PostgreSQL 15 local (porta 5433)
├── docker-compose.test.yml         # Banco PostgreSQL 15 em tmpfs para testes (porta 5435)
├── Dockerfile                      # Imagem Docker do Backend FastAPI (Python 3.12 + uv)
├── pyproject.toml                  # Dependências Python (produção + dev) e configuração do Pytest
└── uv.lock                         # Lockfile determinístico gerenciado pelo uv
```

---

## ⚙️ Setup Local, Variáveis de Ambiente e Operação

> **Única fonte de verdade:** este `README.md` centraliza todo o fluxo de setup e operação local do projeto. **Não use `pip install` nem crie arquivos `.env` manualmente** — o ambiente Python é gerenciado exclusivamente via **`uv`** e os segredos/variáveis são injetados em tempo de execução via **Doppler**.

### 1. Pré-requisitos
* **`uv`** (gerenciador de ambiente e pacotes Python — instala e utiliza automaticamente **Python 3.12** conforme [.python-version](.python-version))
* **`doppler` CLI** (gestão de segredos e variáveis de ambiente — projeto `licitadocs`, dois ambientes principais: `dev` no **Neon** e `prd` no **Supabase**)
* **Node.js** (`20+` e `npm`)
* *(Opcional)* **Docker & Docker Compose**, caso deseje subir PostgreSQL local em container.

### 2. Setup em Máquina Nova (Notebook Pessoal ou PC sem Docker)
Na raiz do repositório:

```bash
# 1. Atualizar o código
git pull

# 2. Sincronizar ambiente virtual (.venv) e dependências Python (produção + dev)
uv sync

# 3. Autenticar no Doppler e vincular este diretório ao projeto
doppler login
doppler setup
# Quando solicitado, selecione:
#   Projeto: licitadocs
#   Config:  dev
```

### 3. Comandos do Dia a Dia

#### A. Backend (API FastAPI)
```bash
doppler run -- uv run uvicorn app.main:app --reload
```
*Health check:* `http://localhost:8000/` (Swagger em `/docs` quando `ENV != production`).

#### B. Migrações de Banco de Dados (Alembic)
```bash
# Aplicar todas as migrações pendentes
doppler run -- uv run alembic upgrade head

# Verificar head atual
doppler run -- uv run alembic heads
```

#### C. Testes Backend (`pytest`)
```bash
doppler run -- uv run pytest
```
> **Isolamento garantido:** `app/tests/conftest.py` força `ENV=test`, remove `SENTRY_DSN` e `REDIS_URL` antes de importar a aplicação e **aborta imediatamente** caso detecte `ENV=production/prd` ou `supabase` na `DATABASE_URL`. Assim, os testes nunca enviam eventos ao Sentry nem tocam no Redis ou no banco de produção.
>
> No CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)), a execução é distribuída com `pytest-split` (`uv run pytest --splits 4 --group <1..4>`).

#### D. Frontend (React + Vite)
Consulte também o guia complementar em [frontend/README.md](frontend/README.md):
```bash
cd frontend && npm install && npm run dev
```
A interface estará disponível em `http://localhost:5173`.

**Checks, testes e build do Frontend** (a partir de `frontend/`):
```bash
npx vitest run      # Testes unitários e de componentes (Vitest — sem envio para Sentry/PostHog)
npm run coverage    # Cobertura de testes
npm run type-check  # Checagem de tipos TypeScript
npm run lint        # Lint (ESLint)
npm run build       # Build de produção
```
> Em `MODE=test`, tanto `initSentry()` quanto `initPostHog()` retornam `false` (no-op), garantindo zero chamadas externas de telemetria durante a suíte Vitest.

#### E. Docker Compose (Totalmente Opcional)
O desenvolvimento local **não depende de Docker** (nem para PostgreSQL nem para Redis). Os arquivos `docker-compose.yml` (porta `5433`) e `docker-compose.test.yml` (`tmpfs` na porta `5435`) permanecem apenas como opção caso deseje subir um PostgreSQL local em container:
```bash
docker compose up -d
```

### 4. Referência de Variáveis de Ambiente (Doppler, Render e Vercel)
O projeto utiliza **Doppler** (projeto `licitadocs`, apenas `dev` e `prd` — sem `staging`) como fonte única de verdade e **Bitwarden** como cofre de backup:
* **`dev`** → Banco **Neon** (desenvolvimento local e testes)
* **`prd`** → Banco **Supabase** (produção)

#### Matriz de Destino em Produção (`Render` vs `Vercel`)
* **Apenas Backend — Render (`licitadocs-api`, inserção manual, sem sync automático do Doppler):**
  * `SENTRY_DSN`, `REDIS_URL` (`rediss://...` com TLS)
  * Opcionais: `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` (`0.1`), `SENTRY_PROFILES_SAMPLE_RATE` (`0.0`), `REDIS_CACHE_TTL_SECONDS` (`300`)
* **Apenas Frontend — Vercel (`licitadocs-web`, `visibility: config` para prefixo `VITE_`):**
  * `VITE_SENTRY_DSN`, `VITE_POSTHOG_KEY`
  * Opcionais: `VITE_POSTHOG_HOST` (`https://us.i.posthog.com`), `VITE_POSTHOG_ENABLED`, `VITE_SENTRY_ENV`, `VITE_SENTRY_RELEASE`, `VITE_SENTRY_TRACES_SAMPLE_RATE`, `VITE_SENTRY_REPLAYS_SESSION_SAMPLE_RATE`, `VITE_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE`
* **Separação estrita:** **`REDIS_URL` nunca vai para a Vercel** e **`VITE_POSTHOG_KEY` / `VITE_SENTRY_DSN` nunca vão para o Render**.

O arquivo [.env.example](.env.example) existe apenas como catálogo de documentação das chaves ativas utilizadas pela aplicação:

| Categoria | Variáveis Ativas |
| :--- | :--- |
| **Ambiente & Infra** | `ENV` (`development`, `test`, `production`), `FRONTEND_URL`, `CORS_ORIGINS`, `ALLOWED_EXTENSIONS` |
| **Banco de Dados & Storage** | `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_KEY` |
| **Segurança & Auth (JWT/OAuth)** | `SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `RESET_TOKEN_EXPIRE_MINUTES`, `SUPABASE_JWT_SECRET` |
| **IA & Observabilidade (Backend)** | `GOOGLE_API_KEY`, `SENTRY_DSN`, `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE`, `SENTRY_PROFILES_SAMPLE_RATE` |
| **Cache (Upstash Redis — Backend)** | `REDIS_URL` (`rediss://...`), `REDIS_CACHE_TTL_SECONDS` (`300`) |
| **E-mail Transacional (Resend)** | `EMAILS_FROM_NAME`, `SMTP_PASSWORD` *(API Key do Resend)*, `EMAILS_FROM_EMAIL`, `ADMIN_EMAIL_NOTIFICATIONS` |
| **WhatsApp & Alertas (Evolution API)** | `WHATSAPP_ENABLED`, `WHATSAPP_API_URL`, `WHATSAPP_API_TOKEN`, `WHATSAPP_INSTANCE`, `WHATSAPP_TIMEOUT_SECONDS`, `DOCUMENT_EXPIRATION_ALERT_DAYS` |
| **Pagamentos (Stripe)** | `STRIPE_ENABLED`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_PRO_ANNUAL` *(opcional — sem ele usa `price_data` de `app/core/pricing.py`)*, `STRIPE_SUCCESS_URL`, `STRIPE_CANCEL_URL`, `STRIPE_TIMEOUT_SECONDS` |
| **Frontend (Vite / Vercel) & E2E** | `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_URL`, `VITE_COMING_SOON_MODE`, `VITE_SENTRY_DSN`, `VITE_SENTRY_ENV`, `VITE_SENTRY_RELEASE`, `VITE_SENTRY_TRACES_SAMPLE_RATE`, `VITE_SENTRY_REPLAYS_SESSION_SAMPLE_RATE`, `VITE_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE`, `VITE_POSTHOG_KEY`, `VITE_POSTHOG_HOST`, `VITE_POSTHOG_ENABLED`, `PLAYWRIGHT_BASE_URL`, `PLAYWRIGHT_SKIP_WEBSERVER` |

---

## 📚 Mapa da Documentação e Governança

1. **Contribuição e PRs:** Leia [CONTRIBUTING.md](CONTRIBUTING.md) para fluxo de branches, Conventional Commits e checklist obrigatório de PR.
2. **Histórico de Versões:** Acompanhe entregas e mudanças em [CHANGELOG.md](CHANGELOG.md) (releases anteriores até `v2.1.0` arquivadas em `docs/historico/releases/`).
3. **Arquitetura e Regras Técnicas:** Consulte [docs/architecture.md](docs/architecture.md) e [AGENTS.md](AGENTS.md) (Zero Guessing Policy e PostgreSQL obrigatório).
4. **Domínio e Regras de Negócio:** Consulte [docs/domain.md](docs/domain.md).
5. **Decisões Arquiteturais (ADRs):** Consulte [docs/adr/](docs/adr/) ([ADR-0001: uv](docs/adr/0001-uv-package-manager.md), [ADR-0002: Doppler](docs/adr/0002-doppler-secrets.md)).
6. **Operação e Deploy (Runbooks):** Consulte [docs/runbooks/deploy-and-migrations.md](docs/runbooks/deploy-and-migrations.md).
7. **Grafo de Arquitetura (Graphify):** Após alterações estruturais no código, atualize o grafo de conhecimento local executando `graphify update .` (instalação única via `uv tool install --python 3.12 graphifyy`).

---
**LicitaDocs** — Repositório privado.
