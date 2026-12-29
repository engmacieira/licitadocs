# 🚀 Runbook: Deploy, Migrations e Gestão de Acessos

Guia operacional objetivo para deploy em produção, execução segura de migrações Alembic entre **Neon (`dev`)** e **Supabase (`prd`)**, e governança de segredos (**Doppler** vs **Bitwarden**).

---

## 1. Ambientes e Serviços Ativos

O LicitaDocs opera com **apenas dois ambientes** (`dev` e `prd`) — **não há ambiente `staging`** nem dependência de Docker local para desenvolvimento (banco ou Redis):

| Ambiente | Doppler Config | Banco PostgreSQL | Uso |
| :--- | :---: | :--- | :--- |
| **Desenvolvimento / Testes** | `dev` | **Neon** (serverless) | Desenvolvimento local, validação de migrations e suíte `pytest` |
| **Produção** | `prd` | **Supabase** (PostgreSQL oficial + Storage) | Aplicação em produção |

**Topologia de Produção:**
* **DNS & Borda de Segurança:** **Cloudflare** (`licitadocs.com.br` com Security.txt, Bot Fight Mode, TLS mínimo 1.2 e AI Labyrinth)
* **Frontend:** **Vercel** (`licitadocs-web`, build e deploy contínuo a partir de `frontend/`)
* **Backend:** **Render** (`licitadocs-api`, hospedagem FastAPI via `Dockerfile` + `uv`)
* **Cache:** **Upstash Redis** (`rediss://` com TLS, sem dependência de Docker local)
* **E-mail Transacional:** **Resend** (`EmailService`, via chave legada `SMTP_PASSWORD`)
* **E-mail Corporativo:** **Zoho Mail** (caixas administrativas e institucionais)
* **Erros em Tempo Real:** **Sentry** (backend `app/core/sentry.py` e frontend `frontend/src/lib/sentry.ts` + `ErrorBoundary`)
* **Analytics de Produto:** **PostHog** (frontend `frontend/src/lib/posthog.ts` + `PostHogPageView.tsx`, apenas em produção)

---

## 2. Pré-Checklist de Deploy

1. Confirmar que o Pull Request passou em todos os checks do CI (`.github/workflows/ci.yml`: 4 shards backend + 3 shards frontend).
2. Confirmar que há **apenas 1 head** no Alembic:
   ```bash
   doppler run -- uv run alembic heads
   ```
3. Conferir se toda nova variável documentada no `.env.example` já está cadastrada no **Doppler** (`dev` e `prd`) e espelhada no destino correto (**Render** manualmente para backend; **Vercel** com `visibility: config` para prefixo `VITE_` no frontend), validando previamente com `doppler run -c prd -- uv run python tools/smoke_env.py --scope backend --deploy-gate`.
4. Para migrations com alterações destrutivas (drop de coluna/tabela, mudança de tipo ou backfill pesado), realizar **backup/snapshot** prévio no painel do **Supabase** antes de aplicar em `prd`.

---

## 3. Execução Segura de Migrations (Neon → Supabase)

**Regra obrigatória:** valide **sempre** a migration primeiro no **Neon (`dev`)** antes de aplicá-la no **Supabase (`prd`)**.

### Passo 1 — Validar no Neon (`dev`)
```bash
doppler run -- uv run alembic current
doppler run -- uv run alembic upgrade head
doppler run -- uv run pytest
```

### Passo 2 — Aplicar no Supabase oficial (`prd`)
```bash
doppler run -c prd -- uv run alembic current
doppler run -c prd -- uv run alembic upgrade head
doppler run -c prd -- uv run alembic current
```

---

## 4. Deploy (Render & Vercel)

1. **Migrations primeiro:** execute o Passo 2 acima antes de liberar código que dependa de novas colunas/tabelas em `prd`.
2. **Backend (Render — `licitadocs-api`):** o merge em `main` dispara o build via `Dockerfile` (`python:3.12-slim` + `uv sync --frozen --no-dev --no-install-project`). As variáveis de ambiente em produção são **inseridas manualmente no painel do Render** (não há sync automático com o Doppler). No startup (`lifespan` em `app/main.py`), `app/core/startup_checks.py` executa o smoke test de backend e aborta o deploy automaticamente em caso de falha crítica. Valide `GET /`, os logs iniciais no painel do Render e a ausência de erros no **Sentry**.
3. **Frontend (Vercel — `licitadocs-web`):** o merge em `main` dispara o `npm run build`, que executa antes do Vite o gate `frontend/tools/smoke-env.mjs` (validando `VITE_API_URL` via `GET /`, `VITE_SUPABASE_*`, `VITE_SENTRY_DSN`, `VITE_POSTHOG_*` e bloqueando vazamento de segredos de backend) e publica sob o domínio protegido pelo **Cloudflare** (`licitadocs.com.br`).
4. **Rollback:**
   * **Aplicação:** acione *Rollback / Redeploy* da revisão estável anterior diretamente nos painéis do **Render** (`licitadocs-api`) ou **Vercel** (`licitadocs-web`).
   * **Migration:** inspecione `downgrade()` na revisão em `alembic/versions/` e execute `doppler run -c prd -- uv run alembic downgrade -1` apenas se a reversão não causar perda de dados; em alterações irreversíveis, restaure o backup do Supabase.

---

## 5. Gestão de Acessos, Matriz de Variáveis e Rotação

Separação estrita de responsabilidades entre **Doppler** (fonte única de verdade para variáveis de ambiente) e **Bitwarden** (cofre de backup):

| Tipo de Credencial | Onde Fica | Regra |
| :--- | :---: | :--- |
| **Variáveis de aplicação** (`dev` e `prd`) | **Doppler** (`licitadocs` / `dev` e `prd`) | Fonte única de verdade; nunca em `.env` commitado |
| **Backup de contas, logins, senhas, 2FA/recovery codes e faturamento** (Render, Vercel, Supabase, Neon, Upstash, Doppler, Resend, Cloudflare, Zoho Mail, Sentry, PostHog) | **Bitwarden** | **Exclusivamente** no cofre de backup da equipe — nunca no Git nem em arquivos soltos |

### Matriz de Destino de Variáveis (Backend vs Frontend)

| Destino | Modo de Configuração | Variáveis |
| :--- | :--- | :--- |
| **Apenas Backend — Render (`licitadocs-api`)** | Inserção **manual** no painel do Render (sem sync automático do Doppler) | Obrigatórias/ativas de observabilidade e cache: `SENTRY_DSN`, `REDIS_URL` (`rediss://...` com TLS). Opcionais: `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` (`0.1`), `SENTRY_PROFILES_SAMPLE_RATE` (`0.0`), `REDIS_CACHE_TTL_SECONDS` (`300`). *(Além das demais variáveis de backend: `ENV`, `DATABASE_URL`, `SECRET_KEY`, `SUPABASE_*`, `GOOGLE_API_KEY`, `SMTP_PASSWORD`, `WHATSAPP_*`, `INFINITEPAY_*`.)* |
| **Apenas Frontend — Vercel (`licitadocs-web`)** | Variáveis com prefixo `VITE_` (`visibility: config`) | `VITE_SENTRY_DSN`, `VITE_POSTHOG_KEY`. Opcionais: `VITE_POSTHOG_HOST` (`https://us.i.posthog.com`), `VITE_POSTHOG_ENABLED`, `VITE_SENTRY_ENV`, `VITE_SENTRY_RELEASE`, `VITE_SENTRY_TRACES_SAMPLE_RATE`, `VITE_SENTRY_REPLAYS_SESSION_SAMPLE_RATE`, `VITE_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE`. *(Além de `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_URL`, `VITE_COMING_SOON_MODE`.)* |

> **Regra de isolamento obrigatório:**
> * **`REDIS_URL` NÃO vai para a Vercel** (segredo exclusivamente de backend).
> * **`VITE_POSTHOG_KEY` e `VITE_SENTRY_DSN` NÃO vão para o Render** (chaves exclusivamente de frontend).

### Rotação de Chaves
1. Gere a nova credencial no provedor correspondente.
2. Atualize o valor no **Doppler** (`prd` e, se aplicável, `dev`).
3. Para variáveis de backend, atualize também **manualmente** no painel do **Render** (`licitadocs-api`) e acione o reinício/redeploy; para variáveis `VITE_*`, atualize na **Vercel** (`licitadocs-web`) e dispare um novo build/deploy.
4. Valide o fluxo impactado (e verifique ausência de erros no **Sentry**) antes de revogar a chave antiga.
5. **Nota sobre `SECRET_KEY`:** rotacionar `SECRET_KEY` invalida todos os JWTs ativos (usuários precisarão autenticar novamente).
