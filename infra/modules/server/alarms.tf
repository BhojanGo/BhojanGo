# Three alarms per server (nine for the account: CloudWatch's free tier is 10 alarms and 10 custom metrics), e-mailed
# through one SNS topic. The server also publishes here itself when a backup or the weekly restore test fails.
# Whether the sites answer is checked from outside by .github/workflows/uptime.yml.
resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  server_dims = { InstanceId = aws_instance.server.id }
  alarms = {
    # The server is down or impaired (also a Spot interruption on QA).
    status = { ns = "AWS/EC2", metric = "StatusCheckFailed", stat = "Maximum", op = "GreaterThanThreshold", threshold = 0, missing = "breaching" }
    # CloudWatch agent (files/cloudwatch-agent.json): the stack no longer fits in memory, or the disk fills.
    memory = { ns = "CWAgent", metric = "mem_used_percent", stat = "Average", op = "GreaterThanThreshold", threshold = 90, missing = "missing" }
    disk   = { ns = "CWAgent", metric = "disk_used_percent", stat = "Maximum", op = "GreaterThanOrEqualToThreshold", threshold = 80, missing = "missing" }
  }
}

resource "aws_cloudwatch_metric_alarm" "server" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value.ns
  metric_name         = each.value.metric
  dimensions          = local.server_dims
  statistic           = each.value.stat
  period              = 300
  evaluation_periods  = 2
  threshold           = each.value.threshold
  comparison_operator = each.value.op
  treat_missing_data  = each.value.missing
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
