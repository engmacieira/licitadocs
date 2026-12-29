"""
Testes unitários do smoke test de startup e política de bloqueio (Opção A — 2 níveis).
"""

import pytest

from app.core import startup_checks


def test_should_run_startup_gate_never_runs_in_test(monkeypatch):
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("STARTUP_SMOKE_TEST", "true")
    assert startup_checks.should_run_startup_gate() is False


def test_should_run_startup_gate_defaults_by_env(monkeypatch):
    monkeypatch.delenv("STARTUP_SMOKE_TEST", raising=False)

    monkeypatch.setenv("ENV", "production")
    assert startup_checks.should_run_startup_gate() is True

    monkeypatch.setenv("ENV", "development")
    assert startup_checks.should_run_startup_gate() is False

    monkeypatch.setenv("STARTUP_SMOKE_TEST", "true")
    assert startup_checks.should_run_startup_gate() is True

    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("STARTUP_SMOKE_TEST", "false")
    assert startup_checks.should_run_startup_gate() is False


def test_backend_and_frontend_scopes_are_separated():
    assert "frontend" not in startup_checks.BACKEND_CHECKS
    assert list(startup_checks.FRONTEND_CHECKS.keys()) == ["frontend"]
    for critical in startup_checks.CRITICAL_BACKEND_SERVICES:
        assert critical in startup_checks.BACKEND_CHECKS


def test_option_a_blocks_critical_warn_and_fail():
    results = [
        startup_checks.CheckResult(
            service="supabase",
            scope="backend",
            status="WARN",
            summary="Buckets ausentes",
            env_vars={"SUPABASE_URL": "OK", "SUPABASE_JWT_SECRET": "WARN"},
            blocking=True,
        ),
        startup_checks.CheckResult(
            service="db",
            scope="backend",
            status="FAIL",
            summary="Conexão recusada",
            env_vars={"DATABASE_URL": "FAIL"},
            blocking=True,
        ),
    ]
    blockers = startup_checks.evaluate_blocking_failures(results)
    assert [b.service for b in blockers] == ["supabase", "db"]


def test_option_a_tolerates_transient_optional_warn_but_blocks_invalid_credentials():
    results = [
        startup_checks.CheckResult(
            service="redis",
            scope="backend",
            status="WARN",
            summary="Redis temporariamente inacessível (timeout)",
            env_vars={"REDIS_URL": "WARN"},
            blocking=False,
        ),
        startup_checks.CheckResult(
            service="gemini",
            scope="backend",
            status="FAIL",
            summary="GOOGLE_API_KEY inválida (400)",
            env_vars={"GOOGLE_API_KEY": "FAIL"},
            blocking=True,
        ),
    ]
    blockers = startup_checks.evaluate_blocking_failures(results)
    assert [b.service for b in blockers] == ["gemini"]


def test_run_backend_startup_gate_raises_on_blocker(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("STARTUP_SMOKE_TEST", raising=False)

    fake_results = [
        startup_checks.CheckResult(
            service="resend",
            scope="backend",
            status="WARN",
            summary="Domínio não verificado",
            env_vars={"SMTP_PASSWORD": "OK", "EMAILS_FROM_EMAIL": "WARN"},
            blocking=True,
        ),
    ]
    monkeypatch.setattr(startup_checks, "run_checks", lambda **kwargs: fake_results)

    with pytest.raises(RuntimeError) as exc_info:
        startup_checks.run_backend_startup_gate()

    msg = str(exc_info.value)
    assert "resend(WARN)" in msg
    assert "EMAILS_FROM_EMAIL" in msg


def test_run_backend_startup_gate_passes_when_only_non_blocking_warns(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("STARTUP_SMOKE_TEST", raising=False)

    fake_results = [
        startup_checks.CheckResult(
            service="db",
            scope="backend",
            status="OK",
            summary="OK",
            env_vars={"DATABASE_URL": "OK"},
        ),
        startup_checks.CheckResult(
            service="redis",
            scope="backend",
            status="WARN",
            summary="Timeout transitório",
            env_vars={"REDIS_URL": "WARN"},
            blocking=False,
        ),
    ]
    monkeypatch.setattr(startup_checks, "run_checks", lambda **kwargs: fake_results)

    returned = startup_checks.run_backend_startup_gate()
    assert len(returned) == 2


def test_check_settings_contract_does_not_leak_secret_on_import_validation_error(monkeypatch):
    import sys

    secret_token = "dummy-secret-for-test"

    monkeypatch.setenv("SMTP_PASSWORD", secret_token)
    # Simula erro de ValidationError vindo do import/instanciação de Settings
    monkeypatch.delitem(sys.modules, "app.core.config", raising=False)
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "not_an_int")

    res = startup_checks.check_settings_contract(1.0)
    assert res.status == "FAIL"
    assert res.blocking is True
    joined = " ".join(res.details) + " " + res.summary
    assert secret_token not in joined


def test_check_sentry_and_infinitepay_handle_invalid_port(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://public@example.invalid:bad/1")
    res_sentry = startup_checks.check_sentry(timeout=1.0)
    assert res_sentry.status == "FAIL"
    assert res_sentry.blocking is True

    monkeypatch.setenv("INFINITEPAY_ENABLED", "true")
    monkeypatch.setenv("INFINITEPAY_HANDLE", "licitadocs")
    monkeypatch.setenv("INFINITEPAY_API_URL", "https://api.infinitepay.io:bad")
    res_ip = startup_checks.check_infinitepay(timeout=1.0)
    assert res_ip.status == "FAIL"
    assert res_ip.blocking is True


def test_check_whatsapp_rejects_invalid_url_and_remote_http(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_API_TOKEN", "tok_test_123")

    monkeypatch.setenv("WHATSAPP_API_URL", "not-a-url")
    res_invalid = startup_checks.check_whatsapp(timeout=1.0)
    assert res_invalid.status == "FAIL"
    assert res_invalid.blocking is True

    monkeypatch.setenv("WHATSAPP_API_URL", "http://evolution.remote.example.com")
    res_http = startup_checks.check_whatsapp(timeout=1.0)
    assert res_http.status == "FAIL"
    assert res_http.blocking is True


def test_check_resend_flags_sender_when_no_verified_domains(monkeypatch):
    import httpx

    monkeypatch.setenv("SMTP_PASSWORD", "dummy-test-key")
    monkeypatch.setenv("EMAILS_FROM_EMAIL", "contato@licitadocs.com.br")

    class _FakeResp:
        status_code = 200
        content = b'{"data": []}'

        def json(self):
            return {"data": []}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    res = startup_checks.check_resend(timeout=1.0)
    assert res.status == "WARN"
    assert res.blocking is True
    assert res.env_vars["EMAILS_FROM_EMAIL"] == "WARN"


def test_check_frontend_envs_rejects_sentry_placeholder_and_matches_posthog_precedence(monkeypatch):
    monkeypatch.delenv("VITE_SUPABASE_URL", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_ANON_KEY", raising=False)
    monkeypatch.setenv("VITE_SENTRY_DSN", "https://public@yourserver.io/1")
    monkeypatch.setenv("VITE_POSTHOG_KEY", "")
    monkeypatch.setenv("VITE_PUBLIC_POSTHOG_KEY", "phc_alias_should_be_ignored")

    res = startup_checks.check_frontend_envs(timeout=1.0)
    assert res.status == "FAIL"
    assert res.env_vars["VITE_SENTRY_DSN"] == "FAIL"
    # Como VITE_POSTHOG_KEY="" prevalece sobre o alias (igual ao initPostHog), PostHog não deve ser validado como OK
    assert res.env_vars["VITE_POSTHOG_KEY"] != "OK"


def test_smoke_env_cli_deploy_gate_respects_strict(monkeypatch):
    from tools import smoke_env

    fake_results = [
        startup_checks.CheckResult(
            service="redis",
            scope="backend",
            status="WARN",
            summary="Timeout transitório",
            env_vars={"REDIS_URL": "WARN"},
            blocking=False,
        ),
    ]
    monkeypatch.setattr(smoke_env, "run_checks", lambda **kwargs: fake_results)

    assert smoke_env.main(["--scope", "backend", "--deploy-gate", "--json"]) == 0
    assert smoke_env.main(["--scope", "backend", "--deploy-gate", "--strict", "--json"]) == 1
