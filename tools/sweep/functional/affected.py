"""R65: which website/admin functions a pull request's changed files can affect (stdlib only).

    git diff --name-only <base> HEAD | python affected.py          # prints JSON: {"full": bool, "routes": [...], "modules": [...], "why": "..."}

full=true: run everything (shared code, the stack, the run machinery, or a file this map doesn't know).
Otherwise "routes" are [app, route] pairs (a function matches its own route or one below it, plus the app's "*" checks)
and "modules" are the tools/sweep/functional/<name>.py files whose functions run. Both empty = nothing affected.
run_web.py reads the JSON from the AFFECTED environment variable (shards.select).
"""
from __future__ import annotations

import json
import re
import sys

FN = "tools/sweep/functional/"
APPS = {"apps/web/": "web", "apps/admin/": "admin"}
# Files that register functions: a change there reruns the functions it defines (their module).
FUNCTION_FILES = {"web", "admin", "apps", "r43", "r47", "r48", "r49", "r50", "r51", "r55", "tc3"}
# Never affects the website or admin functions.
IGNORED = (r"^docs/", r"\.md$", r"^apps/(customer|rider|partner|mobile)/", r"^tools/mobile/", r"^LICENSE", r"^\.gitignore$",
           r"^\.github/workflows/(?!e2e\.yml$)", r"^\.github/(ISSUE_TEMPLATE|CODEOWNERS|PULL_REQUEST_TEMPLATE)",
           r"^tools/sweep/functional/(specs|explore|app_flows)\.py$", r"^tools/sweep/functional/(web|admin|customer|rider|partner)/.*\.json$",
           r"^tools/sweep/(apps|screens)", r"^tools/screens/")


def norm(route: str) -> str:
    """{id} and [id] are the same segment."""
    return re.sub(r"\{(\w+)\}", r"[\1]", route)


def classify(files: list[str]) -> dict:
    routes: set[tuple[str, str]] = set()
    modules: set[str] = set()
    full = ""
    for raw in files:
        p = raw.strip().replace("\\", "/")
        if not p or any(re.search(rx, p) for rx in IGNORED):
            continue
        m = re.match(r"^tools/sweep/functional/(\w+)\.py$", p)
        if m and m.group(1) in FUNCTION_FILES:
            modules.add(m.group(1))
            continue
        app = next((a for pre, a in APPS.items() if p.startswith(pre)), "")
        if app:
            rest = p[len(f"apps/{app}/"):]
            m = re.match(r"^src/app/(.+)$", rest)
            if m:
                parts = [s for s in m.group(1).split("/") if not re.match(r"^\(.*\)$", s)]
                *dirs, name = parts
                if name.startswith("page.") and not dirs:
                    routes.add((app, "/"))
                    continue
                if dirs and not (dirs[0] == "api"):
                    routes.add((app, "/" + "/".join(dirs)))
                    continue
        full = full or p  # shared code, the stack, the run machinery, or a path this map doesn't know: everything
    if full:
        return {"full": True, "routes": [], "modules": [], "why": f"{full} is shared (or unknown): full suite"}
    return {"full": False, "routes": sorted(routes), "modules": sorted(modules),
            "why": "no website/admin functions affected" if not routes and not modules else
                   f"{len(routes)} route(s), {len(modules)} function file(s)"}


def matches(sel: dict, app: str, route: str, module: str) -> bool:
    """Is a function (its app, route, defining module) one the change affects?"""
    if sel.get("full"):
        return True
    if module in sel.get("modules", ()):
        return True
    r = norm(route)
    for a, base in sel.get("routes", ()):
        if a != app:
            continue
        if r == "*" or r == base or (base != "/" and r.startswith(base + "/")):
            return True
    return False


def main() -> int:
    files = sys.argv[1:] or sys.stdin.read().split("\n")
    print(json.dumps(classify(files)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
