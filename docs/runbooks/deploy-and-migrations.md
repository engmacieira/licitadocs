# 🚀 Runbook: Deploy, Migrations e Gestão de Acessos

Guia operacional objetivo para deploy em produção, execução segura de migrações Alembic entre **Neon (`dev`)** e **Supabase (`prd`)**, e governança de segredos (**Doppler** vs **Bitwarden**).

---

## 1. Ambientes e Serviços Ativos

O LicitaDocs opera com **apenas dois ambientes principais** (sem ambiente de staging intermediário):

| Ambiente | Doppler Config | Banco PostgreSQL | Uso |
| :--- | :---: | :--- | :--- |
| **Desenvolvimento / Testes** | `dev` | **Neon** (serverless) | Desenvolvimento local, validação de migrations e suíte `pytest` |
| **Produção** | `prd` | **Supabase** (PostgreSQL oficial + Storage) | Aplicação em produção |

**Topologia de Produção:**
* **DNS & Segurança:** **Cloudflare** (`licitadocs.com.br`)
* **Frontend:** **Vercel** (build e deploy contínuo a partir de `frontend/`)
* **Backend:** **Render** (hospedagem FastAPI via `Dockerfile` + `uv`)
* **E-mail Transacional:** **Resend** (`EmailService`, via chave legada `SMTP_PASSWORD`)
* **E-mail Corporativo:** **Zoho Mail** (caixas administrativas e institucionais)
* **Erros em Tempo Real:** **Sentry** (backend e frontend)

---

## 2. Pré-Checklist de Deploy

1. Confirmar que o Pull Request passou em todos os checks do CI (`.github/workflows/ci.yml`: 4 shards backend + 3 shards frontend).
2. Confirmar que há **apenas 1 head** no Alembic:
   ```bash
   doppler run -- uv run alembic heads
   ```
3. Conferir se toda nova variável documentada no `.env.example` já está cadastrada no **Doppler** (`dev` e `prd`).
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
2. **Backend (Render):** o merge em `main` dispara o build via `Dockerfile` (`python:3.12-slim` + `uv sync --frozen --no-dev --no-install-project`) com variáveis sincronizadas do **Doppler (`prd`)**. Valide `GET /` e os logs iniciais no painel do Render e no **Sentry**.
3. **Frontend (Vercel):** o merge em `main` dispara o build Vite e publica sob o domínio gerenciado no **Cloudflare** (`licitadocs.com.br`).
4. **Rollback:**
   * **Aplicação:** acione *Rollback / Redeploy* da revisão estável anterior diretamente nos painéis do **Render** (backend) ou **Vercel** (frontend).
   * **Migration:** inspecione `downgrade()` na revisão em `alembic/versions/` e execute `doppler run -c prd -- uv run alembic downgrade -1` apenas se a reversão não causar perda de dados; em alterações irreversíveis, restaure o backup do Supabase.

---

## 5. Gestão de Acessos, Segredos e Rotação

Separação estrita de responsabilidades entre **Doppler** e **Bitwarden**:

| Tipo de Credencial | Onde Fica | Regra |
| :--- | :---: | :--- |
| **Variáveis de aplicação** (runtime/build: `DATABASE_URL`, `SECRET_KEY`, `SUPABASE_KEY`, `SMTP_PASSWORD`, `GOOGLE_API_KEY`, `INFINITEPAY_*`, `WHATSAPP_*`, `SENTRY_DSN`, `VITE_*`) | **Doppler** (`licitadocs` / `dev` e `prd`) | Injetadas automaticamente em runtime/build; nunca em `.env` commitado |
| **Dono das contas, logins, senhas, 2FA/recovery codes e faturamento** (Render, Vercel, Supabase, Neon, Doppler, Resend, Cloudflare, Zoho Mail, Sentry) | **Bitwarden** | **Exclusivamente** no cofre da equipe — nunca no Git nem em arquivos soltos no Drive |

### Rotação de Chaves no Doppler
1. Gere a nova credencial no provedor correspondente.
2. Atualize o valor no **Doppler** (`prd` e, se aplicável, `dev`).
3. Acione o reinício/redeploy do serviço no **Render** (ou **Vercel** para variáveis `VITE_*`).
4. Valide o fluxo impactado (e verifique ausência de erros no **Sentry**) antes de revogar a chave antiga.
5. **Nota sobre `SECRET_KEY`:** rotacionar `SECRET_KEY` invalida todos os JWTs ativos (usuários precisarão autenticar novamente).
