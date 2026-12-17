# The money brake (as SaaradhiGo, 10 Dec): when actual spend on project=bhojango reaches 100% of the
# bhojango-monthly budget (infra/bootstrap/github-oidc.yml), AWS Budgets stops the QA server on its own and
# posts to the alerts topic. Production is never stopped. Start QA again from the EC2 console (or the next
# apply) once the budget is raised or the month turns.
resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    # This replaces the topic's whole policy: the owner's default rights, CloudWatch alarms, and Budgets.
    Statement = [
      {
        Sid       = "Owner", Effect = "Allow", Principal = { AWS = "*" }, Resource = aws_sns_topic.alerts.arn,
        Action    = ["SNS:GetTopicAttributes", "SNS:SetTopicAttributes", "SNS:AddPermission", "SNS:RemovePermission", "SNS:DeleteTopic", "SNS:Subscribe", "SNS:ListSubscriptionsByTopic", "SNS:Publish"],
        Condition = { StringEquals = { "AWS:SourceOwner" = data.aws_caller_identity.me.account_id } }
      },
      {
        Sid       = "Alarms", Effect = "Allow", Principal = { Service = "cloudwatch.amazonaws.com" }, Action = "SNS:Publish",
        Resource  = aws_sns_topic.alerts.arn,
        Condition = { ArnLike = { "aws:SourceArn" = "arn:aws:cloudwatch:${var.region}:${data.aws_caller_identity.me.account_id}:alarm:${local.name}-*" } }
      },
      {
        Sid       = "Budgets", Effect = "Allow", Principal = { Service = "budgets.amazonaws.com" }, Action = "SNS:Publish",
        Resource  = aws_sns_topic.alerts.arn,
        Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.me.account_id } }
      },
    ]
  })
}

# The name is fixed: the QA deploy role may pass only bhojango-qa-budget-stop to Budgets.
resource "aws_iam_role" "budget_stop" {
  name                 = "${local.name}-budget-stop"
  permissions_boundary = "arn:aws:iam::${data.aws_caller_identity.me.account_id}:policy/bhojango-qa-boundary"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Principal = { Service = "budgets.amazonaws.com" }, Action = "sts:AssumeRole",
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.me.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "budget_stop" {
  name = "${local.name}-budget-stop"
  role = aws_iam_role.budget_stop.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "ec2:StopInstances", Resource = aws_instance.server.arn },
      { Effect = "Allow", Action = ["ec2:DescribeInstances", "ec2:DescribeInstanceStatus", "ssm:StartAutomationExecution", "ssm:GetAutomationExecution"], Resource = "*" },
    ]
  })
}

resource "aws_budgets_budget_action" "stop_qa" {
  budget_name        = var.budget_name
  action_type        = "RUN_SSM_DOCUMENTS"
  approval_model     = "AUTOMATIC"
  notification_type  = "ACTUAL"
  execution_role_arn = aws_iam_role.budget_stop.arn
  action_threshold {
    action_threshold_type  = "PERCENTAGE"
    action_threshold_value = 100
  }
  definition {
    ssm_action_definition {
      action_sub_type = "STOP_EC2_INSTANCES"
      region          = var.region
      instance_ids    = [aws_instance.server.id]
    }
  }
  subscriber {
    subscription_type = "SNS"
    address           = aws_sns_topic.alerts.arn
  }
  depends_on = [aws_sns_topic_policy.alerts, aws_iam_role_policy.budget_stop]
}
