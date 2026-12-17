#!/usr/bin/env bash
# Create (once) one environment's image repositories in one region and (always) apply the lifecycle rule
# (ecr-lifecycle.json), as SaaradhiGo. QA: bhojango-qa/<image> in us-west-2 (with QA's road map, osrm);
# production: bhojango/<image> in the country's region, which QA's role cannot read or write.
# Repositories carry only project=bhojango: production's role reads QA's to promote the digests that passed QA.
#   usage: ensure-registry.sh <region> <bhojango-qa|bhojango> [image ...]   (default: all of the namespace's images)
set -euo pipefail
REGION="$1"
NAMESPACE="$2"
HERE="$(cd "$(dirname "$0")" && pwd)"
case "$NAMESPACE" in
  bhojango-qa) IMAGES="core-api realtime worker web admin osrm" ;;
  bhojango) IMAGES="core-api realtime worker web admin" ;;
  *) echo "::error::namespace must be bhojango-qa or bhojango" >&2; exit 1 ;;
esac
if [ "$#" -gt 2 ]; then IMAGES="${*:3}"; fi
for image in $IMAGES; do
  repo="$NAMESPACE/$image"
  aws ecr describe-repositories --region "$REGION" --repository-names "$repo" >/dev/null 2>&1 ||
    aws ecr create-repository --region "$REGION" --repository-name "$repo" \
      --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true \
      --encryption-configuration encryptionType=AES256 \
      --tags Key=project,Value=bhojango Key=managed_by,Value=ensure-registry >/dev/null
  aws ecr put-lifecycle-policy --region "$REGION" --repository-name "$repo" \
    --lifecycle-policy-text "file://$HERE/ecr-lifecycle.json" >/dev/null
done
echo "registries $NAMESPACE/* ready in $REGION"
