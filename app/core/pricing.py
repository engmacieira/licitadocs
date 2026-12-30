"""
Configuração Centralizada de Preços e Planos do LicitaDocs.

FONTE ÚNICA DA VERDADE para valores exibidos no frontend (via GET /payments/plans)
e cobrados no Stripe Checkout.

Para alterar os valores da assinatura anual, edite apenas os campos
`annual_price_brl` e `monthly_price_brl` abaixo:
  - `annual_price_brl`: valor total do plano anual (pagamento único no cartão ou PIX).
  - `monthly_price_brl`: valor equivalente mensal (dividido em 12x).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict


@dataclass(frozen=True)
class PlanPricing:
    """Definição de preço e metadados de um plano anual."""

    code: str
    name: str
    description: str
    annual_price_brl: float
    monthly_price_brl: float
    billing_period_days: int = 365
    currency: str = "brl"

    @property
    def annual_price_cents(self) -> int:
        return int(
            (Decimal(str(self.annual_price_brl)) * Decimal("100")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )

    @property
    def monthly_price_cents(self) -> int:
        return int(
            (Decimal(str(self.monthly_price_brl)) * Decimal("100")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )


# ==============================================================================
# 💰 TABELA OFICIAL DE PREÇOS (EDITE AQUI)
# ==============================================================================
PLAN_PRICING: Dict[str, PlanPricing] = {
    "PRO": PlanPricing(
        code="PRO",
        name="LicitaDocs PRO",
        description="Assinatura Anual — Gestão completa de certidões, cofre digital e monitoramento.",
        annual_price_brl=178.80,
        monthly_price_brl=14.90,
        billing_period_days=365,
    ),
}

DEFAULT_PLAN_CODE = "PRO"


def get_plan_pricing(plan_code: str | None) -> PlanPricing:
    """Retorna a configuração de preço do plano solicitado (fallback para PRO)."""
    normalized = (plan_code or DEFAULT_PLAN_CODE).strip().upper()
    return PLAN_PRICING.get(normalized, PLAN_PRICING[DEFAULT_PLAN_CODE])


def get_amount_cents(plan_code: str | None, billing_cycle: str = "annual") -> int:
    """Retorna o valor em centavos para o plano e ciclo informados."""
    plan = get_plan_pricing(plan_code)
    cycle = (billing_cycle or "annual").strip().lower()
    if cycle == "monthly":
        return plan.monthly_price_cents
    return plan.annual_price_cents
