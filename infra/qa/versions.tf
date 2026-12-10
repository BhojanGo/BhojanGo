# QA on AWS us-west-2 (docs/launch/aws-plan.md, "Approved with changes" 2; spec docs/specs/03-two-country.md):
# ONE t4g.medium with an Elastic IP running BOTH country stacks under docker compose (core-api, realtime and
# worker per country, one web and one admin that pick the country by host), Valkey, OSRM, and Caddy on
# 80/443 with Let's Encrypt for the 8 hosts. RDS PostgreSQL 16 db.t4g.micro holds bhojango_us and
# bhojango_in. Test data only. Phase 1 writes this; Phase 2 applies it after Srini has seen the plan.
terraform {
  required_version = ">= 1.11.0" # terraform test: override_during
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.73, < 7.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }
  # Own state: bucket bhojango-tfstate-us-west-2-<account>, key qa/terraform.tfstate, lock table
  # bhojango-tflock-qa. All three come from -backend-config (infra/scripts/ensure-state.sh qa us-west-2).
  backend "s3" {
    encrypt = true
  }
}

# Every resource: project=bhojango (the budget's filter and the deploy roles' scope) and env=qa.
locals {
  default_tags = { project = "bhojango", env = "qa", managed_by = "terraform" }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = local.default_tags
  }
}
