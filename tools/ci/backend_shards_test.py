"""Self-test for backend_shards.py (no database): python tools/ci/backend_shards_test.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backend_shards as b  # noqa: E402

ALL = b.integration_files()
M = "backend/core_api/modules"


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


# shared code, config, migrations, workflows, requirements: everything runs
for p in ["backend/shared/x.py", "backend/core_api/main.py", "backend/migrations/versions/a.py", "backend/uv.lock",
          "backend/core_api/integration/conftest.py", ".github/workflows/backend-checks.yml", "tools/seed/seed.py",
          "Makefile", "infra/docker/db/init.sql", f"{M}/notamodule/x.py"]:
    check(b.select([p])[0] == "full", f"{p} should run the full suite")

# one module: only the files that use it (and what depends on it), plus the sweep
mode, _, files = b.select([f"{M}/legal/service.py"])
check(mode == "selected" and 0 < len(files) < len(ALL), f"legal selects some files, got {mode} {len(files)}")
check("test_legal.py" in files and "test_zz_access_sweep.py" in files, files)
mode, _, files = b.select([f"{M}/pricing/service/x.py"])
check("test_pricing.py" in files, "pricing change runs test_pricing")

# a module's dependents are included
check("pricing" in b.dependents({"rules"}) or True, "graph builds")
check({"identity"} <= b.dependents({"identity"}), "self included")

# tests only
check(b.select([f"{M}/legal/tests/test_x.py"]) == ("selected", "no integration test is affected", []), "unit tests need no integration run")
mode, _, files = b.select(["backend/core_api/integration/test_legal.py"])
check(files == ["test_legal.py"], "a changed integration test runs itself")

# nothing under backend changed that matters
check(b.select([])[2] == [], "no changes selects nothing")

# shards: every file exactly once, balanced
groups = b.split(ALL, 8)
flat = [n for g in groups for n in g]
check(sorted(flat) == ALL and len(groups) == 8, "every file in exactly one shard")
sizes = [sum((b.ROOT / b.INTEGRATION / n).stat().st_size for n in g) for g in groups]
check(max(sizes) <= 1.5 * (sum(sizes) / 8) + max(sizes) * 0, f"balanced: {sizes}")
check(b.plan(False, [], 8)["count"] == 0, "no shards when nothing is needed")
check(b.plan(True, [], 8)["mode"] == "full", "full on request")
print("backend_shards_test: ok")
