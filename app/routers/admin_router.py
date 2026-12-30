"""
Router Administrativo (Backoffice).
Gerenciamento global de empresas, status de acesso e documentos via painel do Admin.
"""
from fastapi import APIRouter, Depends, HTTPException, status, File, UploadFile, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.schemas.audit_schemas import PaginatedAuditLogs
from app.repositories.audit_repository import AuditRepository
from datetime import datetime


from app.core.database import get_db
from app.dependencies import require_role
from app.models.user_model import User, UserRole
from app.schemas.company_schemas import CompanyCreate, CompanyUpdate, CompanyResponse
from app.schemas.payment_schemas import (
    AdminPaymentEventsResponse,
    AdminPaymentOverviewResponse,
    AdminSubscriptionUpdateRequest,
    PaymentStatusResponse,
)
from app.repositories.company_repository import CompanyRepository
from app.repositories.document_repository import DocumentRepository
from app.services.document_notification_service import DocumentNotificationService
from app.services.payment_service import PaymentService
from app.utils.file_helper import save_upload_file

# Constantes de Segurança
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

# Prefixo /admin + Tag "Administração" organiza tudo no Swagger
router = APIRouter(prefix="/admin", tags=["Administração (Backoffice)"])

# ==========================================
# 🏢 GESTÃO DE EMPRESAS
# ==========================================

@router.post(
    "/companies", 
    response_model=CompanyResponse, 
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar nova Empresa",
    description="Cria uma empresa manualmente no sistema (Apenas Administradores)."
)
def create_company(
    company: CompanyCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    # Uso limpo do repositório (inclui soft-deleted para evitar HTTP 500 por índice UNIQUE)
    existing_company = CompanyRepository.get_by_cnpj_including_deleted(db, company.cnpj)
    if existing_company:
        if existing_company.deleted_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Este CNPJ pertence a uma empresa excluída. Contate o suporte para reativação.",
            )
        raise HTTPException(status_code=400, detail="Já existe uma empresa com este CNPJ.")
    return CompanyRepository.create(db, company)

@router.get(
    "/companies", 
    response_model=List[CompanyResponse],
    summary="Listar Todas as Empresas"
)
def list_companies(
    skip: int = 0, 
    limit: int = Query(100, le=500),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    return CompanyRepository.get_all(db, skip, limit)

@router.get(
    "/companies/{company_id}", 
    response_model=CompanyResponse,
    summary="Detalhes da Empresa"
)
def get_company_details(
    company_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    # Substituído db.query() pelo repositório que já aplica Soft Delete
    company = CompanyRepository.get_by_id(db, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return company

@router.put(
    "/companies/{company_id}", 
    response_model=CompanyResponse,
    summary="Atualizar Empresa"
)
def update_company(
    company_id: str,
    company_data: CompanyUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    updated = CompanyRepository.update(db, company_id, company_data)
    if not updated:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return updated

@router.delete(
    "/companies/{company_id}", 
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover Empresa (Soft Delete)"
)
def delete_company(
    company_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    try:
        success = CompanyRepository.delete(db, company_id, actor_id=str(current_admin.id))
    except ValueError:
        raise HTTPException(status_code=500, detail="Erro interno ao remover empresa.")
    if not success:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return None

@router.patch(
    "/companies/{company_id}/toggle-status",
    status_code=status.HTTP_200_OK,
    summary="Ativar/Bloquear Acesso da Empresa"
)
def toggle_company_status(
    company_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    company = CompanyRepository.get_by_id(db, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")

    # Inverte o status de acesso apenas da empresa, preservando o usuário raiz
    new_status = not company.is_active
    company.is_active = new_status
    db.commit()
    
    status_msg = "ativada" if new_status else "bloqueada"
    return {"message": f"Empresa {status_msg} com sucesso!", "is_active": new_status}

# ==========================================
# 📂 GESTÃO DE DOCUMENTOS (Visão Admin)
# ==========================================

@router.get(
    "/companies/{company_id}/documents",
    summary="Listar Documentos da Empresa"
)
def list_company_documents(
    company_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    if not CompanyRepository.get_by_id(db, company_id):
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")

    # Usamos a busca unificada do DocumentRepository! Muito mais rico para o Frontend.
    return DocumentRepository.get_unified_by_company(db, company_id)

@router.post(
    "/companies/{company_id}/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload Administrativo de Documento"
)
async def upload_company_document(
    company_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas arquivos .pdf são aceitos.")
        
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="Arquivo muito grande. Máximo permitido: 5MB.")

    if not CompanyRepository.get_by_id(db, company_id):
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")

    try:
        # Delega o salvamento físico para o file_helper
        file_path, _ = await save_upload_file(file, "admin_uploads")
        
        # Delega o salvamento no banco para o Repository
        new_doc = DocumentRepository.create_legacy(
            db=db,
            title="Documento Administrativo",
            filename=file.filename,
            file_path=file_path,
            company_id=company_id,
            uploaded_by_id=current_admin.id,
            is_client_upload=False # Flag que indica que foi o sistema/admin que subiu
        )
        return new_doc
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro no processamento do arquivo: {str(e)}")

@router.get(
    "/companies/{company_id}/documents/{doc_id}/download",
    summary="Download de Documento (Admin)"
)
async def download_company_document(
    company_id: str,
    doc_id: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    # Delega a busca segura do path para o Repositório, blindando contra IDOR
    file_path = DocumentRepository.get_file_path(db, item_id=doc_id, company_id=company_id)
    
    if not file_path or file_path == "SEM_ANEXO":
        raise HTTPException(status_code=404, detail="Arquivo não encontrado ou acesso negado.")
        
    from app.utils.file_helper import get_file_url
    from fastapi.responses import RedirectResponse
    signed_url = await get_file_url(file_path)
    if not signed_url:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado no armazenamento.")
    return RedirectResponse(url=signed_url)

# ==========================================
# 📊 AUDITORIA (Audit Trail)
# ==========================================

@router.get(
    "/audit-logs",
    response_model=PaginatedAuditLogs,
    summary="Listar Logs de Auditoria",
    description="Retorna os logs de auditoria do sistema com suporte a paginação e filtros detalhados. Restrito a Administradores."
)
def list_audit_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, le=500),
    entity_name: str = Query(None, description="Filtrar por nome da entidade (ex: User, Company)"),
    entity_id: str = Query(None, description="Filtrar por ID da entidade"),
    user_id: str = Query(None, description="Filtrar pelo ID do usuário que realizou a ação"),
    action: str = Query(None, description="Filtrar por ação (ex: CREATE, UPDATE, DELETE)"),
    request_id: str = Query(None, description="Filtrar pelo ID da requisição"),
    start_date: datetime = Query(None, description="Data de início (ISO 8601)"),
    end_date: datetime = Query(None, description="Data de fim (ISO 8601)"),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    logs, total = AuditRepository.get_audit_logs(
        db=db,
        skip=skip,
        limit=limit,
        entity_name=entity_name,
        entity_id=entity_id,
        user_id=user_id,
        action=action,
        request_id=request_id,
        start_date=start_date,
        end_date=end_date
    )

    return PaginatedAuditLogs(
        items=logs,
        total=total,
        skip=skip,
        limit=limit
    )


# ==========================================
# 🔔 NOTIFICAÇÕES DE DOCUMENTOS
# ==========================================

@router.post(
    "/notifications/documents/dispatch",
    summary="Disparar Notificações de Vencimento e Irregularidade",
    description="Executa o disparo de alertas (WhatsApp, E-mail e Mensagem Interna) para documentos próximos do vencimento ou irregulares."
)
async def dispatch_document_notifications(
    days: Optional[int] = Query(None, ge=1, le=365, description="Janela em dias para alertas de vencimento"),
    dry_run: bool = Query(False, description="Se verdadeiro, simula o processamento sem enviar mensagens"),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value]))
):
    return await DocumentNotificationService.notify_expiring_and_irregular_documents(
        db,
        days_threshold=days,
        dry_run=dry_run
    )


# ==========================================
# 💳 FINANCEIRO E ASSINATURAS (Visão Admin)
# ==========================================

@router.get(
    "/payments/overview",
    response_model=AdminPaymentOverviewResponse,
    summary="Resumo Financeiro e de Assinaturas",
    description="Retorna KPIs consolidados de assinaturas ativas, pendentes, inadimplentes e receita.",
)
def get_payments_overview(
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value])),
):
    return PaymentService.get_admin_overview(db)


@router.get(
    "/payments/events",
    response_model=AdminPaymentEventsResponse,
    summary="Listar Eventos de Pagamento e Webhooks",
    description="Retorna o histórico paginado de checkouts, webhooks Stripe e ajustes manuais.",
)
def list_payment_events(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    company_id: Optional[str] = Query(None, description="Filtrar por ID da empresa"),
    status_filter: Optional[str] = Query(None, alias="status", description="Filtrar por status do evento"),
    event_type: Optional[str] = Query(None, description="Filtrar por tipo de evento"),
    provider: Optional[str] = Query(None, description="Filtrar por provedor (stripe, sandbox, manual_admin)"),
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value])),
):
    return PaymentService.list_admin_events(
        db,
        skip=skip,
        limit=limit,
        company_id=company_id,
        status_filter=status_filter,
        event_type=event_type,
        provider=provider,
    )


@router.patch(
    "/companies/{company_id}/subscription",
    response_model=PaymentStatusResponse,
    summary="Ajustar Assinatura Manualmente (Admin)",
    description="Permite ativação manual (cortesia/suporte) ou revogação da assinatura com registro auditável.",
)
def admin_update_company_subscription(
    company_id: str,
    payload: AdminSubscriptionUpdateRequest,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_role([UserRole.ADMIN.value])),
):
    return PaymentService.admin_update_subscription(
        db,
        company_id=company_id,
        payload=payload,
        admin_user=current_admin,
    )
