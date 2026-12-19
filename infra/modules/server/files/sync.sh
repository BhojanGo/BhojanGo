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
echo "sync: files from s3://$BUCKET/config/ installed"
