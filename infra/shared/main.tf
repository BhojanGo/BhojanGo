# BhojanGo's account-wide pieces (docs/launch/aws-plan.md), in BhojanGo's own AWS account. Applied first, by
# .github/workflows/infra.yml (task apply-shared) through the role bhojango-github-infra; infra/qa and
# infra/production come after.
#
#   ECR      bhojango/<image> in us-west-2, one registry for every environment: immutable tags, scan on push.
#            QA pushes sha-<commit> (osrm-/postgres-<hash> for the two rebuilt only when their Dockerfile
#            changes); production pushes its own web and admin builds (prod-<country>-...) and deploys the
#            backend digests QA ran. The newest 15 prod-* images and the newest 30 of all are kept.
#   Deploy   one GitHub Actions role per environment (modules/deploy-role): qa from deploy.yml on dev,
#   roles    production-us / production-in from deploy.yml on main. They push and pull images, record digests and
#            run the server's deploy through SSM; they cannot change infrastructure.
#   Budget   one monthly cost budget for the whole account, e-mail only (no actions): USD 20 while only QA runs,
#            80 once both productions run (var.budget_usd).
# The GitHub OIDC provider is made by infra/bootstrap/github-infra.yml and only looked up here.
terraform {
  required_version = ">= 1.11.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.73, < 7.0"
    }
  }
  # bucket bhojango-tfstate-<account> (us-west-2), key shared/terraform.tfstate: -backend-config in infra.yml.
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "us-west-2"
  default_tags {
    tags = { project = "bhojango", environment = "shared", managed_by = "terraform" }
  }
}

variable "budget_usd" {
  description = "Monthly budget for the whole account: 20 while only QA runs, 80 once both productions run (Srini, 17 Dec)."
  type        = number
  default     = 20
}

variable "budget_email" {
  description = "Where the budget e-mails go (infra environment secret ALERT_EMAIL)."
  type        = string
}

locals {
  images = ["core-api", "realtime", "worker", "web", "admin", "osrm", "postgres"]
  # Region of each environment's server; the deploy roles' SSM and EC2 rights are limited to it.
  environments = {
    qa = {
      region = "us-west-2", github = ["qa", "QA"], workflow_ref = "deploy.yml@refs/heads/dev",
      push   = [for i in local.images : "bhojango/${i}"]
    }
    production-us = {
      region = "us-west-2", github = ["production-us"], workflow_ref = "deploy.yml@refs/heads/main",
      push   = ["bhojango/web", "bhojango/admin"]
    }
    production-in = {
      region = "ap-south-1", github = ["production-in"], workflow_ref = "deploy.yml@refs/heads/main",
      push   = ["bhojango/web", "bhojango/admin"]
    }
  }
}

data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

resource "aws_ecr_repository" "image" {
  for_each             = toset(local.images)
  name                 = "bhojango/${each.value}"
  image_tag_mutability = "IMMUTABLE" # a tag always means the same image; rollback redeploys an old digest
  image_scanning_configuration {
    scan_on_push = true # basic scanning, free
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "image" {
  for_each   = aws_ecr_repository.image
  repository = each.value.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1, description = "Keep the 15 newest production images (prod-*)",
        selection    = { tagStatus = "tagged", tagPrefixList = ["prod-"], countType = "imageCountMoreThan", countNumber = 15 },
        action       = { type = "expire" }
      },
      {
        rulePriority = 2, description = "Keep the 30 newest images",
        selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 30 },
        action       = { type = "expire" }
      },
    ]
  })
}

module "deploy_role" {
  source                = "../modules/deploy-role"
  for_each              = local.environments
  env                   = each.key
  region                = each.value.region
  oidc_provider_arn     = data.aws_iam_openid_connect_provider.github.arn
  github_environments   = each.value.github
  workflow_ref          = each.value.workflow_ref
  ecr_push_repositories = each.value.push
}

resource "aws_budgets_budget" "monthly" {
  name         = "bhojango-monthly"
  budget_type  = "COST"
  limit_amount = format("%.2f", var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  # E-mail only: nothing is stopped by the budget.
  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}

output "deploy_role_arns" {
  description = "AWS_DEPLOY_ROLE_ARN for the GitHub environments qa, production-us and production-in."
  value       = { for k, m in module.deploy_role : k => m.role_arn }
}

output "registry" {
  value = split("/", aws_ecr_repository.image["core-api"].repository_url)[0]
}
