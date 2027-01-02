#!/usr/bin/env bash
# R87: refresh only the QA demo kitchens (tools/seed/demo.py --kitchens-only: details, menus, opening hours, pickup
# and the standing states - one busy, one paused, one coming soon per city - covers and ratings) in each country's own
# database, through SSM Run Command on the QA server, as qa-seed.sh does. No account is touched, so no QA password
# changes (the full seed gives every account a new random one). tools/seed refuses production by itself
# (demo_guard.py); this script also refuses any environment but qa.
#   usage: qa-demo-kitchens.sh <commit sha>
set -euo pipefail
SHA="$1"
REGION=us-west-2
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "::error::need a full commit sha"; exit 1; }
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }
read -r -d '' REMOTE <<SCRIPT || true
set -euo pipefail
grep -qE "^ENV='?qa'?\$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
T=\$(mktemp -d)
curl -fsSL "https://codeload.github.com/BhojanGo/BhojanGo/tar.gz/$SHA" | tar -xz -C "\$T" --strip-components=1 --wildcards '*/tools/seed/*'
for c in us in; do
  C=\$(echo "\$c" | tr a-z A-Z)
  ctr=\$(docker ps -q --filter "label=com.docker.compose.service=core-api-\$c" | head -1)
  [ -n "\$ctr" ] || { echo "core-api-\$c is not running"; exit 1; }
  docker exec -u 0 "\$ctr" rm -rf /srv/tools/seed
  docker cp "\$T/tools/seed" "\$ctr:/srv/tools/seed"
  echo "== \$C: demo kitchens"
  docker exec -u 0 "\$ctr" python /srv/tools/seed/demo.py --kitchens-only | tail -4
  docker exec -u 0 "\$ctr" rm -rf /srv/tools/seed
done
rm -rf "\$T"
echo "demo kitchens refreshed"
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa demo kitchens $SHA" --parameters "$PARAMS" --timeout-seconds 900 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 180); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -40
echo "qa demo kitchens: $STATUS"
[ "$STATUS" = Success ]
