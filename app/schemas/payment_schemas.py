"""
Schemas Pydantic para Integração Stripe, Gestão de Assinaturas e Painel Financeiro Admin.
"""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class PlanPricingResponse(BaseModel):
    """Definição pública de preço e ciclo de um plano."""

    code: str
    name: str
    description: str
    annual_price_brl: float
    monthly_price_brl: float
    annual_price_cents: int
    monthly_price_cents: int
    billing_period_days: int = 365
    currency: str = "brl"


class PaymentPlansResponse(BaseModel):
    """Catálogo oficial de planos e métodos de pagamento aceitos."""

    default_plan: str
    plans: List[PlanPricingResponse]
    payment_methods: List[str]


class CheckoutCreateRequest(BaseModel):
    """Requisição para geração de sessão de checkout Stripe."""

    company_id: str
    plan: str = "PRO"
    billing_cycle: str = "annual"


class CheckoutCreateResponse(BaseModel):
    """Resposta da geração de link de checkout."""

    checkout_url: str
    session_id: str
    order_nsu: str
    status: str
    mode: str
    amount_cents: int
    currency: str = "brl"


class PaymentStatusResponse(BaseModel):
    """Status atual da assinatura e pagamento da empresa."""

    company_id: str
    is_payment_active: bool
    subscription_status: str
    subscription_plan: Optional[str] = None
    subscription_billing_cycle: Optional[str] = "annual"
    subscription_current_period_end: Optional[datetime] = None
    last_payment_at: Optional[datetime] = None
    stripe_customer_id: Optional[str] = None
    latest_receipt_url: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 📊 SCHEMAS ADMINISTRATIVOS (BACKOFFICE)
# ==========================================

class AdminPaymentOverviewResponse(BaseModel):
    """KPIs financeiros consolidados para o Painel Administrativo."""

    total_companies: int
    active_subscriptions: int
    pending_subscriptions: int
    past_due_subscriptions: int
    canceled_subscriptions: int
    refunded_subscriptions: int
    estimated_annual_revenue_cents: int
    estimated_mrr_cents: int
    confirmed_revenue_month_cents: int


class AdminPaymentEventItem(BaseModel):
    """Item de histórico de evento de pagamento/webhook para visão administrativa."""

    id: str
    company_id: Optional[str] = None
    company_name: Optional[str] = None
    company_cnpj: Optional[str] = None
    provider: str
    event_type: str
    status: str
    currency: str = "brl"
    amount_cents: Optional[int] = None
    order_nsu: Optional[str] = None
    stripe_event_id: Optional[str] = None
    stripe_session_id: Optional[str] = None
    receipt_url: Optional[str] = None
    processed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class AdminPaymentEventsResponse(BaseModel):
    """Resposta paginada de eventos de pagamento para o Backoffice."""

    items: List[AdminPaymentEventItem]
    total: int
    skip: int
    limit: int


class AdminSubscriptionUpdateRequest(BaseModel):
    """Payload para ajuste/cortesia manual de assinatura pelo Administrador."""

    is_payment_active: bool
    subscription_status: str = Field(..., description="active, pending, past_due, canceled, expired, refunded")
    subscription_plan: Optional[str] = "PRO"
    period_days: Optional[int] = Field(default=365, ge=0, le=3650)
    reason: str = Field(..., min_length=3, max_length=500, description="Motivo obrigatório para trilha de auditoria")
