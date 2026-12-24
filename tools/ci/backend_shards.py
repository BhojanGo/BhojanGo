"""Which backend integration tests a change needs, and how to split them into balanced shards.

The slow part of backend CI is backend/core_api/integration (about 80 files, ~40 minutes in one job). This
script decides, from the changed paths, whether to run all of it or only the files that can be affected, and
splits the chosen files into shards that run as parallel jobs (each with its own Postgres and Redis).

    python tools/ci/backend_shards.py --base origin/dev --shards 8          # a pull request
    python tools/ci/backend_shards.py --full --shards 8                     # push to dev, nightly, manual

Prints JSON: {"mode": "full"|"selected", "reason": "...", "count": N, "shards": [{"id": 1, "files": "a b"}, ...]}.

Rules (when unsure, run everything):
  - A change under backend/core_api/modules/<X>/ (not its tests) runs the integration files that import
    <X> or any module that depends on <X>, plus the route access sweep.
  - A changed integration test file runs itself.
  - Changed module unit tests need no integration run (the unit job always runs every unit test).
  - Anything else (shared code, core_api/*.py, migrations, conftest, requirements, tools, infra, Makefile,
    workflows, files this script cannot place) runs the full integration suite.

    python tools/ci/backend_shards_test.py
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
INTEGRATION = "backend/core_api/integration"
MODULES = "backend/core_api/modules"
ALWAYS_WITH_SELECTION = ["test_zz_access_sweep.py"]  # sweeps every route: cheap insurance for any module change
SKIP = {"__init__.py", "conftest.py", "mock_webhook.py"}
OWN_STEP = "test_markets_only_seed.py"  # runs in the Migrations job on its own database, never in a shard


def integration_files(root: Path = ROOT) -> list[str]:
    folder = root / INTEGRATION
    return sorted(p.name for p in folder.glob("test_*.py") if p.name != OWN_STEP)


def module_names(root: Path = ROOT) -> list[str]:
    return sorted(p.name for p in (root / MODULES).iterdir() if p.is_dir() and not p.name.startswith("_"))


def _imports(text: str) -> set[str]:
    return set(re.findall(r"core_api\.modules\.([a-z_]+)", text)) | set(re.findall(r"modules/([a-z_]+)/", text))


def dependents(changed: set[str], root: Path = ROOT) -> set[str]:
    """The changed modules plus every module that (transitively) imports one of them."""
    graph: dict[str, set[str]] = {}
    for name in module_names(root):
        used: set[str] = set()
        for py in (root / MODULES / name).rglob("*.py"):
            if "tests" in py.relative_to(root / MODULES / name).parts:
                continue
            used |= _imports(py.read_text(encoding="utf-8", errors="ignore"))
        graph[name] = used - {name}
    result = set(changed)
    grew = True
    while grew:
        grew = False
        for name, used in graph.items():
            if name not in result and used & result:
                result.add(name)
                grew = True
    return result


def select(changed_paths: list[str], root: Path = ROOT) -> tuple[str, str, list[str]]:
    """Returns (mode, reason, files). files is only meaningful for mode "selected"."""
    all_files = integration_files(root)
    modules = set(module_names(root))
    touched_modules: set[str] = set()
    touched_tests: set[str] = set()
    for path in changed_paths:
        path = path.strip().replace("\\", "/")
        if not path:
            continue
        if path.startswith(INTEGRATION + "/"):
            name = path.rsplit("/", 1)[1]
            if name == OWN_STEP:
                continue  # the Migrations job always runs it
            if name in all_files:
                touched_tests.add(name)
                continue
            if name in SKIP or name.startswith("test_"):  # shared fixtures, or a deleted test: be safe
                return "full", f"{path} is shared by the integration tests", all_files
            return "full", f"unplaced file {path}", all_files
        if path.startswith(MODULES + "/"):
            parts = path[len(MODULES) + 1 :].split("/")
            if parts[0] in modules and len(parts) > 1:
                if "tests" in parts[1:-1] or (parts[1] == "tests"):
                    continue  # unit tests: the unit job runs them all
                touched_modules.add(parts[0])
                continue
            return "full", f"unplaced file {path}", all_files
        if path.startswith("backend/core_api/tests/") or re.match(r"backend/(realtime|worker)/tests/", path):
            continue  # unit tests only
        return "full", f"{path} is shared code or config", all_files
    chosen: set[str] = set(touched_tests)
    if touched_modules:
        affected = dependents(touched_modules, root)
        for name in all_files:
            text = (root / INTEGRATION / name).read_text(encoding="utf-8", errors="ignore")
            if _imports(text) & affected:
                chosen.add(name)
        chosen |= {n for n in ALWAYS_WITH_SELECTION if n in all_files}
    reason = f"modules {sorted(touched_modules)}, tests {sorted(touched_tests)}" if chosen else "no integration test is affected"
    return "selected", reason, sorted(chosen)


def weights(files: list[str], root: Path = ROOT) -> dict[str, float]:
    """Seconds a file took in CI (backend_durations.json, from a real run); file size for a file not in it."""
    known = json.loads((root / "tools" / "ci" / "backend_durations.json").read_text()) if (root / "tools" / "ci" / "backend_durations.json").exists() else {}
    typical = (sum(known.values()) / len(known)) if known else 1.0
    return {n: float(known.get(n, max(typical, (root / INTEGRATION / n).stat().st_size / 2000))) for n in files}


def split(files: list[str], shards: int, root: Path = ROOT) -> list[list[str]]:
    """Greedy balance by run time: slowest file first, onto the lightest shard."""
    shards = max(1, min(shards, len(files))) if files else 0
    bins: list[tuple[float, list[str]]] = [(0, []) for _ in range(shards)]
    w = weights(files, root)
    for name in sorted(files, key=lambda n: (-w[n], n)):
        i = min(range(shards), key=lambda k: bins[k][0])
        weight, items = bins[i]
        bins[i] = (weight + w[name], items + [name])
    return [sorted(items) for _, items in bins]


def plan(mode_full: bool, changed: list[str], shards: int, root: Path = ROOT) -> dict:
    if mode_full:
        mode, reason, files = "full", "full run requested", integration_files(root)
    else:
        mode, reason, files = select(changed, root)
        if mode == "full":
            files = integration_files(root)
    groups = split(files, shards if mode == "full" else min(shards, 4), root)
    return {
        "mode": mode,
        "reason": reason,
        "count": len(groups),
        "shards": [{"id": i + 1, "files": " ".join(f"core_api/integration/{n}" for n in g)} for i, g in enumerate(groups)],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", help="git ref to diff against (pull requests)")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--shards", type=int, default=8)
    args = ap.parse_args()
    changed: list[str] = []
    if not args.full:
        if not args.base:
            args.full = True
        else:
            out = subprocess.run(["git", "diff", "--name-only", f"{args.base}...HEAD"], cwd=ROOT, capture_output=True, text=True)
            if out.returncode != 0:
                args.full = True  # cannot tell what changed: run everything
            changed = out.stdout.splitlines()
    print(json.dumps(plan(args.full, changed, args.shards)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
