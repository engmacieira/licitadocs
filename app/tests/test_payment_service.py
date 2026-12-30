import json
import time
from datetime import timedelta
from unittest.mock import patch

import pytest
import stripe
from fastapi import HTTPException

from app.core.config import settings
from app.core.pricing import PLAN_PRICING
from app.models.payment_model import PaymentEvent
from app.services.payment_service import PaymentService


@pytest.mark.asyncio
async def test_create_checkout_sandbox_mode(db_session, test_company):
    with patch.object(settings, "STRIPE_ENABLED", False), \
         patch.object(settings, "STRIPE_SECRET_KEY", None), \
         patch.object(settings, "ENV", "development"), \
         patch.object(settings, "FRONTEND_URL", "http://localhost:5173"):
        result = await PaymentService.create_checkout(
            db=db_session,
            company_id=test_company.id,
            plan="PRO",
            billing_cycle="annual",
        )

    assert result.mode == "sandbox"
    assert result.status == "pending"
    assert result.session_id.startswith("cs_sandbox_")
    assert result.amount_cents == PLAN_PRICING["PRO"].annual_price_cents
    assert f"order_nsu={result.order_nsu}" in result.checkout_url
    assert "mode=sandbox" in result.checkout_url

    db_session.refresh(test_company)
    assert test_company.subscription_plan == "PRO"
    assert test_company.subscription_billing_cycle == "annual"
    assert test_company.subscription_external_id == result.session_id

    event = (
        db_session.query(PaymentEvent)
        .filter(PaymentEvent.order_nsu == result.order_nsu)
        .first()
    )
    assert event is not None
    assert event.provider == "sandbox"
    assert event.event_type == "checkout_created"
    assert event.status == "pending"
    assert event.amount_cents == PLAN_PRICING["PRO"].annual_price_cents


@pytest.mark.asyncio
async def test_create_checkout_production_without_stripe_returns_503(db_session, test_company):
    with patch.object(settings, "STRIPE_ENABLED", False), \
         patch.object(settings, "STRIPE_SECRET_KEY", None), \
         patch.object(settings, "ENV", "production"):
        with pytest.raises(HTTPException) as exc:
            await PaymentService.create_checkout(
                db=db_session,
                company_id=test_company.id,
            )
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_create_checkout_stripe_mock(db_session, test_company):
    with patch.object(settings, "STRIPE_ENABLED", True), \
         patch.object(settings, "STRIPE_SECRET_KEY", "sk_test_123456"), \
         patch.object(settings, "STRIPE_PRICE_PRO_ANNUAL", None), \
         patch.object(settings, "FRONTEND_URL", "https://app.licitadocs.com.br"), \
         patch("stripe.Customer.create", return_value={"id": "cus_test_001"}) as mock_cust, \
         patch(
             "stripe.checkout.Session.create",
             return_value={
                 "id": "cs_test_abc123",
                 "url": "https://checkout.stripe.com/c/pay/cs_test_abc123",
             },
         ) as mock_session:
        result = await PaymentService.create_checkout(
            db=db_session,
            company_id=test_company.id,
            plan="PRO",
            billing_cycle="annual",
        )

    assert result.mode == "stripe"
    assert result.session_id == "cs_test_abc123"
    assert result.checkout_url == "https://checkout.stripe.com/c/pay/cs_test_abc123"
    mock_cust.assert_called_once()
    mock_session.assert_called_once()
    call_kwargs = mock_session.call_args.kwargs
    assert call_kwargs["mode"] == "payment"
    assert "payment_method_types" not in call_kwargs
    assert call_kwargs["customer"] == "cus_test_001"

    db_session.refresh(test_company)
    assert test_company.stripe_customer_id == "cus_test_001"


def test_verify_and_parse_stripe_webhook_signature():
    secret = "whsec_test_secret_123"
    payload = json.dumps({"id": "evt_1", "type": "checkout.session.completed"}).encode("utf-8")
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{payload.decode('utf-8')}"
    signature = stripe.WebhookSignature._compute_signature(signed_payload, secret)
    header = f"t={timestamp},v1={signature}"

    with patch.object(settings, "STRIPE_WEBHOOK_SECRET", secret):
        parsed = PaymentService.verify_and_parse_webhook(payload, header)
        assert parsed["id"] == "evt_1"

        with pytest.raises(HTTPException) as exc:
            PaymentService.verify_and_parse_webhook(payload, "t=123,v1=invalid")
        assert exc.value.status_code == 401

        with pytest.raises(HTTPException) as exc_missing:
            PaymentService.verify_and_parse_webhook(payload, None)
        assert exc_missing.value.status_code == 401

    with patch.object(settings, "STRIPE_WEBHOOK_SECRET", None), \
         patch.object(settings, "ENV", "production"):
        with pytest.raises(HTTPException) as exc_prod:
            PaymentService.verify_and_parse_webhook(payload, None)
        assert exc_prod.value.status_code == 401


def test_process_stripe_webhook_activation_idempotency_and_refund(db_session, test_company):
    paid_event = {
        "id": "evt_paid_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test_001",
                "object": "checkout.session",
                "payment_status": "paid",
                "customer": "cus_001",
                "payment_intent": "pi_test_001",
                "client_reference_id": test_company.id,
                "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
                "metadata": {
                    "company_id": test_company.id,
                    "plan": "PRO",
                    "billing_cycle": "annual",
                },
            }
        },
    }
    raw_paid = json.dumps(paid_event).encode("utf-8")

    res1 = PaymentService.process_stripe_webhook(db_session, paid_event, raw_paid)
    assert res1["status"] == "processed"
    assert res1["idempotent"] is False
    assert res1["is_payment_active"] is True

    db_session.refresh(test_company)
    assert test_company.is_payment_active is True
    assert test_company.subscription_status == "active"
    assert test_company.stripe_customer_id == "cus_001"
    assert test_company.last_payment_at is not None
    first_period_end = test_company.subscription_current_period_end
    assert first_period_end is not None

    # Idempotência: mesmo evt_id não deve duplicar nem estender período
    res2 = PaymentService.process_stripe_webhook(db_session, paid_event, raw_paid)
    assert res2 == {"status": "already_processed", "idempotent": True}
    db_session.refresh(test_company)
    assert test_company.subscription_current_period_end == first_period_end
    assert (
        db_session.query(PaymentEvent)
        .filter(PaymentEvent.idempotency_key == "stripe:evt_paid_001")
        .count()
        == 1
    )

    # PIX assíncrono (extensão de +365 dias)
    pix_event = {
        "id": "evt_pix_002",
        "type": "checkout.session.async_payment_succeeded",
        "data": {
            "object": {
                "id": "cs_test_002",
                "object": "checkout.session",
                "customer": "cus_001",
                "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
                "metadata": {"plan": "PRO", "billing_cycle": "annual"},
            }
        },
    }
    res_pix = PaymentService.process_stripe_webhook(db_session, pix_event, b"{}")
    assert res_pix["status"] == "processed"
    db_session.refresh(test_company)
    assert test_company.subscription_current_period_end > first_period_end + timedelta(days=300)

    # Reembolso/disputa resolvido apenas pelo payment_intent (sem customer/metadata) desativa assinatura
    dispute_event = {
        "id": "evt_dispute_003",
        "type": "charge.dispute.created",
        "data": {
            "object": {
                "id": "dp_001",
                "object": "dispute",
                "payment_intent": "pi_test_001",
                "amount": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
            }
        },
    }
    res_dispute = PaymentService.process_stripe_webhook(db_session, dispute_event, b"{}")
    assert res_dispute["is_payment_active"] is False
    db_session.refresh(test_company)
    assert test_company.is_payment_active is False
    assert test_company.subscription_status == "refunded"

    # Reativa via invoice.paid e valida cenário separado de charge.refunded
    invoice_paid = {
        "id": "evt_inv_004",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_001",
                "object": "invoice",
                "customer": "cus_001",
                "amount_paid": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
            }
        },
    }
    res_inv = PaymentService.process_stripe_webhook(db_session, invoice_paid, b"{}")
    assert res_inv["is_payment_active"] is True

    refund_event = {
        "id": "evt_refund_005",
        "type": "charge.refunded",
        "data": {
            "object": {
                "id": "ch_001",
                "object": "charge",
                "customer": "cus_001",
                "amount": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
            }
        },
    }
    res_refund = PaymentService.process_stripe_webhook(db_session, refund_event, b"{}")
    assert res_refund["is_payment_active"] is False
    db_session.refresh(test_company)
    assert test_company.is_payment_active is False
    assert test_company.subscription_status == "refunded"


def test_async_payment_failed_preserves_active_paid_session(db_session, test_company):
    # Sessão B é paga e ativa a assinatura com vigência futura
    paid_b = {
        "id": "evt_session_b_paid",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_session_B",
                "object": "checkout.session",
                "payment_status": "paid",
                "customer": "cus_dual_001",
                "client_reference_id": test_company.id,
                "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
                "metadata": {"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
            }
        },
    }
    PaymentService.process_stripe_webhook(db_session, paid_b, b"{}")
    db_session.refresh(test_company)
    assert test_company.is_payment_active is True
    assert test_company.subscription_status == "active"
    assert test_company.subscription_external_id == "cs_session_B"
    paid_period_end = test_company.subscription_current_period_end

    # Sessão A (anterior) falha depois — deve registrar evento sem desativar nem sobrescrever B
    failed_a = {
        "id": "evt_session_a_failed",
        "type": "checkout.session.async_payment_failed",
        "data": {
            "object": {
                "id": "cs_session_A",
                "object": "checkout.session",
                "customer": "cus_dual_001",
                "client_reference_id": test_company.id,
                "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
                "metadata": {"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
            }
        },
    }
    res_fail = PaymentService.process_stripe_webhook(db_session, failed_a, b"{}")
    assert res_fail["status"] == "processed"
    assert res_fail["is_payment_active"] is True

    db_session.refresh(test_company)
    assert test_company.is_payment_active is True
    assert test_company.subscription_status == "active"
    assert test_company.subscription_external_id == "cs_session_B"
    assert test_company.subscription_current_period_end == paid_period_end

    failed_ev = (
        db_session.query(PaymentEvent)
        .filter(PaymentEvent.idempotency_key == "stripe:evt_session_a_failed")
        .first()
    )
    assert failed_ev is not None
    assert failed_ev.status == "failed"


def test_webhook_rollback_on_company_update_failure_allows_retry(db_session, test_company):
    paid_event = {
        "id": "evt_atomic_001",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_atomic_001",
                "object": "checkout.session",
                "payment_status": "paid",
                "customer": "cus_atomic_001",
                "payment_intent": "pi_atomic_001",
                "client_reference_id": test_company.id,
                "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
                "metadata": {"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
            }
        },
    }

    # Primeira entrega falha ao atualizar a empresa -> deve reverter também o PaymentEvent
    with patch(
        "app.repositories.payment_repository.PaymentRepository.update_company_subscription",
        side_effect=ValueError("Simulated DB failure"),
    ):
        with pytest.raises(HTTPException) as exc:
            PaymentService.process_stripe_webhook(db_session, paid_event, b"{}")
        assert exc.value.status_code == 500

    assert (
        db_session.query(PaymentEvent)
        .filter(PaymentEvent.idempotency_key == "stripe:evt_atomic_001")
        .count()
        == 0
    )
    db_session.refresh(test_company)
    assert test_company.is_payment_active is False

    # Reentrega do mesmo evento pela Stripe agora processa e ativa a empresa normalmente
    retry_res = PaymentService.process_stripe_webhook(db_session, paid_event, b"{}")
    assert retry_res["status"] == "processed"
    assert retry_res["idempotent"] is False
    assert retry_res["is_payment_active"] is True
    db_session.refresh(test_company)
    assert test_company.is_payment_active is True


def test_refund_of_duplicate_charge_keeps_company_active_until_all_refunded(db_session, test_company):
    # Dois pagamentos confirmados para a mesma empresa (cobrança duplicada acidental)
    for idx in (1, 2):
        ev = {
            "id": f"evt_dup_paid_{idx}",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": f"cs_dup_{idx}",
                    "object": "checkout.session",
                    "payment_status": "paid",
                    "customer": "cus_dup_001",
                    "payment_intent": f"pi_dup_{idx}",
                    "client_reference_id": test_company.id,
                    "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                    "currency": "brl",
                    "metadata": {"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
                }
            },
        }
        PaymentService.process_stripe_webhook(db_session, ev, b"{}")

    db_session.refresh(test_company)
    assert test_company.is_payment_active is True

    # Reembolso apenas da cobrança duplicada (pi_dup_2) -> pi_dup_1 ainda cobre a vigência!
    refund_dup = {
        "id": "evt_dup_refund_2",
        "type": "charge.refunded",
        "data": {
            "object": {
                "id": "ch_dup_2",
                "object": "charge",
                "customer": "cus_dup_001",
                "payment_intent": "pi_dup_2",
                "amount": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
            }
        },
    }
    res_keep = PaymentService.process_stripe_webhook(db_session, refund_dup, b"{}")
    assert res_keep["is_payment_active"] is True
    db_session.refresh(test_company)
    assert test_company.is_payment_active is True
    assert test_company.subscription_status == "active"

    # Se a primeira cobrança (pi_dup_1) também for reembolsada -> desativa a empresa
    refund_first = {
        "id": "evt_dup_refund_1",
        "type": "charge.refunded",
        "data": {
            "object": {
                "id": "ch_dup_1",
                "object": "charge",
                "customer": "cus_dup_001",
                "payment_intent": "pi_dup_1",
                "amount": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
            }
        },
    }
    res_deact = PaymentService.process_stripe_webhook(db_session, refund_first, b"{}")
    assert res_deact["is_payment_active"] is False
    db_session.refresh(test_company)
    assert test_company.is_payment_active is False
    assert test_company.subscription_status == "refunded"
