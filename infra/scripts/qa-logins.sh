#!/usr/bin/env bash
# R75: the lead's own QA logins (super admin, restaurant owner, delivery partner) in both countries' QA databases
# (deploy.yml qa_task=qa-logins), through SSM Run Command on the QA server only. The emails and Argon2 password
# HASHES come from the GitHub secret QA_LOGINS_JSON (environment QA_LOGINS_JSON here); no plain password exists
# outside the lead's PC, and nothing here prints an email or a hash. tools/seed/qa_logins.py (copied into
# core-api-<c> from this public repository at the given commit, removed after) refuses production by itself.
#   usage: QA_LOGINS_JSON=... qa-logins.sh <commit sha>
set -euo pipefail
SHA="$1"
REGION=us-west-2
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "::error::need a full commit sha"; exit 1; }
[ -n "${QA_LOGINS_JSON:-}" ] || { echo "::error::the QA_LOGINS_JSON secret is not set"; exit 1; }
echo "$QA_LOGINS_JSON" | jq -e 'has("admin") and has("owner") and has("rider")' >/dev/null \
  || { echo "::error::QA_LOGINS_JSON needs admin, owner and rider"; exit 1; }
# Every value is masked on its own too (the secret as a whole is masked by GitHub, its parts are not).
while IFS= read -r v; do [ -n "$v" ] && echo "::add-mask::$v"; done < <(echo "$QA_LOGINS_JSON" | jq -r '.[] | .email, .hash')
B64=$(printf '%s' "$QA_LOGINS_JSON" | base64 -w0)
echo "::add-mask::$B64"
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }

read -r -d '' REMOTE <<SCRIPT || true
set -euo pipefail
grep -qE "^ENV='?qa'?\$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
T=\$(mktemp -d)
curl -fsSL "https://codeload.github.com/BhojanGo/BhojanGo/tar.gz/$SHA" | tar -xz -C "\$T" --strip-components=1 --wildcards '*/tools/seed/*'
J=\$(echo "$B64" | base64 -d)
for c in us in; do
  C=\$(echo "\$c" | tr a-z A-Z)
  ctr=\$(docker ps -q --filter "label=com.docker.compose.service=core-api-\$c" | head -1)
  [ -n "\$ctr" ] || { echo "core-api-\$c is not running"; exit 1; }
  docker exec -u 0 "\$ctr" rm -rf /srv/tools/seed
  docker cp "\$T/tools/seed" "\$ctr:/srv/tools/seed"
  docker exec -u 0 -e QA_LOGINS_JSON="\$J" "\$ctr" python /srv/tools/seed/qa_logins.py --country "\$C"
  docker exec -u 0 "\$ctr" rm -rf /srv/tools/seed
done
rm -rf "\$T"
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa logins" --parameters "$PARAMS" --timeout-seconds 600 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 60); do
  sleep 5
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -20
echo "qa logins: $STATUS"
[ "$STATUS" = Success ]
