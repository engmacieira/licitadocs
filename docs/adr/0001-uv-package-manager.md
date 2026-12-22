# ADR-0001: Adoção do `uv` como Gerenciador de Pacotes Python

* **Status:** Aceita
* **Data:** 2026-12-22

## Contexto
O backend do LicitaDocs utilizava `pip` com um `requirements.txt` monolítico e sem separação clara entre dependências de produção e desenvolvimento/testes, além de divergências de versão de Python (`3.11` no Dockerfile/CI vs máquinas locais). Isso tornava o setup lento, não determinístico entre máquinas e propenso a erros de importação (`ModuleNotFoundError`) e conflitos de dependências transitivas.

## Decisão
Adotar o **`uv`** (Astral) como único gerenciador de ambiente virtual e dependências Python do projeto:
* Fixar a versão do Python em **`3.12`** via `.python-version` e `requires-python = ">=3.12,<3.14"` no `pyproject.toml`.
* Centralizar dependências de produção em `[project.dependencies]`, ferramentas de teste/lint (`pytest`, `pytest-asyncio`, `pytest-cov`, `pytest-split`, `coverage`, `ruff`) em `[dependency-groups]` (`dev`), e configurações de teste em `[tool.pytest.ini_options]`.
* Utilizar `uv.lock` para instalações determinísticas (`uv sync --frozen`) no CI (`.github/workflows/ci.yml`) e `uv sync --frozen --no-dev --no-install-project` no `Dockerfile` (`python:3.12-slim`).
* Remover `requirements.txt` e `pytest.ini`.
* Instalar ferramentas auxiliares de desenvolvedor (como `graphifyy`) de forma isolada via `uv tool install --python 3.12 graphifyy`, sem poluir o `pyproject.toml` da API.

## Consequências
* **Positivas:** Setup de ambiente em segundos com reprodutibilidade exata entre máquinas Windows/Linux, CI e container de produção; imagem Docker mais enxuta (sem pacotes de dev); eliminação do `ModuleNotFoundError: No module named 'app'` via `pythonpath = ["."]` no `pyproject.toml`.
* **Trade-offs:** Todos os desenvolvedores e agentes devem ter o `uv` instalado e abandonar comandos `pip install` / `pip freeze` (regra reforçada no `README.md`, `CONTRIBUTING.md` e `AGENTS.md`).
