# Usa uma imagem oficial e leve do Python alinhada com .python-version (3.12)
FROM python:3.12-slim

# Copia o binário oficial do uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Define o diretório de trabalho dentro do contêiner
WORKDIR /src

# Otimizações do uv para containers e inclusão da .venv no PATH
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/src/.venv/bin:$PATH"

# Copia os manifestos de dependência e instala apenas dependências de produção
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# Copia o código da pasta app para dentro do contêiner
COPY ./app ./app

# Copia o motor de migrações para o contêiner
COPY alembic.ini .
COPY alembic ./alembic

# Expõe a porta que o FastAPI vai rodar
EXPOSE 8000

# Comando para iniciar o servidor Uvicorn
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
