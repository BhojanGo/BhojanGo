#!/usr/bin/env bash
# One release on one server (docs/launch/aws-plan.md, "Release"), for QA and production alike:
#   1. remember the digests running now (<prefix>/deploy/<image>), record the new ones (images file, name=ref);
#   2. the server dumps every database to S3, migrates with the new core-api image, swaps the containers and
#      waits for core-api (run-on-server.sh -> deploy.sh);
#   3. smoke test the public URLs (when DNS points at the server);
#   4. on failure, record the previous digests again and, if the containers were already swapped, swap back
#      (deploy.sh --no-migrate). A failed migration never swaps; deploy.sh restores the database if the schema had
#      moved part-way. After a successful migration the database is never rolled back: migrations only add.
#   usage: release.sh <env> <region> <images file> [smoke URL...]
set -uo pipefail
ENV="$1"
REGION="$2"
IMAGES="$3"
shift 3
PREFIX="/bhojango/$ENV/deploy"
HERE=$(cd "$(dirname "$0")" && pwd)

PREVIOUS=$(mktemp)
while IFS='=' read -r image _; do
  old=$(aws ssm get-parameter --region "$REGION" --name "$PREFIX/$image" --query Parameter.Value --output text 2>/dev/null || echo "")
  echo "$image=$old" >> "$PREVIOUS"
done < "$IMAGES"

record() {
  while IFS='=' read -r image ref; do
    [ -n "$ref" ] && aws ssm put-parameter --region "$REGION" --name "$PREFIX/$image" --type String --value "$ref" --overwrite >/dev/null
  done < "$1"
}
smoke() {
  for url in "$@"; do
    ok=0
    for _ in 1 2 3 4 5; do
      if curl -fsS -o /dev/null --max-time 10 "$url"; then ok=1; break; fi
      sleep 15
    done
    [ "$ok" = 1 ] || { echo "::error::smoke test failed: $url"; return 1; }
    echo "smoke ok: $url"
  done
}

record "$IMAGES" || exit 1
"$HERE/run-on-server.sh" "$ENV" "$REGION" --tag "${GITHUB_SHA:-manual}"
RC=$?
if [ "$RC" = 0 ] && smoke "$@"; then
  echo "$ENV is on the new digests"
  exit 0
fi

if ! grep -q '=.' "$PREVIOUS"; then
  echo "::error::$ENV failed on its first release; there is nothing to roll back to"
  exit 1
fi
record "$PREVIOUS"
case "$RC" in
  1) echo "::error::$ENV: stopped before anything changed; previous digests recorded again" ;;
  2) echo "::error::$ENV: migration failed; the old containers kept running (database restored if it had moved)" ;;
  *)
    echo "::error::$ENV: new containers unhealthy or smoke test failed; swapping back to the previous digests"
    if "$HERE/run-on-server.sh" "$ENV" "$REGION" --no-migrate --tag "rollback-${GITHUB_SHA:-manual}" && smoke "$@"; then
      echo "$ENV is back on the previous digests"
    else
      echo "::error::$ENV: the rollback did not come back healthy either - look now (docs/runbooks/aws-setup.md)"
    fi
    ;;
esac
exit 1
