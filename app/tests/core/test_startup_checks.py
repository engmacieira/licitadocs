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
