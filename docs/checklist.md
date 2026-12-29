# 🚀 Checklist e Manual de Consulta Rápida — LicitaDocs

Guia pessoal consolidado com os comandos do dia a dia, setup do ambiente (`uv` + `Doppler`), padrões técnicos, Git Flow e checklist de PR do **LicitaDocs**.

> **Fontes oficiais de referência no repositório:**
> [README.md](../README.md) · [CONTRIBUTING.md](../CONTRIBUTING.md) · [AGENTS.md](../AGENTS.md) · [architecture.md](architecture.md) · [domain.md](domain.md) · [deploy-and-migrations.md](runbooks/deploy-and-migrations.md)

---

## 1. 🏛️ Padrões Técnicos e Arquitetura (Obrigatórios)

### Backend (`app/` — Python 3.12 + FastAPI + SQLAlchemy + Alembic)
* **Gerenciador de Pacotes & Segredos:** Python **3.12** gerenciado exclusivamente via **`uv`** (`pyproject.toml` + `uv.lock`) e variáveis injetadas em tempo de execução via **Doppler** (`dev` → Neon, `prd` → Supabase). **Nunca usar `pip install`, `requirements.txt` ou criar/commitar `.env` manualmente.**
* **Arquitetura MVC / Repository:** Separação estrita de responsabilidades: `routers/` → `services/` → `repositories/` → `models/` + `schemas/`.
* **PostgreSQL Obrigatório:** 100% PostgreSQL em todos os ambientes (desenvolvimento, testes e produção). **O uso de SQLite é expressamente proibido.**
* **Migrations (Alembic):** Toda alteração em `models/` exige migration correspondente, mantendo sempre **apenas 1 `head`** ativo.
* **Soft Delete:** Inativação lógica obrigatória (`SoftDeleteMixin`) — nunca deletar fisicamente registros críticos.
* **Observabilidade & Cache:** Upstash Redis (`rediss://` com TLS e fallback silencioso) e Sentry (`send_default_pii=False`), ambos desabilitados automaticamente em `ENV=test`.

### Frontend (`frontend/` — React 19 + TypeScript + Vite + Tailwind v4)
* **Arquitetura Orchestrator / Feature:** `src/pages/` → `src/features/` → `src/services/` + `src/hooks/` + `src/types/`.
* **Tipagem Estrita:** Proibido usar `any`. Centralizar interfaces em `src/types/` (`index.ts`).
* **Validação & UI:** Formulários com React Hook Form + Zod (`src/schemas/`), ícones com Lucide React.
* **Notificações (`sonner`):** Não existe `toast.warning()` — usar `toast.error()` ou `toast()` padrão.
* **Branding:** Renderizar o nome da aplicação como string pura a partir de `APP_CONFIG.name` (sem spans/estilização segmentada).
* **Testes:** Co-localizados com os arquivos testados usando Vitest (`.spec.tsx` / `.test.tsx`).

### Documentação, Rastreabilidade & Governança
* **Linear (`LIC`):** Mover a issue para *In Progress* ao iniciar e para *Done* ao finalizar/testar.
* **Changelog & ADRs:** Registrar entregas relevantes em `[Unreleased]` no [CHANGELOG.md](../CHANGELOG.md) e decisões arquiteturais em `docs/adr/`.
* **Grafo de Arquitetura (Graphify):** Após alterações estruturais no código, atualizar o grafo local com `graphify update .`.

---

## 2. ⚙️ Setup Inicial (Máquina Nova)

Não há dependência de Docker local para desenvolvimento (nem para PostgreSQL nem para Redis).

**Pré-requisitos:** `uv`, `doppler` CLI e Node.js (`>= 22.0.0`).

```powershell
# 1. Atualizar o repositório
git pull

# 2. Criar .venv e instalar dependências Python (produção + dev) via uv
uv sync

# 3. Autenticar e vincular o Doppler ao projeto
doppler login
doppler setup
# Selecione:
#   Projeto: licitadocs
#   Config:  dev
```

> **Dica de IDE (VS Code / Cursor):** Se a IDE apontar erro de importação em pacotes Python, abra a paleta de comandos (`Ctrl+Shift+P`), busque por **Python: Select Interpreter** e selecione o interpretador dentro da `.venv` gerada pelo `uv sync`.

---

## 3. 💻 Comandos do Dia a Dia

### Backend (na raiz do repositório)
1. **Rodar a API (dev com reload):**
   ```powershell
   doppler run -- uv run uvicorn app.main:app --reload
   ```
   * Acesso: `http://localhost:8000` (Swagger em `/docs` quando `ENV != production`).
2. **Adicionar / remover dependências Python:**
   ```powershell
   uv add <pacote>
   uv add --dev <pacote>
   uv remove <pacote>
   ```
3. **Migrations (Alembic):**
   ```powershell
   # Gerar nova migração a partir dos models
   doppler run -- uv run alembic revision --autogenerate -m "descricao_da_migracao"

   # Verificar head atual (garantir apenas 1 head)
   doppler run -- uv run alembic heads
   doppler run -- uv run alembic current

   # Aplicar migrações em dev (Neon)
   doppler run -- uv run alembic upgrade head
   ```
4. **Aplicar Migrations em Produção (Supabase — sempre validar em `dev` primeiro):**
   ```powershell
   doppler run -c prd -- uv run alembic current
   doppler run -c prd -- uv run alembic upgrade head
   doppler run -c prd -- uv run alembic current
   ```
5. **Testes Backend (`pytest` — isolados contra Neon `dev`, sem Sentry/Redis):**
   ```powershell
   doppler run -- uv run pytest
   ```
6. **Testes Backend com Cobertura:**
   ```powershell
   doppler run -- uv run pytest --cov=app
   ```
7. **Lint Backend (`ruff`):**
   ```powershell
   uv run ruff check .
   ```
8. **Smoke Test de Variáveis & Conexões (Doppler `dev` / `prd`):**
   ```powershell
   doppler run -- uv run python tools/smoke_env.py
   doppler run -c prd -- uv run python tools/smoke_env.py --scope backend --deploy-gate
   ```

### Frontend (na pasta `frontend/`)
1. **Instalar dependências:** `npm install`
2. **Rodar servidor de desenvolvimento:** `npm run dev` (`http://localhost:5173`)
3. **Rodar testes (execução única — padrão CI):** `npx vitest run`
4. **Rodar testes (modo watch):** `npm run test`
5. **Rodar testes com cobertura:** `npm run coverage`
6. **Checagem de tipos TypeScript:** `npm run type-check`
7. **Lint (ESLint):** `npm run lint`
8. **Build de produção:** `npm run build` *(já configurado com `NODE_OPTIONS="--max-old-space-size=4096"`)*
9. **Testes E2E (Playwright):** `npm run test:e2e`

### Graphify (Mapa de Código Local)
```powershell
# Instalação global única (não altera pyproject.toml)
uv tool install --python 3.12 graphifyy

# Atualizar grafo local (AST-only, sem custo de API)
graphify update .
```

### Docker Compose (Opcional)
Caso deseje subir um PostgreSQL local em container (não é obrigatório):
```powershell
docker compose up -d
```

---

## 4. 🔄 Git Flow, Branches e Commits

### Branches
| Branch / Prefixo | Finalidade |
| :--- | :--- |
| `main` | Produção estável (protegida — apenas via PR) |
| `develop` | Integração contínua das entregas em validação |
| `feat/<escopo>` | Nova funcionalidade (ex.: `feat/pncp-crm-filters`) |
| `fix/<escopo>` | Correção de bug (ex.: `fix/download-idor-check`) |
| `hotfix/<escopo>` | Correção crítica urgente em produção |
| `chore/<escopo>` | Manutenção, dependências, CI/CD e limpeza |
| `docs/<escopo>` | Criação ou atualização de documentação |

### Ciclo de Vida de uma Tarefa (Passo a Passo)
1. **Verificar estado atual:** `git status` / `git branch`
2. **Ir para a base atualizada:** `git checkout develop` e `git pull origin develop`
3. **Criar a branch da tarefa:** `git checkout -b feat/nome-da-tarefa`
4. **Desenvolver, testar e commitar:** `git add .` e `git commit -m "feat(escopo): LIC-XX resumo"`
5. **Enviar para o remoto:** `git push -u origin feat/nome-da-tarefa`
6. **Abrir PR** apontando para `develop` (ou `main` em hotfix/release).
7. **Limpeza pós-merge:**
   ```powershell
   git checkout develop
   git pull origin develop
   git branch -d feat/nome-da-tarefa
   ```

### Comandos Úteis de Git
* **Descartar alterações não commitadas:** `git restore <arquivo>` (ou `git restore .`)
* **Guardar trabalho temporariamente:** `git stash` / recuperar com `git stash pop`
* **Forçar disparo do GitHub Actions:** `git commit --allow-empty -m "chore(ci): retrigger workflow"`

### Padrão de Commit (Conventional Commits + Linear)
* **Idioma:** Português (Brasil), no imperativo, com a tag da issue do Linear (`LIC-XX`) no início da descrição:
```text
<tipo>(<escopo>): LIC-XX <descrição curta no imperativo>
```
* **Tipos:** `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `perf`.
* **Exemplos:**
  * `feat(pncp): LIC-42 adiciona filtro de cooldown na listagem de leads`
  * `fix(vault): LIC-58 corrige validação de tenant no download de certidões`
  * `docs(checklist): atualiza manual pessoal de comandos para uv e Doppler`

---

## 5. ✅ Checklist Antes de Abrir Pull Request

### Backend
- [ ] `doppler run -- uv run pytest` passando 100%
- [ ] `uv run ruff check .` sem erros
- [ ] Se mexeu em migrations: `doppler run -- uv run alembic heads` retornando **apenas 1 head**

### Frontend (se alterou `frontend/`)
- [ ] `npm run type-check`
- [ ] `npm run lint`
- [ ] `npx vitest run`
- [ ] `npm run build`

### Governança & Segredos
- [ ] Nenhum `.env` real, credencial ou pasta ignorada (`.venv/`, `graphify-out/`, `frontend/coverage/`) no diff
- [ ] Novas variáveis documentadas no [.env.example](../.env.example) e cadastradas no **Doppler** (`dev` e `prd`)
- [ ] Separação estrita em produção respeitada:
  * **Render (`licitadocs-api`, manual):** variáveis de backend (`SENTRY_DSN`, `REDIS_URL`, `DATABASE_URL`, etc.) — **nunca `VITE_*`**
  * **Vercel (`licitadocs-web`, `visibility: config`):** variáveis `VITE_*` (`VITE_SENTRY_DSN`, `VITE_POSTHOG_KEY`, etc.) — **nunca `REDIS_URL`**
- [ ] Acessos administrativos, senhas, 2FA e recovery codes salvos apenas no **Bitwarden**
- [ ] `doppler run -- uv run python tools/smoke_env.py` passando no ambiente `dev`
- [ ] [CHANGELOG.md](../CHANGELOG.md) (`[Unreleased]`) e Graphify (`graphify update .`) atualizados quando aplicável
