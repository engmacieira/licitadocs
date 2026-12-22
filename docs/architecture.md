# 🏗️ Arquitetura Técnica — LicitaDocs

Este documento consolida a visão arquitetural, as camadas do sistema, o modelo de persistência, as integrações externas e as diretrizes técnicas imutáveis do **LicitaDocs**.

---

## 1. Mapa de Serviços e Integrações

```mermaid
flowchart TD
    User["Usuário / Navegador"] -->|HTTPS| CF["Cloudflare (DNS & Segurança - licitadocs.com.br)"]
    CF --> Vercel["Vercel (Frontend React + Vite)"]
    Vercel -->|REST API + JWT + X-Request-ID| Render["Render (Backend FastAPI - Python 3.12 + uv)"]

    subgraph Backend["Backend (app/)"]
        MW["Middlewares (Audit, PayloadLimit, CorrelationID, RateLimit)"]
        Routers["routers/ (FastAPI + RBAC)"]
        Services["services/ (Regras de Negócio + Crawlers + IA)"]
        Repos["repositories/ (BaseRepository + SQLAlchemy)"]
        Models["models/ + schemas/ (ORM + Pydantic)"]
        MW --> Routers --> Services --> Repos --> Models
    end

    Render --> MW
    Models -->|prd| SupaDB[("Supabase PostgreSQL (prd)")]
    Models -->|dev / testes| NeonDB[("Neon PostgreSQL Serverless (dev)")]
    Services --> SupaStorage["Supabase Storage Privado & OAuth"]
    Services --> Resend["Resend (E-mails Transacionais)"]
    Services --> Gemini["Google Gemini API (AI Concierge RAG)"]
    Services --> PNCP["API Pública PNCP (Prospecção)"]
    Services --> WA["WhatsApp (Evolution API)"]
    Services --> Pay["Infinite Pay (Checkout + Webhooks)"]

    Render --> Sentry["Sentry (Erros Backend/Frontend)"]
    Vercel --> Sentry
    Vercel --> PostHog["PostHog (Analytics)"]

    Doppler["Doppler (licitadocs: dev / prd)"] -.->|Injeta env vars| Render
    Doppler -.->|Injeta env vars| Vercel
    Bitwarden["Bitwarden (Cofre Fora do Git)"] -.->|Logins admin, 2FA & recovery codes| Doppler
```

* **Tráfego de Produção:** Usuário → **Cloudflare** (`licitadocs.com.br`) → **Vercel** (Frontend) → **Render** (Backend FastAPI).
* **Persistência por Ambiente:** **Supabase** (PostgreSQL oficial `prd` + Storage privado) em produção; **Neon** (PostgreSQL serverless `dev`) em desenvolvimento local e testes.
* **Comunicação & Observabilidade:** **Resend** para e-mails transacionais (`EmailService`), **Zoho Mail** para e-mail corporativo/administrativo, **Sentry** para erros em tempo real (backend e frontend) e **PostHog** para analytics no frontend.
* **Segredos vs. Acessos:** **Doppler** injeta variáveis de runtime/build (`dev` e `prd`); **Bitwarden** armazena exclusivamente logins administrativos, chaves mestras, 2FA e recovery codes fora do repositório.

---

## 2. Arquitetura em Camadas

### Backend (`app/`) — Padrão MVC / Repository
* **`app/routers/`:** Controladores HTTP (FastAPI), validação de contratos de entrada/saída, injeção de dependências (`app/dependencies.py`) e enforcement de RBAC (`ADMIN`/`CLIENT`) e Multi-Tenancy (`MASTER`/`VIEWER`).
* **`app/services/`:** Lógica de negócio, orquestração de processos (`AIService`, `EmailService`, `WhatsAppService`, `DocumentNotificationService`, `PaymentService`, `PncpService`, `OrchestratorService`) e motor de crawlers (`app/services/crawlers/`).
* **`app/repositories/`:** Camada de acesso a dados via SQLAlchemy ORM (`BaseRepository` + repositórios por domínio), garantindo filtragem por tenant e *Soft Delete*.
* **`app/models/`:** Entidades relacionais SQLAlchemy (`User`, `Company`, `UserCompanyLink`, `Document`, `Certificate`, `EmissionRule`, `EmissionRequest`, `Message`, `AIUsage`, `PncpLead`, `PaymentEvent`, `AuditLog`).
* **`app/schemas/`:** Contratos Pydantic v2 para validação estrita e serialização.
* **`app/middlewares/` e `app/core/`:** `AuditMiddleware` (trilha de auditoria), `PayloadSizeLimitMiddleware` (limite de 20 MB), `asgi-correlation-id` (`X-Request-ID`), `slowapi` (rate limiting com suporte a `X-Forwarded-For`), `config.py` (`pydantic-settings` *fail-fast*) e `database.py` (*connection pool*).

### Frontend (`frontend/src/`) — Padrão Orchestrator / Feature
* **`src/pages/`:** Camada fina de roteamento com *lazy loading* (`App.tsx`) que delega para as features.
* **`src/features/`:** Módulos de domínio isolados contendo **Orquestradores** (estado e efeitos), hooks específicos e componentes de UI.
* **`src/services/`:** Clientes HTTP (Axios) segregados por domínio.
* **`src/types/`:** Fonte única de verdade para interfaces TypeScript (`index.ts` como barrel file — uso de `any` proibido).
* **`src/schemas/`:** Validação de formulários com Zod + React Hook Form.

---

## 3. Persistência e Storage

* **100% PostgreSQL (Restrição Imutável):** O LicitaDocs opera exclusivamente sobre **PostgreSQL 15+** — **Neon** em `dev`/testes e **Supabase** em `prd`. **O uso de SQLite é expressamente proibido**, inclusive em testes automatizados.
* **Migrações:** Gerenciadas via **Alembic** (`alembic/versions/`), mantendo sempre um único `head` ativo (`doppler run -- uv run alembic heads`).
* **Soft Delete:** Modelos críticos utilizam `SoftDeleteMixin` para preservação de histórico e conformidade legal.
* **Armazenamento de Arquivos:** Buckets privados no **Supabase Storage** (`documentos-usuarios` e `cofre-digital`) acessados com validação anti-IDOR no backend.

---

## 4. Integrações Externas

| Integração | Módulo Backend | Finalidade |
| :--- | :--- | :--- |
| **Supabase (Storage + OAuth)** | `app/utils/file_helper.py`, `auth_router.py` | Armazenamento privado de PDFs/documentos e login social OAuth |
| **Google Gemini (`google-genai`)** | `app/core/ai_client.py`, `ai_service.py` | Consultor IA (AI Concierge) com RAG sobre o cofre e cota diária (`AIQuotaRepository`, 30.000 tokens/dia) |
| **PNCP (API Pública)** | `app/services/pncp_service.py`, `pncp_lead_router.py` | Captura assíncrona de licitantes/fornecedores por UF e modalidade com deduplicação por CNPJ |
| **WhatsApp (Evolution API)** | `app/services/whatsapp_service.py`, `document_notification_service.py` | Alertas automáticos de vencimento/irregularidade com normalização de telefone BR e modo *no-op* quando desabilitado |
| **Infinite Pay** | `app/services/payment_service.py`, `payment_router.py` | Checkout, consulta de status e webhooks idempotentes de assinatura (`PaymentEvent`) |
| **Resend** | `app/services/email_service.py` | E-mails transacionais com templates Jinja2 via `BackgroundTasks` (usa a chave legada `SMTP_PASSWORD`) |
| **Sentry & PostHog** | `app/main.py`, `frontend/src/` | Rastreamento de erros (backend/frontend) e telemetria de produto (frontend) |

---

## 5. Motor de Crawlers e Viabilidade de Extração

O módulo `app/services/crawlers/` utiliza o padrão **Strategy** (`BaseCrawler` + `CrawlerFactory`) com `httpx` e `playwright`, orquestrado pelo `OrchestratorService` (atualmente com agendamento automático pausado no `main.py` enquanto a operação assistida/manual predomina).

| Categoria | Documento | Complexidade | Estratégia / Status |
| :--- | :--- | :---: | :--- |
| **Habilitação Jurídica** | Cartão CNPJ | Baixa (Nível 1) | `CartaoCNPJCrawler` via BrasilAPI/ReceitaWS (JSON → PDF) |
| **Habilitação Jurídica** | Contrato Social / RG-CPF Sócios | Manual (Nível 4) | `is_automatable: False` (envio manual / Junta Comercial) |
| **Fiscal & Trabalhista** | CND Trabalhista (TST) | Média (Nível 2) | `TSTCrawlerV1` (portal oficial) |
| **Fiscal & Trabalhista** | CRF do FGTS (Caixa) | Alta (Nível 3) | `FGTSCrawlerV1` (Playwright / validação HTML) |
| **Fiscal & Trabalhista** | CND Federal / Estadual / Municipal | Alta / Manual (Níveis 3–4) | Captcha complexo ou >5.000 portais municipais (operação assistida) |
| **Econômico-Financeira & Técnica** | Balanço, Atestados, Falência, Conselhos | Alta / Manual (Níveis 3–4) | Emissão manual / assistida pelo backoffice |

---

## 6. Diretrizes Imutáveis de Engenharia

1. **Zero Guessing Policy:** Nunca suponha nomes de arquivos, funções, campos de modelo ou métodos de repositório sem ler o código-fonte (ou consultar o grafo `graphify-out/`).
2. **PostgreSQL Mandatory:** Nunca introduza SQLite em código, fixtures ou CI.
3. **Gestão de Ambiente e Segredos:** Python 3.12 via `uv` (`pyproject.toml` + `uv.lock`) e variáveis injetadas exclusivamente via **Doppler** (`doppler run --`). Veja [ADR-0001](adr/0001-uv-package-manager.md) e [ADR-0002](adr/0002-doppler-secrets.md).
4. **Segurança e Isolamento:** Toda rota autenticada deve validar o vínculo do usuário com o `company_id` solicitado (`user_company_links`), exceto `ADMIN`.
