# Regras de Comportamento GitHub — LicitaDocs

Diretrizes operacionais para agentes atuando no repositório `engmacieira/licitadocs` via `gh` CLI (e MCP do GitHub, quando disponível).

## 1. Fluxo e Regra de Ouro
- **Branches:** criar branches sempre a partir de `develop`; abrir PRs para `develop` (ou `develop` -> `main` em releases).
- **Commits:** seguir Conventional Commits limpo (ex.: `feat(payments): adiciona webhook de faturas`, `fix(vault): corrige download de certidão`).
- **Rastreabilidade:** centralizada 100% no **GitHub Issues**, vinculada via `Closes #<ID>` ou `Refs #<ID>` no corpo do PR.
- **Merge proibido sem aprovação:** NUNCA executar `gh pr merge` (em `main` ou `develop`), alterar Branch Protection, deletar branches remotas principais ou fechar Issues sem confirmação explícita do usuário.
- **Economia de tokens:** usar `--json` + `--jq` nas chamadas `gh` para retornar apenas os campos necessários; nunca despejar payloads ou logs inteiros no chat.

## 2. Ao Iniciar uma Nova Tarefa
1. Verificar se existe Issue aberta relacionada (`gh issue list --state open --search "<tema>" --json number,title,labels`).
2. Se não houver Issue e a tarefa não for trivial, perguntar ao usuário se deseja criar uma antes de codar.

## 3. Ao Abrir ou Atualizar um Pull Request
Ao criar (`gh pr create`) ou atualizar (`gh pr edit`) um PR, preencher (ou sugerir explicitamente caso falte permissão):
- **Assignee:** `--assignee @me` (`engmacieira`).
- **Labels:** derivar automaticamente do diff:
  - `app/**`, `alembic/**`, `pyproject.toml`, `uv.lock` -> `area:backend`
  - `frontend/**` -> `area:frontend`
  - `.github/**`, `Dockerfile` -> `ci/cd`
  - Correções de segurança/auth/segredos -> `security`
  - Tipo principal: `feature`, `bug`, `tech-debt` ou `documentation`.
- **Milestone:** aplicar se houver milestone ativa compatível.
- **Vínculo com Issue (Development):** incluir `Closes #<ID>` no corpo do PR quando a entrega resolver uma Issue (ou `Refs #<ID>` se for entrega parcial).
- **Corpo enxuto:** seguir `.github/pull_request_template.md` com resumo objetivo, vínculo de Issue e checklist de validação.

## 4. Ao Revisar um Pull Request (Antes de Sugerir Merge)
1. **CI Gate:** checar `gh pr view <N> --json statusCheckRollup` e confirmar que `CI Gate` (e `Secret Scanning (Gitleaks)`) está verde.
2. **CodeRabbit:** listar *review comments* (`gh api repos/engmacieira/licitadocs/pulls/<N>/comments --jq '[.[] | select(.user.login == "coderabbitai[bot]") | {path, line, body}]'`) e reportar pendências não resolvidas.
3. **Segurança:** consultar alertas abertos de *Secret Scanning* (`gh api "repos/engmacieira/licitadocs/secret-scanning/alerts?state=open"`) e, quando ativados no repositório, *Dependabot*. Avisar imediatamente sobre qualquer alerta novo antes de recomendar merge.
4. **Preview Deploy:** informar o link de Preview (Vercel) quando houver alteração de frontend, para conferência manual pelo usuário.

## 5. Ao Concluir um Merge (Pós-Merge)
1. Confirmar que a Issue vinculada (`Closes #<ID>`) foi fechada automaticamente; caso contrário, avisar o usuário.
2. Se o escopo `project` estiver habilitado e houver quadro ativo em Projects (v2), confirmar que o cartão refletiu o status `Done` (ou avisar para atualização manual no board).
