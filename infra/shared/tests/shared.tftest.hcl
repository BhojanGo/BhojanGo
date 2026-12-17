# A mocked plan of infra/shared (no credentials, nothing in AWS). Run: terraform init -backend=false && terraform test
mock_provider "aws" {
  override_during = plan
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = { repository_url = "123456789012.dkr.ecr.us-west-2.amazonaws.com/bhojango/x" }
  }
}

variables {
  budget_email = "alerts@example.com"
}

run "shared" {
  command = plan

  assert {
    condition     = length(aws_ecr_repository.image) == 7 && alltrue([for r in aws_ecr_repository.image : r.image_tag_mutability == "IMMUTABLE" && startswith(r.name, "bhojango/")])
    error_message = "Seven bhojango/* repositories with immutable tags"
  }
  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "20.00" && length(aws_budgets_budget.monthly.notification) == 4
    error_message = "One budget at USD 20 with e-mail notifications"
  }
  assert {
    condition     = toset(keys(module.deploy_role)) == toset(["qa", "production-us", "production-in"])
    error_message = "One deploy role per environment"
  }
  assert {
    condition     = module.deploy_role["qa"].subjects == ["repo:BhojanGo/BhojanGo:environment:qa:job_workflow_ref:BhojanGo/BhojanGo/.github/workflows/deploy.yml@refs/heads/dev", "repo:BhojanGo/BhojanGo:environment:QA:job_workflow_ref:BhojanGo/BhojanGo/.github/workflows/deploy.yml@refs/heads/dev"]
    error_message = "QA deploys only from deploy.yml on dev, in environment qa"
  }
  assert {
    condition     = module.deploy_role["production-in"].subjects == ["repo:BhojanGo/BhojanGo:environment:production-in:job_workflow_ref:BhojanGo/BhojanGo/.github/workflows/deploy.yml@refs/heads/main"]
    error_message = "production-in deploys only from deploy.yml on main, in environment production-in"
  }
  assert {
    condition     = one([for s in module.deploy_role["production-in"].policy_statements : s if s.Sid == "Digests"]).Resource == "arn:aws:ssm:ap-south-1:123456789012:parameter/bhojango/production-in/deploy/*"
    error_message = "production-in's role writes only its own digests, in ap-south-1"
  }
  assert {
    condition     = one([for s in module.deploy_role["production-us"].policy_statements : s if s.Sid == "EcrPush"]).Resource == ["arn:aws:ecr:us-west-2:123456789012:repository/bhojango/web", "arn:aws:ecr:us-west-2:123456789012:repository/bhojango/admin"]
    error_message = "Production pushes only its own web and admin builds"
  }
  assert {
    condition     = alltrue([for m in module.deploy_role : length([for s in m.policy_statements : s if contains(flatten([s.Action]), "ssm:GetParametersByPath") || contains(flatten([s.Action]), "iam:PassRole")]) == 0])
    error_message = "Deploy roles read no settings or secrets and pass no roles"
  }
}
