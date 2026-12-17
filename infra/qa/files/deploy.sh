#!/bin/bash
# The QA server's deploy (infra/qa). Run at boot and by CI through SSM Run Command
# (infra/scripts/qa-deploy.sh) after new image digests are recorded:
#   1. configuration from SSM: /etc/bhojango/{us,in,web}.env;
#   2. the two databases (bhojango_us, bhojango_in), created if missing;
#   3. `alembic upgrade head` per country with the NEW core-api image;
#   4. only then the containers are swapped to the new digests.
# A failed migration stops at 3: the running containers keep the old images.
set -euo pipefail
# One deploy at a time: the first boot's run and CI's Run Command can overlap on a new server.
exec 9>/var/lock/bhojango-deploy.lock
flock 9
# shellcheck source=/dev/null
source /opt/bhojango/qa.conf # REGION, PREFIX (written by user data)
umask 077
mkdir -p /etc/bhojango

envfile() {
  aws ssm get-parameters-by-path --region "$REGION" --path "$PREFIX/$1/" --with-decryption --recursive \
    --query 'Parameters[*].[Name,Value]' --output text \
    | while IFS=$'\t' read -r name value; do echo "${name##*/}=$value"; done > "/etc/bhojango/$1.env.new"
  mv "/etc/bhojango/$1.env.new" "/etc/bhojango/$1.env"
}
for part in us in web; do envfile "$part"; done

param() {
  aws ssm get-parameter --region "$REGION" --name "$PREFIX/deploy/$1" --query Parameter.Value --output text 2>/dev/null || true
}
CORE_API_IMAGE=$(param core-api)
REALTIME_IMAGE=$(param realtime)
WORKER_IMAGE=$(param worker)
WEB_IMAGE=$(param web)
ADMIN_IMAGE=$(param admin)
OSRM_IMAGE=$(param osrm)
for v in CORE_API_IMAGE REALTIME_IMAGE WORKER_IMAGE WEB_IMAGE ADMIN_IMAGE OSRM_IMAGE; do
  if [ -z "${!v}" ] || [ "${!v}" = "None" ]; then
    echo "No $v recorded yet ($PREFIX/deploy/); nothing to start until CI records the images."
    exit 0
  fi
done
export CORE_API_IMAGE REALTIME_IMAGE WORKER_IMAGE WEB_IMAGE ADMIN_IMAGE OSRM_IMAGE AWS_REGION="$REGION"

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${CORE_API_IMAGE%%/*}"
cd /opt/bhojango
docker compose pull --quiet

ADMIN_URL=$(aws ssm get-parameter --region "$REGION" --name "$PREFIX/db/ADMIN_URL" --with-decryption \
  --query Parameter.Value --output text)
for db in bhojango_us bhojango_in; do
  if [ "$(psql "$ADMIN_URL" -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'")" != "1" ]; then
    psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db"
    echo "created database $db"
  fi
done

docker compose up -d valkey osrm
for c in us in; do
  echo "migrating $c"
  docker compose run --rm --no-deps "core-api-$c" alembic upgrade head
done

docker compose up -d --remove-orphans
docker image prune -af --filter until=168h >/dev/null
docker compose ps --format '{{.Service}} {{.State}}'
