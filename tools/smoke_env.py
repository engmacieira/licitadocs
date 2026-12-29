"""
Smoke Test CLI de Variáveis de Ambiente e Conexões — LicitaDocs.

Reutiliza os checks compartilhados de `app/core/startup_checks.py`, permitindo
auditar tudo (`--scope all`), simular exatamente o gate do Render (`--scope backend`)
ou simular o escopo de variáveis do Frontend (`--scope frontend`).

Uso recomendado (sempre via Doppler + uv):
    doppler run -- uv run python tools/smoke_env.py
    doppler run -c prd -- uv run python tools/smoke_env.py
    doppler run -c prd -- uv run python tools/smoke_env.py --scope backend
    doppler run -c prd -- uv run python tools/smoke_env.py --scope frontend
    doppler run -- uv run python tools/smoke_env.py --only db,supabase,redis,gemini
    doppler run -- uv run python tools/smoke_env.py --strict
    doppler run -- uv run python tools/smoke_env.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

# Garante importação de `app.*` independente do diretório de execução
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.core.startup_checks import (  # noqa: E402
    ALL_CHECKS,
    BACKEND_CHECKS,
    FRONTEND_CHECKS,
    CheckResult,
    Scope,
    Status,
    VarStatus,
    evaluate_blocking_failures,
    run_checks,
)

STATUS_ICON: dict[Status, str] = {
    "OK": "✅ OK  ",
    "WARN": "⚠️ WARN",
    "SKIP": "⏭️ SKIP",
    "FAIL": "❌ FAIL",
}

VAR_STATUS_PRIORITY: dict[VarStatus, int] = {
    "FAIL": 5,
    "WARN": 4,
    "OK": 3,
    "SET": 2,
    "DEFAULT": 1,
    "SKIP": 1,
    "UNSET": 0,
}


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _aggregate_var_statuses(results: list[CheckResult]) -> dict[str, VarStatus]:
    merged: dict[str, VarStatus] = {}
    for res in results:
        for var_name, var_status in res.env_vars.items():
            prev = merged.get(var_name)
            if prev is None or VAR_STATUS_PRIORITY[var_status] > VAR_STATUS_PRIORITY[prev]:
                merged[var_name] = var_status
    return merged


def _format_vars_line(env_vars: dict[str, VarStatus]) -> str:
    return " | ".join(f"{name}={status}" for name, status in env_vars.items())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Smoke test de variáveis de ambiente e conexões do LicitaDocs.",
    )
    parser.add_argument(
        "--scope",
        choices=("all", "backend", "frontend"),
        default="all",
        help="Escopo de validação: all (padrão), backend (Render) ou frontend (Vercel).",
    )
    parser.add_argument(
        "--only",
        type=str,
        default="",
        help=f"Lista separada por vírgula dos checks a executar ({', '.join(ALL_CHECKS.keys())}).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=8.0,
        help="Timeout de rede em segundos por serviço (default: 8.0).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Trata resultados WARN como falha (exit code 1).",
    )
    parser.add_argument(
        "--deploy-gate",
        action="store_true",
        help="Avalia exit code pela política de deploy Opção A (2 níveis, usada no Render).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emite resultado estruturado em JSON.",
    )
    return parser.parse_args(argv)


def _registry_for_scope(scope: Scope) -> dict[str, object]:
    if scope == "backend":
        return BACKEND_CHECKS
    if scope == "frontend":
        return FRONTEND_CHECKS
    return ALL_CHECKS


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scope: Scope = args.scope
    registry = _registry_for_scope(scope)

    selected: list[str] | None = None
    if args.only:
        requested = [item.strip().lower() for item in args.only.split(",") if item.strip()]
        invalid = [item for item in requested if item not in registry]
        if invalid:
            print(
                f"❌ Check(s) desconhecido(s) para scope='{scope}': {', '.join(invalid)}. "
                f"Opções: {', '.join(registry.keys())}",
                file=sys.stderr,
            )
            return 2
        selected = requested

    results = run_checks(scope=scope, only=selected, timeout=args.timeout)

    counts = {
        "OK": sum(1 for r in results if r.status == "OK"),
        "WARN": sum(1 for r in results if r.status == "WARN"),
        "SKIP": sum(1 for r in results if r.status == "SKIP"),
        "FAIL": sum(1 for r in results if r.status == "FAIL"),
    }
    var_summary = _aggregate_var_statuses(results)
    blockers = evaluate_blocking_failures(results)

    if args.deploy_gate:
        has_failure = len(blockers) > 0 or (args.strict and counts["WARN"] > 0)
    else:
        has_failure = counts["FAIL"] > 0 or (args.strict and counts["WARN"] > 0)

    if args.as_json:
        payload = {
            "env": _env("ENV") or "(unset)",
            "scope": scope,
            "ok": not has_failure,
            "summary": counts,
            "deploy_blockers": [r.service for r in blockers],
            "variables": var_summary,
            "results": [asdict(r) for r in results],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if has_failure else 0

    print("\n🧪 LicitaDocs — Smoke Test de Ambiente & Conexões")
    print("=" * 80)
    print(
        f"Ambiente (ENV): {_env('ENV') or '(não definido)'} | "
        f"Scope: {scope} | Timeout: {args.timeout:.1f}s"
    )
    print("-" * 80)
    for res in results:
        latency = f" [{res.latency_ms}ms]" if res.latency_ms is not None else ""
        print(f"{STATUS_ICON[res.status]} | {res.service:<12} | {res.summary}{latency}")
        if res.env_vars:
            branch = "├─" if res.details else "└─"
            print(f"        | {'':<12} | {branch} vars: {_format_vars_line(res.env_vars)}")
        for idx, detail in enumerate(res.details):
            branch = "└─" if idx == len(res.details) - 1 else "├─"
            print(f"        | {'':<12} | {branch} {detail}")
    print("-" * 80)
    print(
        f"Resumo: {counts['OK']} OK | {counts['WARN']} WARN | {counts['SKIP']} SKIP | {counts['FAIL']} FAIL"
    )

    failed_vars = [k for k, v in var_summary.items() if v == "FAIL"]
    warn_vars = [k for k, v in var_summary.items() if v == "WARN"]
    ok_vars = [k for k, v in var_summary.items() if v == "OK"]
    unset_vars = [k for k, v in var_summary.items() if v == "UNSET"]

    print("-" * 80)
    print("📋 Resumo por Variável:")
    if ok_vars:
        print(f"  ✅ Conectadas/Válidas : {', '.join(ok_vars)}")
    if warn_vars:
        print(f"  ⚠️ Com alerta         : {', '.join(warn_vars)}")
    if failed_vars:
        print(f"  ❌ Falharam           : {', '.join(failed_vars)}")
    if unset_vars:
        print(f"  ⏭️ Não configuradas   : {', '.join(unset_vars)}")
    if args.deploy_gate:
        gate_label = (
            f"BLOQUEADO ({', '.join(r.service for r in blockers)})"
            if blockers
            else "APROVADO"
        )
        print(f"  🚦 Deploy Gate (Opção A): {gate_label}")
    print("=" * 80)

    return 1 if has_failure else 0


if __name__ == "__main__":
    raise SystemExit(main())
