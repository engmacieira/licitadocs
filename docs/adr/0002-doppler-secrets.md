# ADR-0002: Adoção do Doppler para Gestão de Segredos e Variáveis de Ambiente

* **Status:** Aceita
* **Data:** 2026-12-22

## Contexto
O desenvolvimento do LicitaDocs ocorre em múltiplas máquinas (incluindo notebook pessoal e PC de trabalho sem Docker), e o projeto depende de dezenas de variáveis sensíveis (PostgreSQL/Supabase, JWT, Google Gemini, Resend, WhatsApp, Infinite Pay, Sentry). Manter arquivos `.env` e `.env.test` locais manualmente gerava risco de vazamento acidental, dessincronização entre ambientes e atrito no onboarding de máquinas novas.

## Decisão
Adotar o **Doppler** (projeto `licitadocs`, configs `dev` e `prd`) como fonte única de segredos e variáveis de ambiente:
* Desenvolvedores autenticam via `doppler login` e vinculam o diretório com `doppler setup` (`licitadocs` / `dev`).
* Comandos locais do backend são executados via `doppler run -- uv run ...` (API, Alembic e Pytest), injetando variáveis em memória sem persistir `.env` no disco.
* O arquivo `.env.example` é mantido no repositório **apenas como catálogo de documentação** das chaves exigidas pela aplicação.

## Consequências
* **Positivas:** Sincronização instantânea de segredos entre múltiplas máquinas sem copiar `.env` manualmente; redução drástica do risco de vazar credenciais no Git; rotação centralizada com trilha de auditoria no Doppler.
* **Trade-offs:** Requer o CLI do Doppler instalado e autenticado para executar comandos locais dependentes de variáveis de ambiente (documentado no `README.md` e `CONTRIBUTING.md`).
