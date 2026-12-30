import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# ------------------------------------------------------------------
# 1. Configurar o Python Path para encontrar a pasta 'app'
# Sem isso, o Alembic não consegue importar seus models.
# ------------------------------------------------------------------
sys.path.append(os.getcwd())

# ------------------------------------------------------------------
# 2. Importar configurações centralizadas (Doppler / env)
# ------------------------------------------------------------------
from app.core.config import settings

# ------------------------------------------------------------------
# 3. Importar a Base e os Models
# IMPORTANTE: Importe TODOS os arquivos de modelo aqui.
# Se um modelo não for importado, o Alembic não detecta a tabela.
# ------------------------------------------------------------------
from app.core.database import Base, SoftDeleteMixin
from app.models import (
    ai_usage_model,
    certificate_model,
    company_model, 
    document_automation_model,
    document_category_model,
    document_model, 
    document_type_model,
    emission_request_model,
    emission_rule_model,
    message_model,
    payment_model,
    pncp_lead_model,
    user_model, 
) 

# ------------------------------------------------------------------
# 4. Configurações do Alembic
# ------------------------------------------------------------------
config = context.config

# Configura o Logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Define o alvo para 'autogenerate' (nossos models)
target_metadata = Base.metadata

def get_url():
    """
    Retorna exclusivamente settings.DATABASE_URL (PostgreSQL).
    Falha rápido se a variável não estiver configurada.
    """
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL não configurada para execução do Alembic.")
    return settings.DATABASE_URL

def run_migrations_offline() -> None:
    """Executa migrations no modo 'offline' (sem conexão, apenas gera SQL)."""
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online() -> None:
    """Executa migrations no modo 'online' (conectado ao banco)."""
    
    # Injeta a URL dinâmica na configuração do Alembic
    configuration = config.get_section(config.config_ini_section)
    configuration["sqlalchemy.url"] = get_url()
    
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, 
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()