#!/bin/bash
# Deploy the stack on this server (docs/runbooks/aws-setup.md, "Release"). Run at first boot and by
# .github/workflows/deploy.yml through SSM Run Command (infra/scripts/run-on-server.sh), after the new image
# digests are recorded in <PREFIX>/deploy/<image>:
#   1. make the generated secrets that are still missing (secrets.list; never overwritten, never printed);
#   2. env files from SSM: /etc/bhojango/{<country>,web,db}.env;
#   3. Postgres and Valkey up, one database per country created if missing;
#   4. pg_dump of every database to s3://<bucket>/pre-migrate/ (backup.sh --pre-migrate), then
#      `alembic upgrade head` per country with the NEW core-api image;
#   5. only then the containers are swapped to the new digests, and core-api must answer /health/ready.
# Exit 0: done. 1: stopped before anything changed. 2: a migration failed (the running containers keep the old
# images; if the schema had moved, that country's database was restored from the step-4 dump). 3: swapped but
# not healthy (deploy.yml records the previous digests and runs this again with --no-migrate).
#   usage: deploy.sh [--no-migrate] [--tag <commit>]
set -euo pipefail
MIGRATE=1
TAG=manual
while [ $# -gt 0 ]; do
  case "$1" in
    --no-migrate) MIGRATE=0 ;;
    --tag) TAG="$2"; shift ;;
    *) echo "unknown option $1"; exit 1 ;;
  esac
  shift
done
# One deploy at a time: the first boot's run and a Run Command can overlap on a new server.
exec 9>/var/lock/bhojango-deploy.lock
flock 9
# shellcheck source=/dev/null
source /opt/bhojango/server.conf # ENV REGION PREFIX BUCKET TOPIC REGISTRY COUNTRIES DATABASES OSRM
cd /opt/bhojango
umask 077
mkdir -p /etc/bhojango

get() { aws ssm get-parameter --region "$REGION" --name "$1" --with-decryption --query Parameter.Value --output text 2>/dev/null || true; }

# 1. Generated secrets: made here once, so no person, CI log or Terraform state ever sees them.
make_secret() {
  case "$1" in
    hex) openssl rand -hex 24 | tr -d '\n' ;;
    token) openssl rand -base64 48 | tr -d '\n=+/' ;;
    # One line in an env file: the app turns the literal \n back into newlines (shared/jwt_keys.py).
    rsa) openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 2>/dev/null | awk '{printf "%s\\n", $0}' | sed 's/\\n$//' ;;
  esac
}
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
while read -r part name kind; do
  [ -z "$part" ] && continue
  path="$PREFIX/secret/$part/$name"
  if [ -z "$(get "$path")" ]; then
    make_secret "$kind" > "$tmp"
    aws ssm put-parameter --region "$REGION" --name "$path" --type SecureString --value "file://$tmp" >/dev/null
    echo "secret $part/$name: made"
  fi
done < secrets.list
: > "$tmp"

# 2. Env files.
by_path() {
  aws ssm get-parameters-by-path --region "$REGION" --path "$1" --with-decryption \
    --query 'Parameters[*].[Name,Value]' --output text \
    | while IFS=$'\t' read -r name value; do echo "${name##*/}=$value"; done
}
PGPASS=$(get "$PREFIX/secret/db/POSTGRES_PASSWORD")
printf 'POSTGRES_USER=bhojango\nPOSTGRES_PASSWORD=%s\nPOSTGRES_DB=postgres\n' "$PGPASS" > /etc/bhojango/db.env.new
mv /etc/bhojango/db.env.new /etc/bhojango/db.env
for c in $COUNTRIES; do
  db=$(echo "$DATABASES" | tr ' ' '\n' | grep "_${c}\$")
  {
    by_path "$PREFIX/$c/"
    by_path "$PREFIX/secret/shared/"
    by_path "$PREFIX/secret/$c/"
    echo "DATABASE_URL=postgresql+asyncpg://bhojango:$PGPASS@postgres:5432/$db"
  } > "/etc/bhojango/$c.env.new"
  mv "/etc/bhojango/$c.env.new" "/etc/bhojango/$c.env"
done
{ by_path "$PREFIX/web/"; by_path "$PREFIX/secret/web/"; } > /etc/bhojango/web.env.new
mv /etc/bhojango/web.env.new /etc/bhojango/web.env
unset PGPASS

# Image digests recorded by deploy.yml.
IMAGES="core-api realtime worker web admin postgres"
[ "$OSRM" = 1 ] && IMAGES="$IMAGES osrm"
for image in $IMAGES; do
  ref=$(get "$PREFIX/deploy/$image")
  if [ -z "$ref" ] || [ "$ref" = None ]; then
    echo "No $image digest recorded yet ($PREFIX/deploy/); nothing to start until deploy.yml records the images."
    exit 0
  fi
  var="$(echo "$image" | tr 'a-z-' 'A-Z_')_IMAGE"
  export "$var=$ref"
done
export AWS_REGION="$REGION"
aws ecr get-login-password --region us-west-2 | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null
# R59: QA deploys ~20 times a day; a week of old images filled its 30 GB disk ("no space left on device" while
# pulling, 21 Dec). Before pulling, drop images no container uses that are older than an hour (a rollback
# re-pulls from ECR), and say how much room is left.
docker image prune -af --filter until=1h >/dev/null || true
df -h / | awk 'NR==2 {print "disk before pull: " $4 " free of " $2}'
docker compose pull --quiet

# 3. Data services and the databases.
SERVICES="postgres valkey"
[ "$OSRM" = 1 ] && SERVICES="$SERVICES osrm"
# shellcheck disable=SC2086
docker compose up -d --wait $SERVICES
psql_admin() { docker compose exec -T postgres psql -U bhojango -d postgres -v ON_ERROR_STOP=1 -tA "$@"; }
for db in $DATABASES; do
  if [ "$(psql_admin -c "SELECT 1 FROM pg_database WHERE datname = '$db'")" != 1 ]; then
    psql_admin -c "CREATE DATABASE $db"
    echo "created database $db"
  fi
done

# 4. Dump, then migrate each country with the new core-api image.
if [ "$MIGRATE" = 1 ]; then
  /opt/bhojango/backup.sh --pre-migrate "$TAG" || { echo "pre-migration dump failed: nothing changed"; exit 1; }
  version() { docker compose exec -T postgres psql -U bhojango -d "$1" -tA -c "SELECT version_num FROM alembic_version" 2>/dev/null || true; }
  for c in $COUNTRIES; do
    db=$(echo "$DATABASES" | tr ' ' '\n' | grep "_${c}\$")
    before=$(version "$db")
    echo "migrating $c ($db, at ${before:-empty})"
    if ! docker compose run --rm --no-deps "core-api-$c" alembic upgrade head; then
      after=$(version "$db")
      if [ "$after" != "$before" ]; then
        echo "migration of $c failed part-way ($before -> $after): restoring $db from the pre-migration dump"
        docker compose stop "core-api-$c" "realtime-$c" "worker-$c" || true
        key=$(aws s3 ls --region "$REGION" "s3://$BUCKET/pre-migrate/$db/" | awk '{print $4}' | sort | tail -1)
        psql_admin -c "DROP DATABASE $db WITH (FORCE)"
        psql_admin -c "CREATE DATABASE $db"
        aws s3 cp --region "$REGION" "s3://$BUCKET/pre-migrate/$db/$key" - \
          | docker compose exec -T postgres pg_restore -U bhojango -d "$db" --no-owner --exit-on-error
        docker compose start "core-api-$c" "realtime-$c" "worker-$c"
        echo "restored $db from pre-migrate/$db/$key"
      fi
      echo "migration of $c failed: the running containers keep the old images"
      exit 2
    fi
  done
fi

# 5. Swap, then wait for core-api to be ready in every country.
docker compose up -d --remove-orphans
for c in $COUNTRIES; do
  ok=0
  for _ in $(seq 1 36); do
    if docker compose exec -T "core-api-$c" python -c \
      "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health/ready', timeout=5)" 2>/dev/null; then
      ok=1
      break
    fi
    sleep 5
  done
  if [ "$ok" != 1 ]; then
    echo "core-api-$c is not ready after 3 minutes"
    docker compose ps --format '{{.Service}} {{.State}} {{.Status}}'
    exit 3
  fi
done
docker image prune -af --filter until=24h >/dev/null
docker compose ps --format '{{.Service}} {{.State}}'
echo "deploy: done ($TAG)"
