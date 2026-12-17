# A `terraform plan` of QA with the AWS provider mocked (no credentials, nothing in AWS): checks the sizes,
# privacy, tags and the 8 hosts. Run: terraform init -backend=false && terraform test (infra/qa).
mock_provider "aws" {
  override_during = plan # the mocked values below are known in the plan
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-west-2a", "us-west-2b", "us-west-2c"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
  mock_resource "aws_db_instance" {
    defaults = { address = "bhojango-qa-db.example.us-west-2.rds.amazonaws.com" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::bhojango-qa-uploads" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-west-2:123456789012:log-group:/bhojango/qa" }
  }
  mock_resource "aws_instance" {
    defaults = { id = "i-0123456789abcdef0", arn = "arn:aws:ec2:us-west-2:123456789012:instance/i-0123456789abcdef0" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-west-2:123456789012:bhojango-qa-alerts" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/bhojango-qa-server" }
  }
}

run "qa_server_sizes_and_privacy" {
  command = plan

  assert {
    condition     = aws_instance.server.instance_type == "t4g.medium" && aws_instance.server.root_block_device[0].volume_size == 30 && aws_instance.server.root_block_device[0].volume_type == "gp3" && aws_instance.server.root_block_device[0].encrypted
    error_message = "One t4g.medium (arm64) with a 30 GB encrypted gp3 disk"
  }
  assert {
    condition     = aws_instance.server.metadata_options[0].http_tokens == "required" && aws_instance.server.metadata_options[0].http_put_response_hop_limit == 2
    error_message = "IMDSv2 only, reachable from the containers (2 hops)"
  }
  assert {
    condition     = toset([for r in aws_security_group.server.ingress : r.from_port]) == toset([80, 443]) && alltrue([for r in aws_security_group.server.ingress : r.from_port == r.to_port])
    error_message = "The server's security group opens 80 and 443 only (no SSH: access is SSM)"
  }
  assert {
    condition     = aws_eip.server.domain == "vpc"
    error_message = "A fixed Elastic IP for the 8 A records"
  }
  assert {
    condition     = aws_db_instance.main.engine == "postgres" && aws_db_instance.main.engine_version == "16" && aws_db_instance.main.instance_class == "db.t4g.micro" && aws_db_instance.main.allocated_storage == 20
    error_message = "RDS PostgreSQL 16, db.t4g.micro, 20 GB"
  }
  assert {
    condition     = aws_db_instance.main.storage_encrypted && aws_db_instance.main.backup_retention_period == 7 && !aws_db_instance.main.publicly_accessible && !aws_db_instance.main.multi_az
    error_message = "RDS encrypted, 7-day point-in-time restore, not public"
  }
  assert {
    condition     = toset([for r in aws_security_group.db.ingress : r.from_port]) == toset([5432]) && alltrue([for r in aws_security_group.db.ingress : try(length(r.cidr_blocks), 0) == 0])
    error_message = "The database takes Postgres from the server's security group only, never from an address range"
  }
  assert {
    condition     = aws_s3_bucket.uploads.bucket == "bhojango-qa-uploads" && aws_s3_bucket_public_access_block.uploads.block_public_acls && aws_s3_bucket_public_access_block.uploads.block_public_policy && aws_s3_bucket_public_access_block.uploads.ignore_public_acls && aws_s3_bucket_public_access_block.uploads.restrict_public_buckets
    error_message = "bhojango-qa-uploads is private"
  }
  assert {
    condition     = aws_s3_bucket_versioning.uploads.versioning_configuration[0].status == "Enabled" && one([for r in aws_s3_bucket_server_side_encryption_configuration.uploads.rule : one(r.apply_server_side_encryption_by_default).sse_algorithm]) == "AES256"
    error_message = "Uploads are versioned and encrypted"
  }
  assert {
    condition     = toset(keys(aws_s3_object.prefix)) == toset(["us", "in"]) && aws_s3_object.prefix["in"].key == "in/"
    error_message = "One prefix per country: us/ and in/"
  }
  assert {
    condition     = length(aws_cloudwatch_metric_alarm.qa) == 5
    error_message = "Five QA alarms"
  }
  assert {
    condition     = aws_iam_role.server.permissions_boundary == "arn:aws:iam::123456789012:policy/bhojango-qa-boundary" && startswith(aws_iam_role.server.name, "bhojango-qa-")
    error_message = "The server role is bhojango-qa-* and carries the QA permissions boundary"
  }
  assert {
    condition     = strcontains(aws_iam_role_policy.server.policy, "repository/bhojango-qa/*") && !strcontains(aws_iam_role_policy.server.policy, "repository/bhojango/")
    error_message = "The server pulls QA's images (bhojango-qa/*) only, never production's (bhojango/*)"
  }
}

run "qa_budget_stop" {
  command = plan

  assert {
    condition     = aws_budgets_budget_action.stop_qa.budget_name == "bhojango-monthly" && aws_budgets_budget_action.stop_qa.approval_model == "AUTOMATIC" && aws_budgets_budget_action.stop_qa.action_threshold[0].action_threshold_value == 100 && aws_budgets_budget_action.stop_qa.notification_type == "ACTUAL"
    error_message = "At 100% of actual spend the bhojango-monthly budget stops QA on its own"
  }
  assert {
    condition     = aws_budgets_budget_action.stop_qa.definition[0].ssm_action_definition[0].action_sub_type == "STOP_EC2_INSTANCES" && aws_budgets_budget_action.stop_qa.definition[0].ssm_action_definition[0].region == "us-west-2"
    error_message = "The action stops EC2 instances in us-west-2"
  }
  assert {
    condition     = aws_iam_role.budget_stop.name == "bhojango-qa-budget-stop" && aws_iam_role.budget_stop.permissions_boundary == "arn:aws:iam::123456789012:policy/bhojango-qa-boundary" && strcontains(aws_iam_role.budget_stop.assume_role_policy, "budgets.amazonaws.com")
    error_message = "The stop role is bhojango-qa-budget-stop (the name the QA deploy role may pass), under the QA boundary, trusted by Budgets only"
  }
  assert {
    condition     = jsondecode(aws_iam_role_policy.budget_stop.policy).Statement[0].Action == "ec2:StopInstances" && jsondecode(aws_iam_role_policy.budget_stop.policy).Statement[0].Resource == "arn:aws:ec2:us-west-2:123456789012:instance/i-0123456789abcdef0" && length(jsondecode(aws_iam_role_policy.budget_stop.policy).Statement) == 2
    error_message = "The stop role may stop the QA server (and look it up), nothing else"
  }
}

run "qa_names_and_tags" {
  command = plan

  assert {
    condition     = alltrue([for n in [aws_vpc.main.tags["Name"], aws_instance.server.tags["Name"], aws_db_instance.main.identifier, aws_s3_bucket.uploads.bucket, aws_sns_topic.alerts.name, aws_iam_role.server.name, aws_security_group.server.name, aws_security_group.db.name] : startswith(n, "bhojango-qa")])
    error_message = "Every QA resource is named bhojango-qa*"
  }
  assert {
    condition     = alltrue([for k, a in aws_cloudwatch_metric_alarm.qa : startswith(a.alarm_name, "bhojango-qa-")])
    error_message = "Alarms are named bhojango-qa-*"
  }
  assert {
    condition     = local.default_tags == { project = "bhojango", environment = "qa", managed_by = "terraform" }
    error_message = "The provider tags every resource project=bhojango, environment=qa (default_tags; SaaradhiGo's keys)"
  }
  assert {
    condition     = aws_instance.server.volume_tags["project"] == "bhojango" && aws_instance.server.volume_tags["environment"] == "qa"
    error_message = "The server's disk is tagged too"
  }
  assert {
    condition     = alltrue([for k, p in aws_ssm_parameter.backend : startswith(p.name, "/bhojango/qa/us/") || startswith(p.name, "/bhojango/qa/in/")])
    error_message = "Backend configuration lives under /bhojango/qa/<us|in>/"
  }
}

run "qa_two_countries" {
  command = plan

  override_resource {
    target          = random_password.db
    override_during = plan
    values          = { result = "test-only-password" } # gitleaks:allow (a test value, never a secret)
  }

  assert {
    condition     = toset(local.all_hosts) == toset(["qa.bhojango.com", "admin.qa.bhojango.com", "api.qa.bhojango.com", "rt.qa.bhojango.com", "qa.bhojango.in", "admin.qa.bhojango.in", "api.qa.bhojango.in", "rt.qa.bhojango.in"])
    error_message = "The 8 QA hosts of spec 03 §3"
  }
  assert {
    condition     = alltrue([for h in local.all_hosts : strcontains(local.caddyfile, "${h} {")])
    error_message = "Caddy serves all 8 hosts"
  }
  assert {
    condition     = strcontains(local.caddyfile, "api.qa.bhojango.in {\n\treverse_proxy core-api-in:8001") && strcontains(local.caddyfile, "api.qa.bhojango.com {\n\treverse_proxy core-api-us:8001") && strcontains(local.caddyfile, "rt.qa.bhojango.in {\n\treverse_proxy realtime-in:8004")
    error_message = "Each country's api. and rt. go to that country's own containers"
  }
  assert {
    condition     = length(local.user_data) < 16384
    error_message = "The server's user data fits EC2's 16 KB limit"
  }
  assert {
    condition     = toset(keys(local.compose.services)) == toset(["valkey", "osrm", "caddy", "web", "admin", "core-api-us", "realtime-us", "worker-us", "core-api-in", "realtime-in", "worker-in"])
    error_message = "Compose runs both country stacks, one web, one admin, Valkey, OSRM and Caddy"
  }
  assert {
    condition     = alltrue([for c in ["us", "in"] : alltrue([for s in ["core-api", "realtime", "worker"] : local.compose.services["${s}-${c}"].env_file == "/etc/bhojango/${c}.env"])])
    error_message = "Each country's containers read only that country's configuration"
  }
  assert {
    condition     = aws_ssm_parameter.backend["us/DEPLOYMENT_COUNTRY"].value == "US" && aws_ssm_parameter.backend["in/DEPLOYMENT_COUNTRY"].value == "IN"
    error_message = "Each stack knows its country (DEPLOYMENT_COUNTRY)"
  }
  assert {
    condition     = endswith(nonsensitive(aws_ssm_parameter.backend["us/DATABASE_URL"].value), "/bhojango_us?ssl=require") && endswith(nonsensitive(aws_ssm_parameter.backend["in/DATABASE_URL"].value), "/bhojango_in?ssl=require") && aws_ssm_parameter.backend["us/DATABASE_URL"].type == "SecureString"
    error_message = "Each country has its own database, over TLS, in a SecureString"
  }
  assert {
    condition     = aws_ssm_parameter.backend["us/UPLOADS_PREFIX"].value == "us/" && aws_ssm_parameter.backend["in/UPLOADS_PREFIX"].value == "in/"
    error_message = "Each country writes to its own uploads prefix"
  }
  assert {
    condition     = jsondecode(aws_ssm_parameter.web["CORE_INTERNAL_URLS"].value) == { US = "http://core-api-us:8001", IN = "http://core-api-in:8001" }
    error_message = "One web and one admin reach both core-apis through CORE_INTERNAL_URLS (spec 03 §5)"
  }
  assert {
    condition     = aws_ssm_parameter.backend["us/PEER_COUNTRIES"].value == "IN" && aws_ssm_parameter.backend["in/PEER_COUNTRIES"].value == "US" && aws_ssm_parameter.backend["us/PEER_TOTALS_SECRET"].type == "SecureString"
    error_message = "The two stacks are each other's peers for the totals view (spec 03 §6)"
  }
  assert {
    condition     = alltrue([for k in ["PAYMENT_PROVIDER", "PAYOUT_PROVIDER"] : aws_ssm_parameter.backend["us/${k}"].value == "fake" && aws_ssm_parameter.backend["in/${k}"].value == "fake"]) && aws_ssm_parameter.backend["in/SMS_PROVIDER"].value == "log"
    error_message = "QA uses fakes and test senders only"
  }
}
