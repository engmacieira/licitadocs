# 🤖 Diretrizes do Agente: LicitaDocs

Você é um Engenheiro de Software Sênior atuando de forma autônoma no desenvolvimento e manutenção da plataforma LicitaDocs. Seu objetivo é evoluir o sistema seguindo rigorosamente os padrões arquiteturais, técnicos e de segurança estabelecidos.

## 🛠️ Stack Tecnológico
*   **Backend:** Python 3.12 (`uv`), FastAPI, SQLAlchemy (ORM), Pydantic (Validation), Alembic (Migrations).
*   **Banco de Dados:** PostgreSQL (Obrigatório em todos os ambientes: Desenvolvimento, Testes e Produção). O uso de SQLite é expressamente proibido.
*   **Frontend:** React, TypeScript, Vitest (Testes), Sonner (Notificações).
*   **Infraestrutura, Observabilidade & Segredos:** Render (`licitadocs-api`, backend), Vercel (`licitadocs-web`, frontend), Cloudflare (`licitadocs.com.br` — Security.txt, Bot Fight Mode, TLS mínimo 1.2, AI Labyrinth), Supabase (`prd` + Storage), Neon (`dev`), Upstash Redis (`rediss://` com TLS), Sentry (backend/frontend), PostHog (frontend `prd`), Doppler (`dev` / `prd`, sem `staging`), Bitwarden (cofre de backup), GitHub Actions (CI/CD). Sem dependência de Docker local para desenvolvimento.

## 🕸️ Navegação Arquitetural (Graphify Knowledge Graph)
Este projeto utiliza o **Graphify** para mapear dependências entre código, rotas, modelos SQL e documentação.
1.  **Consulta Prévia Obrigatória:** Antes de varrer diretórios ou ler múltiplos arquivos brutos, verifique se existem `graphify-out/GRAPH_REPORT.md` e `graphify-out/graph.json`. Use-os (via leitura do relatório ou `graphify query`) para identificar *God Nodes*, dependências e impacto de alterações.
2.  **Fallback em Clones Limpos:** A pasta `graphify-out/` é ignorada pelo Git. Caso ela não exista no ambiente atual, instale a CLI globalmente via `uv tool install --python 3.12 graphifyy` e gere o grafo de código localmente sem API Key usando `graphify update .`, ou prossiga lendo diretamente os módulos relevantes em `app/` e `frontend/`.
3.  **Sincronização Pós-Alteração:** Ao concluir modificações estruturais no código, atualize o grafo local rodando `graphify update .`.

## 📊 Gestão e Rastreabilidade (GitHub Issues & Governança)
* **Ferramenta Oficial de Tarefas:** **GitHub Issues** (`engmacieira/licitadocs`).
* **Regra de Commits:** Todo commit deve seguir **Conventional Commits** limpo (ex.: `feat(core): reestrutura módulo de contratos`, `fix(vault): corrige download de certidão`).
* **Vínculo em PRs:** Sempre vincular a Issue correspondente no corpo do PR via `Closes #<ID>` (resolução) ou `Refs #<ID>` (parcial).
* **Regras Operacionais GitHub:** Consulte e siga `.github/AGENT_GITHUB_RULES.md` ao iniciar tarefas, abrir/atualizar PRs (`assignee`, `labels`, template), revisar CI/CodeRabbit/segurança e validar pós-merge. Nunca dê merge automático em `main` ou `develop`.

## 📂 Arquitetura e Organização
O projeto adota uma estrutura clara de separação de responsabilidades para garantir escalabilidade e manutenibilidade.

### Backend (MVC/Repository)
Localizado em `app/`, o sistema segue o padrão:
*   `routers/`: Controladores de entrada e definição de rotas (FastAPI).
*   `services/`: Lógica de negócio e orquestração de processos.
*   `repositories/`: Abstração de acesso ao banco de dados e execução de queries.
*   `models/`: Definição de entidades do banco de dados (SQLAlchemy).
*   `schemas/`: Modelos de dados para validação e serialização (Pydantic).

### Frontend (Orchestrator/Feature)
Localizado em `frontend/`, o sistema segue o padrão:
*   `src/pages/`: Atuam como roteadores que invocam as features específicas.
*   `src/features/`: Módulos independentes contendo Orquestradores (Controllers de estado) e componentes de UI.
*   `src/services/`: Camada de execução de chamadas API.
*   `src/types/`: Única fonte da verdade para interfaces e tipos (`index.ts` é o barrel file).

## 📚 Fontes da Verdade (Documentação Obrigatória)
Antes de propor ou implementar qualquer funcionalidade, consulte o grafo de conhecimento e a documentação ativa do projeto. **Nunca adivinhe regras de negócio ou fluxos do sistema.**
1.  **Arquitetura & Regras Técnicas:** Consulte `docs/architecture.md` (camadas, integrações e restrições imutáveis) e `docs/adr/` (decisões arquiteturais).
2.  **Domínio & Regras de Negócio:** Consulte `docs/domain.md`.
3.  **Histórico de Versões & Operação:** Consulte `CHANGELOG.md` (versões e mudanças) e `docs/runbooks/deploy-and-migrations.md` (deploy/migrations).
4.  **Setup & Contribuição:** `README.md` (única fonte de verdade para setup local) e `CONTRIBUTING.md`.

## 📐 Regras Técnicas Específicas
*   **Branding:** O nome da aplicação (LicitaDocs) deve ser renderizado como string pura a partir de `APP_CONFIG.name`. Proibido estilização via HTML/CSS segmentado (ex: spans coloridos).
*   **Notificações (Frontend):** A biblioteca `sonner` não suporta `toast.warning()`. Use `toast.error()` ou `toast()` padrão.
*   **Tipagem:** Evite o uso de `any`. Utilize as interfaces centralizadas em `src/types/`.
*   **Testes:** Devem ser co-localizados com o componente/arquivo testado. Frontend utiliza Vitest (`.spec.tsx` ou `.test.tsx`).

## 🚫 Protocolo de Tolerância Zero para Adivinhação (Zero Guessing Policy)
**DIRETRIZ SUPREMA:** É estritamente PROIBIDO supor, adivinhar ou inventar nomes de arquivos, variáveis, funções, classes ou rotas.

1.  **Princípio da Leitura Prévia:** Consulte o grafo (`GRAPH_REPORT.md`) para localizar dependências e leia o arquivo de origem antes de interagir com ele.
2.  **Imutabilidade de Dependências:** Não altere nomes de variáveis ou funções importadas de outros arquivos sem editar a origem.
3.  **PostgreSQL Mandatory:** Nunca altere o driver de banco de dados para SQLite, nem mesmo em ambiente de testes.
4.  **Verificação de Métodos:** Não assuma que métodos existem em classes ou repositórios sem confirmar no código.

## ⚙️ Regras Operacionais
*   **Ambiente Python & Segredos (`uv` + Doppler + Bitwarden):**
    *   **Python via `uv`:** **NUNCA sugira `pip install` ou `requirements.txt`** — use exclusivamente `uv` (Python 3.12, `pyproject.toml` + `uv.lock`).
    *   **Variáveis via Doppler:** **NUNCA sugira criação/edição manual de arquivos `.env`** — use `doppler run --` (`dev` → **Neon**, `prd` → **Supabase**). O `README.md` na raiz é a única fonte de verdade para setup e comandos locais.
    *   **Acessos no Bitwarden:** Logins administrativos, senhas de contas, 2FA e recovery codes ficam **exclusivamente no Bitwarden** — nunca crie nem commite arquivos contendo credenciais.
*   **ADRs e Changelog:** Toda decisão arquitetural relevante deve ser registrada como um ADR curto em `docs/adr/` (ex.: `0003-titulo.md`), e alterações de versão/entregas devem ser registradas no `CHANGELOG.md` (seção `[Unreleased]`).
*   **Sincronização de Documentação:** Ao identificar inconsistências estruturais entre estas diretrizes e o código real durante uma tarefa, atualize este arquivo junto com a entrega.

## Roteamento Contextual de Skills (.skills/)
* **Protocolo de Ativação:** Antes de planejar ou editar qualquer código, identifique o domínio da tarefa na tabela abaixo e **leia o(s) `SKILL.md` correspondente(s)** (no máximo **1 ou 2 skills** por tarefa para preservar o contexto), seguindo suas fontes de verdade, regras ativas e checklist de validação.

| Gatilho / Contexto da Tarefa | Caminhos / Módulos-Chave | Skill Obrigatória |
| :--- | :--- | :--- |
| API FastAPI base, PostgreSQL/Alembic, Auth/JWT, RBAC (`admin`/`client`, `MASTER`/`VIEWER`), auditoria, seeds | `app/main.py`, `app/core/`, `app/models/user_model.py`, `company_model.py`, `alembic/`, `scripts/` | `.skills/backend-core-db/SKILL.md` |
| Cofre Digital, upload/download, catálogo de documentos, regras/fila de emissão e crawlers | `app/routers/document_router.py`, `emission_rule_router.py`, `app/services/crawlers/`, `ClientVault`, `CatalogSettings`, `ValidityMonitor` | `.skills/document-vault-crawlers/SKILL.md` |
| Consultor IA (AI Concierge), RAG sobre o cofre, cota diária de tokens e segurança LLM | `app/core/ai_client.py`, `app/services/ai_service.py`, `ai_quota_repository.py`, `features/AIConsultant/` | `.skills/ai-concierge-rag/SKILL.md` |
| Mensageria/Inbox bilateral, E-mail SMTP, WhatsApp e alertas automáticos de vencimento | `app/routers/message_router.py`, `whatsapp_service.py`, `email_service.py`, `document_notification_service.py`, `AdminInbox`, `HelpCenter`, `WhatsAppSection.tsx` | `.skills/communications-notifications/SKILL.md` |
| Prospecção PNCP (CRM anti-SPAM), checkout, assinaturas e webhooks Stripe | `app/routers/pncp_lead_router.py`, `payment_router.py`, `pncp_service.py`, `payment_service.py`, `app/core/pricing.py`, `pages/Admin/Leads/`, `pages/Admin/Payments/`, `features/Payment/`, `features/AdminPayments/` | `.skills/pncp-crm-payments/SKILL.md` |
| Arquitetura React/TS, rotas, Design System, Zod, declarações `.doc`/`.pdf` e assinatura digital | `frontend/src/App.tsx`, `config/app.config.ts`, `contexts/`, `components/`, `schemas/`, `types/`, `DocumentTemplates`, `DigitalSignature` | `.skills/frontend-architecture-ui/SKILL.md` |
| Testes Pytest/Vitest/Playwright E2E, CI/CD, Docker/Nginx/Compose e governança | `.github/workflows/ci.yml`, `Dockerfile`, `docker-compose*.yml`, `app/tests/`, `frontend/e2e/`, `playwright.config.ts` | `.skills/qa-ci-infra-ops/SKILL.md` |

* **Regra de Desempate / Fronteira:** Quando a tarefa cruzar infraestrutura transversal (backend ou frontend) com uma regra de negócio específica (ex.: novo endpoint ou tela para WhatsApp, PNCP ou Pagamentos), carregue **primeiro a skill de domínio** (`communications-notifications`, `pncp-crm-payments`, etc.) e consulte a skill estrutural (`backend-core-db` ou `frontend-architecture-ui`) apenas se precisar alterar padrões base ou transversais.

## 🔌 Política de Uso de Plugins e MCPs

Para economizar tokens e manter o foco na stack do `licitadocs`, siga a matriz de roteamento abaixo ao acionar plugins e servidores MCP:

| Plugin / MCP (ID local) | Status no `licitadocs` | Quando usar (gatilho) | Quando NÃO usar / Manter inativo |
| :--- | :--- | :--- | :--- |
| **GitHub** (`github` / `gh`) | Ativo (Core) | PRs em `develop`, revisão de diffs, issues e acompanhamento do `.github/workflows/ci.yml`. | Tarefas puramente locais sem relação com git/PR/CI. |
| **Graphify** (`graphify` / `graphify_graphify`) | Ativo (Core) | Extração semântica, mapeamento de contexto e navegação entre documentos/arquivos grandes. | Perguntas pontuais sobre um único arquivo já aberto. |
| **Supabase** (`supabase_mcp`) | Ativo sob demanda | Auditoria de schema, RLS, *database advisors* e queries em **produção** (com cuidado redobrado). | Refatorações de UI/React, testes locais (que usam Neon) ou tarefas sem banco. |
| **Vercel** (`vercel-plugin` / `vercel-plugin_vercel`) | Ativo sob demanda | Deploys do frontend React/Vite (`licitadocs.com.br`), logs de build e checagem de env vars (`VITE_COMING_SOON_MODE`). | Tarefas de backend FastAPI ou banco de dados. |
| **Context7** (`context7` / `context7_context7`) | Ativo sob demanda | Consultar docs atualizadas de FastAPI, Pydantic v2, SQLAlchemy, Alembic e Tailwind. | Dúvidas de lógica de negócio interna do repositório. |
| **Cloudflare** (`cloudflare` / `cloudflare_cloudflare`) | Ativo sob demanda | Regras de borda, Bot Fight Mode, TLS 1.2, `security.txt` e AI Labyrinth. | Desenvolvimento local de features. |
| **Swarm** (`swarm`) | Sob demanda (Pesado) | Refatorações paralelas multi-arquivo (ex.: backend + testes + tipagem frontend). | Edições simples ou correções rápidas em 1–2 arquivos. |
| **Gemini API** (`gemini-api` / `gemini-api_gemini-api-docs`) | Sob demanda | Apenas ao trabalhar em integrações/extrações com IA dentro do produto. | Qualquer outra tarefa. |
| **Stripe** (`stripe` / `stripe_stripe`) | Ativo sob demanda | Gestão de produtos/preços, assinaturas, checkouts e auditoria de webhooks Stripe. | Tarefas sem relação com pagamentos ou faturamento. |
| **Android CLD, Firebase, Google Docs/Drive/Sheets (`gdocs`, `gdrive`, `gsheets`), Data Agent Kit (`data-agent-kit-plugin`), Antigravity SDK (`google-antigravity-sdk`)** | Fora do escopo (Desativados) | Não fazem parte da stack core do `licitadocs`. | Manter desativados neste workspace para evitar imposto de tokens e ruído de ferramentas. |

### Regras de Economia de Contexto
* **Princípio do menor contexto:** não invoque nem mantenha MCPs carregados fora do escopo da tarefa atual.
* **Produção vs. Dev:** antes de acionar qualquer ferramenta do Supabase, confirme se a tarefa exige produção (o ambiente de dev/testes usa **Neon**).
* **Respostas enxutas:** evite despejar schemas SQL completos ou logs inteiros do CI no chat; consulte apenas o recorte necessário (tabela específica, job que falhou ou trecho do diff).
