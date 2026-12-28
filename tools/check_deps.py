#!/usr/bin/env python3
"""
Verifica localmente novas versões ESTÁVEIS de dependências diretas do LicitaDocs
(Backend Python/uv via PyPI e Frontend via npm Registry), sem envolver o GitHub.

Uso:
    uv run python tools/check_deps.py
    uv run python tools/check_deps.py --locked-only
    uv run python tools/check_deps.py --backend-only
    uv run python tools/check_deps.py --frontend-only
    uv run python tools/check_deps.py --all
    uv run python tools/check_deps.py --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PYPROJECT_PATH = ROOT_DIR / "pyproject.toml"
UV_LOCK_PATH = ROOT_DIR / "uv.lock"
FRONTEND_PKG_PATH = ROOT_DIR / "frontend" / "package.json"
FRONTEND_LOCK_PATH = ROOT_DIR / "frontend" / "package-lock.json"

REQUEST_TIMEOUT_SECONDS = 8
MAX_WORKERS = 12

# Pacotes com trava explícita de série no pyproject.toml / dependabot.yml
PINNED_BACKEND_PACKAGES = {
    "sqlalchemy": "travado <2.1 (driver psycopg2 vs psycopg v3)",
    "supabase": "travado <3.0 (aguardando 3.0.0 estável)",
    "httpx": "travado <0.29 (exigência do supabase 2.x)",
}

PRERELEASE_RE = re.compile(r"(?:a|b|rc|alpha|beta|dev|pre|canary|next|nightly)\d*", re.IGNORECASE)
SEMVER_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?$")
PEP508_NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")


@dataclass
class DependencyCheck:
    ecosystem: str
    name: str
    section: str
    specifier: str
    current: str
    latest_stable: str
    update_kind: str  # "up-to-date" | "patch" | "minor" | "major" | "error"
    locked_reason: str | None = None
    error: str | None = None


def normalize_py_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def is_stable_version(version: str) -> bool:
    if "-" in version or "+" in version:
        return False
    if PRERELEASE_RE.search(version):
        return False
    return bool(SEMVER_RE.match(version.strip()))


def parse_version_tuple(version: str) -> tuple[int, ...]:
    cleaned = version.strip().lstrip("v^~>=<")
    match = SEMVER_RE.match(cleaned)
    if not match:
        nums = re.findall(r"\d+", cleaned)
        return tuple(int(n) for n in nums[:4]) if nums else (0,)
    return tuple(int(g) for g in match.groups() if g is not None)


def classify_update(current: str, latest: str) -> str:
    cur_t = parse_version_tuple(current)
    lat_t = parse_version_tuple(latest)
    max_len = max(len(cur_t), len(lat_t), 3)
    cur_p = cur_t + (0,) * (max_len - len(cur_t))
    lat_p = lat_t + (0,) * (max_len - len(lat_t))

    if lat_p <= cur_p:
        return "up-to-date"
    if lat_p[0] > cur_p[0]:
        return "major"
    if lat_p[1] > cur_p[1]:
        return "minor"
    return "patch"


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "licitadocs-check-deps/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_pypi_latest_stable(pkg_name: str) -> str:
    url = f"https://pypi.org/pypi/{urllib.parse.quote(pkg_name)}/json"
    data = fetch_json(url)
    info_version = str(data.get("info", {}).get("version", "")).strip()
    if info_version and is_stable_version(info_version):
        return info_version

    releases = data.get("releases", {})
    stable_versions = [
        ver
        for ver, files in releases.items()
        if files and is_stable_version(ver) and not all(f.get("yanked") for f in files)
    ]
    if not stable_versions:
        return info_version or "unknown"
    return max(stable_versions, key=parse_version_tuple)


def fetch_npm_latest_stable(pkg_name: str) -> str:
    encoded = urllib.parse.quote(pkg_name, safe="@")
    url = f"https://registry.npmjs.org/{encoded}/latest"
    data = fetch_json(url)
    latest = str(data.get("version", "")).strip()
    if latest and is_stable_version(latest):
        return latest

    # Fallback: busca dist-tags / versions se latest não for estável
    full_data = fetch_json(f"https://registry.npmjs.org/{encoded}")
    versions = [v for v in full_data.get("versions", {}) if is_stable_version(v)]
    if not versions:
        return latest or "unknown"
    return max(versions, key=parse_version_tuple)


def load_uv_lock_versions() -> dict[str, str]:
    if not UV_LOCK_PATH.exists():
        return {}
    data = tomllib.loads(UV_LOCK_PATH.read_text(encoding="utf-8"))
    versions: dict[str, str] = {}
    for pkg in data.get("package", []):
        name = pkg.get("name")
        version = pkg.get("version")
        if name and version:
            versions[normalize_py_name(name)] = str(version)
    return versions


def collect_backend_targets() -> list[tuple[str, str, str, str]]:
    if not PYPROJECT_PATH.exists():
        return []
    pyproject = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    lock_versions = load_uv_lock_versions()

    raw_entries: list[tuple[str, str]] = []
    for dep in pyproject.get("project", {}).get("dependencies", []):
        raw_entries.append(("dependencies", dep))
    for group_name, deps in pyproject.get("dependency-groups", {}).items():
        for dep in deps:
            raw_entries.append((f"dev:{group_name}", dep))

    targets: list[tuple[str, str, str, str]] = []
    for section, raw in raw_entries:
        match = PEP508_NAME_RE.match(raw.strip())
        if not match:
            continue
        name = match.group(1)
        norm = normalize_py_name(name)
        current = lock_versions.get(norm, "unknown")
        targets.append((name, section, raw.strip(), current))
    return targets


def load_npm_lock_versions() -> dict[str, str]:
    if not FRONTEND_LOCK_PATH.exists():
        return {}
    lock = json.loads(FRONTEND_LOCK_PATH.read_text(encoding="utf-8"))
    versions: dict[str, str] = {}
    for pkg_path, meta in lock.get("packages", {}).items():
        if pkg_path.startswith("node_modules/") and pkg_path.count("node_modules/") == 1:
            name = pkg_path[len("node_modules/") :]
            if "version" in meta:
                versions[name] = str(meta["version"])
    return versions


def collect_frontend_targets() -> list[tuple[str, str, str, str]]:
    if not FRONTEND_PKG_PATH.exists():
        return []
    pkg_json = json.loads(FRONTEND_PKG_PATH.read_text(encoding="utf-8"))
    lock_versions = load_npm_lock_versions()

    targets: list[tuple[str, str, str, str]] = []
    for section in ("dependencies", "devDependencies"):
        for name, spec in pkg_json.get(section, {}).items():
            current = lock_versions.get(name) or str(spec).lstrip("^~>=< ")
            targets.append((name, section, str(spec), current))
    return targets


def check_one_backend(item: tuple[str, str, str, str]) -> DependencyCheck:
    name, section, spec, current = item
    norm = normalize_py_name(name)
    try:
        latest = fetch_pypi_latest_stable(name)
        kind = classify_update(current, latest) if current != "unknown" else "error"
        reason = PINNED_BACKEND_PACKAGES.get(norm)
        if not reason and kind == "major":
            reason = "semver-major ignorado no dependabot.yml"
        return DependencyCheck(
            ecosystem="backend",
            name=name,
            section=section,
            specifier=spec,
            current=current,
            latest_stable=latest,
            update_kind=kind,
            locked_reason=reason,
        )
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        return DependencyCheck(
            ecosystem="backend",
            name=name,
            section=section,
            specifier=spec,
            current=current,
            latest_stable="?",
            update_kind="error",
            error=str(exc),
        )


def check_one_frontend(item: tuple[str, str, str, str]) -> DependencyCheck:
    name, section, spec, current = item
    try:
        latest = fetch_npm_latest_stable(name)
        kind = classify_update(current, latest) if current != "unknown" else "error"
        reason = "semver-major ignorado no dependabot.yml" if kind == "major" else None
        return DependencyCheck(
            ecosystem="frontend",
            name=name,
            section=section,
            specifier=spec,
            current=current,
            latest_stable=latest,
            update_kind=kind,
            locked_reason=reason,
        )
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        return DependencyCheck(
            ecosystem="frontend",
            name=name,
            section=section,
            specifier=spec,
            current=current,
            latest_stable="?",
            update_kind="error",
            error=str(exc),
        )


def print_table(title: str, items: list[DependencyCheck], show_all: bool, locked_only: bool) -> list[DependencyCheck]:
    filtered = []
    for item in items:
        if locked_only:
            if item.update_kind != "up-to-date" and item.locked_reason:
                filtered.append(item)
        elif show_all or item.update_kind != "up-to-date":
            filtered.append(item)

    filtered.sort(key=lambda x: (x.update_kind != "major", x.locked_reason is None, x.name.lower()))

    print(f"\n=== {title} ({len(filtered)} exibidos / {len(items)} verificados) ===")
    if not filtered:
        print("  Tudo em dia (nenhuma atualização estável pendente neste filtro).")
        return []

    print(f"  {'Pacote':<30} {'Atual':<12} {'Estável':<12} {'Tipo':<11} {'Observação'}")
    print(f"  {'-' * 30} {'-' * 12} {'-' * 12} {'-' * 11} {'-' * 40}")
    for item in filtered:
        if item.update_kind == "error":
            tag = "ERRO"
            note = item.error or "falha na consulta"
        elif item.update_kind == "up-to-date":
            tag = "ok"
            note = item.locked_reason or ""
        elif item.locked_reason:
            tag = f"LOCK:{item.update_kind}"
            note = item.locked_reason
        else:
            tag = item.update_kind
            note = "pronto para minor/patch"
        print(f"  {item.name:<30} {item.current:<12} {item.latest_stable:<12} {tag:<11} {note}")

    return filtered


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verifica versões estáveis disponíveis no PyPI e npm para o LicitaDocs."
    )
    parser.add_argument("--all", action="store_true", help="Exibe também pacotes já atualizados.")
    parser.add_argument(
        "--locked-only",
        action="store_true",
        help="Exibe apenas pacotes travados/major com nova versão estável disponível.",
    )
    parser.add_argument("--backend-only", action="store_true", help="Verifica apenas backend (PyPI).")
    parser.add_argument("--frontend-only", action="store_true", help="Verifica apenas frontend (npm).")
    parser.add_argument("--json", action="store_true", help="Imprime resultado em JSON.")
    args = parser.parse_args()

    backend_targets = [] if args.frontend_only else collect_backend_targets()
    frontend_targets = [] if args.backend_only else collect_frontend_targets()

    backend_results: list[DependencyCheck] = []
    frontend_results: list[DependencyCheck] = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(check_one_backend, t): "backend" for t in backend_targets}
        for t in frontend_targets:
            futures[executor.submit(check_one_frontend, t)] = "frontend"

        for future in as_completed(futures):
            result = future.result()
            if futures[future] == "backend":
                backend_results.append(result)
            else:
                frontend_results.append(result)

    if args.json:
        payload = {
            "backend": [asdict(r) for r in sorted(backend_results, key=lambda x: x.name.lower())],
            "frontend": [asdict(r) for r in sorted(frontend_results, key=lambda x: x.name.lower())],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    shown_backend: list[DependencyCheck] = []
    shown_frontend: list[DependencyCheck] = []

    if not args.frontend_only:
        shown_backend = print_table("Backend (Python / PyPI)", backend_results, args.all, args.locked_only)
    if not args.backend_only:
        shown_frontend = print_table("Frontend (Node / npm)", frontend_results, args.all, args.locked_only)

    locked_upgrades = [
        item
        for item in (shown_backend + shown_frontend)
        if item.update_kind != "up-to-date" and item.locked_reason
    ]
    if locked_upgrades:
        names = ", ".join(f"{i.name} ({i.current} -> {i.latest_stable})" for i in locked_upgrades[:8])
        print("\nDica Context7:")
        print(
            "  Para planejar upgrades travados/major com segurança, peça ao agente para consultar "
            "breaking changes via Context7 para:"
        )
        print(f"  {names}")

    has_errors = any(r.update_kind == "error" for r in backend_results + frontend_results)
    return 1 if has_errors else 0


if __name__ == "__main__":
    sys.exit(main())
