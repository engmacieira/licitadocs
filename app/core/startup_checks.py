"""
Smoke Test Compartilhado de Variáveis de Ambiente e Conexões — LicitaDocs.

Usado tanto pelo `lifespan` do FastAPI (`app/main.py` no Render) quanto pelo
script CLI local (`tools/smoke_env.py`).

Política de bloqueio em produção (Opção A — 2 níveis):
- Serviços críticos (`settings`, `db`, `supabase`, `resend`):
  bloqueiam o startup/deploy em `FAIL` ou `WARN`.
- Serviços opcionais (`redis`, `gemini`, `sentry`, `whatsapp`, `stripe`):
  bloqueiam o startup/deploy apenas em erro de configuração/credencial (`blocking=True`,
  ex.: chave 401/400, DSN/URL inválida ou módulo habilitado sem credencial).
  Timeouts ou falhas transitórias de rede geram `WARN` não-bloqueante para
  preservar a degradação graciosa (cache no-op / IA indisponível).
- Nunca registra valores de segredos, tokens ou senhas em logs.
"""

from __future__ import annotations

import logging
import os
import re
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlparse

logger = logging.getLogger("app.core.startup_checks")

Status = Literal["OK", "WARN", "SKIP", "FAIL"]
VarStatus = Literal["OK", "WARN", "FAIL", "SKIP", "SET", "DEFAULT", "UNSET"]
Scope = Literal["all", "backend", "frontend"]

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
EXPECTED_SUPABASE_BUCKETS = ("documentos-usuarios", "cofre-digital")
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"

CRITICAL_BACKEND_SERVICES = frozenset({"settings", "db", "supabase", "resend"})
FRONTEND_ONLY_LEAK_VARS = ("VITE_SENTRY_DSN", "VITE_POSTHOG_KEY")

PLACEHOLDER_PATTERNS = (
    "seu-projeto.supabase.co",
    "sua-supabase-",
    "troque-por-uma-chave",
    "sua-google-gemini",
    "seu-token",
    "seu-endpoint.upstash.io",
    "re_sua_api_key",
    "seudominio.com.br",
    "sk_test_sua_chave_stripe",
    "whsec_seu_webhook_secret",
    "seu-webhook-secret",
    "phc_sua_chave",
    "yourserver.io",
    "usuario:senha@host",
)


@dataclass
class CheckResult:
    service: str
    scope: Literal["backend", "frontend"]
    status: Status
    summary: str
    latency_ms: int | None = None
    env_vars: dict[str, VarStatus] = field(default_factory=dict)
    details: list[str] = field(default_factory=list)
    blocking: bool = False


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _load_runtime_settings():
    """Carrega Settings resolvido sem quebrar o smoke test caso variáveis obrigatórias estejam ausentes."""
    try:
        from app.core.config import settings as runtime_settings
        return runtime_settings
    except Exception:
        return None


def _resolved_setting(name: str, runtime_settings: object | None = None) -> str:
    """Resolve uma configuração priorizando os.environ com fallback para Settings resolvido."""
    env_val = _env(name)
    if env_val:
        return env_val
    settings_obj = runtime_settings if runtime_settings is not None else _load_runtime_settings()
    if settings_obj is None:
        return ""
    raw = getattr(settings_obj, name, None)
    if raw is None:
        return ""
    return str(raw).strip()


def _presence_status(name: str, *, has_default: bool = False) -> VarStatus:
    if _env(name):
        return "SET"
    return "DEFAULT" if has_default else "UNSET"


def _is_truthy(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on")


def _looks_like_placeholder(value: str) -> bool:
    lowered = value.strip().lower()
    return any(pattern in lowered for pattern in PLACEHOLDER_PATTERNS)


def _safe_host(url: str) -> str:
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        scheme = parsed.scheme or ""
        return f"{scheme}://{host}{port}" if host else "(url inválida)"
    except Exception:
        return "(url inválida)"


def _parse_env_example_keys(path: Path) -> set[str]:
    if not path.exists():
        return set()
    keys: set[str] = set()
    pattern = re.compile(r"^\s*#?\s*([A-Z][A-Z0-9_]{2,})=")
    for line in path.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if match:
            keys.add(match.group(1))
    return keys


def _is_transient_network_error(exc: Exception) -> bool:
    """Identifica falhas transitórias de rede/timeout (para degradação graciosa nos opcionais)."""
    if isinstance(exc, (TimeoutError, ConnectionError, socket.timeout)):
        return True
    name = type(exc).__name__.lower()
    if any(token in name for token in ("timeout", "connect", "network", "connection")):
        return True
    return False


def check_settings_contract(_timeout: float) -> CheckResult:
    """Valida Pydantic Settings e detecta placeholders ou chaves fracas."""
    start = time.perf_counter()
    details: list[str] = []
    required_vars = [
        "ENV",
        "FRONTEND_URL",
        "CORS_ORIGINS",
        "SECRET_KEY",
        "ALGORITHM",
        "ACCESS_TOKEN_EXPIRE_MINUTES",
        "RESET_TOKEN_EXPIRE_MINUTES",
        "EMAILS_FROM_NAME",
    ]
    env_vars: dict[str, VarStatus] = {
        name: ("OK" if _env(name) else "FAIL") for name in required_vars
    }
    env_vars["ALLOWED_EXTENSIONS"] = _presence_status("ALLOWED_EXTENSIONS", has_default=True)

    try:
        from pydantic import ValidationError

        try:
            from app.core.config import Settings

            cfg = Settings()
        except ValidationError as exc:
            missing = []
            for err in exc.errors():
                loc = ".".join(str(part) for part in err.get("loc", ()))
                if loc:
                    env_vars[loc] = "FAIL"
                missing.append(f"{loc}: {err.get('msg')}")
            return CheckResult(
                service="settings",
                scope="backend",
                status="FAIL",
                summary=f"Falha ao validar Settings ({len(missing)} erro(s))",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                details=missing,
                blocking=True,
            )

        placeholder_hits: list[str] = []
        example_keys = _parse_env_example_keys(ROOT_DIR / ".env.example")
        for key in sorted(example_keys):
            if key.startswith("VITE_"):
                continue
            val = _env(key)
            if val and _looks_like_placeholder(val):
                placeholder_hits.append(key)
                env_vars[key] = "WARN"

        if placeholder_hits:
            details.append(f"Possíveis placeholders detectados: {', '.join(placeholder_hits)}")

        if len(cfg.SECRET_KEY) < 16:
            env_vars["SECRET_KEY"] = "WARN"
            details.append("SECRET_KEY curta (< 16 caracteres); recomenda-se >= 32 bytes hex.")

        # Alerta informativo se variáveis exclusivas da Vercel estiverem no Render
        if _env("RENDER"):
            leaked = [var for var in FRONTEND_ONLY_LEAK_VARS if _env(var)]
            if leaked:
                details.append(
                    f"Variáveis exclusivas do Frontend detectadas no Render: {', '.join(leaked)}"
                )

        status: Status = "WARN" if details else "OK"
        summary = (
            f"Settings válido (ENV={cfg.ENV}, pool={cfg.DB_POOL_SIZE}+{cfg.DB_MAX_OVERFLOW})"
            if status == "OK"
            else f"Settings carregado (ENV={cfg.ENV}), com {len(details)} alerta(s)"
        )
        return CheckResult(
            service="settings",
            scope="backend",
            status=status,
            summary=summary,
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=details,
            blocking=bool(placeholder_hits or len(cfg.SECRET_KEY) < 16),
        )
    except Exception as exc:
        return CheckResult(
            service="settings",
            scope="backend",
            status="FAIL",
            summary=f"Erro inesperado ao validar Settings: {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[f"Falha interna ({type(exc).__name__}) durante validação de Settings."],
            blocking=True,
        )


def check_database(timeout: float) -> CheckResult:
    """Testa conexão real PostgreSQL via SQLAlchemy (proíbe SQLite)."""
    start = time.perf_counter()
    db_url = _resolved_setting("DATABASE_URL")
    env_vars: dict[str, VarStatus] = {
        "DATABASE_URL": "FAIL",
        "DB_POOL_SIZE": _presence_status("DB_POOL_SIZE", has_default=True),
        "DB_MAX_OVERFLOW": _presence_status("DB_MAX_OVERFLOW", has_default=True),
    }

    if not db_url:
        return CheckResult(
            service="db",
            scope="backend",
            status="FAIL",
            summary="DATABASE_URL não configurada",
            env_vars=env_vars,
            blocking=True,
        )

    if db_url.lower().startswith("sqlite"):
        return CheckResult(
            service="db",
            scope="backend",
            status="FAIL",
            summary="SQLite detectado em DATABASE_URL (expressamente proibido no LicitaDocs)",
            env_vars=env_vars,
            blocking=True,
        )

    try:
        from sqlalchemy import create_engine, text

        engine = create_engine(
            db_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": max(2, int(timeout))},
        )
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                version = conn.execute(text("SELECT version()")).scalar() or ""
                short_version = str(version).split(",")[0]
        finally:
            engine.dispose()

        env_vars["DATABASE_URL"] = "OK"
        return CheckResult(
            service="db",
            scope="backend",
            status="OK",
            summary=f"PostgreSQL conectado ({_safe_host(db_url)})",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[short_version] if short_version else [],
        )
    except Exception as exc:
        return CheckResult(
            service="db",
            scope="backend",
            status="FAIL",
            summary=f"Falha ao conectar no PostgreSQL ({_safe_host(db_url)}): {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=True,
        )


def check_supabase(timeout: float) -> CheckResult:
    """Testa conexão com Supabase Storage e verifica existência dos buckets privados."""
    start = time.perf_counter()
    runtime_settings = _load_runtime_settings()
    url = _resolved_setting("SUPABASE_URL", runtime_settings)
    key = _resolved_setting("SUPABASE_KEY", runtime_settings)
    jwt_secret = _resolved_setting("SUPABASE_JWT_SECRET", runtime_settings)
    env_vars: dict[str, VarStatus] = {
        "SUPABASE_URL": "SET" if url else "UNSET",
        "SUPABASE_KEY": "SET" if key else "UNSET",
        "SUPABASE_JWT_SECRET": "SET" if jwt_secret else "UNSET",
    }

    if not url or not key:
        if not url:
            env_vars["SUPABASE_URL"] = "WARN"
        if not key:
            env_vars["SUPABASE_KEY"] = "WARN"
        missing = [name for name, val in (("SUPABASE_URL", url), ("SUPABASE_KEY", key)) if not val]
        return CheckResult(
            service="supabase",
            scope="backend",
            status="WARN",
            summary=f"Supabase Storage não configurado (ausente: {', '.join(missing)})",
            env_vars=env_vars,
            blocking=True,
        )

    try:
        from supabase import ClientOptions, create_client

        client = create_client(
            url,
            key,
            options=ClientOptions(storage_client_timeout=max(1, int(timeout))),
        )
        buckets = client.storage.list_buckets()
        bucket_names = {
            getattr(b, "name", None) or (b.get("name") if isinstance(b, dict) else None)
            for b in (buckets or [])
        }
        bucket_names.discard(None)

        env_vars["SUPABASE_URL"] = "OK"
        env_vars["SUPABASE_KEY"] = "OK"

        missing_buckets = [b for b in EXPECTED_SUPABASE_BUCKETS if b not in bucket_names]
        details = [f"Buckets encontrados: {', '.join(sorted(bucket_names)) or '(nenhum)'}"]
        warnings_found = False

        if not jwt_secret:
            env_vars["SUPABASE_JWT_SECRET"] = "WARN"
            details.append("SUPABASE_JWT_SECRET ausente (usando fallback SECRET_KEY).")
            warnings_found = True

        if missing_buckets:
            details.append(f"Buckets esperados ausentes: {', '.join(missing_buckets)}")
            warnings_found = True

        if warnings_found:
            return CheckResult(
                service="supabase",
                scope="backend",
                status="WARN",
                summary=f"Supabase conectado ({_safe_host(url)}), mas com pendência(s) de configuração",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                details=details,
                blocking=True,
            )

        return CheckResult(
            service="supabase",
            scope="backend",
            status="OK",
            summary=f"Supabase Storage OK ({_safe_host(url)})",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=details,
        )
    except Exception as exc:
        env_vars["SUPABASE_URL"] = "FAIL"
        env_vars["SUPABASE_KEY"] = "FAIL"
        return CheckResult(
            service="supabase",
            scope="backend",
            status="FAIL",
            summary=f"Falha no Supabase Storage ({_safe_host(url)}): {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=True,
        )


def check_redis(timeout: float) -> CheckResult:
    """Testa PING no Upstash Redis (TLS rediss://)."""
    start = time.perf_counter()
    redis_url = _env("REDIS_URL")
    env_vars: dict[str, VarStatus] = {
        "REDIS_URL": "UNSET" if not redis_url else "FAIL",
        "REDIS_CACHE_TTL_SECONDS": _presence_status("REDIS_CACHE_TTL_SECONDS", has_default=True),
    }

    if not redis_url:
        return CheckResult(
            service="redis",
            scope="backend",
            status="SKIP",
            summary="REDIS_URL não configurada (cache opera em modo no-op)",
            env_vars=env_vars,
        )

    details: list[str] = []
    if not redis_url.startswith("rediss://"):
        details.append("REDIS_URL sem TLS (esperado rediss:// para Upstash).")

    try:
        import redis

        client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=timeout,
            socket_timeout=timeout,
            retry_on_timeout=False,
        )
        try:
            ok = bool(client.ping())
        finally:
            client.close()

        if not ok:
            return CheckResult(
                service="redis",
                scope="backend",
                status="WARN",
                summary=f"Redis respondeu falso ao PING ({_safe_host(redis_url)})",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                details=details,
                blocking=False,
            )

        env_vars["REDIS_URL"] = "WARN" if details else "OK"
        return CheckResult(
            service="redis",
            scope="backend",
            status="WARN" if details else "OK",
            summary=f"Redis PING OK ({_safe_host(redis_url)})",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=details,
            blocking=False,
        )
    except Exception as exc:
        # Credencial inválida bloqueia; timeout/rede transitória degrada para WARN
        is_auth_err = (
            "authentication" in type(exc).__name__.lower()
            or "wrongpass" in str(exc).lower()
            or "noauth" in str(exc).lower()
            or isinstance(exc, ValueError)
        )
        if not is_auth_err and _is_transient_network_error(exc):
            env_vars["REDIS_URL"] = "WARN"
            return CheckResult(
                service="redis",
                scope="backend",
                status="WARN",
                summary=f"Redis temporariamente inacessível ({_safe_host(redis_url)}): {type(exc).__name__}",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                details=[str(exc).splitlines()[0][:200], "Fallback no-op ativo em runtime."],
                blocking=False,
            )
        return CheckResult(
            service="redis",
            scope="backend",
            status="FAIL",
            summary=f"Falha ao autenticar/conectar no Redis ({_safe_host(redis_url)}): {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=is_auth_err,
        )


def check_gemini(timeout: float) -> CheckResult:
    """Valida GOOGLE_API_KEY via leitura de metadados do modelo (sem gastar tokens)."""
    start = time.perf_counter()
    api_key = _env("GOOGLE_API_KEY")
    env_vars: dict[str, VarStatus] = {
        "GOOGLE_API_KEY": "UNSET" if not api_key else "FAIL",
    }

    if not api_key:
        return CheckResult(
            service="gemini",
            scope="backend",
            status="SKIP",
            summary="GOOGLE_API_KEY não configurada (Consultor IA desativado)",
            env_vars=env_vars,
        )

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=max(1000, int(timeout * 1000))),
        )
        model_info = client.models.get(model=DEFAULT_GEMINI_MODEL)
        display_name = getattr(model_info, "display_name", None) or DEFAULT_GEMINI_MODEL

        env_vars["GOOGLE_API_KEY"] = "OK"
        return CheckResult(
            service="gemini",
            scope="backend",
            status="OK",
            summary=f"Google Gemini autenticado (modelo {DEFAULT_GEMINI_MODEL} acessível)",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[f"Modelo verificado: {display_name}"],
        )
    except Exception as exc:
        msg = str(exc)
        is_invalid_key = any(
            marker in msg.lower()
            for marker in ("api_key_invalid", "api key not valid", "401", "403", "permission_denied", "400 invalid_argument")
        )
        if not is_invalid_key and _is_transient_network_error(exc):
            env_vars["GOOGLE_API_KEY"] = "WARN"
            return CheckResult(
                service="gemini",
                scope="backend",
                status="WARN",
                summary=f"Google Gemini temporariamente inacessível: {type(exc).__name__}",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                details=[msg.splitlines()[0][:200]],
                blocking=False,
            )
        return CheckResult(
            service="gemini",
            scope="backend",
            status="FAIL",
            summary=f"Falha ao autenticar no Google Gemini: {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[msg.splitlines()[0][:200]],
            blocking=is_invalid_key,
        )


def check_resend(timeout: float) -> CheckResult:
    """Valida credencial do Resend (SMTP_PASSWORD) e domínio remetente sem disparar e-mail."""
    start = time.perf_counter()
    runtime_settings = _load_runtime_settings()
    api_key = _resolved_setting("SMTP_PASSWORD", runtime_settings)
    from_email = _resolved_setting("EMAILS_FROM_EMAIL", runtime_settings)
    env_vars: dict[str, VarStatus] = {
        "SMTP_PASSWORD": "UNSET" if not api_key else "FAIL",
        "EMAILS_FROM_EMAIL": "SET" if from_email else "UNSET",
        "EMAILS_FROM_NAME": _presence_status("EMAILS_FROM_NAME"),
        "ADMIN_EMAIL_NOTIFICATIONS": _presence_status("ADMIN_EMAIL_NOTIFICATIONS"),
    }

    if not api_key:
        is_prod = _resolved_setting("ENV", runtime_settings).lower() == "production"
        return CheckResult(
            service="resend",
            scope="backend",
            status="WARN" if is_prod else "SKIP",
            summary="SMTP_PASSWORD (Resend API Key) não configurada (e-mails em modo mock)",
            env_vars=env_vars,
            blocking=is_prod,
        )

    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(
                "https://api.resend.com/domains",
                headers={"Authorization": f"Bearer {api_key}"},
            )

        details: list[str] = []
        has_warning = False
        if not from_email:
            env_vars["EMAILS_FROM_EMAIL"] = "WARN"
            details.append("EMAILS_FROM_EMAIL ausente (EmailService cairá em modo mock).")
            has_warning = True

        if resp.status_code == 200:
            env_vars["SMTP_PASSWORD"] = "OK"
            payload = resp.json() if resp.content else {}
            domains = payload.get("data", []) if isinstance(payload, dict) else []
            verified = [d.get("name") for d in domains if d.get("status") == "verified"]
            details.append(f"Domínios verificados no Resend: {', '.join(verified) or '(nenhum)'}")
            if from_email and "@" in from_email:
                sender_domain = from_email.split("@", 1)[1].lower()
                verified_lower = [v.lower() for v in verified if v]
                if sender_domain not in verified_lower:
                    env_vars["EMAILS_FROM_EMAIL"] = "WARN"
                    details.append(f"Domínio remetente '{sender_domain}' não está verificado no Resend.")
                    has_warning = True
                else:
                    env_vars["EMAILS_FROM_EMAIL"] = "OK"
            return CheckResult(
                service="resend",
                scope="backend",
                status="WARN" if has_warning else "OK",
                summary="Resend API Key válida (full access)",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                details=details,
                blocking=has_warning,
            )

        if resp.status_code == 401:
            body_text = resp.text.lower()
            if "restricted" in body_text or "only send" in body_text:
                env_vars["SMTP_PASSWORD"] = "OK"
                if from_email:
                    env_vars["EMAILS_FROM_EMAIL"] = "OK"
                details.append(
                    "API Key restrita a envio (sending-only) — formato e autenticação aceitos pelo Resend."
                )
                return CheckResult(
                    service="resend",
                    scope="backend",
                    status="WARN" if not from_email else "OK",
                    summary="Resend API Key válida (escopo sending-only)",
                    latency_ms=int((time.perf_counter() - start) * 1000),
                    env_vars=env_vars,
                    details=details,
                    blocking=not from_email,
                )
            return CheckResult(
                service="resend",
                scope="backend",
                status="FAIL",
                summary="Resend rejeitou SMTP_PASSWORD (HTTP 401 — chave inválida ou revogada)",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
                blocking=True,
            )

        env_vars["SMTP_PASSWORD"] = "WARN"
        return CheckResult(
            service="resend",
            scope="backend",
            status="WARN",
            summary=f"Resposta inesperada do Resend (HTTP {resp.status_code})",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=details,
            blocking=True,
        )
    except Exception as exc:
        return CheckResult(
            service="resend",
            scope="backend",
            status="FAIL",
            summary=f"Falha ao contatar API do Resend: {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=True,
        )


def check_sentry(timeout: float) -> CheckResult:
    """Valida formato da SENTRY_DSN e conectividade TCP/TLS ao host de ingestão."""
    start = time.perf_counter()
    dsn = _env("SENTRY_DSN")
    env_vars: dict[str, VarStatus] = {
        "SENTRY_DSN": "UNSET" if not dsn else "FAIL",
        "SENTRY_RELEASE": _presence_status("SENTRY_RELEASE"),
        "SENTRY_TRACES_SAMPLE_RATE": _presence_status("SENTRY_TRACES_SAMPLE_RATE", has_default=True),
        "SENTRY_PROFILES_SAMPLE_RATE": _presence_status("SENTRY_PROFILES_SAMPLE_RATE", has_default=True),
    }

    if not dsn:
        return CheckResult(
            service="sentry",
            scope="backend",
            status="SKIP",
            summary="SENTRY_DSN não configurada (observabilidade backend desativada)",
            env_vars=env_vars,
        )

    parsed = urlparse(dsn)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.username
        or not parsed.hostname
        or not parsed.path.strip("/")
    ):
        return CheckResult(
            service="sentry",
            scope="backend",
            status="FAIL",
            summary="SENTRY_DSN em formato inválido",
            env_vars=env_vars,
            blocking=True,
        )

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return CheckResult(
            service="sentry",
            scope="backend",
            status="FAIL",
            summary="SENTRY_DSN com porta inválida",
            env_vars=env_vars,
            blocking=True,
        )

    try:
        with socket.create_connection((parsed.hostname, port), timeout=timeout):
            pass
        env_vars["SENTRY_DSN"] = "OK"
        return CheckResult(
            service="sentry",
            scope="backend",
            status="OK",
            summary=f"Sentry DSN válida e host alcançável ({parsed.hostname}:{port})",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
        )
    except Exception as exc:
        env_vars["SENTRY_DSN"] = "WARN"
        return CheckResult(
            service="sentry",
            scope="backend",
            status="WARN",
            summary=f"Host do Sentry temporariamente inacessível ({parsed.hostname}): {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=False,
        )


def check_whatsapp(timeout: float) -> CheckResult:
    """Verifica conectividade com a Evolution API quando WHATSAPP_ENABLED=true."""
    runtime_settings = _load_runtime_settings()

    start = time.perf_counter()
    raw_enabled = _env("WHATSAPP_ENABLED")
    enabled = _is_truthy(raw_enabled) if raw_enabled else bool(getattr(runtime_settings, "WHATSAPP_ENABLED", False))
    api_url = _resolved_setting("WHATSAPP_API_URL", runtime_settings).rstrip("/")
    api_token = _resolved_setting("WHATSAPP_API_TOKEN", runtime_settings)
    instance = _resolved_setting("WHATSAPP_INSTANCE", runtime_settings)
    env_vars: dict[str, VarStatus] = {
        "WHATSAPP_ENABLED": "SET" if _env("WHATSAPP_ENABLED") else "DEFAULT",
        "WHATSAPP_API_URL": _presence_status("WHATSAPP_API_URL"),
        "WHATSAPP_API_TOKEN": _presence_status("WHATSAPP_API_TOKEN"),
        "WHATSAPP_INSTANCE": _presence_status("WHATSAPP_INSTANCE"),
        "WHATSAPP_TIMEOUT_SECONDS": _presence_status("WHATSAPP_TIMEOUT_SECONDS", has_default=True),
        "DOCUMENT_EXPIRATION_ALERT_DAYS": _presence_status("DOCUMENT_EXPIRATION_ALERT_DAYS", has_default=True),
    }

    if not enabled:
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="SKIP",
            summary="WHATSAPP_ENABLED=false (modo no-op)",
            env_vars=env_vars,
        )

    if not api_url or not api_token:
        if not api_url:
            env_vars["WHATSAPP_API_URL"] = "FAIL"
        if not api_token:
            env_vars["WHATSAPP_API_TOKEN"] = "FAIL"
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="FAIL",
            summary="WHATSAPP_ENABLED=true, mas WHATSAPP_API_URL ou WHATSAPP_API_TOKEN ausente",
            env_vars=env_vars,
            blocking=True,
        )

    try:
        parsed_wa = urlparse(api_url)
        _ = parsed_wa.port
    except ValueError:
        env_vars["WHATSAPP_API_URL"] = "FAIL"
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="FAIL",
            summary="WHATSAPP_API_URL malformada ou com porta inválida",
            env_vars=env_vars,
            blocking=True,
        )

    if parsed_wa.scheme not in ("http", "https") or not parsed_wa.hostname:
        env_vars["WHATSAPP_API_URL"] = "FAIL"
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="FAIL",
            summary="WHATSAPP_API_URL em formato inválido (esperado http:// ou https:// com host)",
            env_vars=env_vars,
            blocking=True,
        )

    if parsed_wa.scheme == "http" and parsed_wa.hostname not in ("localhost", "127.0.0.1", "::1"):
        env_vars["WHATSAPP_API_URL"] = "FAIL"
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="FAIL",
            summary="WHATSAPP_API_URL deve usar HTTPS para hosts remotos",
            env_vars=env_vars,
            details=["Recusado envio de token WhatsApp sem TLS para host remoto."],
            blocking=True,
        )

    target_url = f"{api_url}/instance/connectionState/{instance}" if instance else api_url
    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(
                target_url,
                headers={"apikey": api_token, "Authorization": f"Bearer {api_token}"},
            )

        if 200 <= resp.status_code < 300:
            env_vars["WHATSAPP_API_URL"] = "OK"
            env_vars["WHATSAPP_API_TOKEN"] = "OK"
            if instance:
                env_vars["WHATSAPP_INSTANCE"] = "OK"
            return CheckResult(
                service="whatsapp",
                scope="backend",
                status="OK",
                summary=f"Evolution API acessível ({_safe_host(api_url)}, HTTP {resp.status_code})",
                latency_ms=int((time.perf_counter() - start) * 1000),
                env_vars=env_vars,
            )

        is_auth_err = resp.status_code in (401, 403)
        env_vars["WHATSAPP_API_URL"] = "FAIL" if is_auth_err else "WARN"
        env_vars["WHATSAPP_API_TOKEN"] = "FAIL" if is_auth_err else "WARN"
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="FAIL" if is_auth_err else "WARN",
            summary=f"Evolution API retornou HTTP {resp.status_code} ({_safe_host(api_url)})",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            blocking=is_auth_err,
        )
    except Exception as exc:
        env_vars["WHATSAPP_API_URL"] = "WARN"
        return CheckResult(
            service="whatsapp",
            scope="backend",
            status="WARN",
            summary=f"Evolution API temporariamente inacessível ({_safe_host(api_url)}): {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=False,
        )


def check_stripe(timeout: float) -> CheckResult:
    """Verifica configuração e alcançabilidade da API Stripe quando STRIPE_ENABLED=true."""
    start = time.perf_counter()
    enabled = _is_truthy(_env("STRIPE_ENABLED"))
    secret_key = _env("STRIPE_SECRET_KEY")
    webhook_secret = _env("STRIPE_WEBHOOK_SECRET")
    env_vars: dict[str, VarStatus] = {
        "STRIPE_ENABLED": "SET" if _env("STRIPE_ENABLED") else "DEFAULT",
        "STRIPE_SECRET_KEY": _presence_status("STRIPE_SECRET_KEY"),
        "STRIPE_WEBHOOK_SECRET": _presence_status("STRIPE_WEBHOOK_SECRET"),
        "STRIPE_SUCCESS_URL": _presence_status("STRIPE_SUCCESS_URL"),
        "STRIPE_CANCEL_URL": _presence_status("STRIPE_CANCEL_URL"),
    }

    if not enabled:
        return CheckResult(
            service="stripe",
            scope="backend",
            status="SKIP",
            summary="STRIPE_ENABLED=false (checkout real desativado)",
            env_vars=env_vars,
        )

    if not secret_key or not secret_key.startswith(("sk_test_", "sk_live_", "rk_test_", "rk_live_")):
        env_vars["STRIPE_SECRET_KEY"] = "FAIL"
        return CheckResult(
            service="stripe",
            scope="backend",
            status="FAIL",
            summary="STRIPE_ENABLED=true, mas STRIPE_SECRET_KEY está ausente ou em formato inválido",
            env_vars=env_vars,
            blocking=True,
        )

    details: list[str] = []
    missing_prod_secret = _env("ENV").lower() == "production" and not webhook_secret
    if missing_prod_secret:
        env_vars["STRIPE_WEBHOOK_SECRET"] = "FAIL"
        details.append("STRIPE_WEBHOOK_SECRET ausente em produção (webhooks serão rejeitados).")

    try:
        with socket.create_connection(("api.stripe.com", 443), timeout=timeout):
            pass
        env_vars["STRIPE_SECRET_KEY"] = "OK"
        return CheckResult(
            service="stripe",
            scope="backend",
            status="FAIL" if missing_prod_secret else "OK",
            summary="Stripe configurado e host alcançável (api.stripe.com:443)",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=details,
            blocking=missing_prod_secret,
        )
    except Exception as exc:
        return CheckResult(
            service="stripe",
            scope="backend",
            status="WARN",
            summary=f"Host Stripe temporariamente inacessível (api.stripe.com): {type(exc).__name__}",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=[str(exc).splitlines()[0][:200]],
            blocking=missing_prod_secret,
        )


def check_frontend_envs(timeout: float) -> CheckResult:
    """Valida variáveis VITE_* presentes no ambiente (Supabase público, PostHog e Sentry)."""
    start = time.perf_counter()
    vite_sb_url = _env("VITE_SUPABASE_URL")
    vite_sb_key = _env("VITE_SUPABASE_ANON_KEY")
    raw_ph_key = (
        os.environ["VITE_POSTHOG_KEY"]
        if "VITE_POSTHOG_KEY" in os.environ
        else os.environ.get("VITE_PUBLIC_POSTHOG_KEY", "")
    )
    vite_ph_key = raw_ph_key.strip()
    raw_ph_host = (
        os.environ["VITE_POSTHOG_HOST"]
        if "VITE_POSTHOG_HOST" in os.environ
        else os.environ.get("VITE_PUBLIC_POSTHOG_HOST", "")
    )
    vite_ph_host = raw_ph_host.strip() or "https://us.i.posthog.com"
    vite_sentry = _env("VITE_SENTRY_DSN")
    env_vars: dict[str, VarStatus] = {
        "VITE_SUPABASE_URL": _presence_status("VITE_SUPABASE_URL"),
        "VITE_SUPABASE_ANON_KEY": _presence_status("VITE_SUPABASE_ANON_KEY"),
        "VITE_API_URL": _presence_status("VITE_API_URL", has_default=True),
        "VITE_COMING_SOON_MODE": _presence_status("VITE_COMING_SOON_MODE", has_default=True),
        "VITE_SENTRY_DSN": _presence_status("VITE_SENTRY_DSN"),
        "VITE_POSTHOG_KEY": _presence_status("VITE_POSTHOG_KEY"),
        "VITE_POSTHOG_HOST": _presence_status("VITE_POSTHOG_HOST", has_default=True),
        "VITE_POSTHOG_ENABLED": _presence_status("VITE_POSTHOG_ENABLED", has_default=True),
    }

    if not any([vite_sb_url, vite_sb_key, vite_ph_key, vite_sentry]):
        return CheckResult(
            service="frontend",
            scope="frontend",
            status="SKIP",
            summary="Nenhuma variável VITE_* no ambiente atual (esperado em ambiente backend-only)",
            env_vars=env_vars,
        )

    details: list[str] = []
    failures: list[str] = []

    if vite_sb_url and vite_sb_key:
        try:
            import httpx

            health_url = f"{vite_sb_url.rstrip('/')}/auth/v1/health"
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(health_url, headers={"apikey": vite_sb_key})
            if 200 <= resp.status_code < 300:
                env_vars["VITE_SUPABASE_URL"] = "OK"
                env_vars["VITE_SUPABASE_ANON_KEY"] = "OK"
                details.append(f"Supabase Auth público OK ({_safe_host(vite_sb_url)})")
            else:
                env_vars["VITE_SUPABASE_URL"] = "FAIL"
                env_vars["VITE_SUPABASE_ANON_KEY"] = "FAIL"
                failures.append(f"Supabase Auth público retornou HTTP {resp.status_code}")
        except Exception as exc:
            env_vars["VITE_SUPABASE_URL"] = "FAIL"
            env_vars["VITE_SUPABASE_ANON_KEY"] = "FAIL"
            failures.append(f"Supabase Auth público inacessível: {type(exc).__name__}")
    elif vite_sb_url or vite_sb_key:
        if not vite_sb_url:
            env_vars["VITE_SUPABASE_URL"] = "FAIL"
        if not vite_sb_key:
            env_vars["VITE_SUPABASE_ANON_KEY"] = "FAIL"
        failures.append("VITE_SUPABASE_URL e VITE_SUPABASE_ANON_KEY devem estar ambas preenchidas.")

    if vite_ph_key:
        parsed_ph = urlparse(vite_ph_host)
        try:
            with socket.create_connection((parsed_ph.hostname, parsed_ph.port or 443), timeout=timeout):
                pass
            env_vars["VITE_POSTHOG_KEY"] = "OK"
            env_vars["VITE_POSTHOG_HOST"] = "OK"
            details.append(f"PostHog host alcançável ({parsed_ph.hostname})")
        except Exception as exc:
            env_vars["VITE_POSTHOG_HOST"] = "FAIL"
            failures.append(f"PostHog host inacessível ({parsed_ph.hostname}): {type(exc).__name__}")

    if vite_sentry:
        parsed_s = urlparse(vite_sentry)
        if (
            "yourserver.io" in vite_sentry.lower()
            or parsed_s.scheme not in ("http", "https")
            or not parsed_s.username
            or not parsed_s.hostname
            or not parsed_s.path.strip("/")
        ):
            env_vars["VITE_SENTRY_DSN"] = "FAIL"
            failures.append("VITE_SENTRY_DSN em formato inválido ou placeholder (yourserver.io).")
        else:
            env_vars["VITE_SENTRY_DSN"] = "OK"
            details.append(f"VITE_SENTRY_DSN válida ({parsed_s.hostname})")

    if failures:
        return CheckResult(
            service="frontend",
            scope="frontend",
            status="FAIL",
            summary=f"Falha em {len(failures)} verificação(ões) de variáveis VITE_*",
            latency_ms=int((time.perf_counter() - start) * 1000),
            env_vars=env_vars,
            details=failures + details,
            blocking=True,
        )

    return CheckResult(
        service="frontend",
        scope="frontend",
        status="OK",
        summary=f"Variáveis VITE_* validadas ({len(details)} item(ns))",
        latency_ms=int((time.perf_counter() - start) * 1000),
        env_vars=env_vars,
        details=details,
    )


BACKEND_CHECKS: dict[str, Callable[[float], CheckResult]] = {
    "settings": check_settings_contract,
    "db": check_database,
    "supabase": check_supabase,
    "redis": check_redis,
    "gemini": check_gemini,
    "resend": check_resend,
    "sentry": check_sentry,
    "whatsapp": check_whatsapp,
    "stripe": check_stripe,
}

FRONTEND_CHECKS: dict[str, Callable[[float], CheckResult]] = {
    "frontend": check_frontend_envs,
}

ALL_CHECKS: dict[str, Callable[[float], CheckResult]] = {
    **BACKEND_CHECKS,
    **FRONTEND_CHECKS,
}


def run_checks(
    *,
    scope: Scope = "all",
    only: list[str] | None = None,
    timeout: float = 8.0,
) -> list[CheckResult]:
    """Executa o conjunto de smoke checks conforme escopo (`all`, `backend`, `frontend`)."""
    if scope == "backend":
        registry = BACKEND_CHECKS
    elif scope == "frontend":
        registry = FRONTEND_CHECKS
    else:
        registry = ALL_CHECKS

    selected = only if only else list(registry.keys())
    return [registry[name](timeout) for name in selected]


def evaluate_blocking_failures(results: list[CheckResult]) -> list[CheckResult]:
    """
    Aplica a política Opção A (2 níveis) para gate de deploy no Render:
    - Serviços críticos (`settings`, `db`, `supabase`, `resend`): bloqueiam em FAIL ou WARN.
    - Serviços opcionais: bloqueiam apenas se `res.blocking` for True (ex.: credencial/formato inválido).
    """
    blockers: list[CheckResult] = []
    for res in results:
        if res.service in CRITICAL_BACKEND_SERVICES:
            if res.status in ("FAIL", "WARN"):
                blockers.append(res)
        elif res.blocking and res.status in ("FAIL", "WARN"):
            blockers.append(res)
    return blockers


def should_run_startup_gate() -> bool:
    """
    Define se o gate de startup deve rodar no boot do FastAPI:
    - Nunca roda em ENV=test.
    - Roda automaticamente em ENV=production (a menos que STARTUP_SMOKE_TEST=false).
    - Em development, só roda se STARTUP_SMOKE_TEST=true.
    """
    env = _resolved_setting("ENV").lower()
    if env == "test":
        return False
    override = _env("STARTUP_SMOKE_TEST").lower()
    if override in ("0", "false", "no", "off"):
        return False
    if override in ("1", "true", "yes", "on"):
        return True
    return env == "production"


def run_backend_startup_gate(timeout: float = 8.0) -> list[CheckResult]:
    """
    Executa o smoke test de backend no startup do FastAPI (Render).
    Levanta RuntimeError se houver qualquer bloqueio pela política Opção A,
    fazendo o Render abortar o deploy e preservar a versão anterior saudável.
    """
    if not should_run_startup_gate():
        logger.info("⏭️ [STARTUP_SMOKE] Gate de startup pulado (ENV=%s).", _env("ENV") or "unset")
        return []

    logger.info("🧪 [STARTUP_SMOKE] Iniciando validação de ambiente backend (scope=backend)...")
    results = run_checks(scope="backend", timeout=timeout)

    for res in results:
        vars_str = ", ".join(f"{k}={v}" for k, v in res.env_vars.items())
        log_msg = f"[STARTUP_SMOKE] {res.status:<4} | {res.service:<11} | {res.summary} | vars: {vars_str}"
        if res.status == "FAIL":
            logger.error(log_msg)
        elif res.status == "WARN":
            logger.warning(log_msg)
        else:
            logger.info(log_msg)

    blockers = evaluate_blocking_failures(results)
    if blockers:
        failed_vars = sorted({
            var
            for res in blockers
            for var, status in res.env_vars.items()
            if status in ("FAIL", "WARN")
        })
        failed_services = ", ".join(f"{r.service}({r.status})" for r in blockers)
        error_msg = (
            f"Startup bloqueado pelo smoke test de ambiente — serviços: [{failed_services}] | "
            f"variáveis: [{', '.join(failed_vars)}]"
        )
        logger.critical("🚨 [STARTUP_SMOKE] %s", error_msg)
        raise RuntimeError(error_msg)

    logger.info("✅ [STARTUP_SMOKE] Gate de backend aprovado. Subindo API.")
    return results
