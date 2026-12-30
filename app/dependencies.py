"""
Injeção de Dependências (Segurança, Autenticação e Autorização).
Centraliza a lógica de validação de Tokens JWT e controle de acesso baseado em cargos (RBAC).
Implementa a lógica de Multi-tenancy para isolamento de dados entre empresas.
"""

from typing import Optional, List, Any
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from jwt.exceptions import PyJWTError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.config import settings
from app.core.context import user_id_var
from app.models.company_model import Company
from app.models.user_model import UserRole, User, UserCompanyLink
from app.repositories.user_repository import UserRepository

# Configuração do esquema OAuth2 para integração automática com o Swagger UI
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def verify_supabase_oauth_token(token: str) -> dict[str, str]:
    """
    Valida o JWT emitido pelo provedor OAuth (Supabase Auth) e extrai
    o identificador (`sub`) e o e-mail verificado do usuário.
    Rejeita tokens internos sem `audience="authenticated"`.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token OAuth do provedor inválido ou expirado.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    jwt_key = settings.SUPABASE_JWT_SECRET or settings.SECRET_KEY
    try:
        payload = jwt.decode(
            token,
            jwt_key,
            algorithms=[settings.ALGORITHM],
            audience="authenticated",
        )
    except PyJWTError:
        raise credentials_exception

    sub = str(payload.get("sub") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    if not sub or "@" in sub or not email or "@" not in email:
        raise credentials_exception

    return {"sub": sub, "email": email}

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    """
    Decodifica o Token JWT do Supabase e recupera o usuário do banco de dados.
    Garante que o portador do token é um usuário válido e armazena o id em contextvars.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais de autenticação inválidas ou expiradas.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        # 🛡️ Validação com o Segredo do JWT do Supabase
        # O payload do Supabase contém 'sub' que é o UUID do usuário.
        # Se SUPABASE_JWT_SECRET estiver definido, usamos ele; caso contrário, fallback para SECRET_KEY antigo (para transição).
        jwt_key = settings.SUPABASE_JWT_SECRET or settings.SECRET_KEY

        payload = jwt.decode(token, jwt_key, algorithms=[settings.ALGORITHM], audience="authenticated")
        user_id_val = payload.get("sub")
        if user_id_val is None:
            raise credentials_exception
        
        user_id: str = str(user_id_val)
            
        # Se user_id for um e-mail, forçamos o erro para cair no fallback de legacy tokens.
        # Isso acontece em ambientes de teste onde SUPABASE_JWT_SECRET não está definido.
        if "@" in user_id:
            raise PyJWTError("Legacy token detected in primary decode")
            
    except PyJWTError:
        # Se falhar, tentamos validar sem audience (fallback apenas para tokens de sessão "access")
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            token_type = payload.get("type")
            if token_type != "access":
                raise credentials_exception

            email_val = payload.get("sub") # No antigo usávamos email como sub
            if not email_val:
                raise credentials_exception
            email: str = str(email_val)
            user = UserRepository.get_by_email(db, email=email)
            if user:
                user_id = str(user.id)
            else:
                raise credentials_exception
        except PyJWTError:
            raise credentials_exception
        
    # Busca o usuário utilizando o UUID do Supabase
    user = UserRepository.get_by_id(db, user_id=user_id)
    if user is None:
        # Caso o usuário exista no Auth mas não no nosso public.users, podemos estar em transição
        raise credentials_exception
        
    # Armazena o ID do usuário no contextvar para a auditoria de negócios (Audit Trail)
    user_id_var.set(str(user.id))

    return user

def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """Verifica se o usuário autenticado está com a conta ativa."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Usuário inativo no sistema."
        )
    return current_user

# --- Sistema de Controle de Acesso (RBAC) ---

def require_role(allowed_roles: List[Any]):
    """
    Fábrica de dependência para restrição de acesso por cargo (ADMIN/CLIENT).
    Uso: current_user = Depends(require_role([UserRole.ADMIN.value]))
    """
    allowed_roles_str = [str(role) for role in allowed_roles]
    
    def role_checker(current_user: User = Depends(get_current_active_user)) -> User:
        user_role = str(current_user.role.value) if hasattr(current_user.role, 'value') else str(current_user.role)
        
        if user_role not in allowed_roles_str:
            detail = f"Acesso negado: Requer privilégios de {', '.join(allowed_roles_str)}."
            if "client" in allowed_roles_str and len(allowed_roles_str) == 1:
                detail = "O Chatbot IA é um recurso exclusivo para clientes."

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=detail
            )
        return current_user
        
    return role_checker

def get_current_active_admin(
    current_user: User = Depends(require_role([UserRole.ADMIN.value]))
) -> User:
    return current_user

# --- Validação de Tenant (Multi-tenancy) ---

def get_active_company_ids_for_user(
    db: Session,
    user: User,
    required_role: Optional[str] = None,
) -> List[str]:
    """
    Retorna os IDs das empresas ativas e não deletadas com as quais o usuário
    possui vínculo ativo e não deletado (opcionalmente filtrado por cargo na empresa).
    """
    query = (
        db.query(UserCompanyLink.company_id)
        .join(Company, UserCompanyLink.company_id == Company.id)
        .filter(
            UserCompanyLink.user_id == user.id,
            UserCompanyLink.is_active.is_(True),
            UserCompanyLink.deleted_at.is_(None),
            Company.is_active.is_(True),
            Company.deleted_at.is_(None),
        )
    )
    if required_role:
        query = query.filter(UserCompanyLink.role == required_role)
    return [str(row[0]) for row in query.all()]

def verify_company_access(
    company_id: str, 
    user: User, 
    db: Session = Depends(get_db),
    required_role: Optional[str] = None
) -> Optional[UserCompanyLink]:
    """
    Valida se o usuário tem permissão para acessar ou manipular dados de uma empresa.
    Implementa a 'Chave Mestra' para Administradores do LicitaDoc.
    Garante o respeito ao Soft Delete, status do vínculo e status ativo da empresa.
    """
    
    if user.role == UserRole.ADMIN.value:
        return None  
    
    link = (
        db.query(UserCompanyLink)
        .join(Company, UserCompanyLink.company_id == Company.id)
        .filter(
            UserCompanyLink.user_id == user.id,
            UserCompanyLink.company_id == company_id,
            UserCompanyLink.is_active.is_(True),
            UserCompanyLink.deleted_at.is_(None),
            Company.is_active.is_(True),
            Company.deleted_at.is_(None),
        )
        .first()
    )

    if not link:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Acesso negado: Você não possui vínculo ativo com esta empresa ou a empresa está suspensa."
        )

    if required_role and link.role != required_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail=f"Permissão insuficiente nesta empresa. Requer nível: {required_role}."
        )
    
    return link
