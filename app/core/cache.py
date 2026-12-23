"""
Camada central de cache (Upstash Redis) com inicialização lazy e fallback silencioso.

Regras operacionais:
- Se `ENV == "test"` ou `REDIS_URL` estiver vazia/nula, todas as operações são no-op.
- Falhas de conexão, timeouts ou erros de serialização nunca propagam exceções para a requisição.
- Suporta `rediss://` (TLS gerenciado pelo Upstash) sem depender de Docker local.
- Nunca registra `REDIS_URL` nem credenciais em logs.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import redis
from redis.exceptions import RedisError

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

_CACHE_KEY_PREFIX = "licitadocs"
_DEFAULT_SOCKET_TIMEOUT_SECONDS = 2.0

_redis_client: redis.Redis | None = None
_redis_client_url: str | None = None


def reset_cache_client() -> None:
    """Reinicia o cliente Redis em cache local (útil para testes e recarga de config)."""
    global _redis_client, _redis_client_url
    _redis_client = None
    _redis_client_url = None


def _normalized_env(cfg: Settings = settings) -> str:
    return (cfg.ENV or "development").strip().lower() or "development"


def _is_cache_enabled(cfg: Settings = settings) -> bool:
    if _normalized_env(cfg) == "test":
        return False
    return bool((cfg.REDIS_URL or "").strip())


def build_cache_key(
    namespace: str,
    key: str,
    *,
    cfg: Settings = settings,
) -> str:
    """Padroniza chaves no formato `licitadocs:{env}:{namespace}:{key}`."""
    env = _normalized_env(cfg)
    clean_ns = namespace.strip().strip(":")
    clean_key = key.strip().strip(":")
    return f"{_CACHE_KEY_PREFIX}:{env}:{clean_ns}:{clean_key}"


def _get_redis_client(cfg: Settings = settings) -> redis.Redis | None:
    """Inicializa o cliente Redis sob demanda (lazy) com timeouts conservadores."""
    global _redis_client, _redis_client_url

    if not _is_cache_enabled(cfg):
        return None

    redis_url = (cfg.REDIS_URL or "").strip()
    if _redis_client is not None and _redis_client_url == redis_url:
        return _redis_client

    try:
        client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=_DEFAULT_SOCKET_TIMEOUT_SECONDS,
            socket_timeout=_DEFAULT_SOCKET_TIMEOUT_SECONDS,
            retry_on_timeout=False,
        )
        _redis_client = client
        _redis_client_url = redis_url
        return client
    except Exception as exc:
        logger.warning(
            "Cache Redis indisponível na inicialização (fallback silencioso): %s",
            type(exc).__name__,
        )
        return None


def get_cache(
    namespace: str,
    key: str,
    *,
    cfg: Settings = settings,
) -> Any | None:
    """Lê e desserializa JSON do cache. Retorna `None` em miss, modo no-op ou falha."""
    client = _get_redis_client(cfg)
    if client is None:
        return None

    cache_key = build_cache_key(namespace, key, cfg=cfg)
    try:
        raw = client.get(cache_key)
        if raw is None:
            return None
        return json.loads(raw)
    except (RedisError, TimeoutError, OSError, ValueError, TypeError) as exc:
        logger.warning(
            "Falha ao ler cache (key=%s, fallback silencioso): %s",
            cache_key,
            type(exc).__name__,
        )
        return None


def set_cache(
    namespace: str,
    key: str,
    value: Any,
    ttl_seconds: int | None = None,
    *,
    cfg: Settings = settings,
) -> bool:
    """Serializa valor em JSON e grava no Redis com TTL. Ignora falhas silenciosamente."""
    client = _get_redis_client(cfg)
    if client is None:
        return False

    ttl = cfg.REDIS_CACHE_TTL_SECONDS if ttl_seconds is None else ttl_seconds
    if not isinstance(ttl, int) or ttl <= 0:
        logger.warning(
            "TTL inválido para cache (namespace=%s, key=%s, ttl=%r); escrita ignorada.",
            namespace,
            key,
            ttl,
        )
        return False

    cache_key = build_cache_key(namespace, key, cfg=cfg)
    try:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        client.setex(cache_key, ttl, payload)
        return True
    except (RedisError, TimeoutError, OSError, ValueError, TypeError) as exc:
        logger.warning(
            "Falha ao gravar cache (key=%s, fallback silencioso): %s",
            cache_key,
            type(exc).__name__,
        )
        return False


def invalidate_cache(
    namespace: str,
    key: str,
    *,
    cfg: Settings = settings,
) -> bool:
    """Remove uma chave específica do cache. Ignora falhas silenciosamente."""
    client = _get_redis_client(cfg)
    if client is None:
        return False

    cache_key = build_cache_key(namespace, key, cfg=cfg)
    try:
        deleted = client.delete(cache_key)
        return bool(deleted)
    except (RedisError, TimeoutError, OSError) as exc:
        logger.warning(
            "Falha ao invalidar cache (key=%s, fallback silencioso): %s",
            cache_key,
            type(exc).__name__,
        )
        return False


def cache_healthcheck(*, cfg: Settings = settings) -> dict[str, Any]:
    """Diagnóstico seguro da camada de cache (sem expor URL ou credenciais)."""
    env = _normalized_env(cfg)
    if env == "test":
        return {"enabled": False, "healthy": False, "reason": "disabled_in_test"}

    if not (cfg.REDIS_URL or "").strip():
        return {"enabled": False, "healthy": False, "reason": "not_configured"}

    client = _get_redis_client(cfg)
    if client is None:
        return {"enabled": True, "healthy": False, "reason": "client_init_failed"}

    try:
        ok = bool(client.ping())
        return {"enabled": True, "healthy": ok}
    except (RedisError, TimeoutError, OSError) as exc:
        logger.warning(
            "Healthcheck do cache Redis falhou (fallback silencioso): %s",
            type(exc).__name__,
        )
        return {"enabled": True, "healthy": False, "reason": "connection_error"}
