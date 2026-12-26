"""R65: affected.py's map from changed files to functions, and shards.py's split (python -m pytest tools/sweep/functional -q)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import affected as aff  # noqa: E402
import shards  # noqa: E402


def test_web_page_change_selects_its_route_and_below():
    sel = aff.classify(["apps/web/src/app/checkout/page.tsx"])
    assert not sel["full"] and sel["routes"] == [("web", "/checkout")] or sel["routes"] == [["web", "/checkout"]]
    sel["routes"] = [tuple(r) for r in sel["routes"]]
    assert aff.matches(sel, "web", "/checkout", "web")
    assert aff.matches(sel, "web", "/checkout/return", "web")
    assert aff.matches(sel, "web", "*", "r55")
    assert not aff.matches(sel, "web", "/help", "web")
    assert not aff.matches(sel, "admin", "/checkout", "admin")


def test_route_groups_and_dynamic_segments():
    sel = aff.classify(["apps/web/src/app/(shop)/orders/[id]/track/page.tsx"])
    assert [tuple(r) for r in sel["routes"]] == [("web", "/orders/[id]/track")]
    assert aff.matches(sel, "web", "/orders/{id}/track", "r49")  # {id} and [id] are one segment


def test_admin_and_home():
    sel = aff.classify(["apps/admin/src/app/finance/page.tsx", "apps/web/src/app/page.tsx"])
    assert {tuple(r) for r in sel["routes"]} == {("admin", "/finance"), ("web", "/")}
    assert aff.matches(sel, "admin", "/finance/statements/[id]", "admin")
    assert aff.matches(sel, "web", "/", "web") and not aff.matches(sel, "web", "/cities", "web")


def test_function_file_selects_its_module_only():
    sel = aff.classify(["tools/sweep/functional/r50.py"])
    assert sel["modules"] == ["r50"] and not sel["full"]
    assert aff.matches(sel, "admin", "/finance", "r50") and not aff.matches(sel, "admin", "/finance", "admin")


def test_shared_code_runs_everything():
    for p in ["apps/web/src/components/Bill.tsx", "apps/admin/src/lib/api.ts", "packages/ui/src/x.ts", "backend/core_api/main.py",
              "infra/docker/compose.yaml", "tools/sweep/functional/framework.py", "tools/sweep/functional/run.sh",
              ".github/workflows/e2e.yml", "tools/seed/seed.py", "apps/web/src/app/layout.tsx", "apps/web/next.config.mjs", "something/unknown.bin"]:
        assert aff.classify([p])["full"], p
    assert aff.classify(["apps/web/src/app/checkout/page.tsx", "backend/x.py"])["full"]


def test_nothing_affected():
    sel = aff.classify(["docs/PLAYBOOK.md", "apps/customer/app/index.tsx", ".github/workflows/deploy.yml", "README.md"])
    assert not sel["full"] and not sel["routes"] and not sel["modules"] and "no website/admin" in sel["why"]
    assert not aff.matches(sel, "web", "/", "web")


class F:
    def __init__(self, app, route, id, module="web", down=False):
        self.app, self.route, self.id, self.down = app, route, id, down
        self.run = type("R", (), {"__module__": module})


def test_shards_cover_everything_once_and_keep_pages_together():
    fns = [F("web", f"/p{i % 7}", f"f{i}") for i in range(40)]
    parts = shards.assign(fns, 3)
    flat = [f for p in parts for f in p]
    assert sorted(id(f) for f in flat) == sorted(id(f) for f in fns)
    for route in {f.route for f in fns}:
        assert len({i for i, p in enumerate(parts) if any(f.route == route for f in p)}) == 1
    for p in parts:
        assert [f.id for f in p] == sorted((f.id for f in p), key=lambda s: [x.id for x in fns].index(s))  # registry order kept


def test_real_registry_is_split_without_loss():
    fns = shards.registry()
    parts = shards.assign(fns, 12)
    assert sum(len(p) for p in parts) == len(fns) and all(parts)


def test_a_page_with_one_affected_function_runs_whole():
    fns = [F("admin", "/finance", "prepare-approve", "admin"), F("admin", "/finance/statements/[id]", "breakdown", "r50"),
           F("admin", "/finance/statements/[id]", "numbers", "admin"), F("web", "/help", "x", "web")]
    got = shards.select(fns, aff.classify(["tools/sweep/functional/r50.py"]))
    assert [f.id for f in got] == ["prepare-approve", "breakdown", "numbers"]  # the statements page rides with /finance
    assert shards.select(fns, None) == fns
