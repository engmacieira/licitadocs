# 📋 Changelog

Todas as mudanças notáveis deste projeto são documentadas neste arquivo.

O formato segue o padrão [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adere ao [Versionamento Semântico (SemVer)](https://semver.org/lang/pt-BR/).

> **Nota sobre histórico legado:** As release notes detalhadas das versões `v0.1.0` até `v2.1.0` permanecem preservadas em `docs/historico/releases/`. A partir desta versão, todo o histórico de mudanças passa a ser mantido **exclusivamente** neste `CHANGELOG.md`.

---

## [Unreleased]

### Adicionado
* **Migração de Pagamentos para Stripe & Painel Financeiro Administrativo (ADR 0003):**
  * Configuração centralizada de preços em `app/core/pricing.py` (`annual_price_brl` e `monthly_price_brl`) exposta via `GET /payments/plans` como fonte única da verdade.
  * Checkout Stripe (`POST /payments/checkout`) em `mode="payment"` com suporte a **Cartão de Crédito e PIX** para assinatura anual (365 dias), webhook oficial `POST /payments/webhook/stripe` com validação `Stripe-Signature` e idempotência em `payment_events`, além de migration Alembic `e7a1c3f9b2d4`.
  * Hardening: bloqueio de `PATCH /companies/{company_id}/onboarding-step?step=payment` para usuários não-`ADMIN`.
  * Frontend do cliente: `OrderSummary.tsx` exibindo valores reais (sem desconto falso de `R$ 0,00`), `StripeCheckoutForm.tsx`, polling automático em `/payment/success` e remoção do legado `MockPaymentForm.tsx`.
  * Painel Financeiro Admin: nova página `/admin/payments` (*Financeiro & Assinaturas*) com KPIs e histórico de eventos/webhooks, coluna dedicada de *Assinatura* em `CompaniesTable.tsx`, atalho no `AdminDashboard` e card `CompanySubscriptionCard.tsx` com ajuste manual auditado em `CompanyDetails`.
* **Auditoria de Variáveis de Ambiente e Gates de Deploy (`tools/smoke_env.py`, `app/core/startup_checks.py`, `frontend/tools/smoke-env.mjs`):**
  * Smoke test CLI (`tools/smoke_env.py`) com saída detalhada por variável, suporte a `--scope all|backend|frontend`, `--deploy-gate`, `--strict` e `--json`, reutilizando o módulo compartilhado `app/core/startup_checks.py`.
  * Gate automático de startup no **Render** via `lifespan` em `app/main.py` (ativo em `ENV=production`, pulado em `ENV=test`) aplicando política em 2 níveis (bloqueia em `FAIL`/`WARN` nos críticos `settings`, `db`, `supabase`, `resend` e em credenciais inválidas nos opcionais, tolerando timeouts transitórios de rede em `redis`/`gemini`/`sentry`).
  * Gate automático de build na **Vercel** (`frontend/tools/smoke-env.mjs` no `npm run build`), validando `VITE_API_URL` (incluindo `GET /` no Render), `VITE_SUPABASE_*`, `VITE_SENTRY_DSN`, `VITE_POSTHOG_*` e bloqueando vazamento de segredos de backend (`DATABASE_URL`, `REDIS_URL`, `SUPABASE_KEY`, `SECRET_KEY`, `SMTP_PASSWORD`, `GOOGLE_API_KEY`) para a Vercel.
  * Paridade completa do `.env.example` com `app/core/config.py` e `app/tests/conftest.py` (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `TEST_DATABASE_URL`, `PYTEST_USE_ALEMBIC_SCHEMA`, `STARTUP_SMOKE_TEST`).
* **Hardening e Evolução Completa da Pipeline CI/CD (`.github/workflows/ci.yml`, `cd-smoke-test.yml`, `dependabot.yml`):**
  * Job dedicado `backend-migrations` (único head Alembic, `alembic upgrade head` executado uma única vez por pipeline e `alembic check` advisory para detecção de drift entre models e migrations).
  * Job `frontend-e2e` executando testes Playwright (Chromium com cache) e upload de relatório HTML em falhas.
  * Job `docker-build` validando build de `Dockerfile` e `frontend/Dockerfile` (`push: false` com cache GHA).
  * Workflow pós-deploy `.github/workflows/cd-smoke-test.yml` para validação de saúde do Frontend e API em `main`.
  * `.github/dependabot.yml` para atualizações semanais de `github-actions`, `uv`, `npm` e `docker`.
  * Relatórios JUnit XML, cobertura (`pytest-cov` / `@vitest/coverage-v8`) e resumos automáticos no `$GITHUB_STEP_SUMMARY` em todos os jobs críticos e na auditoria de dependências (agora também agendada semanalmente via `schedule:`).
  * Supply-chain hardening: todas as GitHub Actions fixadas por commit SHA completo e verificação `sha256sum -c` no download do Gitleaks.
  * Padronização de Node.js `22` (`frontend/.nvmrc` e `engines.node` em `frontend/package.json`).
* **Observabilidade com Sentry (Backend e Frontend):** módulos `app/core/sentry.py` e `frontend/src/lib/sentry.ts` integrados ao `ErrorBoundary`, com `send_default_pii=False`, sanitização de PII/tokens/CPF/CNPJ (`before_send`/`beforeSend`), *sample rate* conservador (`0.1` em produção) e desativação automática em `ENV=test` / `MODE=test` ou sem DSN.
* **Cache gerenciado com Upstash Redis (`app/core/cache.py`):** suporte a `rediss://` com TLS (sem Docker local), inicialização *lazy*, timeout de `2s`, fallback silencioso obrigatório em ausência/teste/erro, namespace `licitadocs:{env}:{namespace}:{key}` e integração em `GET /documents/types` com invalidação pós-`commit()` em `app/repositories/document_repository.py`.
* **Analytics de produto com PostHog (`frontend/src/lib/posthog.ts` + `PostHogPageView.tsx`):** ativo apenas em produção (bloqueado em `test` e fora de `PROD` sem `VITE_POSTHOG_ENABLED=true`), `person_profiles: 'identified_only'`, `disable_session_recording: true`, autocapture restrito a `a`/`button` com mascaramento LGPD e helpers *no-op* (`trackEvent`, `identifyUser`, `resetPostHog`).
* **Blindagem de isolamento em testes (`app/tests/conftest.py`):** bloqueio explícito contra execução com `ENV=production/prd` ou `DATABASE_URL` apontando para Supabase, além de limpeza automática de `SENTRY_DSN` e `REDIS_URL`.
* Migração completa do backend e CI para **`uv`** (`pyproject.toml`, `uv.lock`, `.python-version` fixado em Python `3.12`) com `[dependency-groups]` (`dev`) e `[tool.pytest.ini_options]`.
* Adoção do **Doppler** (`licitadocs` / `dev` e `prd`, sem `staging`) como fonte oficial de segredos e variáveis de ambiente locais (`doppler run --`), com **Bitwarden** como cofre de backup, eliminando a dependência de `.env` manual e de Docker local.
* Reestruturação da documentação para o padrão *Docs-as-Code*: criação de `CONTRIBUTING.md`, `CHANGELOG.md`, `docs/architecture.md`, `docs/domain.md`, ADRs (`docs/adr/0001-uv-package-manager.md`, `docs/adr/0002-doppler-secrets.md`) e runbook operacional (`docs/runbooks/deploy-and-migrations.md`).
* Configuração do **Graphify** via `uv tool install --python 3.12 graphifyy` e `.graphifyignore` enxuto.

### Alterado
* **Otimização da Pipeline de CI para fluxo 100% orientado a Pull Request (`.github/workflows/ci.yml`):**
  * Removido gatilho `on.push` em `develop` e `main`, eliminando execuções duplicadas pós-merge, corridas paralelas em PRs `develop` → `main` e disparos fora de escopo; removidos também o step `Run Gitleaks (Push commits)` e o disparo redundante de `dependency-audit` em `push` na `main`.
  * Refinado o job `changes` (`dorny/paths-filter`) com `predicate-quantifier: some-with-excludes`, inclusão de `.coveragerc` em `backend` e `alembic.ini` em `docker_backend`, e exclusão de documentação interna (`!app/**/*.md`, `!alembic/README`, `!frontend/**/*.md`).
* `Dockerfile` atualizado para `python:3.12-slim` com binário oficial do `uv` e `uv sync --frozen --no-dev --no-install-project`.
* Pipeline `.github/workflows/ci.yml` migrado para `astral-sh/setup-uv@v4` com cache em `uv.lock`, `uv sync --frozen` e `uv run alembic/pytest`.
* `README.md` consolidado como única fonte de verdade de setup e operação local.
* Documentos jurídicos (`docs/juridico/`) e minutas (`docs/minutas/`) separados da documentação técnica de engenharia.

### Removido
* `requirements.txt` e `pytest.ini` (consolidados em `pyproject.toml` e `uv.lock`).
* Artefatos legados e rastreamento indevido de `frontend/coverage/` no índice Git (`app/services/crawlers/tst_crawler_poc.py`, `frontend/public/favicon-licitadocs(antigo).png`, `docs/historico/releases/v0.9.0_BLINDAGEM (sprint10).md`).

### Segurança
* **Onda 5 P3 — Hardening: Autoescape E-mail, Open Redirect, Sentry PII e WhatsApp HTTPS (`#121`):**
  * `app/services/email_service.py`: habilitado `autoescape=select_autoescape(["html", "xml"])` no `jinja2.Environment`, neutralizando injeção HTML via `company_name` nos alertas administrativos.
  * `PaymentSuccessOrchestrator.tsx` e `PaymentSuccess.tsx`: removida leitura de `receipt_url` da query string (usando apenas `latest_receipt_url` retornado pelo backend autenticado) e adicionada validação estrita `https:` + whitelist de origens Stripe (`getSafeReceiptUrl`).
  * `app/core/sentry.py`: `include_local_variables=False` em `sentry_sdk.init` e sanitização de `frame["vars"]` em `sanitize_sentry_event` para evitar vazamento de CPF/CNPJ.
  * `app/services/whatsapp_service.py` e `app/core/startup_checks.py`: validação unificada via `Settings` resolvido e bloqueio de URLs remotas sem HTTPS no adapter antes do envio de credenciais.
* **Onda 4 P2 — Persistência de Soft-Delete e Atribuição de Auditoria (`#120`):**
  * `CompanyRepository.delete` e `EmissionRuleRepository.delete` agora efetivam `db.commit()` (com rollback em falhas) via `BaseRepository.soft_delete(..., commit=True)` antes de retornar sucesso e só disparam eventos de auditoria após o commit confirmado.
  * `DELETE /admin/companies/{company_id}` e `DELETE /emission-rules/{rule_id}` propagam explicitamente `actor_id=str(current_admin.id)` para a auditoria, evitando perda de atribuição de `AuditLog.user_id` entre worker threads síncronas do FastAPI.
* **Onda 3 P2 — Integridade de Onboarding e Aprovação de Documentos (`#119`):**
  * `PATCH /companies/{company_id}/onboarding-step?step=contract` agora exige verificação server-side de que `Contrato SaaS Assinado` e `Procuração Assinada` (com anexos físicos válidos) foram enviados pela empresa (preservando override de `ADMIN`), mantendo `step=payment` bloqueado para clientes.
  * `POST /documents/upload` agora força `is_client_upload=True` e status inicial pendente para não-admins, rejeitando com `403` tentativas de clientes de enviar `is_client_upload=false` ou sobrescrever `status`.
* **Onda 2 P1 — Multi-Tenancy, RBAC (`VIEWER`/`MASTER`) e Suspensão de Empresas (`#118`):**
  * `verify_company_access` e `get_active_company_ids_for_user` (`app/dependencies.py`) agora validam `Company.is_active == True` e `Company.deleted_at IS NULL` para não-admins, bloqueando acesso de empresas suspensas em perfil, equipe, documentos, dashboard e fila de emissão (preservando acesso administrativo).
  * `POST /documents/upload`, `DELETE /documents/{item_id}` e `POST /emission-rules/{rule_id}/requests` agora exigem `required_role=UserCompanyRole.MASTER.value`, bloqueando mutações por membros `VIEWER`.
  * `GET /companies/` e `GET /companies/{company_id}` passaram a exigir usuário/admin ativo (`get_current_active_admin` / `get_current_active_user`).
  * `POST /ai/chat` e `GET /emission-rules/resolve` agora validam acesso via `verify_company_access`, fechando acesso por vínculos revogados e IDOR de localização.
  * `PATCH /messages/{message_id}/read` agora valida o papel do destinatário via `MessageRepository.can_user_mark_message_as_read`, impedindo remetentes de forjar confirmação de leitura.
* **Onda 1 P0 — Autenticação, OAuth e Vazamento de Tokens (`#117`):**
  * `POST /auth/oauth-register` agora exige e valida token Bearer do provedor OAuth (`audience="authenticated"`), deriva `sub` e `email` exclusivamente do token verificado e bloqueia conflitos de identidade, contas inativas ou contas administrativas.
  * Fallback JWT em `app/dependencies.py` passa a exigir `type == "access"`, rejeitando tokens de `email_verification`, `password_reset` ou sem `type` como sessão Bearer.
  * Tokens de recuperação de senha (`POST /auth/reset-password`) agora usam fingerprint HMAC do `password_hash` atual e atualização condicional atômica, tornando-os de uso único e invalidados após qualquer troca de senha (`PATCH /users/me/password`).
  * `PostHogPageView.tsx` e `frontend/src/lib/posthog.ts` sanitizam URLs (`origin + pathname`) via `sanitizeUrlForAnalytics` e `before_send` em todos os eventos (inclusive `$pageleave`), impedindo vazamento de `?token=...` para analytics.

---

## [2.1.0] - 2026-11-21

### Adicionado
* **Pagamentos e Recorrência (Infinite Pay):** endpoints em `/payments` (`PaymentService`, `PaymentRepository`, `PaymentEvent`) com checkout, consulta de status e webhooks idempotentes; fluxo completo em `frontend/src/features/Payment/`.
* **WhatsApp & Alertas de Documentos:** adapter `WhatsAppService` (Evolution API), serviço `DocumentNotificationService` (`POST /admin/notifications/documents/dispatch`) e painel operacional `WhatsAppSection.tsx`.
* **Prospecção PNCP & CRM Anti-SPAM:** modelo `PncpLead` (`pncp_leads`), `PncpService`, rotas `/admin/leads` com janela de cooldown anti-SPAM e painel `AdminLeadsPage`.
* **E-mail Transacional & OAuth Híbrido:** `EmailService` via Resend API com templates Jinja2 em `BackgroundTasks`, verificação de e-mail (`is_email_verified`) e login social via Supabase OAuth (`POST /auth/oauth-register`).
* **Páginas Legais & Observabilidade:** páginas `TermsOfUse` e `PrivacyPolicy`, configuração centralizada `app.config.ts`, integração com **Sentry** (backend + frontend), **PostHog** e suíte E2E com **Playwright**.

### Alterado
* Troca de senha isolada em `PATCH /users/me/password` (`PasswordUpdateDTO`), removida de `UserUpdate`.
* `ALLOWED_EXTENSIONS` centralizado em `app/core/config.py`; *lazy loading* de rotas e separação de *vendor chunks* no frontend.
* Otimização do CI com sharding (4 shards backend / 3 shards frontend) e filtros de caminho.

### Corrigido
* Alinhamento dos buckets privados do Supabase Storage (`documentos-usuarios` e `cofre-digital`) e rotas de download.
* Loop infinito de re-renderização em `CompanySettings` e redirecionamento indevido para login em rotas públicas no interceptor Axios.

---

## [2.0.4] - 2026-04-15

### Alterado
* Otimização de gatilhos no workflow de CI/CD, incluindo bypass para alterações fora do escopo de testes.

---

## [2.0.3] - 2026-04-15

### Adicionado
* Integração da API Gemini aos módulos automatizados de manutenção/CI.

---

## [2.0.2] - 2026-04-15

### Alterado
* Sincronização da branch `main` com otimizações de cobertura de testes e documentação.

---

## [2.0.1] - 2026-04-15

### Corrigido
* Estabilização de infraestrutura de automação/IA e correção de caminhos no pipeline de CI.

---

## [2.0.0] - 2024-05-22

### Adicionado
* **Motor de Automação de Certidões (Strategy Pattern):** crawlers para Cartão CNPJ (BrasilAPI), TST e FGTS.
* **Cofre Digital de Alta Performance:** gestão centralizada de documentos com *Unified DTOs* e storage em nuvem.
* **Central de Mensagens Bilateral:** Inbox Administrativo e Help Center para clientes.
* **Trilha de Auditoria (`AuditLog`)** e **Soft Delete** nos modelos principais.

### Alterado
* Migração integral para **PostgreSQL** com *Connection Pool* otimizado e arquitetura MVC/Repository desacoplada.
* Blindagem RBAC (`ADMIN` / `CLIENT`, `MASTER` / `VIEWER`), política *Fail Fast* de variáveis críticas e validação matemática de CPF/CNPJ.
* Deploy em produção na AWS EC2 via Docker Compose e CI espelhado com PostgreSQL dedicado.

### Corrigido
* *Race conditions* em cliques múltiplos via *Optimistic Concurrency Control*, travas contra uploads abusivos e erros de codificação no Windows.
