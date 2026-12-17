#!/usr/bin/env bash
# Production release, step 1: copy the three backend images that passed QA (bhojango-qa/<image>:sha-<commit> in
# us-west-2) into this country's own registries (bhojango/<image> in <region>), byte for byte, so the digest that
# ships is the digest QA ran. Web and admin are built for production in the release job instead: their browser
# bundle is built with the environment's addresses. Prints <image>=<registry>/bhojango/<image>@<digest> lines.
#   usage: promote-images.sh <region> <dev commit sha>
set -euo pipefail
REGION="$1"
SHA="$2"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
SRC="$ACCOUNT.dkr.ecr.us-west-2.amazonaws.com"
DST="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
aws ecr get-login-password --region us-west-2 | skopeo login --username AWS --password-stdin "$SRC" >/dev/null
aws ecr get-login-password --region "$REGION" | skopeo login --username AWS --password-stdin "$DST" >/dev/null
for image in core-api realtime worker; do
  DIGEST=$(aws ecr describe-images --region us-west-2 --repository-name "bhojango-qa/$image" \
    --image-ids "imageTag=sha-$SHA" --query 'imageDetails[0].imageDigest' --output text 2>/dev/null || true)
  if [ -z "$DIGEST" ] || [ "$DIGEST" = "None" ]; then
    echo "::error::bhojango-qa/$image has no image sha-$SHA: this commit did not pass through QA" >&2
    exit 1
  fi
  if ! aws ecr describe-images --region "$REGION" --repository-name "bhojango/$image" \
    --image-ids "imageDigest=$DIGEST" >/dev/null 2>&1; then
    skopeo copy --all --preserve-digests --quiet \
      "docker://$SRC/bhojango-qa/$image@$DIGEST" "docker://$DST/bhojango/$image:prod-${SHA:0:12}" >&2
  fi
  echo "$image=$DST/bhojango/$image@$DIGEST"
done
