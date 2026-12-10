#!/usr/bin/env bash
# Create (once) the Terraform state of one environment, in that environment's own region, then print the
# -backend-config flags for `terraform init`:
#   bucket  bhojango-tfstate-<region>-<account>   (one per region; versioned, encrypted, private, TLS only)
#   key     <environment>/terraform.tfstate        (each environment its own key...)
#   table   bhojango-tflock-<environment>          (...and its own lock table)
#   usage: ensure-state.sh <qa|production-us|production-in> <region>
set -euo pipefail
ENVIRONMENT="$1"
REGION="$2"
case "$ENVIRONMENT/$REGION" in
  qa/us-west-2 | production-us/us-west-2 | production-in/ap-south-1) ;;
  *) echo "::error::$ENVIRONMENT does not live in $REGION" >&2; exit 1 ;;
esac
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET="bhojango-tfstate-${REGION}-${ACCOUNT}"
TABLE="bhojango-tflock-${ENVIRONMENT}"

if ! aws s3api head-bucket --bucket "$BUCKET" --region "$REGION" 2>/dev/null; then
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  aws s3api put-bucket-tagging --bucket "$BUCKET" --region "$REGION" \
    --tagging 'TagSet=[{Key=project,Value=bhojango},{Key=env,Value=shared},{Key=managed_by,Value=ensure-state}]'
  aws s3api put-bucket-versioning --bucket "$BUCKET" --region "$REGION" \
    --versioning-configuration Status=Enabled
  aws s3api put-bucket-encryption --bucket "$BUCKET" --region "$REGION" \
    --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
  aws s3api put-public-access-block --bucket "$BUCKET" --region "$REGION" \
    --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  aws s3api put-bucket-policy --bucket "$BUCKET" --region "$REGION" --policy "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"TlsOnly\",\"Effect\":\"Deny\",\"Principal\":\"*\",\"Action\":\"s3:*\",\"Resource\":[\"arn:aws:s3:::$BUCKET\",\"arn:aws:s3:::$BUCKET/*\"],\"Condition\":{\"Bool\":{\"aws:SecureTransport\":\"false\"}}}]}"
fi

if ! aws dynamodb describe-table --table-name "$TABLE" --region "$REGION" >/dev/null 2>&1; then
  aws dynamodb create-table --table-name "$TABLE" --region "$REGION" \
    --attribute-definitions AttributeName=LockID,AttributeType=S --key-schema AttributeName=LockID,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --tags Key=project,Value=bhojango "Key=env,Value=$ENVIRONMENT" >/dev/null
  aws dynamodb wait table-exists --table-name "$TABLE" --region "$REGION"
fi

echo "-backend-config=bucket=$BUCKET -backend-config=key=${ENVIRONMENT}/terraform.tfstate -backend-config=region=$REGION -backend-config=dynamodb_table=$TABLE"
