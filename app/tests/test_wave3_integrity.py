"""
Testes de regressão de segurança — Onda 3 (#119):
Integridade de onboarding (payment/contract) e bloqueio de auto-aprovação em uploads de clientes.
"""

import io
import os
from fastapi import status

from app.models.document_model import Document


def test_client_cannot_forge_payment_or_contract_onboarding_steps(client, auth_headers, admin_headers, test_company, db_session):
    """
    Garante que um cliente MASTER não pode forjar is_payment_active nem is_contract_signed
    sem enviar os documentos assinados obrigatórios.
    """
    # 1. Cliente tentando marcar payment -> 403
    resp_payment = client.patch(
        f"/companies/{test_company.id}/onboarding-step?step=payment",
        headers=auth_headers,
    )
    assert resp_payment.status_code == status.HTTP_403_FORBIDDEN
    db_session.refresh(test_company)
    assert test_company.is_payment_active is False

    # 2. Cliente tentando marcar contract sem nenhum documento -> 400
    resp_contract_empty = client.patch(
        f"/companies/{test_company.id}/onboarding-step?step=contract",
        headers=auth_headers,
    )
    assert resp_contract_empty.status_code == status.HTTP_400_BAD_REQUEST
    db_session.refresh(test_company)
    assert test_company.is_contract_signed is False

    # 3. Apenas 1 dos 2 documentos (Contrato sem Procuração) -> ainda 400
    contract_doc = Document(
        title="Contrato SaaS Assinado",
        filename="contrato.pdf",
        file_path="documentos-usuarios/contrato.pdf",
        company_id=test_company.id,
        is_client_upload=True,
    )
    db_session.add(contract_doc)
    db_session.commit()

    resp_contract_partial = client.patch(
        f"/companies/{test_company.id}/onboarding-step?step=contract",
        headers=auth_headers,
    )
    assert resp_contract_partial.status_code == status.HTTP_400_BAD_REQUEST

    # 4. Com ambos os documentos anexados -> 200 e is_contract_signed=True
    proxy_doc = Document(
        title="Procuração Assinada",
        filename="procuracao.pdf",
        file_path="documentos-usuarios/procuracao.pdf",
        company_id=test_company.id,
        is_client_upload=True,
    )
    db_session.add(proxy_doc)
    db_session.commit()

    resp_contract_ok = client.patch(
        f"/companies/{test_company.id}/onboarding-step?step=contract",
        headers=auth_headers,
    )
    assert resp_contract_ok.status_code == status.HTTP_200_OK
    db_session.refresh(test_company)
    assert test_company.is_contract_signed is True

    # 5. Admin mantém override administrativo em payment
    resp_admin_payment = client.patch(
        f"/companies/{test_company.id}/onboarding-step?step=payment",
        headers=admin_headers,
    )
    assert resp_admin_payment.status_code == status.HTTP_200_OK


def test_client_cannot_self_approve_or_spoof_official_upload(
    client, auth_headers, admin_headers, test_company, test_doc_type, monkeypatch
):
    """
    Garante que clientes não podem sobrescrever is_client_upload=False nem status='valid'
    no upload de documentos manuais ou certidões estruturadas.
    """
    captured_buckets: list[str] = []

    async def fake_save(upload_file, bucket_name):
        captured_buckets.append(bucket_name)
        return (f"{bucket_name}/fake_{os.urandom(3).hex()}.pdf", 512)

    monkeypatch.setattr("app.routers.document_router.save_upload_file", fake_save)

    def make_pdf():
        return {"file": ("doc.pdf", io.BytesIO(b"%PDF-1.4\ncontent"), "application/pdf")}

    # 1. Cliente tenta enviar is_client_upload=false (manual) -> 403
    resp_spoof_manual = client.post(
        "/documents/upload",
        data={"title": "Falso Oficial", "company_id": test_company.id, "is_client_upload": "false"},
        files=make_pdf(),
        headers=auth_headers,
    )
    assert resp_spoof_manual.status_code == status.HTTP_403_FORBIDDEN

    # 2. Cliente tenta enviar status=valid (manual) -> 403
    resp_status_manual = client.post(
        "/documents/upload",
        data={"title": "Auto Aprovado", "company_id": test_company.id, "status": "valid"},
        files=make_pdf(),
        headers=auth_headers,
    )
    assert resp_status_manual.status_code == status.HTTP_403_FORBIDDEN

    # 3. Cliente tenta enviar status=valid (certidão estruturada) -> 403
    resp_status_cert = client.post(
        "/documents/upload",
        data={"type_id": test_doc_type.id, "company_id": test_company.id, "status": "valid"},
        files=make_pdf(),
        headers=auth_headers,
    )
    assert resp_status_cert.status_code == status.HTTP_403_FORBIDDEN
    assert captured_buckets == []

    # 4. Upload legítimo do cliente (manual) -> 201, bucket documentos-usuarios, status pending
    resp_client_manual = client.post(
        "/documents/upload",
        data={"title": "Envio Cliente", "company_id": test_company.id},
        files=make_pdf(),
        headers=auth_headers,
    )
    assert resp_client_manual.status_code == status.HTTP_201_CREATED
    body_manual = resp_client_manual.json()
    assert body_manual["status"] == "pending"
    assert body_manual["is_client_upload"] is True
    assert captured_buckets[-1] == "documentos-usuarios"

    # 5. Upload legítimo do cliente (estruturado) -> 201, bucket documentos-usuarios, status pending
    resp_client_cert = client.post(
        "/documents/upload",
        data={"type_id": test_doc_type.id, "company_id": test_company.id},
        files=make_pdf(),
        headers=auth_headers,
    )
    assert resp_client_cert.status_code == status.HTTP_201_CREATED
    body_cert = resp_client_cert.json()
    assert body_cert["status"] == "pending"
    assert body_cert["is_client_upload"] is True
    assert captured_buckets[-1] == "documentos-usuarios"

    # 6. Admin consegue enviar documento oficial no cofre-digital com status valid -> 201
    resp_admin = client.post(
        "/documents/upload",
        data={
            "type_id": test_doc_type.id,
            "target_company_id": test_company.id,
            "is_client_upload": "false",
            "status": "valid",
        },
        files=make_pdf(),
        headers=admin_headers,
    )
    assert resp_admin.status_code == status.HTTP_201_CREATED
    body_admin = resp_admin.json()
    assert body_admin["status"] == "valid"
    assert body_admin["is_client_upload"] is False
    assert captured_buckets[-1] == "cofre-digital"
