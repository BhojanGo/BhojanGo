#!/bin/bash
# pg_dump of every database on this server to S3 in the same region (custom format, compressed):
#   daily (bhojango-backup.timer)       s3://<bucket>/daily/<db>/<UTC time>.dump
#   --pre-migrate <tag> (deploy.sh)     s3://<bucket>/pre-migrate/<db>/<UTC time>-<tag>.dump
# Both expire after 30 days (bucket lifecycle). A failed daily dump is e-mailed through the alerts topic.
set -euo pipefail
# shellcheck source=/dev/null
source /opt/bhojango/server.conf # ENV REGION PREFIX BUCKET TOPIC REGISTRY COUNTRIES DATABASES OSRM
KIND=daily
SUFFIX=""
if [ "${1:-}" = --pre-migrate ]; then
  KIND=pre-migrate
  SUFFIX="-${2:-manual}"
fi
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
PG=bhojango-postgres-1

alert() {
  aws sns publish --region "$REGION" --topic-arn "$TOPIC" --subject "BhojanGo $ENV: backup FAILED" \
    --message "$1 (server $(hostname), $(date -u)). Check: journalctl -u bhojango-backup on the server." >/dev/null || true
}

failed=""
for db in $DATABASES; do
  key="$KIND/$db/$STAMP$SUFFIX.dump"
  if docker exec "$PG" pg_dump -U bhojango -Fc -Z 6 "$db" \
    | aws s3 cp --region "$REGION" --only-show-errors - "s3://$BUCKET/$key"; then
    size=$(aws s3api head-object --region "$REGION" --bucket "$BUCKET" --key "$key" --query ContentLength --output text)
    echo "backup $db: s3://$BUCKET/$key ($size bytes)"
    [ "$size" -gt 0 ] || failed="$failed $db(empty)"
  else
    failed="$failed $db"
  fi
done
if [ -n "$failed" ]; then
  echo "backup failed:$failed"
  [ "$KIND" = daily ] && alert "pg_dump to S3 failed for:$failed"
  exit 1
fi
