#!/usr/bin/env bash
# Seed AWS QA with the test data (tools/seed/seed.py --country, then tools/seed/demo.py) in each country's own
# database, through SSM Run Command on the QA server (the deploy role may run shell commands on its own server
# only). The seed code comes from this public repository at the given commit; it is copied into the running
# core-api-<c> container for the run and removed after. SEED_PASSWORDS=random: every account gets its own random
# password, written only on the server to /root/qa-logins/<c>.tsv (0600), never printed. tools/seed refuses
# production by itself (demo_guard.py); this script also refuses any environment but qa.
#   usage: qa-seed.sh <commit sha>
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
install -d -m 700 /root/qa-logins
for c in us in; do
  C=\$(echo "\$c" | tr a-z A-Z)
  ctr=\$(docker ps -q --filter "label=com.docker.compose.service=core-api-\$c" | head -1)
  [ -n "\$ctr" ] || { echo "core-api-\$c is not running"; exit 1; }
  docker exec -u 0 "\$ctr" rm -rf /srv/tools/seed /tmp/qa-logins.tsv
  docker cp "\$T/tools/seed" "\$ctr:/srv/tools/seed"
  echo "== \$C: base seed"
  docker exec -u 0 -e SEED_PASSWORDS=random -e SEED_LOGINS_FILE=/tmp/qa-logins.tsv "\$ctr" python /srv/tools/seed/seed.py --country "\$C" | tail -3
  echo "== \$C: demo data"
  docker exec -u 0 -e SEED_PASSWORDS=random -e SEED_LOGINS_FILE=/tmp/qa-logins.tsv "\$ctr" python /srv/tools/seed/demo.py | tail -3
  docker cp "\$ctr:/tmp/qa-logins.tsv" "/root/qa-logins/\$c.tsv"
  chmod 600 "/root/qa-logins/\$c.tsv"
  docker exec -u 0 "\$ctr" rm -rf /srv/tools/seed /tmp/qa-logins.tsv
done
rm -rf "\$T"
echo "seeded; logins in /root/qa-logins/{us,in}.tsv on the server"
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa seed $SHA" --parameters "$PARAMS" --timeout-seconds 1800 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 180); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -40
echo "qa seed: $STATUS"
[ "$STATUS" = Success ]
