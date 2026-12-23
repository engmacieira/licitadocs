# 🤝 Guia de Contribuição — LicitaDocs

Este guia estabelece o fluxo de trabalho, padrões de commit e verificações obrigatórias para contribuir com o repositório **LicitaDocs**. Para setup inicial do ambiente (`uv` + `doppler`), consulte o [README.md](README.md).

---

## 🌿 Fluxo de Branches

| Branch | Finalidade |
| :--- | :--- |
| `main` | Produção estável (protegida — apenas via Pull Request) |
| `develop` | Integração contínua das entregas em validação |
| `feat/<escopo>` | Novas funcionalidades (ex.: `feat/pncp-crm-filters`) |
| `fix/<escopo>` | Correções de bugs (ex.: `fix/download-idor-check`) |
| `chore/<escopo>` | Manutenção, dependências, CI/CD e limpeza (ex.: `chore/limpeza-repo-uv-graphify`) |
| `docs/<escopo>` | Alterações exclusivas de documentação (ex.: `docs/adr-doppler`) |

* Mantenha branches curtas e focadas em um único escopo.
* Abra Pull Requests apontando para `develop` (ou `main` em hotfixes/releases).

---

## 📝 Padrão de Commits

Seguimos **Conventional Commits** em português do Brasil, referenciando a issue do **Linear** (equipe `LIC`) no início da descrição sempre que houver tarefa associada (conforme [AGENTS.md](AGENTS.md)):

```text
<tipo>(<escopo>): [LIC-XX] <descrição curta no imperativo>
```

**Tipos mais usados:** `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `perf`.

**Exemplos:**
* `feat(pncp): LIC-42 adiciona filtro de cooldown na listagem de leads`
* `fix(vault): LIC-58 corrige validação de tenant no download de certidões`
* `chore(infra): migra backend e CI para uv com Python 3.12`
* `docs(adr): registra adoção do Doppler para gestão de segredos`

---

## ✅ Checklist Obrigatório Antes de Abrir Pull Request

Antes de abrir ou solicitar revisão de um PR, execute e valide localmente:

### Backend
- [ ] **Testes passando isolados contra PostgreSQL `dev` (Neon) — sem enviar eventos ao Sentry nem tocar no Redis/Supabase:**
  ```bash
  doppler run -- uv run pytest
  ```
- [ ] **Migrations consistentes (se houver alteração em `alembic/versions/`):**
  ```bash
  doppler run -- uv run alembic heads
  ```
  *(Garanta que existe **apenas 1 head** ativo — nunca deixe múltiplos heads sem merge.)*

### Frontend (se houver alteração em `frontend/`)
- [ ] **Checagem de tipos, lint, testes isolados (sem enviar eventos para Sentry/PostHog) e build:**
  ```bash
  cd frontend
  npm run type-check
  npm run lint
  npx vitest run
  npm run build
  ```

### Documentação e Governança
- [ ] Alterações relevantes de versão registradas na seção `[Unreleased]` do [CHANGELOG.md](CHANGELOG.md).
- [ ] Decisões arquiteturais relevantes documentadas como ADR em `docs/adr/`.
- [ ] Grafo de conhecimento local atualizado (`graphify update .`) após alterações estruturais no código.

---

## 🔒 Regra de Ouro (Segredos e Artefatos Locais)

1. **NUNCA commite** `.env`, `.env.*` (exceto `.env.example`), `frontend/coverage/`, `.venv/`, `graphify-out/` ou qualquer credencial/chave privada.
2. **NUNCA use `pip install` ou `requirements.txt`** — adicione dependências exclusivamente via `uv add` / `uv add --dev` para manter `pyproject.toml` e `uv.lock` sincronizados.
3. **Toda nova variável de ambiente** deve:
   * Ser documentada com descrição clara no [.env.example](.env.example) (sem valores reais);
   * Ser cadastrada no **Doppler** (projeto `licitadocs`, configs `dev` e `prd` — sem `staging`), com backup de acessos no **Bitwarden**;
   * Respeitar a separação de destino em produção: variáveis de backend (incluindo `SENTRY_DSN` e `REDIS_URL`) entram **manualmente** no **Render** (`licitadocs-api`), e variáveis `VITE_*` (`VITE_SENTRY_DSN`, `VITE_POSTHOG_KEY`, etc.) entram na **Vercel** (`licitadocs-web`, `visibility: config`). Nunca misture `REDIS_URL` na Vercel nem `VITE_*` no Render.
4. **PostgreSQL obrigatório:** nunca utilize SQLite nem mesmo em testes automatizados.
