"""
Inicialização padronizada e sanitização PII do Sentry no backend (FastAPI).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

import sentry_sdk

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

REDACTED = "[Filtered]"

_SENSITIVE_HEADER_KEYS = frozenset({
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "x-supabase-auth",
})

_SENSITIVE_FIELD_SUBSTRINGS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "cpf",
    "cnpj",
)

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_CPF_FORMATTED_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_CNPJ_FORMATTED_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")


def _is_sensitive_key(key: str) -> bool:
    lowered = key.strip().lower()
    if lowered in _SENSITIVE_HEADER_KEYS or lowered == "rg":
        return True
    return any(sub in lowered for sub in _SENSITIVE_FIELD_SUBSTRINGS)


def _scrub_string(value: str) -> str:
    scrubbed = _BEARER_RE.sub(rf"\1{REDACTED}", value)
    scrubbed = _CPF_FORMATTED_RE.sub(REDACTED, scrubbed)
    scrubbed = _CNPJ_FORMATTED_RE.sub(REDACTED, scrubbed)
    return scrubbed


def _scrub_value(value: Any, *, depth: int = 0) -> Any:
    if depth > 8:
        return value
    if isinstance(value, str):
        return _scrub_string(value)
    if isinstance(value, dict):
        sanitized: dict[Any, Any] = {}
        for k, v in value.items():
            if isinstance(k, str) and _is_sensitive_key(k):
                sanitized[k] = REDACTED
            else:
                sanitized[k] = _scrub_value(v, depth=depth + 1)
        return sanitized
    if isinstance(value, list):
        return [_scrub_value(item, depth=depth + 1) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub_value(item, depth=depth + 1) for item in value)
    return value


def sanitize_sentry_event(event: dict[str, Any], _hint: dict[str, Any]) -> dict[str, Any] | None:
    """Descarta eventos se ENV=test em runtime e remove headers sensíveis, tokens, CPF/CNPJ e PII."""
    if (os.getenv("ENV") or "").strip().lower() == "test":
        return None

    request = event.get("request")
    if isinstance(request, dict):
        if "cookies" in request:
            request["cookies"] = REDACTED
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {
                k: (REDACTED if isinstance(k, str) and k.strip().lower() in _SENSITIVE_HEADER_KEYS else _scrub_value(v))
                for k, v in headers.items()
            }
        if "data" in request:
            request["data"] = _scrub_value(request["data"])
        if "query_string" in request:
            request["query_string"] = _scrub_value(request["query_string"])

    user = event.get("user")
    if isinstance(user, dict):
        for pii_key in ("email", "ip_address", "username"):
            user.pop(pii_key, None)

    for section in ("extra", "contexts", "tags"):
        if section in event:
            event[section] = _scrub_value(event[section])

    breadcrumbs = event.get("breadcrumbs")
    if isinstance(breadcrumbs, dict) and isinstance(breadcrumbs.get("values"), list):
        breadcrumbs["values"] = _scrub_value(breadcrumbs["values"])

    exception = event.get("exception")
    if isinstance(exception, dict) and isinstance(exception.get("values"), list):
        for exc in exception["values"]:
            if isinstance(exc, dict):
                if isinstance(exc.get("value"), str):
                    exc["value"] = _scrub_string(exc["value"])
                stacktrace = exc.get("stacktrace")
                if isinstance(stacktrace, dict) and isinstance(stacktrace.get("frames"), list):
                    for frame in stacktrace["frames"]:
                        if isinstance(frame, dict) and isinstance(frame.get("vars"), dict):
                            frame["vars"] = _scrub_value(frame["vars"])

    threads = event.get("threads")
    if isinstance(threads, dict) and isinstance(threads.get("values"), list):
        for thread in threads["values"]:
            if isinstance(thread, dict):
                stacktrace = thread.get("stacktrace")
                if isinstance(stacktrace, dict) and isinstance(stacktrace.get("frames"), list):
                    for frame in stacktrace["frames"]:
                        if isinstance(frame, dict) and isinstance(frame.get("vars"), dict):
                            frame["vars"] = _scrub_value(frame["vars"])

    return event


def _resolve_sample_rate(configured: float | None, default: float) -> float:
    if configured is None:
        return default
    return max(0.0, min(1.0, float(configured)))


def init_sentry(cfg: Settings = settings) -> bool:
    """
    Inicializa o Sentry SDK somente fora de `ENV=test` e quando há DSN válido.
    Retorna True se inicializado, False caso contrário.
    """
    env = (cfg.ENV or "").strip().lower()
    dsn = (cfg.SENTRY_DSN or "").strip()

    if env == "test" or not dsn or "yourserver.io" in dsn.lower():
        return False

    release = (
        (cfg.SENTRY_RELEASE or "").strip()
        or (cfg.RENDER_GIT_COMMIT or "").strip()
        or None
    )

    default_traces = 0.1 if env == "production" else 0.2
    traces_sample_rate = _resolve_sample_rate(cfg.SENTRY_TRACES_SAMPLE_RATE, default_traces)
    profiles_sample_rate = _resolve_sample_rate(cfg.SENTRY_PROFILES_SAMPLE_RATE, 0.0)

    sentry_sdk.init(
        dsn=dsn,
        environment=env,
        release=release,
        traces_sample_rate=traces_sample_rate,
        profiles_sample_rate=profiles_sample_rate,
        send_default_pii=False,
        include_local_variables=False,
        before_send=sanitize_sentry_event,
    )
    logger.info(
        "Sentry SDK inicializado (env=%s, release=%s, traces=%s, profiles=%s)",
        env,
        release or "unset",
        traces_sample_rate,
        profiles_sample_rate,
    )
    return True
