"""
Testes de regressão de segurança — Onda 2 (#118):
Multi-tenancy, suspensão de empresas, RBAC (VIEWER vs MASTER), contas inativas,
vínculos revogados no AI Concierge, IDOR em /emission-rules/resolve e forja de leitura em mensagens.
"""

from datetime import datetime, timezone
import io
import os
from fastapi import status

from app.core.security import create_access_token, get_password_hash
from app.models.company_model import Company
from app.models.document_category_model import DocumentCategory
from app.models.document_model import Document
from app.models.document_type_model import DocumentType
from app.models.emission_rule_model import EmissionRule
from app.models.message_model import Message
from app.models.user_model import User, UserCompanyLink, UserCompanyRole, UserRole
from app.tests.conftest import generate_valid_cnpj, generate_valid_cpf


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(data={"sub": user.email, "role": user.role, "user_id": user.id})
    return {"Authorization": f"Bearer {token}"}


def _create_user(db_session, role: str = UserRole.CLIENT.value, is_active: bool = True) -> User:
    user = User(
        email=f"w2_{role}_{os.urandom(4).hex()}@example.com",
        password_hash=get_password_hash("Password123!"),
        role=role,
        is_active=is_active,
        nome="Wave2 User",
        cpf=generate_valid_cpf(),
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _create_company(db_session, owner: User, is_active: bool = True) -> Company:
    company = Company(
        cnpj=generate_valid_cnpj(),
        razao_social=f"Empresa W2 {os.urandom(3).hex()} LTDA",
        owner_id=owner.id,
        is_active=is_active,
        estado="MG",
        cidade="Belo Horizonte",
    )
    db_session.add(company)
    db_session.commit()
    db_session.refresh(company)
    return company


def _link_user(
    db_session,
    user: User,
    company: Company,
    role: str = UserCompanyRole.MASTER.value,
    is_active: bool = True,
    deleted: bool = False,
) -> UserCompanyLink:
    link = UserCompanyLink(
        user_id=user.id,
        company_id=company.id,
        role=role,
        is_active=is_active,
        deleted_at=datetime.now(timezone.utc) if deleted else None,
    )
    db_session.add(link)
    db_session.commit()
    return link


def _create_doc_type(db_session, label: str) -> DocumentType:
    suffix = os.urandom(3).hex()
    cat = DocumentCategory(
        name=f"Cat {label} {suffix}",
        slug=f"cat-{label.lower()}-{suffix}",
    )
    db_session.add(cat)
    db_session.flush()
    doc_type = DocumentType(
        category_id=cat.id,
        name=f"{label} {suffix}",
        slug=f"{label.lower()}-{suffix}",
    )
    db_session.add(doc_type)
    db_session.commit()
    db_session.refresh(doc_type)
    return doc_type


def test_suspended_company_blocked_across_endpoints(client, db_session):
    """Empresa suspensa (is_active=False) bloqueia acesso de clientes/owners, mas preserva ADMIN."""
    owner = _create_user(db_session, role=UserRole.CLIENT.value)
    admin = _create_user(db_session, role=UserRole.ADMIN.value)
    company = _create_company(db_session, owner=owner, is_active=False)
    _link_user(db_session, owner, company, role=UserCompanyRole.MASTER.value)

    doc = Document(
        title="Doc Suspenso",
        filename="suspenso.pdf",
        file_path="cofre-digital/suspenso.pdf",
        company_id=company.id,
        is_client_upload=True,
    )
    db_session.add(doc)
    db_session.commit()

    owner_headers = _auth_header(owner)
    admin_headers = _auth_header(admin)

    # Perfil da empresa, update e gestão de equipe
    assert client.get(f"/companies/{company.id}", headers=owner_headers).status_code == status.HTTP_403_FORBIDDEN
    assert client.get(f"/companies/{company.id}", headers=admin_headers).status_code == status.HTTP_200_OK
    assert client.put(
        f"/companies/{company.id}",
        json={"nome_fantasia": "Bloqueada"},
        headers=owner_headers,
    ).status_code == status.HTTP_403_FORBIDDEN
    assert client.get(f"/companies/{company.id}/members", headers=owner_headers).status_code == status.HTTP_403_FORBIDDEN
    assert client.post(
        f"/companies/{company.id}/members",
        json={"email": "novo@example.com", "role": "VIEWER"},
        headers=owner_headers,
    ).status_code == status.HTTP_403_FORBIDDEN

    # Documentos (listagem, download, exclusão)
    assert client.get(f"/documents/?company_id={company.id}", headers=owner_headers).status_code == status.HTTP_403_FORBIDDEN
    assert client.get(f"/documents/{doc.id}/download", headers=owner_headers).status_code == status.HTTP_403_FORBIDDEN
    assert client.delete(f"/documents/{doc.id}", headers=owner_headers).status_code == status.HTTP_403_FORBIDDEN

    # Dashboard do cliente
    assert client.get(f"/dashboard/client/stats?company_id={company.id}", headers=owner_headers).status_code == status.HTTP_403_FORBIDDEN

    # Listagem /users/me/companies não deve expor empresas suspensas
    my_companies_resp = client.get("/users/me/companies", headers=owner_headers)
    assert my_companies_resp.status_code == status.HTTP_200_OK
    assert all(c["id"] != company.id for c in my_companies_resp.json())


def test_viewer_cannot_upload_delete_or_create_emission_request(client, db_session, monkeypatch):
    """Membro VIEWER não pode fazer upload, deletar documento ou criar pedido de emissão."""
    async def fake_save(f, d):
        return (f"documentos-usuarios/fake_{f.filename}", 1024)

    monkeypatch.setattr("app.routers.document_router.save_upload_file", fake_save)

    master = _create_user(db_session)
    viewer = _create_user(db_session)
    company = _create_company(db_session, owner=master, is_active=True)
    _link_user(db_session, master, company, role=UserCompanyRole.MASTER.value)
    _link_user(db_session, viewer, company, role=UserCompanyRole.VIEWER.value)

    doc = Document(
        title="Certidao Existente",
        filename="cert.pdf",
        file_path="cofre-digital/cert.pdf",
        company_id=company.id,
        is_client_upload=True,
    )
    db_session.add(doc)
    db_session.commit()
    doc_type = _create_doc_type(db_session, "CND-Federal")

    rule = EmissionRule(
        document_type_id=doc_type.id,
        emission_link="https://example.gov.br",
    )
    db_session.add(rule)
    db_session.commit()

    viewer_headers = _auth_header(viewer)
    master_headers = _auth_header(master)

    # 1. VIEWER não pode fazer upload
    resp_upload_viewer = client.post(
        "/documents/upload",
        data={"title": "Upload Indevido", "company_id": company.id},
        files={"file": ("doc.pdf", io.BytesIO(b"%PDF-1.4\ncontent"), "application/pdf")},
        headers=viewer_headers,
    )
    assert resp_upload_viewer.status_code == status.HTTP_403_FORBIDDEN

    # MASTER consegue fazer upload
    resp_upload_master = client.post(
        "/documents/upload",
        data={"title": "Upload Permitido", "company_id": company.id},
        files={"file": ("doc.pdf", io.BytesIO(b"%PDF-1.4\ncontent"), "application/pdf")},
        headers=master_headers,
    )
    assert resp_upload_master.status_code == status.HTTP_201_CREATED

    # 2. VIEWER não pode deletar documento
    assert client.delete(f"/documents/{doc.id}", headers=viewer_headers).status_code == status.HTTP_403_FORBIDDEN
    # MASTER consegue deletar
    assert client.delete(f"/documents/{doc.id}", headers=master_headers).status_code == status.HTTP_204_NO_CONTENT

    # 3. VIEWER não pode criar pedido de emissão
    resp_req_viewer = client.post(
        f"/emission-rules/{rule.id}/requests",
        json={"company_id": company.id, "notes": "Tentativa VIEWER"},
        headers=viewer_headers,
    )
    assert resp_req_viewer.status_code == status.HTTP_403_FORBIDDEN

    # MASTER consegue criar pedido de emissão
    resp_req_master = client.post(
        f"/emission-rules/{rule.id}/requests",
        json={"company_id": company.id, "notes": "Pedido MASTER"},
        headers=master_headers,
    )
    assert resp_req_master.status_code == status.HTTP_201_CREATED


def test_inactive_accounts_cannot_read_companies(client, db_session):
    """Contas inativas (admin ou owner) não podem listar nem ler detalhes de empresas."""
    inactive_admin = _create_user(db_session, role=UserRole.ADMIN.value, is_active=False)
    inactive_owner = _create_user(db_session, role=UserRole.CLIENT.value, is_active=False)
    company = _create_company(db_session, owner=inactive_owner, is_active=True)

    assert client.get("/companies/", headers=_auth_header(inactive_admin)).status_code == status.HTTP_400_BAD_REQUEST
    assert client.get(f"/companies/{company.id}", headers=_auth_header(inactive_owner)).status_code == status.HTTP_400_BAD_REQUEST
    assert client.get("/users/me/companies", headers=_auth_header(inactive_owner)).status_code == status.HTTP_400_BAD_REQUEST


def test_revoked_memberships_blocked_in_ai_chat(client, db_session, monkeypatch):
    """Vínculos inativos ou soft-deleted não podem acessar POST /ai/chat."""
    called = {"count": 0}

    def fake_ai(**kwargs):
        called["count"] += 1
        return "ok"

    monkeypatch.setattr("app.routers.ai_router.AIService.generate_concierge_response", fake_ai)

    owner = _create_user(db_session)
    inactive_member = _create_user(db_session)
    deleted_member = _create_user(db_session)
    company = _create_company(db_session, owner=owner, is_active=True)

    _link_user(db_session, inactive_member, company, is_active=False, deleted=False)
    _link_user(db_session, deleted_member, company, is_active=True, deleted=True)

    for revoked_user in (inactive_member, deleted_member):
        resp = client.post(
            "/ai/chat",
            json={"company_id": company.id, "message": "Quais certidões estão vencidas?"},
            headers=_auth_header(revoked_user),
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    assert called["count"] == 0


def test_emission_rule_resolve_blocks_cross_tenant_idor(client, db_session):
    """GET /emission-rules/resolve rejeita company_id de outro tenant."""
    owner_a = _create_user(db_session)
    owner_b = _create_user(db_session)
    company_b = _create_company(db_session, owner=owner_b, is_active=True)
    _link_user(db_session, owner_b, company_b, role=UserCompanyRole.MASTER.value)

    doc_type = _create_doc_type(db_session, "CND-Estadual")

    resp_idor = client.get(
        f"/emission-rules/resolve?document_type_id={doc_type.id}&company_id={company_b.id}",
        headers=_auth_header(owner_a),
    )
    assert resp_idor.status_code == status.HTTP_403_FORBIDDEN

    resp_ok = client.get(
        f"/emission-rules/resolve?document_type_id={doc_type.id}&company_id={company_b.id}",
        headers=_auth_header(owner_b),
    )
    assert resp_ok.status_code == status.HTTP_200_OK


def test_sender_cannot_forge_recipient_read_acknowledgment(client, db_session):
    """Remetente não pode marcar sua própria mensagem como lida pelo destinatário."""
    client_user = _create_user(db_session, role=UserRole.CLIENT.value)
    admin_user = _create_user(db_session, role=UserRole.ADMIN.value)
    company = _create_company(db_session, owner=client_user, is_active=True)
    _link_user(db_session, client_user, company, role=UserCompanyRole.MASTER.value)

    client_msg = Message(
        company_id=company.id,
        sender_id=client_user.id,
        content="Mensagem do cliente",
        message_type="chat",
        is_read=False,
    )
    admin_msg = Message(
        company_id=company.id,
        sender_id=admin_user.id,
        content="Resposta do admin",
        message_type="chat",
        is_read=False,
    )
    db_session.add_all([client_msg, admin_msg])
    db_session.commit()

    # Cliente tenta forjar leitura da própria mensagem -> 403
    resp_forge = client.patch(
        f"/messages/{client_msg.id}/read",
        headers=_auth_header(client_user),
    )
    assert resp_forge.status_code == status.HTTP_403_FORBIDDEN
    db_session.refresh(client_msg)
    assert client_msg.is_read is False

    # Admin consegue marcar mensagem do cliente como lida -> 200
    resp_admin_ok = client.patch(
        f"/messages/{client_msg.id}/read",
        headers=_auth_header(admin_user),
    )
    assert resp_admin_ok.status_code == status.HTTP_200_OK
    db_session.refresh(client_msg)
    assert client_msg.is_read is True

    # Cliente consegue marcar resposta do admin como lida -> 200
    resp_client_ok = client.patch(
        f"/messages/{admin_msg.id}/read",
        headers=_auth_header(client_user),
    )
    assert resp_client_ok.status_code == status.HTTP_200_OK
    db_session.refresh(admin_msg)
    assert admin_msg.is_read is True
