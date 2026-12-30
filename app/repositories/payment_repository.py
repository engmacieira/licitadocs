"""
Repositório de Pagamentos e Eventos Stripe.
Gerencia persistência de eventos (idempotência/auditoria), consultas administrativas
e atualização de assinatura da empresa.
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.base_repository import BaseRepository
from app.models.payment_model import PaymentEvent
from app.models.company_model import Company


class PaymentRepository(BaseRepository[PaymentEvent]):
    model = PaymentEvent

    @classmethod
    def get_by_idempotency_key(cls, db: Session, idempotency_key: str) -> Optional[PaymentEvent]:
        """Busca evento de pagamento pela chave única de idempotência."""
        return (
            db.query(cls.model)
            .filter(cls.model.idempotency_key == idempotency_key)
            .first()
        )

    @classmethod
    def get_by_order_nsu(cls, db: Session, order_nsu: str) -> Optional[PaymentEvent]:
        """Busca o evento mais recente vinculado a um order_nsu."""
        return (
            db.query(cls.model)
            .filter(cls.model.order_nsu == order_nsu)
            .order_by(cls.model.created_at.desc())
            .first()
        )

    @classmethod
    def get_by_stripe_session_id(cls, db: Session, stripe_session_id: str) -> Optional[PaymentEvent]:
        """Busca o evento mais recente vinculado a um stripe_session_id."""
        return (
            db.query(cls.model)
            .filter(cls.model.stripe_session_id == stripe_session_id)
            .order_by(cls.model.created_at.desc())
            .first()
        )

    @classmethod
    def get_by_stripe_payment_intent_id(
        cls,
        db: Session,
        stripe_payment_intent_id: str,
    ) -> Optional[PaymentEvent]:
        """Busca o evento mais recente vinculado a um stripe_payment_intent_id."""
        return (
            db.query(cls.model)
            .filter(cls.model.stripe_payment_intent_id == stripe_payment_intent_id)
            .order_by(cls.model.created_at.desc())
            .first()
        )

    @classmethod
    def has_other_active_unrefunded_payment(
        cls,
        db: Session,
        *,
        company_id: str,
        excluded_payment_intent_id: Optional[str],
        now: datetime,
    ) -> bool:
        """
        Verifica se existe outra cobrança paga (distinta do payment_intent reembolsado/contestado)
        que não tenha sido reembolsada e ainda cubra a vigência atual da empresa.
        """
        if not excluded_payment_intent_id:
            return False

        refunded_rows = (
            db.query(cls.model.stripe_payment_intent_id)
            .filter(
                cls.model.company_id == company_id,
                cls.model.status == "refunded",
                cls.model.stripe_payment_intent_id.isnot(None),
            )
            .all()
        )
        refunded_pis = {str(r[0]) for r in refunded_rows if r[0]}
        refunded_pis.add(str(excluded_payment_intent_id))

        paid_events = (
            db.query(cls.model)
            .filter(
                cls.model.company_id == company_id,
                cls.model.status.in_(["paid", "active", "approved", "confirmed", "succeeded"]),
                cls.model.stripe_payment_intent_id.isnot(None),
            )
            .all()
        )

        for ev in paid_events:
            pi = str(ev.stripe_payment_intent_id or "")
            if not pi or pi in refunded_pis:
                continue
            paid_at = ev.processed_at or ev.created_at
            if not paid_at:
                continue
            if paid_at.tzinfo is None:
                paid_at = paid_at.replace(tzinfo=timezone.utc)
            period_days = 30 if (ev.raw_payload and '"monthly"' in ev.raw_payload.lower()) else 365
            if paid_at + timedelta(days=period_days) > now:
                return True

        return False

    @classmethod
    def get_latest_receipt_url(cls, db: Session, company_id: str) -> Optional[str]:
        """Retorna a URL do comprovante mais recente da empresa, se houver."""
        event = (
            db.query(cls.model)
            .filter(
                cls.model.company_id == company_id,
                cls.model.receipt_url.isnot(None),
            )
            .order_by(cls.model.created_at.desc())
            .first()
        )
        return event.receipt_url if event else None

    @classmethod
    def create_event(
        cls,
        db: Session,
        idempotency_key: str,
        event_type: str,
        status: str,
        company_id: Optional[str] = None,
        provider: str = "stripe",
        order_nsu: Optional[str] = None,
        transaction_nsu: Optional[str] = None,
        stripe_event_id: Optional[str] = None,
        stripe_session_id: Optional[str] = None,
        stripe_payment_intent_id: Optional[str] = None,
        currency: str = "brl",
        amount_cents: Optional[int] = None,
        checkout_url: Optional[str] = None,
        receipt_url: Optional[str] = None,
        raw_payload: Optional[str] = None,
        processed_at: Optional[datetime] = None,
        commit: bool = True,
    ) -> PaymentEvent:
        """Cria e persiste um novo evento de pagamento."""
        event = cls.model(
            company_id=company_id,
            provider=provider,
            order_nsu=order_nsu,
            transaction_nsu=transaction_nsu,
            stripe_event_id=stripe_event_id,
            stripe_session_id=stripe_session_id,
            stripe_payment_intent_id=stripe_payment_intent_id,
            idempotency_key=idempotency_key,
            event_type=event_type,
            status=status,
            currency=currency,
            amount_cents=amount_cents,
            checkout_url=checkout_url,
            receipt_url=receipt_url,
            raw_payload=raw_payload,
            processed_at=processed_at,
        )
        try:
            db.add(event)
            if commit:
                db.commit()
                db.refresh(event)
            else:
                db.flush()
            return event
        except SQLAlchemyError as e:
            db.rollback()
            raise ValueError(f"Erro ao registrar evento de pagamento: {str(e)}")

    @classmethod
    def get_company_by_external_id(cls, db: Session, external_id: str) -> Optional[Company]:
        """Busca empresa ativa pelo subscription_external_id."""
        return (
            db.query(Company)
            .filter(
                Company.subscription_external_id == external_id,
                Company.deleted_at.is_(None),
            )
            .first()
        )

    @classmethod
    def get_company_by_stripe_customer_id(cls, db: Session, stripe_customer_id: str) -> Optional[Company]:
        """Busca empresa ativa pelo stripe_customer_id."""
        return (
            db.query(Company)
            .filter(
                Company.stripe_customer_id == stripe_customer_id,
                Company.deleted_at.is_(None),
            )
            .first()
        )

    @classmethod
    def update_company_subscription(
        cls,
        db: Session,
        company: Company,
        *,
        is_payment_active: Optional[bool] = None,
        subscription_status: Optional[str] = None,
        subscription_plan: Optional[str] = None,
        subscription_billing_cycle: Optional[str] = None,
        subscription_external_id: Optional[str] = None,
        stripe_customer_id: Optional[str] = None,
        subscription_current_period_end: Optional[datetime] = None,
        last_payment_at: Optional[datetime] = None,
        commit: bool = True,
    ) -> Company:
        """Atualiza os campos de assinatura e status de pagamento da empresa."""
        if is_payment_active is not None:
            company.is_payment_active = is_payment_active
        if subscription_status is not None:
            company.subscription_status = subscription_status
        if subscription_plan is not None:
            company.subscription_plan = subscription_plan
        if subscription_billing_cycle is not None:
            company.subscription_billing_cycle = subscription_billing_cycle
        if subscription_external_id is not None:
            company.subscription_external_id = subscription_external_id
        if stripe_customer_id is not None:
            company.stripe_customer_id = stripe_customer_id
        if subscription_current_period_end is not None:
            company.subscription_current_period_end = subscription_current_period_end
        if last_payment_at is not None:
            company.last_payment_at = last_payment_at

        try:
            if commit:
                db.commit()
                db.refresh(company)
            else:
                db.flush()
            return company
        except SQLAlchemyError as e:
            db.rollback()
            raise ValueError(f"Erro ao atualizar assinatura da empresa: {str(e)}")

    @classmethod
    def get_subscription_overview_rows(
        cls,
        db: Session,
    ) -> List[Tuple[bool, Optional[str], Optional[str], int]]:
        """Agrega contagens de empresas ativas por status/plano direto no banco sem teto fixo."""
        return (
            db.query(
                Company.is_payment_active,
                Company.subscription_status,
                Company.subscription_plan,
                func.count(Company.id),
            )
            .filter(Company.deleted_at.is_(None))
            .group_by(
                Company.is_payment_active,
                Company.subscription_status,
                Company.subscription_plan,
            )
            .all()
        )

    @classmethod
    def list_events_paginated(
        cls,
        db: Session,
        *,
        skip: int = 0,
        limit: int = 50,
        company_id: Optional[str] = None,
        status: Optional[str] = None,
        event_type: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> Tuple[List[Tuple[PaymentEvent, Optional[str], Optional[str]]], int]:
        """Lista eventos de pagamento com dados da empresa e paginação."""
        query = (
            db.query(cls.model, Company.razao_social, Company.cnpj)
            .outerjoin(Company, cls.model.company_id == Company.id)
        )

        if company_id:
            query = query.filter(cls.model.company_id == company_id)
        if status:
            query = query.filter(cls.model.status == status)
        if event_type:
            query = query.filter(cls.model.event_type == event_type)
        if provider:
            query = query.filter(cls.model.provider == provider)

        total = query.count()
        rows = (
            query.order_by(cls.model.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return rows, total

    @classmethod
    def get_confirmed_revenue_month_cents(cls, db: Session) -> int:
        """Soma os valores (em centavos) de eventos pagos confirmados no mês UTC corrente."""
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        total = (
            db.query(func.coalesce(func.sum(cls.model.amount_cents), 0))
            .filter(
                cls.model.status.in_(["paid", "active", "approved", "confirmed", "succeeded"]),
                cls.model.amount_cents.isnot(None),
                cls.model.created_at >= month_start,
            )
            .scalar()
        )
        return int(total or 0)
