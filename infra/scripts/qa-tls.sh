#!/usr/bin/env bash
# QA certificates: Caddy's last certificate (ACME) messages, then a Caddy restart so any host still without a
# certificate is tried again at once (Caddy backs off after early failures, e.g. before the DNS records existed),
# then its messages again. Through SSM Run Command on the QA server only; prints no secrets.
#   usage: qa-tls.sh
set -euo pipefail
REGION=us-west-2
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }
read -r -d '' REMOTE <<'SCRIPT' || true
set -euo pipefail
grep -qE "^ENV='?qa'?\$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
ctr=$(docker ps -q --filter "label=com.docker.compose.service=caddy" | head -1)
[ -n "$ctr" ] || { echo "caddy is not running"; exit 1; }
echo "== hosts in the running Caddyfile"
docker exec "$ctr" sh -c 'grep -E "^[a-z0-9.-]+ \{" /etc/caddy/Caddyfile' || true
echo "== certificate messages, last 2 h"
docker logs --since 2h "$ctr" 2>&1 | grep -iE "acme|certificate|tls|challenge|obtain|error" | cut -c1-400 | tail -25
docker restart "$ctr" >/dev/null
sleep 90
echo "== after the restart"
docker logs --since 95s "$ctr" 2>&1 | grep -iE "acme|certificate|obtain|error" | cut -c1-400 | tail -25
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa tls" --parameters "$PARAMS" --timeout-seconds 600 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 60); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -80
echo "qa tls: $STATUS"
[ "$STATUS" = Success ]
