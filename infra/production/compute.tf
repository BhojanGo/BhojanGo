# Two auto-scaling groups in the public subnets, Graviton (arm64) AL2023, containers on the host network:
#   app     2 x t4g.medium (scales to 4): core-api :8001, realtime :8004, web :3000, admin :3001
#   worker  1 x t4g.small: the worker (timers, outbox, notifications): exactly one
# Configuration from SSM Parameter Store at boot (<ssm_prefix>/backend/, /web/); images are the digests the
# release records in <ssm_prefix>/deploy/<image>. A release records new digests, takes a snapshot, migrates
# (infra/scripts/pre-migration-snapshot.sh), then refreshes the groups; no host is changed by hand.

data "aws_ssm_parameter" "al2023_arm64" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

data "aws_caller_identity" "me" {}

locals {
  registry = "${data.aws_caller_identity.me.account_id}.dkr.ecr.${var.region}.amazonaws.com"
  log_root = "/bhojango/${local.env}"

  # What the ALB sends where (edge.tf) and what runs on each app instance.
  services = {
    core-api = { port = 8001, health = "/health/ready", host = "api", priority = 10 }
    realtime = { port = 8004, health = "/health/ready", host = "realtime", priority = 20 }
    web      = { port = 3000, health = "/", host = "www", priority = 30 }
    admin    = { port = 3001, health = "/login", host = "admin", priority = 40 }
  }

  # Valkey databases as on Railway: core-api 0, realtime 3, the event bus 5.
  valkey = "redis://${aws_elasticache_replication_group.main.primary_endpoint_address}:6379"
  roles = {
    app = {
      instance_type = var.app_instance_type, min = var.images_ready ? 2 : 0, max = 4,
      containers = [
        { name = "core-api", image = "core-api", env = "backend", command = "sh core_api/start.sh",
        vars = { SERVICE_NAME = "core-api", PORT = "8001", REDIS_URL = "${local.valkey}/0", JWKS_URL = "", WEB_CONCURRENCY_MAX = "2", DB_POOL_SIZE = "8", DB_MAX_OVERFLOW = "4" } },
        { name = "realtime", image = "realtime", env = "backend", command = "",
        vars = { SERVICE_NAME = "realtime", PORT = "8004", REDIS_URL = "${local.valkey}/3", KITCHEN_LIVE_REDIS_URL = "${local.valkey}/0", CORE_API_URL = "http://127.0.0.1:8001", JWKS_URL = "http://127.0.0.1:8001/.well-known/jwks.json" } },
        { name = "web", image = "web", env = "web", command = "", vars = { PORT = "3000" } },
        { name = "admin", image = "admin", env = "web", command = "", vars = { PORT = "3001" } },
      ]
    }
    worker = {
      instance_type = var.worker_instance_type, min = var.images_ready ? 1 : 0, max = 1,
      containers = [
        { name = "worker", image = "worker", env = "backend", command = "",
        vars = { SERVICE_NAME = "worker", PORT = "8006", REDIS_URL = "${local.valkey}/0", DB_POOL_SIZE = "5", REALTIME_INTERNAL_URL = "https://${local.hosts.realtime}" } },
      ]
    }
  }

  # Non-secret values Terraform knows. Secrets (JWT_PRIVATE_KEY, INTERNAL_SERVICE_SECRET, IDENTITY_DATA_KEYS,
  # PEER_TOTALS_SECRET, payment and OTP keys, EMAIL_FROM...) are added beside them by hand as SecureString
  # (docs/launch/production-config.md, Phase 4); DATABASE_URL is built at boot from the RDS-managed secret.
  backend_config = merge({
    APP_ENV             = "production"
    DEPLOYMENT_COUNTRY  = local.code
    PEER_COUNTRIES      = local.code == "US" ? "IN" : "US"
    EVENT_BUS           = "redis"
    EVENT_BUS_REDIS_URL = "${local.valkey}/5"
    CORE_API_URL        = "https://${local.hosts.api}"
    JWKS_URL            = "https://${local.hosts.api}/.well-known/jwks.json"
    CORS_ORIGINS        = jsonencode(["https://${local.hosts.www}", "https://${local.hosts.admin}"])
    PUBLIC_WEB_URL      = "https://${local.hosts.www}"
    PUBLIC_API_URL      = "https://${local.hosts.api}"
    PAYMENT_PROVIDER    = "live"
    PAYOUT_PROVIDER     = "live"
    PUSH_PROVIDER       = "live"
    EMAIL_PROVIDER      = "ses"
    SES_REGION          = var.region # spec 03 §7: each country's own SES region
    EMAIL_FROM_NAME     = "BhojanGo"
    STORAGE_PROVIDER    = "s3"
    UPLOADS_BUCKET      = aws_s3_bucket.uploads.bucket
    AWS_REGION          = var.region
    ROUTING_PROVIDER    = "straight_line" # OSRM runs in QA only (aws-plan.md §2)
    LOG_FORMAT          = "json"
    }, local.code == "US" ? {
    OTP_PROVIDER = "twilio_verify"
    SMS_PROVIDER = "off"
    } : {
    OTP_PROVIDER = "local" # core-api makes the code, the worker sends it through MSG91 (spec 03 §7)
    SMS_PROVIDER = "live"
  })

  web_config = {
    APP_ENV            = "production"
    CORE_INTERNAL_URLS = jsonencode({ (local.code) = "http://127.0.0.1:8001" }) # spec 03 §5: only its own country
  }
}

resource "aws_ssm_parameter" "backend" {
  for_each = local.backend_config
  name     = "${local.ssm_prefix}/backend/${each.key}"
  type     = "String"
  value    = each.value
}

resource "aws_ssm_parameter" "web" {
  for_each = local.web_config
  name     = "${local.ssm_prefix}/web/${each.key}"
  type     = "String"
  value    = each.value
}

resource "aws_iam_role" "instance" {
  name = "${local.name}-instance"
  # Required by the production deploy role (infra/bootstrap/github-oidc.yml): the ceiling for this role.
  permissions_boundary = "arn:aws:iam::${data.aws_caller_identity.me.account_id}:policy/bhojango-prod-boundary"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "instance" {
  for_each   = toset(["AmazonSSMManagedInstanceCore", "CloudWatchAgentServerPolicy"])
  role       = aws_iam_role.instance.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

resource "aws_iam_role_policy" "instance" {
  name = "${local.name}-instance"
  role = aws_iam_role.instance.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"],
      Resource = "arn:aws:ecr:${var.region}:${data.aws_caller_identity.me.account_id}:repository/bhojango/*" },
      { Effect = "Allow", Action = ["ssm:GetParametersByPath", "ssm:GetParameter", "ssm:GetParameters"],
      Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.me.account_id}:parameter${local.ssm_prefix}/*" },
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"],
      Resource = aws_db_instance.main.master_user_secret[0].secret_arn },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"],
      Resource = [aws_s3_bucket.uploads.arn, "${aws_s3_bucket.uploads.arn}/*"] },
      { Effect = "Allow", Action = ["ses:SendEmail", "ses:SendRawEmail"],
        Resource = [
          "arn:aws:ses:${var.region}:${data.aws_caller_identity.me.account_id}:identity/${local.domain}",
          "arn:aws:ses:${var.region}:${data.aws_caller_identity.me.account_id}:configuration-set/${local.name}",
      ] },
      { Effect = "Allow", Action = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"],
      Resource = ["arn:aws:logs:${var.region}:${data.aws_caller_identity.me.account_id}:log-group:${local.log_root}/*"] },
    ]
  })
}

resource "aws_iam_instance_profile" "instance" {
  name = "${local.name}-instance"
  role = aws_iam_role.instance.name
}

resource "aws_launch_template" "role" {
  for_each      = local.roles
  name          = "${local.name}-${each.key}"
  image_id      = data.aws_ssm_parameter.al2023_arm64.value
  instance_type = each.value.instance_type
  iam_instance_profile {
    arn = aws_iam_instance_profile.instance.arn
  }
  network_interfaces {
    associate_public_ip_address = true # outbound to ECR, SSM and providers; inbound only from the ALB
    security_groups             = [aws_security_group.app.id]
    delete_on_termination       = true
  }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 2
  }
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size = 20
      volume_type = "gp3"
      encrypted   = true
    }
  }
  user_data = base64encode(templatefile("${path.module}/user_data.sh.tftpl", {
    region     = var.region
    registry   = local.registry
    ssm_prefix = local.ssm_prefix
    log_root   = local.log_root
    db_secret  = aws_db_instance.main.master_user_secret[0].secret_arn
    db_host    = aws_db_instance.main.address
    db_name    = aws_db_instance.main.db_name
    containers = each.value.containers
  }))
  dynamic "tag_specifications" {
    for_each = ["instance", "volume", "network-interface"]
    content {
      resource_type = tag_specifications.value
      tags          = merge(local.default_tags, { Name = "${local.name}-${each.key}", role = each.key })
    }
  }
}

resource "aws_autoscaling_group" "role" {
  for_each                  = local.roles
  name                      = "${local.name}-${each.key}"
  min_size                  = each.value.min
  max_size                  = each.value.max
  vpc_zone_identifier       = aws_subnet.public[*].id
  target_group_arns         = each.key == "app" ? [for tg in aws_lb_target_group.service : tg.arn] : []
  health_check_type         = each.key == "app" ? "ELB" : "EC2"
  health_check_grace_period = 300
  enabled_metrics           = ["GroupInServiceInstances"]
  launch_template {
    id      = aws_launch_template.role[each.key].id
    version = aws_launch_template.role[each.key].latest_version
  }
  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = each.key == "worker" ? 0 : 50
    }
  }
  lifecycle {
    ignore_changes = [desired_capacity]
  }
  tag {
    key                 = "Name"
    value               = "${local.name}-${each.key}"
    propagate_at_launch = true
  }
}

resource "aws_autoscaling_policy" "cpu" {
  for_each               = { for k, v in local.roles : k => v if v.max > 1 }
  name                   = "${local.name}-${each.key}-cpu"
  autoscaling_group_name = aws_autoscaling_group.role[each.key].name
  policy_type            = "TargetTrackingScaling"
  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }
    target_value = 60
  }
}
