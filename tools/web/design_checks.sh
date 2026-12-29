#!/bin/sh
# R75 design gates against `make dev` (tools/web/design_checks.py): sign-in and sign-up never scroll, the heroes fit above
# the fold at 1280x720 ... 390x844, no font above its token max, no doubled borders or outlines. Runs in the Playwright
# image on the compose network; screenshots land in docs/screenshots/web-design.
#   tools/web/design_checks.sh
set -u
ROOT="$(cd "$(dirname "$0")/../.." && (pwd -W 2>/dev/null || pwd))"
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-bhojango}" MSYS_NO_PATHCONV=1
mkdir -p "$ROOT/docs/screenshots/web-design"
docker run --rm --network "${COMPOSE_PROJECT_NAME}_default" \
  -v "$ROOT/tools/web:/t:ro" -v "$ROOT/docs/screenshots/web-design:/out" \
  -e QA_WEB="${QA_WEB:-http://web:3000}" -e SHOTS_DIR=/out \
  mcr.microsoft.com/playwright/python:v1.49.0-jammy \
  sh -c "pip -q install playwright==1.49.0 >/dev/null 2>&1; python /t/design_checks.py"
