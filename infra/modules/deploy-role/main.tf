# The GitHub Actions deploy role of one environment (GitHub OIDC; no AWS keys in GitHub), as NivasGo.
#
#   Trust  only tokens from the repository with audience sts.amazonaws.com whose sub names this environment AND
#          the workflow at its ref (QA: deploy.yml on refs/heads/dev; production: deploy.yml on refs/heads/main).
#          The sub carries job_workflow_ref because the repository's OIDC subject template includes it (repo,
#          context, job_workflow_ref; docs/runbooks/aws-setup.md). GitHub's environment rules (reviewer, branch)
#          are a second layer, not the only one.
#   May    pull every bhojango/* image and push to the listed repositories (us-west-2, tags immutable); read and
#          write this environment's image digests (<prefix>/deploy/*); run AWS-RunShellScript through SSM on the
#          one instance tagged deploy-target=<env>, and read the results. Nothing else: no Terraform, no secrets.

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  account   = data.aws_caller_identity.current.account_id
  partition = data.aws_partition.current.partition
  ecr       = "arn:${local.partition}:ecr:us-west-2:${local.account}:repository"
  subjects = [
    for e in var.github_environments :
    "repo:${var.github_subject_repository}:environment:${e}:job_workflow_ref:${var.github_repository}/.github/workflows/${var.workflow_ref}"
  ]
  statements = concat([
    { Sid = "EcrLogin", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
    { Sid    = "EcrPullAndDescribe", Effect = "Allow",
      Action = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:DescribeImages"],
    Resource = "${local.ecr}/bhojango/*" },
    { Sid = "Digests", Effect = "Allow", Action = ["ssm:GetParameter", "ssm:PutParameter"],
    Resource = "arn:${local.partition}:ssm:${var.region}:${local.account}:parameter/bhojango/${var.env}/deploy/*" },
    # send-command needs permission on both the instance and the document.
    { Sid      = "RunCommandOnOwnServer", Effect = "Allow", Action = ["ssm:SendCommand"],
      Resource = "arn:${local.partition}:ec2:${var.region}:${local.account}:instance/*",
    Condition = { StringEquals = { "ssm:resourceTag/deploy-target" = var.env } } },
    { Sid = "RunShellScriptOnly", Effect = "Allow", Action = ["ssm:SendCommand"],
    Resource = "arn:${local.partition}:ssm:${var.region}::document/AWS-RunShellScript" },
    # No resource-level permissions exist for these read actions.
    { Sid    = "FindServerAndResults", Effect = "Allow",
      Action = ["ec2:DescribeInstances", "ssm:DescribeInstanceInformation", "ssm:GetCommandInvocation", "ssm:ListCommandInvocations"],
    Resource = "*" },
    ], length(var.ecr_push_repositories) == 0 ? [] : [
    { Sid    = "EcrPush", Effect = "Allow",
      Action = ["ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage"],
    Resource = [for r in var.ecr_push_repositories : "${local.ecr}/${r}"] },
  ])
}

resource "aws_iam_role" "deploy" {
  name                 = "bhojango-${var.env}-github-deploy"
  description          = "GitHub Actions ${var.workflow_ref} in environment ${var.env} (${var.github_repository})"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = local.subjects
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "deploy" {
  name   = "bhojango-${var.env}-deploy"
  role   = aws_iam_role.deploy.id
  policy = jsonencode({ Version = "2012-10-17", Statement = local.statements })
}
