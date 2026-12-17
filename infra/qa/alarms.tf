# Five alarms, emailed to alert_email when set. The budget's stop action (budget.tf) posts here too.
resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  server_dims = { InstanceId = aws_instance.server.id }
  db_dims     = { DBInstanceIdentifier = aws_db_instance.main.identifier }
  alarms = {
    # The server is down or impaired.
    instance-status = { ns = "AWS/EC2", metric = "StatusCheckFailed", dims = local.server_dims, stat = "Maximum", op = "GreaterThanThreshold", threshold = 0 }
    # Two country stacks share 4 GiB (files/compose.yml memory limits): the first sign they no longer fit.
    memory = { ns = "CWAgent", metric = "mem_used_percent", dims = local.server_dims, stat = "Average", op = "GreaterThanThreshold", threshold = 90 }
    disk   = { ns = "CWAgent", metric = "disk_used_percent", dims = local.server_dims, stat = "Maximum", op = "GreaterThanOrEqualToThreshold", threshold = 80 }
    db-cpu = { ns = "AWS/RDS", metric = "CPUUtilization", dims = local.db_dims, stat = "Average", op = "GreaterThanThreshold", threshold = 80 }
    # 2 GB left of 20.
    db-free-storage = { ns = "AWS/RDS", metric = "FreeStorageSpace", dims = local.db_dims, stat = "Minimum", op = "LessThanThreshold", threshold = 2147483648 }
  }
}

resource "aws_cloudwatch_metric_alarm" "qa" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value.ns
  metric_name         = each.value.metric
  dimensions          = each.value.dims
  statistic           = each.value.stat
  period              = 300
  evaluation_periods  = 2
  threshold           = each.value.threshold
  comparison_operator = each.value.op
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
