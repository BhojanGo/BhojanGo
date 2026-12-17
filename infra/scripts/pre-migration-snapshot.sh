#!/usr/bin/env bash
# Production release step, before `alembic upgrade head` (aws-plan.md §2 release rules): a manual snapshot of
# the country's database named for the commit, waited for, keeping the last 7. A release that cannot take
# its snapshot does not migrate. Used by the production deploy job (deploy.yml, deploy-production).
#   usage: pre-migration-snapshot.sh <us|in> <commit sha>
set -euo pipefail
COUNTRY="$1"
SHA="$2"
case "$COUNTRY" in
  us) REGION=us-west-2 ;;
  in) REGION=ap-south-1 ;;
  *) echo "::error::country must be us or in" >&2; exit 1 ;;
esac
DB="bhojango-prod-${COUNTRY}-db"
PREFIX="bhojango-prod-${COUNTRY}-pre-"
SNAP="${PREFIX}${SHA:0:12}"
if ! aws rds describe-db-snapshots --region "$REGION" --db-snapshot-identifier "$SNAP" >/dev/null 2>&1; then
  aws rds create-db-snapshot --region "$REGION" --db-instance-identifier "$DB" --db-snapshot-identifier "$SNAP" \
    --tags Key=project,Value=bhojango Key=environment,Value=production "Key=market,Value=${COUNTRY}" >/dev/null
fi
aws rds wait db-snapshot-available --region "$REGION" --db-snapshot-identifier "$SNAP"
echo "snapshot $SNAP available"
aws rds describe-db-snapshots --region "$REGION" --db-instance-identifier "$DB" --snapshot-type manual \
  --query "sort_by(DBSnapshots[?starts_with(DBSnapshotIdentifier, '${PREFIX}')], &SnapshotCreateTime)[].DBSnapshotIdentifier" \
  --output text | tr '\t' '\n' | head -n -7 | while read -r OLD; do
  if [ -n "$OLD" ]; then
    aws rds delete-db-snapshot --region "$REGION" --db-snapshot-identifier "$OLD" >/dev/null
    echo "deleted $OLD"
  fi
done
