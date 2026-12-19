"""The Maestro flows an app's functions name (apps.py), one per line, in the order tools/mobile/functional.sh runs them.

    python tools/sweep/functional/app_flows.py <customer|partner|rider> [main|down]

main: every flow with the API up (alphabetical, as tools/mobile/e2e.sh runs them); down: the flows that need core-api
stopped (r42-api-down, offline-*). Functions whose flow is "" (not automated yet) have no line: index.py counts them.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]

import framework as fw  # noqa: E402
import admin  # noqa: E402,F401
import apps  # noqa: E402,F401
import web  # noqa: E402,F401
import r43  # noqa: E402,F401


def is_down(name: str) -> bool:
    return name.endswith("api-down") or name.startswith("offline-")


def flows(app: str, phase: str = "main") -> list[str]:
    names = {f.maestro.replace("{user}", u) for f in fw.REGISTRY if f.run is None and f.app == app and f.maestro
             for u in f.users}
    # "down" order: api-down first (it needs the sign-in an earlier flow left), offline-* after (they clear the app's state)
    return sorted(n for n in names if is_down(n) == (phase == "down"))


if __name__ == "__main__":
    print("\n".join(flows(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "main")))
