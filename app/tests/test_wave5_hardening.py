"""
Testes de regressão de segurança — Onda 5 (#121):
Autoescape HTML em e-mails Jinja2, proteção contra vazamento de PII em locals do Sentry
e validação de transporte HTTPS no WhatsApp + consistência com Settings em startup_checks.
"""

from unittest.mock import MagicMock, patch
import pytest

from app.core.config import Settings
from app.core.sentry import REDACTED, init_sentry, sanitize_sentry_event
from app.core.startup_checks import check_whatsapp, should_run_startup_gate
from app.services.email_service import template_env
from app.services.whatsapp_service import WhatsAppService


def test_email_template_autoescapes_company_name_html():
    """Garante que tags HTML/links em company_name sejam escapados no alerta administrativo."""
    template = template_env.get_template("send_new_company_alert.html")
    malicious_name = '<a href="https://evil.example">Clique aqui</a><script>alert(1)</script>'

    rendered = template.render(company_name=malicious_name)

    assert '<a href="https://evil.example">' not in rendered
    assert "<script>alert(1)</script>" not in rendered
    assert "&lt;a href=&#34;https://evil.example&#34;&gt;" in rendered or "&lt;a href=&quot;https://evil.example&quot;&gt;" in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered


def test_sentry_disables_local_variables_and_scrubs_frame_vars(monkeypatch):
    """Garante include_local_variables=False no init_sentry e sanitização de frame.vars no before_send."""
    monkeypatch.setenv("ENV", "production")

    cfg = Settings(
        DATABASE_URL="postgresql://user:pass@localhost:5432/db",
        ENV="production",
        SENTRY_DSN="https://public@o1.ingest.sentry.io/1",
    )

    with patch("app.core.sentry.sentry_sdk.init") as mock_init:
        assert init_sentry(cfg) is True
        mock_init.assert_called_once()
        _, kwargs = mock_init.call_args
        assert kwargs["include_local_variables"] is False
        assert kwargs["send_default_pii"] is False

    event = {
        "exception": {
            "values": [
                {
                    "value": "Erro com CPF 123.456.789-00",
                    "stacktrace": {
                        "frames": [
                            {
                                "filename": "app/routers/auth_router.py",
                                "vars": {
                                    "cpf": "12345678900",
                                    "cnpj": "12345678000199",
                                    "notes": "Doc 12.345.678/0001-99",
                                },
                            }
                        ]
                    },
                }
            ]
        }
    }

    sanitized = sanitize_sentry_event(event, {})
    assert sanitized is not None
    frame_vars = sanitized["exception"]["values"][0]["stacktrace"]["frames"][0]["vars"]
    assert frame_vars["cpf"] == REDACTED
    assert frame_vars["cnpj"] == REDACTED
    assert "12.345.678/0001-99" not in frame_vars["notes"]


@pytest.mark.asyncio
async def test_whatsapp_service_blocks_remote_http_before_sending_credentials(monkeypatch):
    """URLs remotas sem HTTPS devem ser bloqueadas antes de enviar apikey/Authorization."""
    from app.core.config import settings as runtime_settings

    monkeypatch.setattr(runtime_settings, "ENV", "production")
    monkeypatch.setattr(runtime_settings, "WHATSAPP_ENABLED", True)
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_URL", "http://evolution.remote.example")
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_TOKEN", "secret-token")

    mock_client = MagicMock()
    with patch("app.services.whatsapp_service.httpx.AsyncClient", mock_client):
        result = await WhatsAppService.send_message("31999998888", "Alerta teste")

    assert result is False
    mock_client.assert_not_called()


@pytest.mark.asyncio
async def test_whatsapp_service_returns_false_on_malformed_url(monkeypatch):
    """URL malformada (ex.: IPv6 sem colchete) deve retornar False sem lançar ValueError."""
    from app.core.config import settings as runtime_settings

    monkeypatch.setattr(runtime_settings, "ENV", "production")
    monkeypatch.setattr(runtime_settings, "WHATSAPP_ENABLED", True)
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_URL", "https://[::1")
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_TOKEN", "secret-token")

    result = await WhatsAppService.send_message("31999998888", "Alerta teste")
    assert result is False


def test_startup_checks_use_resolved_settings_when_env_missing(monkeypatch):
    """startup_checks deve respeitar Settings resolvido (ex.: .env) quando os.environ está vazio."""
    from app.core.config import settings as runtime_settings

    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("STARTUP_SMOKE_TEST", raising=False)
    monkeypatch.setattr(runtime_settings, "ENV", "production")
    assert should_run_startup_gate() is True

    monkeypatch.delenv("WHATSAPP_ENABLED", raising=False)
    monkeypatch.delenv("WHATSAPP_API_URL", raising=False)
    monkeypatch.delenv("WHATSAPP_API_TOKEN", raising=False)
    monkeypatch.setattr(runtime_settings, "WHATSAPP_ENABLED", True)
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_URL", "http://remote.whatsapp.example")
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_TOKEN", "secret-token")

    res = check_whatsapp(timeout=1.0)
    assert res.status == "FAIL"
    assert res.blocking is True

    # URL malformada (ex.: IPv6 sem colchete) via Settings não deve lançar ValueError
    monkeypatch.setattr(runtime_settings, "WHATSAPP_API_URL", "https://[::1")
    res_malformed = check_whatsapp(timeout=1.0)
    assert res_malformed.status == "FAIL"
    assert res_malformed.blocking is True


def test_check_database_uses_resolved_settings_with_env_precedence(monkeypatch):
    """check_database deve reconhecer DATABASE_URL vinda de Settings quando ausente em os.environ, preservando precedência de os.environ."""
    from app.core.config import settings as runtime_settings
    from app.core.startup_checks import check_database

    # 1. Ausente em os.environ, presente apenas em Settings (ex.: .env) -> não falha por "não configurada"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(runtime_settings, "DATABASE_URL", "sqlite:///ignored_settings.db")
    res_from_settings = check_database(timeout=1.0)
    assert res_from_settings.status == "FAIL"
    assert "SQLite detectado" in res_from_settings.summary

    # 2. Presente em os.environ -> os.environ tem precedência sobre Settings
    monkeypatch.setattr(runtime_settings, "DATABASE_URL", "postgresql://user:pass@localhost:5432/from_settings")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///from_env.db")
    res_from_env = check_database(timeout=1.0)
    assert res_from_env.status == "FAIL"
    assert "SQLite detectado" in res_from_env.summary

