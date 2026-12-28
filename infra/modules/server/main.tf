# One BhojanGo server (docs/launch/aws-plan.md): one EC2 Graviton instance with an Elastic IP running the whole
# environment under docker compose: core-api, realtime and worker per country, one web and one admin (the host
# picks the country, spec 03 §5), Postgres with PostGIS, Valkey, OSRM, and Caddy with Let's Encrypt for
# HTTPS. No RDS, load balancer, NAT, ElastiCache, multi-AZ or cross-region copies. Postgres is dumped to S3 in
# the same region every day (30 days) and a restore is tested every week (files/backup.sh, restore-test.sh).
#
# The server's files (compose, Caddyfile, scripts, timers) are objects under s3://<backups>/config/; the server
# syncs them before every deploy (files/sync.sh), so changing them never replaces the server. user_data runs once.

data "aws_caller_identity" "me" {}
data "aws_partition" "current" {}

data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_ssm_parameter" "al2023_arm64" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

locals {
  name       = "bhojango-${var.env}"
  ssm_prefix = "/bhojango/${var.env}"
  account    = data.aws_caller_identity.me.account_id
  partition  = data.aws_partition.current.partition
  production = startswith(var.env, "production-")
  # One image registry for every environment, in us-west-2 (infra/shared): immutable tags, pulled by digest.
  registry  = "${local.account}.dkr.ecr.us-west-2.amazonaws.com"
  az        = data.aws_availability_zones.available.names[0]
  all_hosts = concat(local.country_hosts, local.brand_host_list)
  country_hosts = flatten([for c, v in var.countries : concat(
    [v.hosts.web, v.hosts.admin, v.hosts.api, v.hosts.realtime], v.redirect_host == "" ? [] : [v.redirect_host]
  )])
  brand_host_list = flatten([for c, hs in var.brand_hosts : hs])
}

# --- Network: one public subnet, no NAT ---------------------------------------------------------------------

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = local.name }
}

resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, 0)
  availability_zone = local.az
  tags              = { Name = "${local.name}-public" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${local.name}-public" }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# 80 and 443 only, straight to Caddy. No SSH: a shell is SSM Session Manager.
resource "aws_security_group" "server" {
  name        = "${local.name}-server"
  description = "BhojanGo ${var.env}: Caddy on 80 and 443 only"
  vpc_id      = aws_vpc.main.id
  dynamic "ingress" {
    for_each = [80, 443]
    content {
      description = "Caddy"
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }
  egress {
    description = "ECR, SSM, S3, Lets Encrypt, providers"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# --- The server's role: its own parameters, buckets, log group and topic; images from bhojango/* -------------

resource "aws_iam_role" "server" {
  name = "${local.name}-server"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "server" {
  for_each   = toset(["AmazonSSMManagedInstanceCore", "CloudWatchAgentServerPolicy"])
  role       = aws_iam_role.server.name
  policy_arn = "arn:${local.partition}:iam::aws:policy/${each.key}"
}

locals {
  param_arn = "arn:${local.partition}:ssm:${var.region}:${local.account}:parameter${local.ssm_prefix}"
  server_statements = concat([
    { Sid = "EcrLogin", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
    { Sid    = "EcrPull", Effect = "Allow",
      Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"],
    Resource = "arn:${local.partition}:ecr:us-west-2:${local.account}:repository/bhojango/*" },
    { Sid = "OwnParameters", Effect = "Allow", Action = ["ssm:GetParametersByPath", "ssm:GetParameter", "ssm:GetParameters"],
    Resource = ["${local.param_arn}", "${local.param_arn}/*"] },
    # AmazonSSMManagedInstanceCore allows ssm:GetParameter on *; this Deny is the real boundary.
    { Sid = "NoOtherParameters", Effect = "Deny", Action = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"],
    NotResource = ["${local.param_arn}", "${local.param_arn}/*"] },
    # deploy.sh makes the missing generated secrets once; it may never overwrite one.
    { Sid = "MakeMissingSecrets", Effect = "Allow", Action = ["ssm:PutParameter"], Resource = "${local.param_arn}/secret/*" },
    { Sid = "NeverOverwriteSecrets", Effect = "Deny", Action = ["ssm:PutParameter"], Resource = "${local.param_arn}/secret/*",
    Condition = { StringEquals = { "ssm:Overwrite" = "true" } } },
    { Sid = "ListBuckets", Effect = "Allow", Action = ["s3:ListBucket"], Resource = [aws_s3_bucket.backups.arn, aws_s3_bucket.uploads.arn] },
    # Backups: write and read dumps, read config; never delete (the lifecycle expires them).
    { Sid = "Backups", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${aws_s3_bucket.backups.arn}/*" },
    { Sid = "Uploads", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = "${aws_s3_bucket.uploads.arn}/*" },
    { Sid = "Logs", Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"],
    Resource = [aws_cloudwatch_log_group.server.arn, "${aws_cloudwatch_log_group.server.arn}:*"] },
    { Sid = "Alerts", Effect = "Allow", Action = ["sns:Publish"], Resource = aws_sns_topic.alerts.arn },
    ], var.ses_domain == "" ? [] : [
    { Sid = "SendMailAsOwnDomain", Effect = "Allow", Action = ["ses:SendEmail", "ses:SendRawEmail"],
      Resource = [
        "arn:${local.partition}:ses:${var.region}:${local.account}:identity/${var.ses_domain}",
        "arn:${local.partition}:ses:${var.region}:${local.account}:configuration-set/${local.name}",
    ] },
  ])
}

resource "aws_iam_role_policy" "server" {
  name   = "${local.name}-server"
  role   = aws_iam_role.server.id
  policy = jsonencode({ Version = "2012-10-17", Statement = local.server_statements })
}

resource "aws_iam_instance_profile" "server" {
  name = "${local.name}-server"
  role = aws_iam_role.server.name
}

resource "aws_cloudwatch_log_group" "server" {
  name              = "/bhojango/${var.env}"
  retention_in_days = var.log_retention_days
}

# --- The server ---------------------------------------------------------------------------------------------

locals {
  user_data = templatefile("${path.module}/files/user_data.sh.tftpl", {
    compose_version = "v2.29.7"
    compose_sha256  = "6e9fbd5daa20dca5d7d89145081ae8155d68ef2928b497d9f85b54fe0f9dbb2c" # docker-compose-linux-aarch64
    swap_mb         = var.swap_mb
    server_conf     = local.server_conf
    sync_sh         = file("${path.module}/files/sync.sh")
  })
  server_conf = join("", [for k, v in {
    ENV       = var.env
    REGION    = var.region
    PREFIX    = local.ssm_prefix
    BUCKET    = aws_s3_bucket.backups.bucket
    TOPIC     = aws_sns_topic.alerts.arn
    REGISTRY  = local.registry
    COUNTRIES = join(" ", sort(keys(var.countries)))
    DATABASES = join(" ", [for c in sort(keys(var.countries)) : var.countries[c].db])
    OSRM      = var.osrm ? "1" : "0"
  } : "${k}='${v}'\n"]) # quoted: COUNTRIES and DATABASES hold spaces (the file is sourced)
}

resource "aws_instance" "server" {
  ami                     = data.aws_ssm_parameter.al2023_arm64.value
  instance_type           = var.instance_type
  subnet_id               = aws_subnet.public.id
  vpc_security_group_ids  = [aws_security_group.server.id]
  iam_instance_profile    = aws_iam_instance_profile.server.name
  disable_api_termination = !var.spot # Spot instances cannot have termination protection
  user_data_base64        = base64gzip(local.user_data)

  credit_specification {
    cpu_credits = var.cpu_credits
  }

  dynamic "instance_market_options" {
    for_each = var.spot ? [1] : []
    content {
      market_type = "spot"
      spot_options {
        spot_instance_type             = "persistent"
        instance_interruption_behavior = "stop" # the disk (and Postgres) stays; AWS starts it again
      }
    }
  }

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required" # IMDSv2 only
    # 2 hops: the containers (core-api's uploads, SES) reach the instance role through Docker's bridge.
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_size = var.volume_gb
    volume_type = "gp3"
    encrypted   = true
    # Postgres lives on this disk: a terminated production server leaves it behind.
    delete_on_termination = !local.production
    tags                  = { Name = "${local.name}-server" }
  }

  # A new AL2023 release or a changed boot script must never replace the server (Postgres is on its disk);
  # the files it runs come from S3 at every deploy.
  lifecycle {
    ignore_changes = [ami, user_data, user_data_base64]
  }

  tags = { Name = "${local.name}-server", deploy-target = var.env }
}

# Fixed address for the A records at the registrar.
resource "aws_eip" "server" {
  domain   = "vpc"
  instance = aws_instance.server.id
  tags     = { Name = "${local.name}-server" }
}
