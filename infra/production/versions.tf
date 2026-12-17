# Production on AWS, one deployment per country (docs/launch/aws-plan.md §1-2, spec docs/specs/03-two-country.md):
#   us  us-west-2 Oregon, bhojango.com, DR copies of the database in us-east-2 Ohio
#   in  ap-south-1 Mumbai, bhojango.in, DR copies in ap-south-2 Hyderabad
# ALB (TLS, WAF, host rules) -> 2-4 t4g.medium app instances (core-api, realtime, web, admin) and one
# t4g.small worker -> RDS PostgreSQL 16 + PostGIS, ElastiCache Valkey, S3, SES, SSM Parameter Store.
# Select the country with -var-file=regions/<us|in>.tfvars and that country's own state
# (infra/scripts/ensure-state.sh production-<us|in> <region>). Applied only by CI on main (deploy.yml, job
# deploy-production) through the production OIDC role, after deeptricsllc approves, once that environment has
# DEPLOY_ENABLED=true. Never by hand.
terraform {
  required_version = ">= 1.11.0" # terraform test: override_during
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.73, < 7.0" # 5.73 adds the valkey engine to ElastiCache
    }
  }
  # Own state per environment: bucket bhojango-tfstate-production-<us|in>-<account> in the country's region,
  # locked by the S3 lock file (no DynamoDB table).
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

locals {
  env = "production-${var.country}"
  # SaaradhiGo's tag keys: the deploy roles scope on project and environment; market says which country.
  default_tags = { project = "bhojango", environment = "production", market = var.country, managed_by = "terraform" }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = local.default_tags
  }
}

# The database's backup-copy region, inside the same country.
provider "aws" {
  alias  = "dr"
  region = var.dr_region
  default_tags {
    tags = local.default_tags
  }
}
