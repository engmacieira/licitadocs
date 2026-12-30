"""
Testes de regressão de segurança — Onda 4 (#120):
Persistência de soft-delete (commit) em empresas e regras de emissão,
auditoria apenas pós-commit e atribuição correta de `user_id` do administrador.
"""

import os
from unittest.mock import patch
from fastapi import status
from sqlalchemy.exc import SQLAlchemyError

from app.core.security import create_access_token, get_password_hash
from app.models.company_model import Company
from app.models.document_category_model import DocumentCategory
from app.models.document_type_model import DocumentType
from app.models.emission_rule_model import EmissionRule
from app.models.user_model import User, UserRole
from app.tests.conftest import generate_valid_cnpj, generate_valid_cpf


def _create_admin(db_session) -> tuple[User, dict[str, str]]:
    admin = User(
        email=f"w4_admin_{os.urandom(4).hex()}@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role=UserRole.ADMIN.value,
        is_active=True,
        nome="Wave4 Admin",
        cpf=generate_valid_cpf(),
    )
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)
    token = create_access_token(data={"sub": admin.email, "role": admin.role, "user_id": admin.id})
    return admin, {"Authorization": f"Bearer {token}"}


def test_delete_company_commits_and_attributes_admin_in_audit(client, db_session, monkeypatch):
    """
    Garante que DELETE /admin/companies/{id} chama db.commit(), revoga leitura subsequente
    e dispara auditoria com o ID do administrador autenticado.
    """
    admin, admin_headers = _create_admin(db_session)
    company = Company(
        cnpj=generate_valid_cnpj(),
        razao_social=f"Empresa Delete W4 {os.urandom(3).hex()} LTDA",
        owner_id=admin.id,
        is_active=True,
    )
    db_session.add(company)
    db_session.commit()

    audit_calls: list[dict] = []
    commit_count = {"n": 0}
    orig_commit = db_session.commit

    def spy_commit():
        commit_count["n"] += 1
        return orig_commit()

    def spy_audit(cls, action, entity_id, old_data, new_data, actor_id=None):
        audit_calls.append(
            {
                "entity": cls.model.__name__,
                "action": action,
                "entity_id": entity_id,
                "actor_id": actor_id,
                "committed_before_audit": commit_count["n"] > 0,
            }
        )

    monkeypatch.setattr(db_session, "commit", spy_commit)

    with patch("app.repositories.base_repository.BaseRepository._trigger_audit", new=classmethod(spy_audit)):
        resp = client.delete(f"/admin/companies/{company.id}", headers=admin_headers)

    assert resp.status_code == status.HTTP_204_NO_CONTENT
    assert commit_count["n"] >= 1
    assert len(audit_calls) == 1
    assert audit_calls[0]["entity"] == "Company"
    assert audit_calls[0]["action"] == "DELETE"
    assert audit_calls[0]["entity_id"] == str(company.id)
    assert audit_calls[0]["actor_id"] == str(admin.id)
    assert audit_calls[0]["committed_before_audit"] is True

    # Consulta subsequente não deve encontrar a empresa deletada
    db_session.expire_all()
    assert client.get(f"/companies/{company.id}", headers=admin_headers).status_code == status.HTTP_404_NOT_FOUND


def test_delete_company_commit_failure_skips_audit(client, db_session, monkeypatch):
    """Se db.commit() falhar durante a deleção, a auditoria não deve ser disparada."""
    admin, admin_headers = _create_admin(db_session)
    company = Company(
        cnpj=generate_valid_cnpj(),
        razao_social=f"Empresa Rollback W4 {os.urandom(3).hex()} LTDA",
        owner_id=admin.id,
        is_active=True,
    )
    db_session.add(company)
    db_session.commit()

    audit_calls: list[dict] = []

    def fail_commit():
        raise SQLAlchemyError("Simulated commit failure")

    def spy_audit(cls, action, entity_id, old_data, new_data, actor_id=None):
        audit_calls.append({"entity_id": entity_id})

    monkeypatch.setattr(db_session, "commit", fail_commit)

    with patch("app.repositories.base_repository.BaseRepository._trigger_audit", new=classmethod(spy_audit)):
        resp = client.delete(f"/admin/companies/{company.id}", headers=admin_headers)

    assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert resp.json()["detail"] == "Erro interno ao remover empresa."
    assert "Simulated commit failure" not in resp.json()["detail"]
    assert audit_calls == []


def test_re_registering_soft_deleted_cnpj_returns_controlled_409(client, db_session, monkeypatch):
    """
    Garante que tentar recadastrar um CNPJ de empresa em soft-delete retorna 409 Conflict
    (e não 500 por violação de índice UNIQUE) tanto em /admin/companies quanto em /auth/register.
    """
    import io

    async def fake_save(f, d):
        return (f"documentos-usuarios/fake_{f.filename}", 1024)

    monkeypatch.setattr("app.routers.auth_router.save_upload_file", fake_save)

    admin, admin_headers = _create_admin(db_session)
    cnpj = generate_valid_cnpj()
    company = Company(
        cnpj=cnpj,
        razao_social="Empresa Para Excluir LTDA",
        owner_id=admin.id,
        is_active=True,
    )
    db_session.add(company)
    db_session.commit()

    # 1. Exclui via soft-delete persistido
    del_resp = client.delete(f"/admin/companies/{company.id}", headers=admin_headers)
    assert del_resp.status_code == status.HTTP_204_NO_CONTENT

    # 2. Recadastro via /admin/companies -> 409 Conflict
    admin_recreate = client.post(
        "/admin/companies",
        json={"cnpj": cnpj, "razao_social": "Recadastro Admin LTDA"},
        headers=admin_headers,
    )
    assert admin_recreate.status_code == status.HTTP_409_CONFLICT

    # 3. Recadastro via /auth/register -> 409 Conflict
    files = {
        "social_contract": ("contract.pdf", io.BytesIO(b"%PDF-1.4\ncontent"), "application/pdf"),
        "cnpj_card": ("cnpj.pdf", io.BytesIO(b"%PDF-1.4\ncontent"), "application/pdf"),
        "responsible_doc": ("id.pdf", io.BytesIO(b"%PDF-1.4\ncontent"), "application/pdf"),
    }
    register_recreate = client.post(
        "/auth/register",
        data={
            "email": f"re_reg_{os.urandom(4).hex()}@example.com",
            "password": "Password123!",
            "legal_name": "Recadastro Auth LTDA",
            "cnpj": cnpj,
            "responsible_name": "Dono Novo",
            "cpf": generate_valid_cpf(),
        },
        files=files,
    )
    assert register_recreate.status_code == status.HTTP_409_CONFLICT


def test_delete_emission_rule_commits_and_attributes_admin_in_audit(client, db_session, monkeypatch):
    """
    Garante que DELETE /emission-rules/{id} chama db.commit(), revoga leitura subsequente
    e dispara auditoria atribuída ao administrador autenticado.
    """
    admin, admin_headers = _create_admin(db_session)
    suffix = os.urandom(3).hex()
    cat = DocumentCategory(name=f"Cat W4 {suffix}", slug=f"cat-w4-{suffix}")
    db_session.add(cat)
    db_session.flush()
    doc_type = DocumentType(category_id=cat.id, name=f"Doc W4 {suffix}", slug=f"doc-w4-{suffix}")
    db_session.add(doc_type)
    db_session.flush()
    rule = EmissionRule(document_type_id=doc_type.id, emission_link="https://example.gov.br")
    db_session.add(rule)
    db_session.commit()

    audit_calls: list[dict] = []
    commit_count = {"n": 0}
    orig_commit = db_session.commit

    def spy_commit():
        commit_count["n"] += 1
        return orig_commit()

    def spy_audit(cls, action, entity_id, old_data, new_data, actor_id=None):
        audit_calls.append(
            {
                "entity": cls.model.__name__,
                "action": action,
                "entity_id": entity_id,
                "actor_id": actor_id,
                "committed_before_audit": commit_count["n"] > 0,
            }
        )

    monkeypatch.setattr(db_session, "commit", spy_commit)

    with patch("app.repositories.base_repository.BaseRepository._trigger_audit", new=classmethod(spy_audit)):
        resp = client.delete(f"/emission-rules/{rule.id}", headers=admin_headers)

    assert resp.status_code == status.HTTP_204_NO_CONTENT
    assert commit_count["n"] >= 1
    assert len(audit_calls) == 1
    assert audit_calls[0]["entity"] == "EmissionRule"
    assert audit_calls[0]["action"] == "DELETE"
    assert audit_calls[0]["entity_id"] == str(rule.id)
    assert audit_calls[0]["actor_id"] == str(admin.id)
    assert audit_calls[0]["committed_before_audit"] is True

    db_session.expire_all()
    assert client.get(f"/emission-rules/{rule.id}", headers=admin_headers).status_code == status.HTTP_404_NOT_FOUND
