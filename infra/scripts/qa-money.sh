#!/usr/bin/env bash
# R72: read-only money records of QA orders (deploy.yml qa_task=money-audit), through SSM Run Command on the QA
# server only. Prints no personal data (no names, phones, emails, addresses or user ids): only order status and
# reason, payment and refund amounts, statuses and provider ids, and the order's money events.
#   usage: qa-money.sh <country us|in> <order id or its first 8+ characters>[,<another>...]
#          qa-money.sh <country us|in> unrefunded    paid orders cancelled (or never accepted) with money not given back
set -euo pipefail
C="${1:-}"
REFS="${2:-}"
REGION=us-west-2
[[ "$C" =~ ^(us|in)$ ]] || { echo "::error::country must be us or in"; exit 1; }
[[ "$REFS" =~ ^(unrefunded|[0-9a-f-]{8,36}(,[0-9a-f-]{8,36})*)$ ]] || { echo "::error::order ids (hex, 8+ chars) or 'unrefunded'"; exit 1; }
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }

read -r -d '' REMOTE <<SCRIPT || true
set -euo pipefail
grep -qE "^ENV='?qa'?\\\$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
pg=\$(docker ps -q --filter label=com.docker.compose.service=postgres | head -1)
db=\$(docker exec "\$pg" psql -U bhojango -d postgres -Atc "select datname from pg_database where datname like '%\\_$C'")
q() { docker exec "\$pg" psql -U bhojango -d "\$db" -P pager=off -c "\$1"; }
if [ "$REFS" = unrefunded ]; then
  q "select left(o.id::text,8) as ord, o.status, o.cancellation_reason as reason, o.cancelled_at, p.provider, p.status as pay,
            p.amount, p.refunded_amount as refunded
       from orders o join payment_intents p on p.order_id = o.id
      where p.status in ('succeeded','partially_refunded') and p.amount > coalesce(p.refunded_amount,0)
        and (o.status = 'cancelled' or (o.status = 'placed' and o.accept_due_at < now() - interval '2 minutes'))
      order by o.created_at"
  exit 0
fi
for r in \$(echo "$REFS" | tr ',' ' '); do
  echo "=== order \$r"
  q "select left(id::text,8) as ord, status, cancellation_reason as reason, cancelled_by as by, created_at, placed_at,
            accept_due_at, cancelled_at, total, currency from orders where id::text like '\$r%'"
  q "select left(id::text,8) as intent, provider, provider_payment_id, status, amount, refunded_amount as refunded,
            (metadata->>'razorpay_payment_id') as rz_payment, jsonb_path_query_array(metadata, '\$.refunds[*].refund_id') as refunds,
            created_at, updated_at
       from payment_intents where order_id::text like '\$r%' order by created_at"
  q "select left(id::text,8) as refund, kind, amount, currency, reason, provider_refund_id, status, created_at
       from refunds where order_id::text like '\$r%' order by created_at"
  q "select created_at, event_type, envelope->'payload'->>'reason' as reason, envelope->'payload'->>'error' as error,
            envelope->'payload'->>'refund_amount' as refund_amount, published_at is not null as sent
       from outbox_events where aggregate_id like '\$r%' order by created_at"
done
SCRIPT
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "qa money audit" --parameters "$PARAMS" --timeout-seconds 300 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 30); do
  sleep 5
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text
echo "qa money audit: $STATUS"
[ "$STATUS" = Success ]
