"""
Núcleo de Segurança e Autenticação.
Adaptado para o ecossistema Supabase Auth.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from typing import Optional
import jwt
from passlib.context import CryptContext
from app.core.config import settings

# Mantemos as funções de hash para casos de legado ou senhas de sistema internas,
# mas o fluxo principal agora é via Supabase Auth (JWT).
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def compute_password_fingerprint(password_hash: str) -> str:
    """
    Gera uma impressão digital HMAC do hash da senha atual.
    Como o bcrypt usa salt aleatório por senha, qualquer alteração de senha
    invalida automaticamente tokens de recuperação emitidos anteriormente.
    """
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        password_hash.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]

def create_password_reset_token(
    email: str,
    password_hash: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Cria um token JWT de uso único vinculado ao hash da senha atual do usuário."""
    return create_access_token(
        data={
            "sub": email,
            "type": "password_reset",
            "pwd_fp": compute_password_fingerprint(password_hash),
        },
        expires_delta=expires_delta or timedelta(minutes=settings.RESET_TOKEN_EXPIRE_MINUTES),
    )

# create_access_token agora é opcional, pois o Supabase Auth gera os tokens.
# Mantemos para compatibilidade com rotas que ainda geram tokens internos (ex: reset senha).
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    to_encode.setdefault("type", "access")
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode.update({"exp": expire})
    # Se for um reset de senha, usamos o SECRET_KEY do app.
    # Tokens de sessão vêm do Supabase.
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt
