# 🛠️ Guia de Uso — `tools/check_deps.py`

Script local para verificar novas versões **estáveis** das dependências diretas do **LicitaDocs** (Backend via PyPI e Frontend via npm Registry), sem depender do GitHub ou disparar execuções de CI.

* Usa **apenas biblioteca padrão do Python 3.12** (não adiciona dependências ao `pyproject.toml`).
* Lê as versões reais instaladas em `pyproject.toml` + `uv.lock` e `frontend/package.json` + `frontend/package-lock.json`.
* **Ignora pré-releases** (`alpha`, `beta`, `rc`, `dev`, `canary`) para evitar falsos positivos como `supabase 3.0.0a1`.
* Classifica automaticamente o que está **travado (`LOCK:major` / `LOCK:minor`)** vs o que está pronto para atualização *minor/patch*.

---

## 💻 Como Usar no Dia a Dia

Execute sempre a partir da raiz do repositório:

```powershell
# Relatório completo (exibe apenas pacotes com versão estável mais nova)
uv run python tools/check_deps.py

# Somente pacotes travados/major aguardando planejamento de migração
uv run python tools/check_deps.py --locked-only

# Filtrar apenas Backend (PyPI) ou apenas Frontend (npm)
uv run python tools/check_deps.py --backend-only
uv run python tools/check_deps.py --frontend-only

# Exibir todos os pacotes diretos (incluindo os já atualizados)
uv run python tools/check_deps.py --all

# Exportar em JSON (útil para passar ao agente + Context7)
uv run python tools/check_deps.py --json
```

### Simular resolução do Dependabot localmente (sem dar push)
Antes de alterar travas no `pyproject.toml` ou `.github/dependabot.yml`, simule localmente o mesmo resolvedor `uv` usado pelo Dependabot (sem alterar o `uv.lock`):

```powershell
uv lock --upgrade --dry-run
```

---

## 🌿 Fluxo Seguro Recomendado (Sempre em Branch Dedicada)

**Regra de ouro:** nunca teste upgrades de dependências *major* ou pacotes travados direto na `develop`. Se algo quebrar, o problema fica isolado na branch e a `develop` permanece limpa.

1. **Crie uma branch dedicada a partir da `develop` atualizada:**
   ```powershell
   git checkout develop
   git pull origin develop
   git checkout -b chore/upgrade-deps-YYYY-MM
   ```
2. **Consulte o que há de novo e estável:**
   ```powershell
   uv run python tools/check_deps.py --locked-only
   ```
3. **Revise *breaking changes* com Context7 antes de atualizar:**
   * Peça ao agente para consultar via **Context7** os guias de migração e *breaking changes* dos pacotes escolhidos (ex.: *"use Context7 para ver breaking changes do Vite 8"* ou *"do SQLAlchemy 2.1 com psycopg"*).
4. **Atualize um grupo/pacote por vez** (evite misturar múltiplos *majors* no mesmo PR):
   * **Backend:** ajuste a restrição em `pyproject.toml` (e `.github/dependabot.yml`, se aplicável) e rode `uv lock && uv sync --frozen`.
   * **Frontend:** atualize no `frontend/package.json` via `npm install <pacote>@latest` dentro de `frontend/`.
5. **Valide localmente** (checklist abaixo) e abra um **Pull Request para `develop`** para o CI completo validar em ambiente limpo.

---

## 🔒 Travas Atuais e Quando Destravar

| Pacote / Trava | Onde está configurado | Critério para destravar |
| :--- | :--- | :--- |
| **`supabase <3.0`** e **`httpx <0.29`** | `pyproject.toml` e `.github/dependabot.yml` | Quando sair `supabase 3.0.0` estável (GA, sem `a1`/`rc`). Remover `<3.0` e o ignore de `httpx`, validar Storage e OAuth em PR. |
| **`sqlalchemy <2.1`** | `pyproject.toml` e `.github/dependabot.yml` | Quando migrar o driver PostgreSQL de `psycopg2-binary` para `psycopg[binary]` (v3), validando compatibilidade com pooler do **Supabase** e **Neon**. |
| **`semver-major`** *(Vite 8, ESLint 10, Vitest 5, Sentry 3, etc.)* | `.github/dependabot.yml` | Atualizar individualmente em branch `chore/upgrade-<pacote>` em janela de manutenção. |
| **Python `3.12` e Node `22` LTS** | `pyproject.toml`, `.python-version`, `frontend/.nvmrc`, `Dockerfile`, `frontend/Dockerfile` | Atualizar em conjunto somente quando for migrar a versão de runtime no **Render** e na **Vercel**. |

---

## ✅ Checklist de Validação Antes de Abrir PR

### Backend
```powershell
uv lock --check
uv run ruff check app alembic tools
doppler run -- uv run alembic current
doppler run -- uv run pytest
```

### Frontend
```powershell
cd frontend
npm run type-check
npm run lint
npm run build
npx vitest run
```

### Ferramenta (`tools/check_deps.py`)
```powershell
uv run ruff check tools/check_deps.py
uv run python tools/check_deps.py
```

---

## ℹ️ Relação com o Dependabot e o CI

* **Minor e Patch (automático):** o `.github/dependabot.yml` cuida toda segunda-feira às 09h (BRT) abrindo PRs agrupados contra `develop`.
* **Segurança contínua:** o job `dependency-audit` em `.github/workflows/ci.yml` roda toda segunda-feira e em PRs para `main` (`pip-audit --no-dev` + `npm audit --omit=dev --audit-level=high`), alertando sobre CVEs mesmo em pacotes travados.
