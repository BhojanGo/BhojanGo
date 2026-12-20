#!/bin/bash
# Fetch the server's files from s3://<bucket>/config/ (written by Terraform), install the systemd timers and the
# CloudWatch agent configuration. Run at first boot and before every deploy (infra/scripts/run-on-server.sh).
set -euo pipefail
# shellcheck source=/dev/null
source /opt/bhojango/server.conf # ENV REGION PREFIX BUCKET TOPIC REGISTRY COUNTRIES DATABASES OSRM
aws s3 sync --region "$REGION" --delete --exact-timestamps "s3://$BUCKET/config/" /opt/bhojango/config/
cd /opt/bhojango
install -m 600 config/compose.yml config/Caddyfile config/secrets.list config/cloudwatch-agent.json .
install -m 700 config/deploy.sh config/backup.sh config/restore-test.sh .
install -m 644 config/server.conf .
install -m 700 config/sync.sh . # this script, for the next deploy
install -m 644 config/systemd/* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now bhojango-backup.timer bhojango-restore-test.timer
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s \
  -c file:/opt/bhojango/cloudwatch-agent.json >/dev/null
# A new Caddyfile (hosts, certificates) reaches Caddy only by restarting it: install writes a new file, and the
# container's single-file bind mount keeps the old one (QA, 20 Dec: the India hosts never got their certificates).
# Compared with what the running Caddy sees, so a sync after a missed restart still catches up.
if [ -n "$(docker compose ps -q caddy 2>/dev/null)" ] &&
  ! docker compose exec -T caddy cat /etc/caddy/Caddyfile 2>/dev/null | cmp -s - Caddyfile; then
  docker compose up -d --no-deps --force-recreate caddy >/dev/null
  echo "sync: Caddyfile changed; caddy recreated"
fi
echo "sync: files from s3://$BUCKET/config/ installed"
