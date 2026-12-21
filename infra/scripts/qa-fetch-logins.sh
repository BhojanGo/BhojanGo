#!/usr/bin/env bash
# Copy the QA admin logins (/root/qa-logins/{us,in}.tsv on the QA server) to a file on this runner, through SSM Run
# Command, for the rehearsal harness (tools/rehearsal). QA server only (refuses any other environment). The file is
# mode 600; the content is never printed (the caller masks every password and key before anything else reads them).
#   usage: qa-fetch-logins.sh <output file>
set -euo pipefail
OUTFILE="$1"
REGION=us-west-2
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }
read -r -d '' REMOTE <<'SCRIPT' || true
set -euo pipefail
grep -qE "^ENV='?qa'?$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
head -1 /root/qa-logins/us.tsv
# Both countries seed admin@example.com with its own password: each row ends with its country (column 6).
for c in us in; do tail -n +2 "/root/qa-logins/$c.tsv" | awk -v c="${c^^}" 'BEGIN{FS=OFS="\t"} {if (NF<5) $5=""; print $0, c}'; done
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa rehearsal logins" --parameters "$PARAMS" --timeout-seconds 120 \
  --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 30); do
  sleep 4
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
[ "$STATUS" = Success ] || { echo "::error::fetching the QA logins: $STATUS"; exit 1; }
umask 077
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query StandardOutputContent --output text > "$OUTFILE"
chmod 600 "$OUTFILE"
echo "QA logins fetched: $(($(wc -l < "$OUTFILE") - 1)) rows (not shown)"
