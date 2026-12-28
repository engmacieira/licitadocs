---
name: qa-ci-infra-ops
description: Guia operacional para QA (Pytest, Vitest, Playwright E2E), pipeline CI/CD no GitHub Actions, containers Docker/Nginx e governança de repositório no LicitaDocs. Acione ao alterar testes, fixtures, workflows, Dockerfiles, compose ou regras de operação do agente.
---

# QA, CI/CD, Infraestrutura & Governança Operacional

## Quando Acionar (Gatilhos)
- Criação ou manutenção de testes backend (`pytest`), unitários frontend (`vitest`) ou E2E (`playwright`).
- Alterações em `.github/workflows/ci.yml`, `Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf` ou `docker-compose*.yml`/`yaml`.
- Diagnóstico de falhas de banco de testes, mocks globais (`conftest.py`, `setup.ts`), sharding no CI ou conflito entre Vitest e Playwright.
- Dúvidas sobre governança (`AGENTS.md`, `.agents/rules/graphify.md`).

## Fonte de Verdade no Código
- **CI/CD & Dependências:**
  - [.github/workflows/ci.yml](file:///c:/projetos/licitadocs/.github/workflows/ci.yml) (pipeline principal de CI com 11 jobs e portão único `ci-gate`)
  - [.github/workflows/cd-smoke-test.yml](file:///c:/projetos/licitadocs/.github/workflows/cd-smoke-test.yml) (smoke test pós-deploy em produção ao fazer merge em `main`)
  - [.github/dependabot.yml](file:///c:/projetos/licitadocs/.github/dependabot.yml) (atualizações semanais para `github-actions`, `uv`, `npm` e `docker`)
- **Docker & Nginx:**
  - [Dockerfile](file:///c:/projetos/licitadocs/Dockerfile) (backend FastAPI)
  - [frontend/Dockerfile](file:///c:/projetos/licitadocs/frontend/Dockerfile) (`node:22-alpine` + `npm ci`) e [frontend/nginx.conf](file:///c:/projetos/licitadocs/frontend/nginx.conf)
  - [docker-compose.yml](file:///c:/projetos/licitadocs/docker-compose.yml), [docker-compose.test.yml](file:///c:/projetos/licitadocs/docker-compose.test.yml)
- **Testes Backend:** [pyproject.toml](file:///c:/projetos/licitadocs/pyproject.toml) (`[tool.pytest.ini_options]`, `[tool.ruff]`), [app/tests/conftest.py](file:///c:/projetos/licitadocs/app/tests/conftest.py), [.coveragerc](file:///c:/projetos/licitadocs/.coveragerc).
- **Testes Frontend & E2E:**
  - [frontend/package.json](file:///c:/projetos/licitadocs/frontend/package.json), [frontend/.nvmrc](file:///c:/projetos/licitadocs/frontend/.nvmrc) (Node `22`), [frontend/vite.config.ts](file:///c:/projetos/licitadocs/frontend/vite.config.ts), [frontend/src/test/setup.ts](file:///c:/projetos/licitadocs/frontend/src/test/setup.ts)
  - [frontend/playwright.config.ts](file:///c:/projetos/licitadocs/frontend/playwright.config.ts), [frontend/e2e/auth-and-upload.spec.ts](file:///c:/projetos/licitadocs/frontend/e2e/auth-and-upload.spec.ts)
- **Governança:** [AGENTS.md](file:///c:/projetos/licitadocs/AGENTS.md), [.agents/rules/graphify.md](file:///c:/projetos/licitadocs/.agents/rules/graphify.md).

## Arquitetura, Regras e Padrões Ativos

### 1. Pipeline CI/CD (`.github/workflows/ci.yml` & `cd-smoke-test.yml`)
- **Gatilhos (`ci.yml`):** fluxo 100% orientado a Pull Request — `pull_request` em `[develop, main]` (sem `on.push`, evitando reexecuções duplicadas pós-merge), `schedule` semanal (segundas 09:00 UTC para secret scanning e `dependency-audit`) e `workflow_dispatch` (validação completa sob demanda). `concurrency.cancel-in-progress` cancela apenas execuções obsoletas de `pull_request` (nunca cancela execuções manuais ou agendadas).
- **Hardening de Supply Chain:** `permissions: contents: read` por padrão; todas as GitHub Actions fixadas por **commit SHA completo**; download do Gitleaks validado via checksum `sha256sum -c`; `.github/dependabot.yml` monitorando `github-actions`, `uv`, `npm` e `docker`.
- **Jobs principais:**
  1. `changes` (`dorny/paths-filter` com `predicate-quantifier: some-with-excludes`): detecta alterações em `backend` (incluindo `.coveragerc` e `Dockerfile`, excluindo `app/**/*.md` e `alembic/README`), `frontend` (excluindo `frontend/**/*.md`), `docker_backend` (incluindo `alembic.ini`) e `docker_frontend`; em `workflow_dispatch` ativa validação completa; em `schedule` desativa builds/testes.
  2. `security`: executa Gitleaks v8.24.2 com verificação SHA-256 em todo evento (range de commits em `pull_request` ou working tree em `workflow_dispatch`/`schedule`).
  3. `backend-quality`: `ruff check --output-format=github app alembic` (bloqueante) + checagem incremental em arquivos Python alterados no PR (`ruff format --check` e `ruff check --select I,B,UP,S --ignore B008,S101,S105`) + resumo de segurança (`--select S`) no `$GITHUB_STEP_SUMMARY`.
  4. `backend-migrations`: Postgres 15 em `--tmpfs`, valida **único head** (`alembic heads` == 1), executa `uv run alembic upgrade head` uma única vez por execução e roda `uv run alembic check` (advisory até conciliar models sem migration pendente).
  5. `backend-tests` (4 shards, `fail-fast: false`): Python `3.12` via `uv`, Postgres 15 (`5435:5432`, `--tmpfs`), variáveis sintéticas (sem secrets reais), `pytest --splits 4 --group <1..4> --splitting-algorithm=least_duration --durations=10 --junitxml=... --cov=app` com upload de artefatos JUnit/coverage e resumo no `$GITHUB_STEP_SUMMARY`.
  6. `frontend-quality`: Node `22` (`frontend/.nvmrc`), `npm ci`, `npm run lint` e `npm run build` (`tsc -b && vite build`).
  7. `frontend-tests` (3 shards, `fail-fast: false`): Node `22`, `vitest run --shard=<1..3>/3 --reporter=junit --coverage` com upload de artefatos e resumo no `$GITHUB_STEP_SUMMARY`.
  8. `frontend-e2e`: Node `22`, cache de `~/.cache/ms-playwright`, `playwright install chromium` + `install-deps`, `npm run test:e2e` com upload do relatório HTML em falha.
  9. `docker-build`: validação de build (`push: false` + cache GHA) de `Dockerfile` e `frontend/Dockerfile` quando seus manifestos/Dockerfiles mudam.
  10. `dependency-audit` (advisory): roda em PR para `main`, `schedule` semanal e `workflow_dispatch`; executa `pip-audit --no-dev` e `npm audit --omit=dev --audit-level=high` publicando tabela resumo no `$GITHUB_STEP_SUMMARY`.
  11. `ci-gate`: portão único obrigatório para Branch Protection (`if: always()`), consolidando o resultado de todos os jobs obrigatórios/condicionais em tabela resumo.
- **Smoke Test Pós-Deploy (`cd-smoke-test.yml`):** dispara em `push` para `main` (após janela de 90s) e `workflow_dispatch`, validando disponibilidade HTTP do Frontend (`vars.PROD_WEB_URL || https://licitadocs.com.br`) e da API (`vars.PROD_API_URL`, se configurada).

### 2. QA Backend (`pyproject.toml` & `app/tests/conftest.py`)
- `pyproject.toml` (`[tool.pytest.ini_options]`, `[tool.ruff]`) define `pythonpath = ["."]`, `asyncio_mode = "auto"`, markers `slow` e `asyncio`, filtros de `DeprecationWarning` e baseline Ruff (`target-version = "py312"`, `select = ["E4", "E7", "E9", "F"]`).
- `conftest.py` carrega `.env.test` com `override=False` (preservando variáveis injetadas pelo Doppler/CI), aborta (`pytest.exit`) se `ENV` for `production`/`prd`, se `DATABASE_URL` não estiver definida ou se apontar para `supabase` (PostgreSQL `dev`/teste obrigatório; SQLite proibido), e força `ENV=test` removendo `SENTRY_DSN` e `REDIS_URL` antes de importar `app.*`.
- `setup_db` (`scope="session", autouse=True`) executa `Base.metadata.drop_all` e `create_all` (pulando ambos quando `PYTEST_USE_ALEMBIC_SCHEMA=true`) e faz `engine.dispose()` no teardown; `db_session(setup_db)` reutiliza o mesmo `engine` da sessão e executa `rollback()` ao final de cada teste.
- `client` faz override de `get_db` e desativa rate limiting (`limiter.enabled = False`).
- Fixtures DRY disponíveis: `generate_valid_cpf`, `generate_valid_cnpj`, `test_user`, `auth_headers`, `test_company`, `test_category`, `test_doc_type`, `test_emission_rule`, `admin_user`, `admin_headers`.
- `mock_email_service` (`autouse=True`) faz patch em `EmailService` (`send_verification_email`, `send_new_company_alert`, `send_password_reset_email`, `send_email_recovery_email`).

### 3. QA Frontend & E2E (`fix/divida-tecnicas` — HEAD `4581d9d2`)
- **Scripts (`frontend/package.json`):** `dev`, `build` (`cross-env NODE_OPTIONS="--max-old-space-size=4096" tsc -b && vite build`), `lint`, `test` (`vitest`), `coverage` (`vitest run --coverage`), `type-check` (`tsc --noEmit`), `test:e2e` (`playwright test`).
- **Vitest (`frontend/vite.config.ts` & `src/test/setup.ts`):** `globals: true`, `environment: 'jsdom'`, `css: false`, coverage `v8`. `setup.ts` mocka `@react-pdf/renderer`, `docx`, `file-saver` e `window.URL.createObjectURL`, com `cleanup()` no `afterEach`.
- **Isolamento E2E:** `vite.config.ts` define `test.exclude: ['e2e/**', 'node_modules/**', 'dist/**']` para impedir que o Vitest execute specs do Playwright.
- **Playwright (`frontend/playwright.config.ts` & `frontend/e2e/`):**
  - `testDir: './e2e'`, `fullyParallel: true`, `forbidOnly: !!process.env.CI`, `retries: process.env.CI ? 2 : 0`, `workers: process.env.CI ? 1 : undefined`, `reporter: 'html'`, `trace: 'on-first-retry'`, `screenshot: 'only-on-failure'`, projeto `chromium` (`Desktop Chrome`).
  - `baseURL` usa `PLAYWRIGHT_BASE_URL` (padrão `http://localhost:5173`); `webServer` roda `npm run dev` (desativado se `PLAYWRIGHT_SKIP_WEBSERVER=true`).
  - `frontend/e2e/auth-and-upload.spec.ts` intercepta APIs via `page.route` (`/auth/token`, `/users/me`, `/users/me/companies`, `/documents/**`, `/companies/`, `/documents/types`, `/documents/upload`), cria JWT sintético (`createMockJwt`) para `jwt-decode` no `AuthContext` e injeta `@LicitaDoc:token` e `@LicitaDoc:companyId` no `localStorage`.

### 4. Infraestrutura Docker & Nginx (Opcional no Desenvolvimento Local)
- **Backend (`Dockerfile`):** `python:3.12-slim` com binário `uv` (`uv sync --frozen --no-dev --no-install-project`), `WORKDIR /src`, copia `app/`, `alembic.ini` e `alembic/`, expõe `8000` e inicia `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- **Frontend (`frontend/Dockerfile` & `frontend/nginx.conf`):** Build multi-stage (`node:22-alpine` -> `nginx:alpine`), porta `80`, fallback SPA `try_files $uri $uri/ /index.html;` e cache de `6M` para assets estáticos.
- **Compose (Opcional — desenvolvimento local usa Neon via Doppler, sem Docker obrigatório para banco ou Redis):**
  - `docker-compose.yml`: `db` (`postgres:15-alpine`, `licitadocs_db`, porta `5433:5432`, volume `postgres_data`).
  - `docker-compose.test.yml`: `db-test` (`postgres:15-alpine`, `licitadocs_db_test`, porta `5435:5432`, `tmpfs /var/lib/postgresql/data`, `healthcheck`).

### 5. Governança Operacional (`AGENTS.md` & `graphify.md`)
- Consultar `graphify-out/` (`graphify query` / `GRAPH_REPORT.md`) antes de varrer arquivos e rodar `graphify update .` após alterações estruturais.
- Seguir **Zero Guessing Policy**, **PostgreSQL Mandatory**, rastreabilidade no Linear (equipe `LIC`, `In Progress` -> `Done`) e Conventional Commits com chave da issue (ex.: `feat(core): LIC-12 ...`).

## Armadilhas, Legados e O Que Evitar
- **Misturar E2E com Vitest:** Nunca colocar specs Playwright fora de `frontend/e2e/` sem atualizar `test.exclude` em `vite.config.ts`.
- **Quebrar mocks globais:** Não remover `mock_email_service` no `conftest.py` nem os mocks de `@react-pdf/renderer`, `docx` e `file-saver` em `frontend/src/test/setup.ts`.

## Checklist de Validação Antes de Concluir
- [ ] Testes backend rodando isolados via `doppler run -- uv run pytest` (sem SQLite, sem envio ao Sentry e sem tocar no Redis/Supabase).
- [ ] `cd frontend && npx vitest run` e `npm run build` passando sem capturar arquivos de `frontend/e2e/` e sem envio para Sentry/PostHog.
- [ ] `cd frontend && npm run type-check` e `npm run test:e2e` (quando aplicável a fluxos UI/E2E) validados.
- [ ] Alterações em `ci.yml`, `Dockerfile` ou `docker-compose*.yml` mantêm compatibilidade com sharding, portas (`5433`/`5435`/`8000`/`80`) e `nginx.conf`.
- [ ] Grafo atualizado (`graphify update .`) após mudança estrutural e issue atualizada no Linear.
