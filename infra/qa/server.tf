data "aws_ssm_parameter" "al2023_arm64" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

data "aws_caller_identity" "me" {}

resource "aws_iam_role" "server" {
  name = "${local.name}-server"
  # Required by the QA deploy role (infra/bootstrap/github-oidc.yml): the ceiling for this role.
  permissions_boundary = "arn:aws:iam::${data.aws_caller_identity.me.account_id}:policy/bhojango-qa-boundary"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "server" {
  for_each   = toset(["AmazonSSMManagedInstanceCore", "CloudWatchAgentServerPolicy"])
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

resource "aws_iam_role_policy" "server" {
  name = "${local.name}-server"
  role = aws_iam_role.server.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"],
      Resource = "arn:aws:ecr:${var.region}:${data.aws_caller_identity.me.account_id}:repository/bhojango-qa/*" },
      { Effect = "Allow", Action = ["ssm:GetParametersByPath", "ssm:GetParameter", "ssm:GetParameters"],
      Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.me.account_id}:parameter${local.ssm_prefix}/*" },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"],
      Resource = [aws_s3_bucket.uploads.arn, "${aws_s3_bucket.uploads.arn}/*"] },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"],
      Resource = ["${aws_cloudwatch_log_group.qa.arn}", "${aws_cloudwatch_log_group.qa.arn}:*"] },
    ]
  })
}

resource "aws_iam_instance_profile" "server" {
  name = "${local.name}-server"
  role = aws_iam_role.server.name
}

resource "aws_cloudwatch_log_group" "qa" {
  name              = "/bhojango/qa"
  retention_in_days = 14
}

locals {
  # Parsed so tests/plan.tftest.hcl can check the stack; the server gets the file as is.
  compose   = yamldecode(file("${path.module}/files/compose.yml"))
  caddyfile = templatefile("${path.module}/files/Caddyfile.tftpl", { hosts = local.hosts })
  user_data = templatefile("${path.module}/files/user_data.sh.tftpl", {
    compose_version = "v2.29.7"
    compose_sha256  = "6e9fbd5daa20dca5d7d89145081ae8155d68ef2928b497d9f85b54fe0f9dbb2c" # docker-compose-linux-aarch64
    region          = var.region
    ssm_prefix      = local.ssm_prefix
    compose_b64     = filebase64("${path.module}/files/compose.yml")
    deploy_b64      = filebase64("${path.module}/files/deploy.sh")
    cwagent_b64     = filebase64("${path.module}/files/cloudwatch-agent.json")
    caddyfile_b64   = base64encode(local.caddyfile)
  })
}

resource "aws_instance" "server" {
  ami                         = data.aws_ssm_parameter.al2023_arm64.value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public[0].id
  vpc_security_group_ids      = [aws_security_group.server.id]
  iam_instance_profile        = aws_iam_instance_profile.server.name
  user_data_replace_on_change = true
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required" # IMDSv2 only
    # 2 hops: the containers (core-api's uploads) reach the instance role through Docker's bridge.
    http_put_response_hop_limit = 2
  }
  root_block_device {
    volume_size           = 30 # 13 containers' images, two architectures never stored (arm64 only)
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true
  }
  user_data = local.user_data
  # A new AL2023 release must not replace the server on the next apply.
  lifecycle {
    ignore_changes = [ami]
  }
  tags        = { Name = "${local.name}-server", role = "qa-server" }
  volume_tags = { Name = "${local.name}-server", project = "bhojango", environment = "qa" }
}

# Fixed address: the 8 A records survive a replaced server.
resource "aws_eip" "server" {
  domain   = "vpc"
  instance = aws_instance.server.id
  tags     = { Name = "${local.name}-server" }
}
