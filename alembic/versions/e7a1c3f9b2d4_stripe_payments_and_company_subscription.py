"""stripe_payments_and_company_subscription

Revision ID: e7a1c3f9b2d4
Revises: c4d9e8f1a2b3
Create Date: 2026-12-29 15:10:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "e7a1c3f9b2d4"
down_revision: Union[str, Sequence[str], None] = "c4d9e8f1a2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Garante colunas de assinatura Stripe em companies e tabela payment_events."""
    # 1. Colunas de assinatura e Stripe em companies (idempotente)
    op.execute(
        """
        ALTER TABLE companies
            ADD COLUMN IF NOT EXISTS stripe_customer_id VARCHAR,
            ADD COLUMN IF NOT EXISTS subscription_status VARCHAR DEFAULT 'pending',
            ADD COLUMN IF NOT EXISTS subscription_plan VARCHAR DEFAULT 'PRO',
            ADD COLUMN IF NOT EXISTS subscription_billing_cycle VARCHAR DEFAULT 'annual',
            ADD COLUMN IF NOT EXISTS subscription_external_id VARCHAR,
            ADD COLUMN IF NOT EXISTS subscription_current_period_end TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_payment_at TIMESTAMPTZ;
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ix_companies_stripe_customer_id
            ON companies (stripe_customer_id)
            WHERE stripe_customer_id IS NOT NULL;
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_companies_subscription_external_id
            ON companies (subscription_external_id);
        """
    )

    # 2. Tabela payment_events (criação + evolução idempotente)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS payment_events (
            id VARCHAR PRIMARY KEY,
            company_id VARCHAR REFERENCES companies(id),
            provider VARCHAR NOT NULL DEFAULT 'stripe',
            order_nsu VARCHAR,
            transaction_nsu VARCHAR,
            stripe_event_id VARCHAR,
            stripe_session_id VARCHAR,
            stripe_payment_intent_id VARCHAR,
            idempotency_key VARCHAR NOT NULL UNIQUE,
            event_type VARCHAR NOT NULL,
            status VARCHAR NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'brl',
            amount_cents INTEGER,
            checkout_url TEXT,
            receipt_url TEXT,
            raw_payload TEXT,
            processed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ DEFAULT now()
        );
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'payment_events'
                  AND column_name = 'provider'
            ) THEN
                ALTER TABLE payment_events ADD COLUMN provider VARCHAR NOT NULL DEFAULT 'infinitepay';
                ALTER TABLE payment_events ALTER COLUMN provider SET DEFAULT 'stripe';
            END IF;
        END $$;
        """
    )
    op.execute(
        """
        ALTER TABLE payment_events
            ADD COLUMN IF NOT EXISTS stripe_event_id VARCHAR,
            ADD COLUMN IF NOT EXISTS stripe_session_id VARCHAR,
            ADD COLUMN IF NOT EXISTS stripe_payment_intent_id VARCHAR,
            ADD COLUMN IF NOT EXISTS currency VARCHAR NOT NULL DEFAULT 'brl',
            ADD COLUMN IF NOT EXISTS receipt_url TEXT;
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_id ON payment_events (id);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_company_id ON payment_events (company_id);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_provider ON payment_events (provider);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_order_nsu ON payment_events (order_nsu);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_transaction_nsu ON payment_events (transaction_nsu);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_stripe_event_id ON payment_events (stripe_event_id);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_stripe_session_id ON payment_events (stripe_session_id);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_payment_events_stripe_payment_intent_id ON payment_events (stripe_payment_intent_id);")


def downgrade() -> None:
    """Remove colunas exclusivas do Stripe mantendo compatibilidade segura."""
    op.execute("DROP INDEX IF EXISTS ix_payment_events_stripe_payment_intent_id;")
    op.execute("DROP INDEX IF EXISTS ix_payment_events_stripe_session_id;")
    op.execute("DROP INDEX IF EXISTS ix_payment_events_stripe_event_id;")
    op.execute("DROP INDEX IF EXISTS ix_payment_events_provider;")
    op.execute("DROP INDEX IF EXISTS ix_companies_stripe_customer_id;")
    op.execute(
        """
        ALTER TABLE companies
            DROP COLUMN IF EXISTS stripe_customer_id,
            DROP COLUMN IF EXISTS subscription_billing_cycle;
        """
    )
    op.execute(
        """
        ALTER TABLE payment_events
            DROP COLUMN IF EXISTS receipt_url,
            DROP COLUMN IF EXISTS currency,
            DROP COLUMN IF EXISTS stripe_payment_intent_id,
            DROP COLUMN IF EXISTS stripe_session_id,
            DROP COLUMN IF EXISTS stripe_event_id,
            DROP COLUMN IF EXISTS provider;
        """
    )
