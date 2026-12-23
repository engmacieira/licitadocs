import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.cache import (
    build_cache_key,
    cache_healthcheck,
    get_cache,
    invalidate_cache,
    reset_cache_client,
    set_cache,
)
from app.core.config import Settings, settings
from app.routers.document_router import (
    CATALOG_CACHE_NAMESPACE,
    CATALOG_DOCUMENT_TYPES_KEY,
    get_document_types_catalog,
)


@pytest.fixture(autouse=True)
def _reset_lazy_redis_client():
    reset_cache_client()
    yield
    reset_cache_client()


def _make_settings(**overrides):
    defaults = {
        "ENV": "production",
        "REDIS_URL": "rediss://default:secret-token@example.upstash.io:6379",
        "REDIS_CACHE_TTL_SECONDS": 300,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_pytest_isolates_redis_url_from_real_environment():
    assert os.getenv("REDIS_URL") is None
    assert settings.ENV == "test"
    assert settings.REDIS_URL is None


def test_settings_validates_redis_cache_ttl_bounds():
    base_kwargs = {
        "ENV": "development",
        "FRONTEND_URL": "http://localhost:5173",
        "CORS_ORIGINS": "http://localhost:5173",
        "DATABASE_URL": "postgresql://user:pass@localhost:5432/licitadocs",
        "SECRET_KEY": "secret",
        "ALGORITHM": "HS256",
        "ACCESS_TOKEN_EXPIRE_MINUTES": 30,
        "RESET_TOKEN_EXPIRE_MINUTES": 15,
        "EMAILS_FROM_NAME": "LicitaDocs",
    }

    valid = Settings(**base_kwargs, REDIS_URL="rediss://default:tok@host:6379", REDIS_CACHE_TTL_SECONDS=120)
    assert valid.REDIS_CACHE_TTL_SECONDS == 120

    with pytest.raises(ValidationError):
        Settings(**base_kwargs, REDIS_CACHE_TTL_SECONDS=0)

    with pytest.raises(ValidationError):
        Settings(**base_kwargs, REDIS_CACHE_TTL_SECONDS=-10)

    with pytest.raises(ValidationError):
        Settings(**base_kwargs, REDIS_CACHE_TTL_SECONDS=100_000)


def test_build_cache_key_uses_standard_namespace():
    cfg = _make_settings(ENV="production")
    assert build_cache_key("catalog", "document_types", cfg=cfg) == "licitadocs:production:catalog:document_types"
    assert build_cache_key(" :catalog: ", " :document_types: ", cfg=cfg) == "licitadocs:production:catalog:document_types"


def test_cache_is_noop_when_redis_url_is_missing_or_blank():
    for empty_url in (None, "", "   "):
        cfg = _make_settings(ENV="production", REDIS_URL=empty_url)
        with patch("app.core.cache.redis.Redis.from_url") as mock_from_url:
            assert get_cache("catalog", "document_types", cfg=cfg) is None
            assert set_cache("catalog", "document_types", [{"id": "1"}], cfg=cfg) is False
            assert invalidate_cache("catalog", "document_types", cfg=cfg) is False
            assert cache_healthcheck(cfg=cfg) == {
                "enabled": False,
                "healthy": False,
                "reason": "not_configured",
            }
            mock_from_url.assert_not_called()


def test_cache_is_noop_when_env_is_test_even_with_redis_url():
    cfg = _make_settings(
        ENV="test",
        REDIS_URL="rediss://default:secret-token@example.upstash.io:6379",
    )
    with patch("app.core.cache.redis.Redis.from_url") as mock_from_url:
        assert get_cache("catalog", "document_types", cfg=cfg) is None
        assert set_cache("catalog", "document_types", {"ok": True}, cfg=cfg) is False
        assert invalidate_cache("catalog", "document_types", cfg=cfg) is False
        assert cache_healthcheck(cfg=cfg) == {
            "enabled": False,
            "healthy": False,
            "reason": "disabled_in_test",
        }
        mock_from_url.assert_not_called()


def test_cache_hit_miss_set_and_invalidate_with_mocked_client():
    cfg = _make_settings(ENV="development", REDIS_CACHE_TTL_SECONDS=180)
    mock_client = MagicMock()
    store: dict[str, str] = {}

    def _fake_get(key: str):
        return store.get(key)

    def _fake_setex(key: str, ttl: int, value: str):
        store[key] = value
        return True

    def _fake_delete(key: str):
        return 1 if store.pop(key, None) is not None else 0

    mock_client.get.side_effect = _fake_get
    mock_client.setex.side_effect = _fake_setex
    mock_client.delete.side_effect = _fake_delete
    mock_client.ping.return_value = True

    with patch("app.core.cache.redis.Redis.from_url", return_value=mock_client) as mock_from_url:
        # Miss inicial
        assert get_cache("catalog", "document_types", cfg=cfg) is None

        # Gravação com TTL padrão
        payload = [{"id": "cat-1", "name": "Fiscal", "types": []}]
        assert set_cache("catalog", "document_types", payload, cfg=cfg) is True

        expected_key = "licitadocs:development:catalog:document_types"
        mock_client.setex.assert_called_once_with(
            expected_key,
            180,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        )

        # Hit subsequente
        assert get_cache("catalog", "document_types", cfg=cfg) == payload

        # Healthcheck positivo
        assert cache_healthcheck(cfg=cfg) == {"enabled": True, "healthy": True}

        # Invalidação de chave existente e subsequente miss
        assert invalidate_cache("catalog", "document_types", cfg=cfg) is True
        assert get_cache("catalog", "document_types", cfg=cfg) is None
        assert invalidate_cache("catalog", "document_types", cfg=cfg) is False

        # Inicialização lazy reutilizou o mesmo cliente
        mock_from_url.assert_called_once()


def test_cache_silent_fallback_on_connection_and_timeout_errors():
    cfg = _make_settings(ENV="production")
    mock_client = MagicMock()
    mock_client.get.side_effect = RedisTimeoutError("read timed out")
    mock_client.setex.side_effect = RedisConnectionError("connection refused")
    mock_client.delete.side_effect = TimeoutError("socket timeout")
    mock_client.ping.side_effect = RedisConnectionError("connection refused")

    with patch("app.core.cache.redis.Redis.from_url", return_value=mock_client):
        assert get_cache("catalog", "document_types", cfg=cfg) is None
        assert set_cache("catalog", "document_types", {"a": 1}, ttl_seconds=60, cfg=cfg) is False
        assert invalidate_cache("catalog", "document_types", cfg=cfg) is False
        assert cache_healthcheck(cfg=cfg) == {
            "enabled": True,
            "healthy": False,
            "reason": "connection_error",
        }


def test_cache_silent_fallback_when_client_initialization_fails():
    cfg = _make_settings(ENV="production", REDIS_URL="rediss://invalid-endpoint")
    with patch("app.core.cache.redis.Redis.from_url", side_effect=ValueError("invalid url")):
        assert get_cache("catalog", "document_types", cfg=cfg) is None
        assert set_cache("catalog", "document_types", {"a": 1}, cfg=cfg) is False
        assert invalidate_cache("catalog", "document_types", cfg=cfg) is False
        assert cache_healthcheck(cfg=cfg) == {
            "enabled": True,
            "healthy": False,
            "reason": "client_init_failed",
        }


def test_cache_handles_corrupted_json_and_unserializable_values_silently():
    cfg = _make_settings(ENV="production")
    mock_client = MagicMock()
    mock_client.get.return_value = "{not-valid-json"

    with patch("app.core.cache.redis.Redis.from_url", return_value=mock_client):
        assert get_cache("catalog", "document_types", cfg=cfg) is None
        assert set_cache("catalog", "document_types", {1, 2, 3}, cfg=cfg) is False
        assert set_cache("catalog", "document_types", {"ok": True}, ttl_seconds=0, cfg=cfg) is False


def test_document_types_catalog_endpoint_uses_cache_on_hit_and_populates_on_miss():
    cached_payload = [
        {"id": "cat-1", "name": "Fiscal", "slug": "fiscal", "order": 1, "types": []}
    ]
    fake_db = MagicMock()

    with (
        patch("app.routers.document_router.get_cache", return_value=cached_payload) as mock_get,
        patch("app.routers.document_router.DocumentRepository.get_all_categories_with_types") as mock_repo,
        patch("app.routers.document_router.set_cache") as mock_set,
    ):
        result = get_document_types_catalog(db=fake_db)
        assert result == cached_payload
        mock_get.assert_called_once_with(CATALOG_CACHE_NAMESPACE, CATALOG_DOCUMENT_TYPES_KEY)
        mock_repo.assert_not_called()
        mock_set.assert_not_called()

    fake_category = SimpleNamespace(
        id="cat-2",
        name="Jurídica",
        slug="juridica",
        order=2,
        types=[],
    )
    with (
        patch("app.routers.document_router.get_cache", return_value=None) as mock_get,
        patch(
            "app.routers.document_router.DocumentRepository.get_all_categories_with_types",
            return_value=[fake_category],
        ) as mock_repo,
        patch("app.routers.document_router.set_cache") as mock_set,
    ):
        result = get_document_types_catalog(db=fake_db)
        assert result == [
            {"id": "cat-2", "name": "Jurídica", "slug": "juridica", "order": 2, "types": []}
        ]
        mock_get.assert_called_once_with(CATALOG_CACHE_NAMESPACE, CATALOG_DOCUMENT_TYPES_KEY)
        mock_repo.assert_called_once_with(fake_db)
        mock_set.assert_called_once_with(
            CATALOG_CACHE_NAMESPACE,
            CATALOG_DOCUMENT_TYPES_KEY,
            result,
            ttl_seconds=settings.REDIS_CACHE_TTL_SECONDS,
        )
