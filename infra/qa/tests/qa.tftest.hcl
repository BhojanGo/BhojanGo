# A mocked `terraform plan` of QA (no credentials, nothing in AWS): sizes, privacy, the stack and the 8 hosts.
# Run: terraform init -backend=false && terraform test (infra/qa).
mock_provider "aws" {
  override_during = plan
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-west-2a", "us-west-2b"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::bhojango-qa-backups", id = "bhojango-qa-backups", bucket = "bhojango-qa-backups" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-west-2:123456789012:log-group:/bhojango/qa" }
  }
  mock_resource "aws_instance" {
    defaults = { id = "i-0123456789abcdef0", arn = "arn:aws:ec2:us-west-2:123456789012:instance/i-0123456789abcdef0" }
  }
  mock_resource "aws_eip" {
    defaults = { public_ip = "203.0.113.10" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-west-2:123456789012:bhojango-qa-alerts" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/bhojango-qa-server" }
  }
}

run "qa" {
  command = plan

  assert {
    condition     = module.server.compose.services["postgres"].image == "$${POSTGRES_IMAGE}" && length(module.server.compose.services) == 12
    error_message = "12 containers: Postgres, Valkey, OSRM, web, admin, Caddy and core-api, realtime, worker per country"
  }
  assert {
    condition     = alltrue([for c in ["us", "in"] : alltrue([for s in ["core-api", "realtime", "worker"] : contains(keys(module.server.compose.services), "${s}-${c}")])])
    error_message = "Both country stacks run on the one server"
  }
  assert {
    condition     = contains(module.server.compose.services["core-api-us"].networks.default.aliases, "core-api") && length(module.server.compose.services["core-api-in"].networks.default.aliases) == 0
    error_message = "The US stack answers to core-api for web and admin's build-time rewrites"
  }
  assert {
    condition     = sum([for s in module.server.compose.services : tonumber(trimsuffix(s.mem_limit, "m"))]) <= 6000
    error_message = "Memory caps stay near the t4g.medium (4 GiB + 2 GiB swap)"
  }
  assert {
    condition     = keys(module.server.compose.services["caddy"]) != null && module.server.compose.services["caddy"].ports == ["80:80", "443:443"] && length([for k, s in module.server.compose.services : k if try(length(s.ports), 0) > 0]) == 1
    error_message = "Only Caddy publishes ports"
  }
  assert {
    condition     = length(regexall("(?m)^(qa|admin\\.qa|api\\.qa|rt\\.qa)\\.(in\\.)?bhojango\\.com \\{", module.server.caddyfile)) == 8
    error_message = "Caddy serves the 8 QA hosts"
  }
  assert {
    condition = (strcontains(module.server.caddyfile, "bhojango.com, www.bhojango.com {")
      && strcontains(module.server.caddyfile, "@listed path /account/delete /account/delete/* /privacy")
      && strcontains(module.server.caddyfile, "redir @listed https://qa.bhojango.com{uri} 302")
    && strcontains(module.server.caddyfile, "redir @listed https://qa.in.bhojango.com{uri} 302"))
    error_message = "The public domains serve only the listed pages (account deletion, privacy, terms), redirected to QA's web host"
  }
  assert {
    condition     = length(module.server.dns_records) == 11 && alltrue([for r in module.server.dns_records : r.type == "A"])
    error_message = "11 A records to the Elastic IP (8 QA hosts, 3 public-domain hosts)"
  }
  assert {
    condition     = strcontains(module.server.server_conf, "DATABASES='bhojango_in bhojango_us'\n") && strcontains(module.server.server_conf, "OSRM='1'\n") && strcontains(module.server.server_conf, "REGION='us-west-2'\n")
    error_message = "One database per country; OSRM on QA"
  }
  assert {
    condition     = strcontains(module.server.secrets_list, "us JWT_PRIVATE_KEY rsa\n") && strcontains(module.server.secrets_list, "shared PEER_TOTALS_SECRET token\n") && strcontains(module.server.secrets_list, "shared QA_FIXTURE_KEY token\n") && strcontains(module.server.secrets_list, "db POSTGRES_PASSWORD hex\n")
    error_message = "QA secrets are made on the server"
  }
}

run "qa_server" {
  command = plan
  module {
    source = "../modules/server"
  }
  variables {
    env               = "qa"
    region            = "us-west-2"
    vpc_cidr          = "10.60.0.0/16"
    spot              = true
    cpu_credits       = "standard"
    osrm              = true
    volume_gb         = 30
    web_settings      = { APP_ENV = "qa" }
    generated_secrets = {}

    tls_fallback_internal = false

    countries = {
      us = { code = "US", domain = "bhojango.com", db = "bhojango_us", valkey = { core = 0, realtime = 3, bus = 5 },
        hosts = { web = "qa.bhojango.com", admin = "admin.qa.bhojango.com", api = "api.qa.bhojango.com", realtime = "rt.qa.bhojango.com" },
      settings = { APP_ENV = "qa" } }
    }
  }

  assert {
    condition     = aws_instance.server.instance_type == "t4g.medium" && aws_instance.server.instance_market_options[0].market_type == "spot" && aws_instance.server.instance_market_options[0].spot_options[0].instance_interruption_behavior == "stop" && aws_instance.server.credit_specification[0].cpu_credits == "standard"
    error_message = "QA: t4g.medium Spot that stops (keeps its disk) on interruption, never billed for bursts"
  }
  assert {
    condition     = aws_instance.server.root_block_device[0].volume_size == 30 && aws_instance.server.root_block_device[0].volume_type == "gp3" && aws_instance.server.root_block_device[0].encrypted
    error_message = "30 GB encrypted gp3"
  }
  assert {
    condition     = strcontains(local.server_conf, "COUNTRIES='us'\n") && strcontains(local.server_conf, "ENV='qa'\n") && strcontains(local.config_files["server.conf"], "DATABASES='bhojango_us'")
    error_message = "server.conf: every value quoted (it is sourced; COUNTRIES and DATABASES hold spaces), also synced from S3"
  }
  assert {
    condition     = !strcontains(local.caddyfile, "cert_issuer")
    error_message = "QA Caddy: real Let's Encrypt certificates only (DNS points here), no internal fallback"
  }
  assert {
    condition     = aws_instance.server.metadata_options[0].http_tokens == "required" && aws_instance.server.metadata_options[0].http_put_response_hop_limit == 2
    error_message = "IMDSv2 only, reachable from the containers (2 hops)"
  }
  assert {
    condition     = toset([for r in aws_security_group.server.ingress : r.from_port]) == toset([80, 443]) && alltrue([for r in aws_security_group.server.ingress : r.from_port == r.to_port])
    error_message = "80 and 443 only (no SSH: access is SSM)"
  }
  assert {
    condition     = aws_s3_bucket.backups.bucket == "bhojango-qa-backups" && aws_s3_bucket.uploads.bucket == "bhojango-qa-uploads" && alltrue([for b in aws_s3_bucket_public_access_block.this : b.block_public_acls && b.block_public_policy && b.ignore_public_acls && b.restrict_public_buckets])
    error_message = "Both buckets are private"
  }
  assert {
    condition     = alltrue([for r in aws_s3_bucket_lifecycle_configuration.backups.rule : r.expiration[0].days == 30 if length(r.expiration) > 0]) && length([for r in aws_s3_bucket_lifecycle_configuration.backups.rule : r if length(r.expiration) > 0]) == 3
    error_message = "Dumps (daily, pre-migrate) and restore-test reports expire after 30 days"
  }
  assert {
    condition     = toset(keys(aws_cloudwatch_metric_alarm.server)) == toset(["status", "memory", "disk"]) && aws_cloudwatch_metric_alarm.server["disk"].threshold == 80
    error_message = "Three alarms: status check, memory, disk at 80%"
  }
  assert {
    condition     = length(aws_sesv2_email_identity.domain) == 0
    error_message = "QA sends no real e-mail"
  }
  assert {
    condition     = contains(keys(aws_s3_object.config), "systemd/bhojango-restore-test.timer") && strcontains(aws_s3_object.config["systemd/bhojango-restore-test.timer"].content, "OnCalendar=Sun *-*-* 12:00:00 UTC") && strcontains(aws_s3_object.config["systemd/bhojango-backup.timer"].content, "OnCalendar=*-*-* 10:00:00 UTC")
    error_message = "Daily backup at 10:00 UTC, restore test on Sundays two hours later"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.server.policy).Statement : s if s.Sid == "NeverOverwriteSecrets"]).Effect == "Deny" && one([for s in jsondecode(aws_iam_role_policy.server.policy).Statement : s if s.Sid == "Backups"]).Action == ["s3:GetObject", "s3:PutObject"]
    error_message = "The server makes missing secrets but never overwrites one, and never deletes a backup"
  }
}
