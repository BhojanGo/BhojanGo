# Production on AWS, one deployment per country (docs/launch/aws-plan.md §1-2, spec docs/specs/03-two-country.md):
#   us  us-west-2 Oregon, bhojango.com, DR copies of the database in us-east-2 Ohio
#   in  ap-south-1 Mumbai, bhojango.in, DR copies in ap-south-2 Hyderabad
# ALB (TLS, WAF, host rules) -> 2-4 t4g.medium app instances (core-api, realtime, web, admin) and one
# t4g.small worker -> RDS PostgreSQL 16 + PostGIS, ElastiCache Valkey, S3, SES, SSM Parameter Store.
# Select the country with -var-file=regions/<us|in>.tfvars and that country's own state
# (infra/scripts/ensure-state.sh production-<us|in> <region>). Phase 1: validated, tested and planned
# only. NEVER applied in this phase; there is no apply job for production.
terraform {
  required_version = ">= 1.11.0" # terraform test: override_during
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.73, < 7.0" # 5.73 adds the valkey engine to ElastiCache
    }
  }
  backend "s3" {
    encrypt = true
  }
}

locals {
  env          = "production-${var.country}"
  default_tags = { project = "bhojango", env = local.env, country = upper(var.country), managed_by = "terraform" }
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
