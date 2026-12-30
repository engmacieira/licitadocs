"""
Serviço de Pagamentos e Gestão de Assinaturas (Stripe).
Implementa catálogo centralizado de preços, criação de Stripe Checkout Session
(Cartão + PIX para plano anual), validação oficial de assinatura de webhook,
processamento idempotente e visão administrativa financeira.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

import stripe
from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.pricing import (
    DEFAULT_PLAN_CODE,
    PLAN_PRICING,
    get_amount_cents,
    get_plan_pricing,
)
from app.models.company_model import Company
from app.models.user_model import User
from app.repositories.company_repository import CompanyRepository
from app.repositories.payment_repository import PaymentRepository
from app.schemas.payment_schemas import (
    AdminPaymentEventItem,
    AdminPaymentEventsResponse,
    AdminPaymentOverviewResponse,
    AdminSubscriptionUpdateRequest,
    CheckoutCreateResponse,
    PaymentPlansResponse,
    PaymentStatusResponse,
    PlanPricingResponse,
)

SUPPORTED_PAYMENT_METHODS = ["card", "pix"]

ALLOWED_ADMIN_SUBSCRIPTION_STATUSES = {
    "active",
    "pending",
    "past_due",
    "canceled",
    "expired",
    "refunded",
}


class PaymentService:
    """Orquestrador de pagamentos Stripe e ciclo de vida de assinaturas."""

    @classmethod
    def get_plans(cls) -> PaymentPlansResponse:
        """Retorna a tabela oficial de preços a partir de app/core/pricing.py."""
        plans = [
            PlanPricingResponse(
                code=p.code,
                name=p.name,
                description=p.description,
                annual_price_brl=p.annual_price_brl,
                monthly_price_brl=p.monthly_price_brl,
                annual_price_cents=p.annual_price_cents,
                monthly_price_cents=p.monthly_price_cents,
                billing_period_days=p.billing_period_days,
                currency=p.currency,
            )
            for p in PLAN_PRICING.values()
        ]
        return PaymentPlansResponse(
            default_plan=DEFAULT_PLAN_CODE,
            plans=plans,
            payment_methods=list(SUPPORTED_PAYMENT_METHODS),
        )

    @staticmethod
    def _configure_stripe_client() -> None:
        stripe.api_key = settings.STRIPE_SECRET_KEY
        stripe.default_http_client = stripe.RequestsClient(
            timeout=settings.STRIPE_TIMEOUT_SECONDS
        )

    @classmethod
    async def _ensure_stripe_customer(cls, company: Company) -> str:
        """Retorna o stripe_customer_id existente ou cria um Customer no Stripe fora do event loop."""
        if company.stripe_customer_id:
            return company.stripe_customer_id

        customer = await asyncio.to_thread(
            stripe.Customer.create,
            name=company.razao_social,
            email=company.email_corporativo or None,
            metadata={
                "company_id": company.id,
                "cnpj": company.cnpj,
            },
        )
        return str(customer["id"])

    @classmethod
    async def create_checkout(
        cls,
        db: Session,
        company_id: str,
        plan: str = DEFAULT_PLAN_CODE,
        billing_cycle: str = "annual",
    ) -> CheckoutCreateResponse:
        """
        Gera uma Stripe Checkout Session (Cartão + PIX para assinatura anual) ou
        link sandbox local quando STRIPE_ENABLED=false em ambientes não-produtivos.
        """
        company = CompanyRepository.get_by_id(db, company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Empresa não encontrada.",
            )

        plan_cfg = get_plan_pricing(plan)
        normalized_cycle = (billing_cycle or "annual").strip().lower()
        if normalized_cycle not in {"annual", "monthly"}:
            normalized_cycle = "annual"

        amount_cents = get_amount_cents(plan_cfg.code, normalized_cycle)
        order_nsu = f"licita-{company_id[:8]}-{uuid4().hex[:12]}"
        frontend_base = (settings.FRONTEND_URL or "").rstrip("/")

        stripe_customer_id: Optional[str] = company.stripe_customer_id
        session_id: str

        if settings.STRIPE_ENABLED and settings.STRIPE_SECRET_KEY:
            cls._configure_stripe_client()

            success_url = (
                settings.STRIPE_SUCCESS_URL
                or f"{frontend_base}/payment/success?session_id={{CHECKOUT_SESSION_ID}}"
            )
            cancel_url = (
                settings.STRIPE_CANCEL_URL
                or f"{frontend_base}/payment?canceled=true"
            )

            try:
                stripe_customer_id = await cls._ensure_stripe_customer(company)

                if (
                    settings.STRIPE_PRICE_PRO_ANNUAL
                    and plan_cfg.code == "PRO"
                    and normalized_cycle == "annual"
                ):
                    line_items = [
                        {"price": settings.STRIPE_PRICE_PRO_ANNUAL, "quantity": 1}
                    ]
                else:
                    cycle_label = "Mensal" if normalized_cycle == "monthly" else "Anual"
                    line_items = [
                        {
                            "price_data": {
                                "currency": plan_cfg.currency,
                                "unit_amount": amount_cents,
                                "product_data": {
                                    "name": f"{plan_cfg.name} — Assinatura {cycle_label}",
                                    "description": plan_cfg.description,
                                },
                            },
                            "quantity": 1,
                        }
                    ]

                session = await asyncio.to_thread(
                    stripe.checkout.Session.create,
                    mode="payment",
                    customer=stripe_customer_id,
                    line_items=line_items,
                    client_reference_id=company.id,
                    metadata={
                        "company_id": company.id,
                        "cnpj": company.cnpj,
                        "plan": plan_cfg.code,
                        "billing_cycle": normalized_cycle,
                        "order_nsu": order_nsu,
                    },
                    success_url=success_url,
                    cancel_url=cancel_url,
                )
            except stripe.StripeError as exc:
                detail_msg = (
                    "Erro ao comunicar com o gateway de pagamento."
                    if settings.ENV.lower() == "production"
                    else f"Erro ao comunicar com o Stripe: {str(exc)}"
                )
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=detail_msg,
                ) from exc

            session_data = session.to_dict() if hasattr(session, "to_dict") else dict(session)
            checkout_url = session_data.get("url")
            session_id = str(session_data.get("id") or "")
            if session_data.get("amount_total") is not None:
                amount_cents = int(session_data["amount_total"])
            if not checkout_url or not session_id:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Stripe não retornou URL/ID de checkout.",
                )
            mode = "stripe"
            provider = "stripe"
        else:
            if settings.ENV.lower() == "production":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Integração Stripe não configurada em produção.",
                )
            session_id = f"cs_sandbox_{uuid4().hex[:16]}"
            checkout_url = (
                f"{frontend_base}/payment/success"
                f"?session_id={session_id}&order_nsu={order_nsu}&mode=sandbox"
            )
            mode = "sandbox"
            provider = "sandbox"

        try:
            PaymentRepository.create_event(
                db=db,
                company_id=company.id,
                provider=provider,
                order_nsu=order_nsu,
                stripe_session_id=session_id,
                idempotency_key=f"checkout:{order_nsu}",
                event_type="checkout_created",
                status="pending",
                currency=plan_cfg.currency,
                amount_cents=amount_cents,
                checkout_url=checkout_url,
                raw_payload=json.dumps(
                    {
                        "company_id": company.id,
                        "plan": plan_cfg.code,
                        "billing_cycle": normalized_cycle,
                        "order_nsu": order_nsu,
                        "session_id": session_id,
                        "amount_cents": amount_cents,
                        "mode": mode,
                    }
                ),
                commit=False,
            )

            PaymentRepository.update_company_subscription(
                db,
                company,
                subscription_plan=plan_cfg.code,
                subscription_billing_cycle=normalized_cycle,
                subscription_external_id=session_id,
                stripe_customer_id=stripe_customer_id,
                commit=False,
            )
            db.commit()
            db.refresh(company)
        except (ValueError, SQLAlchemyError) as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Erro ao registrar sessão de checkout.",
            ) from exc

        return CheckoutCreateResponse(
            checkout_url=checkout_url,
            session_id=session_id,
            order_nsu=order_nsu,
            status="pending",
            mode=mode,
            amount_cents=amount_cents,
            currency=plan_cfg.currency,
        )

    @classmethod
    def verify_and_parse_webhook(
        cls,
        raw_body: bytes,
        stripe_signature: Optional[str],
    ) -> Dict[str, Any]:
        """
        Valida a assinatura oficial do Stripe (`Stripe-Signature`) e retorna o evento.
        Em produção, `STRIPE_WEBHOOK_SECRET` é estritamente obrigatório.
        """
        secret = settings.STRIPE_WEBHOOK_SECRET
        if secret:
            if not stripe_signature:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Assinatura Stripe ausente.",
                )
            try:
                event = stripe.Webhook.construct_event(
                    payload=raw_body,
                    sig_header=stripe_signature,
                    secret=secret,
                )
                return event.to_dict()
            except (ValueError, stripe.SignatureVerificationError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Assinatura de webhook Stripe inválida.",
                ) from exc

        if settings.ENV.lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Webhook secret Stripe não configurado em produção.",
            )

        try:
            return json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Payload JSON inválido.",
            ) from exc

    @classmethod
    def _resolve_company_from_stripe_object(
        cls,
        db: Session,
        data_object: Dict[str, Any],
    ) -> Optional[Company]:
        """Localiza a empresa associada ao objeto de evento do Stripe."""
        metadata = data_object.get("metadata") or {}
        company_id = data_object.get("client_reference_id") or metadata.get("company_id")
        if company_id:
            company = CompanyRepository.get_by_id(db, str(company_id))
            if company:
                return company

        session_id = data_object.get("id") if str(data_object.get("object") or "") == "checkout.session" else None
        if session_id:
            prior = PaymentRepository.get_by_stripe_session_id(db, str(session_id))
            if prior and prior.company_id:
                company = CompanyRepository.get_by_id(db, prior.company_id)
                if company:
                    return company
            company = PaymentRepository.get_company_by_external_id(db, str(session_id))
            if company:
                return company

        order_nsu = metadata.get("order_nsu")
        if order_nsu:
            prior = PaymentRepository.get_by_order_nsu(db, str(order_nsu))
            if prior and prior.company_id:
                company = CompanyRepository.get_by_id(db, prior.company_id)
                if company:
                    return company

        customer_id = data_object.get("customer")
        if customer_id:
            company = PaymentRepository.get_company_by_stripe_customer_id(db, str(customer_id))
            if company:
                return company

        payment_intent_id = data_object.get("payment_intent")
        if payment_intent_id:
            prior = PaymentRepository.get_by_stripe_payment_intent_id(db, str(payment_intent_id))
            if prior and prior.company_id:
                company = CompanyRepository.get_by_id(db, prior.company_id)
                if company:
                    return company

        subscription_id = data_object.get("subscription")
        if subscription_id:
            company = PaymentRepository.get_company_by_external_id(db, str(subscription_id))
            if company:
                return company

        return None

    @classmethod
    def process_stripe_webhook(
        cls,
        db: Session,
        event: Dict[str, Any],
        raw_body: bytes,
    ) -> Dict[str, Any]:
        """
        Processa eventos de webhook do Stripe de forma idempotente, atualizando
        o status de pagamento e vigência da empresa correspondente.
        """
        event_id = str(event.get("id") or "").strip()
        event_type = str(event.get("type") or "unknown").strip().lower()
        data_object: Dict[str, Any] = (event.get("data") or {}).get("object") or {}
        metadata: Dict[str, Any] = data_object.get("metadata") or {}

        if event_id:
            idempotency_key = f"stripe:{event_id}"
        else:
            fallback_ref = data_object.get("id") or uuid4().hex
            idempotency_key = f"stripe:{event_type}:{fallback_ref}"

        existing = PaymentRepository.get_by_idempotency_key(db, idempotency_key)
        if existing:
            return {"status": "already_processed", "idempotent": True}

        company = cls._resolve_company_from_stripe_object(db, data_object)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Empresa não encontrada para o evento de pagamento Stripe.",
            )

        now = datetime.now(timezone.utc)
        stripe_session_id = (
            str(data_object.get("id"))
            if str(data_object.get("object") or "") == "checkout.session"
            else None
        )
        stripe_payment_intent_id = (
            str(data_object.get("payment_intent"))
            if data_object.get("payment_intent")
            else None
        )
        stripe_customer_id = (
            str(data_object.get("customer"))
            if data_object.get("customer")
            else company.stripe_customer_id
        )
        order_nsu = metadata.get("order_nsu")
        plan_code = str(metadata.get("plan") or company.subscription_plan or DEFAULT_PLAN_CODE).upper()
        billing_cycle = str(metadata.get("billing_cycle") or company.subscription_billing_cycle or "annual").lower()
        amount_cents = (
            data_object.get("amount_total")
            or data_object.get("amount_paid")
            or data_object.get("amount")
        )
        currency = str(data_object.get("currency") or "brl").lower()
        receipt_url = data_object.get("receipt_url") or data_object.get("hosted_invoice_url")
        raw_payload_text = (
            raw_body.decode("utf-8", errors="replace")
            if raw_body
            else json.dumps(event, default=str)
        )

        new_is_active: Optional[bool] = None
        new_sub_status: Optional[str] = None
        new_period_end: Optional[datetime] = None
        new_last_payment_at: Optional[datetime] = None
        event_status = "processed"

        def _compute_period_end() -> datetime:
            current_end = company.subscription_current_period_end
            if current_end and current_end.tzinfo is None:
                current_end = current_end.replace(tzinfo=timezone.utc)
            base_date = current_end if (current_end and current_end > now) else now
            plan_cfg = get_plan_pricing(plan_code)
            days = 30 if billing_cycle == "monthly" else plan_cfg.billing_period_days
            return base_date + timedelta(days=days)

        if event_type == "checkout.session.completed":
            payment_status = str(data_object.get("payment_status") or "").lower()
            if payment_status == "paid":
                new_is_active = True
                new_sub_status = "active"
                new_last_payment_at = now
                new_period_end = _compute_period_end()
                event_status = "paid"
            else:
                # Ex.: PIX gerado, aguardando confirmação assíncrona
                new_sub_status = company.subscription_status or "pending"
                event_status = "pending"

        elif event_type in {"checkout.session.async_payment_succeeded", "invoice.paid"}:
            new_is_active = True
            new_sub_status = "active"
            new_last_payment_at = now
            new_period_end = _compute_period_end()
            event_status = "paid"

        elif event_type == "checkout.session.async_payment_failed":
            event_status = "failed"
            current_end = company.subscription_current_period_end
            if current_end and current_end.tzinfo is None:
                current_end = current_end.replace(tzinfo=timezone.utc)
            has_valid_paid_period = bool(
                company.is_payment_active and current_end and current_end > now
            )
            if not has_valid_paid_period:
                new_is_active = False
                new_sub_status = "past_due"

        elif event_type == "invoice.payment_failed":
            new_is_active = False
            new_sub_status = "past_due"
            event_status = "failed"

        elif event_type == "customer.subscription.deleted":
            new_is_active = False
            new_sub_status = "canceled"
            event_status = "canceled"

        elif event_type in {"charge.refunded", "charge.dispute.created"}:
            event_status = "refunded"
            has_other_paid = PaymentRepository.has_other_active_unrefunded_payment(
                db,
                company_id=company.id,
                excluded_payment_intent_id=stripe_payment_intent_id,
                now=now,
            )
            if not has_other_paid:
                new_is_active = False
                new_sub_status = "refunded"

        elif event_type == "checkout.session.expired":
            event_status = "expired"
            if not company.is_payment_active:
                new_sub_status = "expired"

        try:
            PaymentRepository.create_event(
                db=db,
                company_id=company.id,
                provider="stripe",
                order_nsu=str(order_nsu) if order_nsu else None,
                stripe_event_id=event_id or None,
                stripe_session_id=stripe_session_id,
                stripe_payment_intent_id=stripe_payment_intent_id,
                idempotency_key=idempotency_key,
                event_type=event_type,
                status=event_status,
                currency=currency,
                amount_cents=int(amount_cents) if amount_cents is not None else None,
                receipt_url=str(receipt_url) if receipt_url else None,
                raw_payload=raw_payload_text,
                processed_at=now,
                commit=False,
            )

            if (
                new_is_active is not None
                or new_sub_status is not None
                or stripe_customer_id != company.stripe_customer_id
            ):
                next_external_id = (
                    str(data_object.get("subscription") or stripe_session_id or company.subscription_external_id)
                    if new_is_active is True
                    else company.subscription_external_id
                )
                PaymentRepository.update_company_subscription(
                    db,
                    company,
                    is_payment_active=new_is_active,
                    subscription_status=new_sub_status,
                    subscription_plan=plan_code,
                    subscription_billing_cycle=billing_cycle,
                    subscription_external_id=next_external_id,
                    stripe_customer_id=stripe_customer_id,
                    subscription_current_period_end=new_period_end,
                    last_payment_at=new_last_payment_at,
                    commit=False,
                )

            db.commit()
            db.refresh(company)
        except (ValueError, SQLAlchemyError) as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Erro ao persistir evento de pagamento Stripe.",
            ) from exc

        return {
            "status": "processed",
            "idempotent": False,
            "company_id": company.id,
            "subscription_status": company.subscription_status,
            "is_payment_active": company.is_payment_active,
        }

    @classmethod
    def get_payment_status(cls, db: Session, company_id: str) -> PaymentStatusResponse:
        """Retorna o status consolidado da assinatura de uma empresa."""
        company = CompanyRepository.get_by_id(db, company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Empresa não encontrada.",
            )

        latest_receipt = PaymentRepository.get_latest_receipt_url(db, company.id)

        return PaymentStatusResponse(
            company_id=company.id,
            is_payment_active=bool(company.is_payment_active),
            subscription_status=company.subscription_status or "pending",
            subscription_plan=company.subscription_plan,
            subscription_billing_cycle=company.subscription_billing_cycle or "annual",
            subscription_current_period_end=company.subscription_current_period_end,
            last_payment_at=company.last_payment_at,
            stripe_customer_id=company.stripe_customer_id,
            latest_receipt_url=latest_receipt,
        )

    # ==========================================
    # 📊 MÉTODOS ADMINISTRATIVOS (BACKOFFICE)
    # ==========================================

    @classmethod
    def get_admin_overview(cls, db: Session) -> AdminPaymentOverviewResponse:
        """Calcula KPIs consolidados de assinaturas e receita direto no banco."""
        rows = PaymentRepository.get_subscription_overview_rows(db)

        total_companies = 0
        active = 0
        pending = 0
        past_due = 0
        canceled = 0
        refunded = 0
        estimated_annual_cents = 0

        for is_payment_active, sub_status_raw, sub_plan, count in rows:
            qty = int(count or 0)
            total_companies += qty
            sub_status = (sub_status_raw or "pending").lower()
            if is_payment_active:
                active += qty
                plan_cfg = get_plan_pricing(sub_plan)
                estimated_annual_cents += plan_cfg.annual_price_cents * qty
            elif sub_status == "past_due":
                past_due += qty
            elif sub_status == "canceled":
                canceled += qty
            elif sub_status == "refunded":
                refunded += qty
            else:
                pending += qty

        estimated_mrr_cents = estimated_annual_cents // 12
        confirmed_month_cents = PaymentRepository.get_confirmed_revenue_month_cents(db)

        return AdminPaymentOverviewResponse(
            total_companies=total_companies,
            active_subscriptions=active,
            pending_subscriptions=pending,
            past_due_subscriptions=past_due,
            canceled_subscriptions=canceled,
            refunded_subscriptions=refunded,
            estimated_annual_revenue_cents=estimated_annual_cents,
            estimated_mrr_cents=estimated_mrr_cents,
            confirmed_revenue_month_cents=confirmed_month_cents,
        )

    @classmethod
    def list_admin_events(
        cls,
        db: Session,
        *,
        skip: int = 0,
        limit: int = 50,
        company_id: Optional[str] = None,
        status_filter: Optional[str] = None,
        event_type: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> AdminPaymentEventsResponse:
        """Retorna lista paginada de eventos de pagamento para auditoria do Admin."""
        rows, total = PaymentRepository.list_events_paginated(
            db,
            skip=skip,
            limit=limit,
            company_id=company_id,
            status=status_filter,
            event_type=event_type,
            provider=provider,
        )
        items = [
            AdminPaymentEventItem(
                id=ev.id,
                company_id=ev.company_id,
                company_name=company_name,
                company_cnpj=company_cnpj,
                provider=ev.provider,
                event_type=ev.event_type,
                status=ev.status,
                currency=ev.currency,
                amount_cents=ev.amount_cents,
                order_nsu=ev.order_nsu,
                stripe_event_id=ev.stripe_event_id,
                stripe_session_id=ev.stripe_session_id,
                receipt_url=ev.receipt_url,
                processed_at=ev.processed_at,
                created_at=ev.created_at,
            )
            for ev, company_name, company_cnpj in rows
        ]
        return AdminPaymentEventsResponse(
            items=items,
            total=total,
            skip=skip,
            limit=limit,
        )

    @classmethod
    def admin_update_subscription(
        cls,
        db: Session,
        *,
        company_id: str,
        payload: AdminSubscriptionUpdateRequest,
        admin_user: User,
    ) -> PaymentStatusResponse:
        """
        Permite ao Administrador ativar (cortesia/suporte) ou revogar manualmente
        a assinatura de uma empresa, registrando evento auditável em payment_events.
        """
        company = CompanyRepository.get_by_id(db, company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Empresa não encontrada.",
            )

        normalized_status = payload.subscription_status.strip().lower()
        if normalized_status not in ALLOWED_ADMIN_SUBSCRIPTION_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Status de assinatura inválido: {payload.subscription_status}",
            )

        now = datetime.now(timezone.utc)
        period_end = company.subscription_current_period_end
        last_payment_at = company.last_payment_at

        if payload.is_payment_active:
            days = payload.period_days if payload.period_days is not None else 365
            period_end = now + timedelta(days=days) if days > 0 else period_end
            last_payment_at = now

        try:
            PaymentRepository.update_company_subscription(
                db,
                company,
                is_payment_active=payload.is_payment_active,
                subscription_status=normalized_status,
                subscription_plan=(payload.subscription_plan or company.subscription_plan or DEFAULT_PLAN_CODE).upper(),
                subscription_current_period_end=period_end,
                last_payment_at=last_payment_at,
                commit=False,
            )

            PaymentRepository.create_event(
                db=db,
                company_id=company.id,
                provider="manual_admin",
                idempotency_key=f"admin:{company.id}:{uuid4().hex}",
                event_type="admin_subscription_override",
                status=normalized_status,
                amount_cents=0,
                raw_payload=json.dumps(
                    {
                        "admin_id": admin_user.id,
                        "admin_email": admin_user.email,
                        "is_payment_active": payload.is_payment_active,
                        "subscription_status": normalized_status,
                        "subscription_plan": company.subscription_plan,
                        "period_days": payload.period_days,
                        "reason": payload.reason,
                    }
                ),
                processed_at=now,
                commit=False,
            )
            db.commit()
            db.refresh(company)
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Erro ao persistir ajuste de assinatura: {str(exc)}",
            ) from exc

        return cls.get_payment_status(db, company.id)
