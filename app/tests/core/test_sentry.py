from types import SimpleNamespace
from unittest.mock import patch

from app.core.sentry import REDACTED, init_sentry, sanitize_sentry_event


def _make_settings(**overrides):
    defaults = {
        "ENV": "development",
        "SENTRY_DSN": None,
        "SENTRY_RELEASE": None,
        "RENDER_GIT_COMMIT": None,
        "SENTRY_TRACES_SAMPLE_RATE": None,
        "SENTRY_PROFILES_SAMPLE_RATE": None,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_init_sentry_skips_when_env_is_test():
    cfg = _make_settings(
        ENV="test",
        SENTRY_DSN="https://key@o12345.ingest.sentry.io/67890",
    )
    with patch("app.core.sentry.sentry_sdk.init") as mock_init:
        assert init_sentry(cfg) is False
        mock_init.assert_not_called()


def test_init_sentry_skips_when_dsn_is_empty_or_placeholder():
    for invalid_dsn in (None, "", "   ", "https://abc@yourserver.io/123"):
        cfg = _make_settings(ENV="production", SENTRY_DSN=invalid_dsn)
        with patch("app.core.sentry.sentry_sdk.init") as mock_init:
            assert init_sentry(cfg) is False
            mock_init.assert_not_called()


def test_init_sentry_uses_conservative_production_defaults_and_render_commit_fallback():
    cfg = _make_settings(
        ENV="production",
        SENTRY_DSN="https://key@o12345.ingest.sentry.io/67890",
        RENDER_GIT_COMMIT="abc123def",
    )
    with patch("app.core.sentry.sentry_sdk.init") as mock_init:
        assert init_sentry(cfg) is True
        mock_init.assert_called_once()
        kwargs = mock_init.call_args.kwargs
        assert kwargs["dsn"] == "https://key@o12345.ingest.sentry.io/67890"
        assert kwargs["environment"] == "production"
        assert kwargs["release"] == "abc123def"
        assert kwargs["traces_sample_rate"] == 0.1
        assert kwargs["profiles_sample_rate"] == 0.0
        assert kwargs["send_default_pii"] is False
        assert kwargs["before_send"] is sanitize_sentry_event


def test_init_sentry_respects_explicit_release_and_sample_rates():
    cfg = _make_settings(
        ENV="production",
        SENTRY_DSN="https://key@o12345.ingest.sentry.io/67890",
        SENTRY_RELEASE="licitadocs@2.1.0",
        RENDER_GIT_COMMIT="abc123def",
        SENTRY_TRACES_SAMPLE_RATE=0.25,
        SENTRY_PROFILES_SAMPLE_RATE=0.05,
    )
    with patch("app.core.sentry.sentry_sdk.init") as mock_init:
        assert init_sentry(cfg) is True
        kwargs = mock_init.call_args.kwargs
        assert kwargs["release"] == "licitadocs@2.1.0"
        assert kwargs["traces_sample_rate"] == 0.25
        assert kwargs["profiles_sample_rate"] == 0.05


def test_sanitize_sentry_event_drops_event_when_env_is_test(monkeypatch):
    monkeypatch.setenv("ENV", "test")
    assert sanitize_sentry_event({"message": "should drop"}, {}) is None


def test_sanitize_sentry_event_redacts_headers_tokens_and_pii(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    event = {
        "request": {
            "cookies": "session=secret-cookie",
            "headers": {
                "Authorization": "Bearer super.secret.jwt",
                "Cookie": "sid=123",
                "User-Agent": "pytest",
            },
            "data": {
                "cpf": "123.456.789-01",
                "cnpj": "12.345.678/0001-90",
                "password": "my-password",
                "note": "Falha para CPF 123.456.789-01 e CNPJ 12.345.678/0001-90 com Bearer tok_123",
            },
        },
        "user": {
            "id": "user-uuid-1",
            "email": "cliente@empresa.com.br",
            "ip_address": "192.168.1.1",
        },
        "exception": {
            "values": [
                {"value": "Erro no token Bearer abc.def.ghi para 123.456.789-01"}
            ]
        },
    }

    sanitized = sanitize_sentry_event(event, {})

    assert sanitized["request"]["cookies"] == REDACTED
    assert sanitized["request"]["headers"]["Authorization"] == REDACTED
    assert sanitized["request"]["headers"]["Cookie"] == REDACTED
    assert sanitized["request"]["headers"]["User-Agent"] == "pytest"
    assert sanitized["request"]["data"]["cpf"] == REDACTED
    assert sanitized["request"]["data"]["cnpj"] == REDACTED
    assert sanitized["request"]["data"]["password"] == REDACTED
    assert "123.456.789-01" not in sanitized["request"]["data"]["note"]
    assert "12.345.678/0001-90" not in sanitized["request"]["data"]["note"]
    assert "tok_123" not in sanitized["request"]["data"]["note"]
    assert sanitized["user"] == {"id": "user-uuid-1"}
    assert "abc.def.ghi" not in sanitized["exception"]["values"][0]["value"]
    assert "123.456.789-01" not in sanitized["exception"]["values"][0]["value"]
