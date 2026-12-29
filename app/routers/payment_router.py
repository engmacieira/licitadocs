"""
Router de Pagamentos e Assinaturas (Stripe).
Expõe endpoints para consulta de planos, criação de checkout, status e recepção de webhooks.
"""

from fastapi import APIRouter, Depends, Path, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import get_current_active_user, verify_company_access
from app.models.user_model import User, UserCompanyRole
from app.schemas.payment_schemas import (
    CheckoutCreateRequest,
    CheckoutCreateResponse,
    PaymentPlansResponse,
    PaymentStatusResponse,
)
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/payments", tags=["Pagamentos e Assinaturas"])


@router.get(
    "/plans",
    response_model=PaymentPlansResponse,
    summary="Listar Planos e Valores Oficiais",
)
def get_payment_plans():
    """
    Retorna a tabela oficial de preços (valor anual e equivalente mensal)
    e os métodos de pagamento suportados no Stripe Checkout.
    """
    return PaymentService.get_plans()


@router.post(
    "/checkout",
    response_model=CheckoutCreateResponse,
    summary="Criar Sessão de Checkout Stripe",
)
async def create_checkout(
    payload: CheckoutCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Gera sessão de checkout no Stripe (Cartão + PIX) para ativação ou renovação
    da assinatura anual da empresa. Requer vínculo MASTER na empresa ou perfil ADMIN.
    """
    verify_company_access(
        payload.company_id,
        current_user,
        db,
        required_role=UserCompanyRole.MASTER.value,
    )
    return await PaymentService.create_checkout(
        db=db,
        company_id=payload.company_id,
        plan=payload.plan,
        billing_cycle=payload.billing_cycle,
    )


@router.get(
    "/status/{company_id}",
    response_model=PaymentStatusResponse,
    summary="Consultar Status da Assinatura",
)
def get_payment_status(
    company_id: str = Path(..., description="ID da empresa"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Retorna o status atual de pagamento e vigência da empresa.
    """
    verify_company_access(company_id, current_user, db)
    return PaymentService.get_payment_status(db=db, company_id=company_id)


@router.post(
    "/webhook/stripe",
    status_code=status.HTTP_200_OK,
    summary="Webhook Stripe",
)
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Endpoint público para recepção de notificações de pagamento do Stripe.
    Valida assinatura oficial (`Stripe-Signature`) e garante processamento idempotente.
    """
    raw_body = await request.body()
    stripe_signature = request.headers.get("stripe-signature")

    event = PaymentService.verify_and_parse_webhook(raw_body, stripe_signature)
    return PaymentService.process_stripe_webhook(
        db=db,
        event=event,
        raw_body=raw_body,
    )
