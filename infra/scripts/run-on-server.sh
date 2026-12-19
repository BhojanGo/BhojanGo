#!/usr/bin/env bash
# Run the server's deploy through SSM Run Command: first sync.sh (the files Terraform wrote to S3), then
# deploy.sh with the given arguments. Exits with deploy.sh's own exit code (0 done, 1 nothing changed,
# 2 migration failed, 3 swapped but not healthy; infra/modules/server/files/deploy.sh). At most 25 minutes.
#   usage: run-on-server.sh <env> <region> [deploy.sh arguments...]
set -euo pipefail
ENV="$1"
REGION="$2"
shift 2
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters "Name=tag:deploy-target,Values=$ENV" Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [ "$ID" = "None" ] || [ -z "$ID" ]; then
  echo "::error::No running $ENV server (apply it with infra.yml; a QA Spot server may be stopped by an interruption)"
  exit 1
fi
# A new server registers with SSM a minute or two after boot: wait up to 10 minutes.
for _ in $(seq 1 60); do
  PING=$(aws ssm describe-instance-information --region "$REGION" --filters "Key=InstanceIds,Values=$ID" \
    --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null || true)
  [ "$PING" = "Online" ] && break
  sleep 10
done
ARGS=$(printf ' %q' "$@")
# A server made before server.conf quoted its values (QA, 19 Dec) can't source it: quote any unquoted value with a
# space first. Idempotent; the next sync installs Terraform's own copy.
FIX_CONF="sed -i -E \"s/^([A-Z_]+)=([^'\\\"].* .*)\$/\\1='\\2'/\" /opt/bhojango/server.conf"
PARAMS=$(jq -n --arg fix "$FIX_CONF" --arg deploy "/opt/bhojango/deploy.sh$ARGS" '{commands: [$fix, "/opt/bhojango/sync.sh", $deploy]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango $ENV deploy ${GITHUB_SHA:-manual}" --parameters "$PARAMS" --timeout-seconds 1500 \
  --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 150); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -60
CODE=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query ResponseCode --output text 2>/dev/null || echo 1)
echo "$ENV deploy: $STATUS (exit $CODE)"
[ "$STATUS" = "Success" ] && exit 0
[ "$CODE" -gt 0 ] 2>/dev/null && exit "$CODE"
exit 1
