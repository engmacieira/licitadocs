import json
import time
from unittest.mock import patch

import stripe

from app.core.config import settings
from app.core.pricing import PLAN_PRICING
from app.models.user_model import UserCompanyLink, UserCompanyRole


def test_get_payment_plans_public(client):
    res = client.get("/payments/plans")
    assert res.status_code == 200
    body = res.json()
    assert body["default_plan"] == "PRO"
    assert "card" in body["payment_methods"]
    assert "pix" in body["payment_methods"]
    assert len(body["plans"]) >= 1
    pro = next(p for p in body["plans"] if p["code"] == "PRO")
    assert pro["annual_price_brl"] == PLAN_PRICING["PRO"].annual_price_brl
    assert pro["monthly_price_brl"] == PLAN_PRICING["PRO"].monthly_price_brl


def test_checkout_and_status_requires_auth_and_master_role(
    client, db_session, test_user, test_company, auth_headers
):
    unauth = client.post(
        "/payments/checkout",
        json={"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
    )
    assert unauth.status_code == 401

    with patch.object(settings, "STRIPE_ENABLED", False), \
         patch.object(settings, "ENV", "development"):
        res = client.post(
            "/payments/checkout",
            json={"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
            headers=auth_headers,
        )
    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "sandbox"
    assert body["status"] == "pending"
    assert body["session_id"].startswith("cs_sandbox_")
    assert body["amount_cents"] == PLAN_PRICING["PRO"].annual_price_cents

    status_res = client.get(f"/payments/status/{test_company.id}", headers=auth_headers)
    assert status_res.status_code == 200
    assert status_res.json()["is_payment_active"] is False

    # MASTER não pode mais burlar pagamento via onboarding-step
    bypass_res = client.patch(
        f"/companies/{test_company.id}/onboarding-step?step=payment",
        headers=auth_headers,
    )
    assert bypass_res.status_code == 403

    # Downgrade para VIEWER -> checkout retorna 403, status continua 200
    link = (
        db_session.query(UserCompanyLink)
        .filter(
            UserCompanyLink.user_id == test_user.id,
            UserCompanyLink.company_id == test_company.id,
        )
        .first()
    )
    link.role = UserCompanyRole.VIEWER.value
    db_session.commit()

    forbidden = client.post(
        "/payments/checkout",
        json={"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
        headers=auth_headers,
    )
    assert forbidden.status_code == 403

    viewer_status = client.get(f"/payments/status/{test_company.id}", headers=auth_headers)
    assert viewer_status.status_code == 200


def test_stripe_webhook_endpoint_signature_and_idempotency(
    client, test_company, auth_headers
):
    with patch.object(settings, "STRIPE_ENABLED", False), \
         patch.object(settings, "ENV", "development"):
        checkout_res = client.post(
            "/payments/checkout",
            json={"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
            headers=auth_headers,
        )
    assert checkout_res.status_code == 200
    session_id = checkout_res.json()["session_id"]

    secret = "whsec_router_secret_123"
    payload = {
        "id": "evt_router_100",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": session_id,
                "object": "checkout.session",
                "payment_status": "paid",
                "customer": "cus_router_100",
                "client_reference_id": test_company.id,
                "amount_total": PLAN_PRICING["PRO"].annual_price_cents,
                "currency": "brl",
                "metadata": {"company_id": test_company.id, "plan": "PRO", "billing_cycle": "annual"},
            }
        },
    }
    raw_bytes = json.dumps(payload).encode("utf-8")
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{raw_bytes.decode('utf-8')}"
    valid_sig = stripe.WebhookSignature._compute_signature(signed_payload, secret)
    valid_header = f"t={timestamp},v1={valid_sig}"

    with patch.object(settings, "STRIPE_WEBHOOK_SECRET", secret):
        missing_res = client.post(
            "/payments/webhook/stripe",
            content=raw_bytes,
            headers={"Content-Type": "application/json"},
        )
        assert missing_res.status_code == 401

        invalid_res = client.post(
            "/payments/webhook/stripe",
            content=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=123,v1=wrong",
            },
        )
        assert invalid_res.status_code == 401

        ok_res = client.post(
            "/payments/webhook/stripe",
            content=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": valid_header,
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["status"] == "processed"
        assert ok_res.json()["is_payment_active"] is True

        dup_res = client.post(
            "/payments/webhook/stripe",
            content=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": valid_header,
            },
        )
        assert dup_res.status_code == 200
        assert dup_res.json() == {"status": "already_processed", "idempotent": True}

    status_res = client.get(f"/payments/status/{test_company.id}", headers=auth_headers)
    assert status_res.status_code == 200
    assert status_res.json()["is_payment_active"] is True
    assert status_res.json()["subscription_status"] == "active"


def test_admin_payments_endpoints_and_manual_override(
    client, test_company, auth_headers, admin_headers
):
    # Cliente comum não pode acessar endpoints administrativos
    assert client.get("/admin/payments/overview", headers=auth_headers).status_code == 403
    assert client.get("/admin/payments/events", headers=auth_headers).status_code == 403

    # Admin obtém overview inicial
    ov_res = client.get("/admin/payments/overview", headers=admin_headers)
    assert ov_res.status_code == 200
    assert ov_res.json()["total_companies"] >= 1

    # Admin ativa assinatura manualmente com motivo auditado
    patch_res = client.patch(
        f"/admin/companies/{test_company.id}/subscription",
        json={
            "is_payment_active": True,
            "subscription_status": "active",
            "subscription_plan": "PRO",
            "period_days": 365,
            "reason": "Cortesia comercial aprovada",
        },
        headers=admin_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_payment_active"] is True
    assert patch_res.json()["subscription_status"] == "active"

    # Admin lista eventos e encontra o registro manual_admin
    ev_res = client.get(
        f"/admin/payments/events?company_id={test_company.id}",
        headers=admin_headers,
    )
    assert ev_res.status_code == 200
    items = ev_res.json()["items"]
    assert len(items) >= 1
    assert items[0]["provider"] == "manual_admin"
    assert items[0]["event_type"] == "admin_subscription_override"
