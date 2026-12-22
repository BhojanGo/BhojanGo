#!/usr/bin/env bash
# R59: free disk space on the QA server (deploy.yml qa_task=disk): unused Docker images older than an hour,
# the build cache and stopped containers. Running containers and their images are never touched.
set -euo pipefail
REGION=us-west-2
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }
read -r -d '' REMOTE <<'SCRIPT' || true
set -euo pipefail
grep -qE "^ENV='?qa'?\$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
echo "before: $(df -h / | awk 'NR==2 {print $4 " free of " $2}')"
docker container prune -f >/dev/null
docker image prune -af --filter until=1h | tail -1
docker builder prune -af >/dev/null 2>&1 || true
echo "after:  $(df -h / | awk 'NR==2 {print $4 " free of " $2}')"
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "qa disk" --parameters "$PARAMS" --timeout-seconds 600 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 60); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -20
echo "qa disk: $STATUS"
[ "$STATUS" = Success ]
