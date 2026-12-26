#!/bin/sh
# R65 screen legs for the website and admin console (tools/sweep/web_screens.py) on a local test stack
# (POSTGRES_DB must name a test database). Results and screenshots: OUT (default qa-artifacts/r65/web).
#   SHARD=web-us-en-a POSTGRES_DB=bhojango_screens_test sh tools/sweep/web_screens.sh
# SHARD=down: everything is prepared with core-api up, then core-api is stopped for the checks and started again.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && (pwd -W 2>/dev/null || pwd))"
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-bhojango}" MSYS_NO_PATHCONV=1
OUT="${OUT:-$ROOT/qa-artifacts/r65/web}"
SHARD="${SHARD:?SHARD names the leg (python tools/sweep/web_screens.py with PLAN=1 lists them)}"
case "${POSTGRES_DB:-}" in *test*) ;; *) echo "REFUSED: POSTGRES_DB must name the stack's test database" >&2; exit 3 ;; esac
mkdir -p "$OUT"
COMPOSE="docker compose -p $COMPOSE_PROJECT_NAME -f $ROOT/infra/docker/compose.yaml"
sh "$ROOT/tools/a11y/fetch_axe.sh" || exit 1
python "$ROOT/tools/mobile/hours.py" open >/dev/null
$COMPOSE exec -T redis sh -c "redis-cli -n 0 --scan --pattern 'otp_attempts:*' | xargs -r redis-cli -n 0 del" >/dev/null
run() {  # run PHASE
  docker run --rm --network "${COMPOSE_PROJECT_NAME}_default" --shm-size=2g -e PHASE="$1" -e SHARD="$SHARD" -e ONLY="${ONLY:-.*}" \
    -e POSTGRES_DB="$POSTGRES_DB" -e WORKERS="${WORKERS:-3}" -e OUT=/out \
    -v "$ROOT/tools/sweep:/t:ro" -v "$ROOT/tools/mobile:/mobile:ro" -v "$ROOT/tools/a11y:/a11y:ro" \
    -v "$ROOT/tools/target_guard.py:/guard/target_guard.py:ro" -v "$ROOT/tools/totp_signin.py:/guard/totp_signin.py:ro" -v "$ROOT/tools/web/web_session.py:/guard/web_session.py:ro" \
    -v "$OUT:/out" mcr.microsoft.com/playwright/python:v1.49.0-jammy \
    sh -c "pip -q install playwright==1.49.0 'psycopg[binary]==3.2.3' tzdata==2025.2 >/dev/null 2>&1; cd /t && python web_screens.py"
}
status=0
if [ "$SHARD" = down ]; then
  run prep || status=1
  $COMPOSE stop core-api >/dev/null
  run run || status=1
  $COMPOSE start core-api >/dev/null
else
  run all || status=1
fi
python "$ROOT/tools/mobile/hours.py" close >/dev/null 2>&1
# the website's and console's server errors (a failed server render shows in the browser only as a digest)
$COMPOSE logs --no-color --tail 3000 web admin 2>/dev/null | grep -iE "error|digest|unhandled|exception" | tail -300 > "$OUT/server-errors.log" || true
exit $status
