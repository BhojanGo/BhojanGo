#!/bin/bash
# Weekly restore test (bhojango-restore-test.timer): for every database, the newest daily dump must be under
# 26 hours old and must restore into a throwaway Postgres container (same image, no network, 384 MB) with the
# same tables as the live database and at least 90% of its rows. Report: s3://<bucket>/restore-test/<time>.txt.
# Any failure is e-mailed through the alerts topic. The live database is only read (counts).
set -uo pipefail
# shellcheck source=/dev/null
source /opt/bhojango/server.conf # ENV REGION PREFIX BUCKET TOPIC REGISTRY COUNTRIES DATABASES OSRM
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
REPORT=$(mktemp)
SCRATCH=bhojango-restore-test
PG=bhojango-postgres-1
IMAGE=$(docker inspect --format '{{.Config.Image}}' "$PG")
trap 'docker rm -f "$SCRATCH" >/dev/null 2>&1; rm -f "$REPORT"' EXIT

# One row per table: "<table> <rows>".
COUNTS="SELECT table_name || ' ' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1"

failed=""
docker rm -f "$SCRATCH" >/dev/null 2>&1
docker run -d --name "$SCRATCH" --network none --memory 384m -e POSTGRES_PASSWORD=restore-test "$IMAGE" >/dev/null
for _ in $(seq 1 30); do docker exec "$SCRATCH" pg_isready -U postgres >/dev/null 2>&1 && break; sleep 2; done

for db in $DATABASES; do
  newest=$(aws s3api list-objects-v2 --region "$REGION" --bucket "$BUCKET" --prefix "daily/$db/" \
    --query 'sort_by(Contents, &LastModified)[-1].[Key, LastModified]' --output text 2>/dev/null)
  key=$(echo "$newest" | awk '{print $1}')
  when=$(echo "$newest" | awk '{print $2}')
  if [ -z "$key" ] || [ "$key" = None ]; then
    echo "$db: FAIL no daily dump" >> "$REPORT"; failed="$failed $db"; continue
  fi
  age=$(( ($(date -u +%s) - $(date -u -d "$when" +%s)) / 3600 ))
  if [ "$age" -ge 26 ]; then
    echo "$db: FAIL newest dump $key is ${age}h old" >> "$REPORT"; failed="$failed $db"
  fi
  start=$(date +%s)
  docker exec "$SCRATCH" createdb -U postgres "$db"
  if ! aws s3 cp --region "$REGION" --only-show-errors "s3://$BUCKET/$key" - \
    | docker exec -i "$SCRATCH" pg_restore -U postgres -d "$db" --no-owner --exit-on-error; then
    echo "$db: FAIL pg_restore of $key" >> "$REPORT"; failed="$failed $db"; continue
  fi
  took=$(( $(date +%s) - start ))
  live=$(docker exec "$PG" psql -U bhojango -d "$db" -tA -c "$COUNTS")
  restored=$(docker exec "$SCRATCH" psql -U postgres -d "$db" -tA -c "$COUNTS")
  live_tables=$(echo "$live" | awk 'NF{print $1}' | sort | tr '\n' ' ')
  restored_tables=$(echo "$restored" | awk 'NF{print $1}' | sort | tr '\n' ' ')
  live_rows=$(echo "$live" | awk '{s+=$2} END {print s+0}')
  restored_rows=$(echo "$restored" | awk '{s+=$2} END {print s+0}')
  line="$db: $key restored in ${took}s; tables live $(echo "$live_tables" | wc -w) restored $(echo "$restored_tables" | wc -w); rows live $live_rows restored $restored_rows"
  if [ "$live_tables" != "$restored_tables" ] || [ $((restored_rows * 10)) -lt $((live_rows * 9)) ]; then
    echo "FAIL $line" >> "$REPORT"; failed="$failed $db"
  else
    echo "ok $line" >> "$REPORT"
  fi
done

cat "$REPORT"
aws s3 cp --region "$REGION" --only-show-errors "$REPORT" "s3://$BUCKET/restore-test/$STAMP.txt" || true
if [ -n "$failed" ]; then
  aws sns publish --region "$REGION" --topic-arn "$TOPIC" --subject "BhojanGo $ENV: weekly restore test FAILED" \
    --message "$(cat "$REPORT")" >/dev/null || true
  exit 1
fi
