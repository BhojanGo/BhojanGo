#!/usr/bin/env bash
# Run the QA server's deploy.sh (migrate both countries, then swap the containers to the digests recorded in
# SSM) through SSM Run Command, and fail if it fails. At most 20 minutes.
#   usage: qa-deploy.sh <region>
set -euo pipefail
REGION="$1"
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:Name,Values=bhojango-qa-server Name=tag:project,Values=bhojango Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [ "$ID" = "None" ] || [ -z "$ID" ]; then
  echo "::error::No running QA server (apply infra/qa first)"
  exit 1
fi
# A new server registers with SSM a minute or two after boot: wait up to 10 minutes.
for _ in $(seq 1 60); do
  PING=$(aws ssm describe-instance-information --region "$REGION" --filters "Key=InstanceIds,Values=$ID" \
    --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null || true)
  [ "$PING" = "Online" ] && break
  sleep 10
done
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa deploy ${GITHUB_SHA:-manual}" \
  --parameters 'commands=["/opt/bhojango/deploy.sh"]' --timeout-seconds 1200 \
  --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 120); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -60
echo "QA deploy: $STATUS"
[ "$STATUS" = "Success" ]
