# A mocked plan of production-in (ap-south-1; no credentials, nothing in AWS).
# Run: terraform init -backend=false && terraform test -var-file=regions/in.tfvars -filter=tests/in.tftest.hcl
mock_provider "aws" {
  override_during = plan
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-south-1a", "ap-south-1b"] }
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
    defaults = { arn = "arn:aws:s3:::bhojango-production-in-backups", id = "bhojango-production-in-backups" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:ap-south-1:123456789012:log-group:/bhojango/production-in" }
  }
  mock_resource "aws_instance" {
    defaults = { id = "i-0123456789abcdef0", arn = "arn:aws:ec2:ap-south-1:123456789012:instance/i-0123456789abcdef0" }
  }
  mock_resource "aws_eip" {
    defaults = { public_ip = "203.0.113.20" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-south-1:123456789012:bhojango-production-in-alerts" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/bhojango-production-in-server" }
  }
}

run "production_in" {
  command = plan

  assert {
    condition     = length(module.server.compose.services) == 9 && contains(keys(module.server.compose.services), "osrm") && !contains(keys(module.server.compose.services), "core-api-us")
    error_message = "Nine containers (Postgres, Valkey, web, admin, Caddy, OSRM with this country's map, core-api, realtime, worker), this country's stack only"
  }
  assert {
    condition     = contains(module.server.compose.services["valkey"].volumes, "valkey-data:/data") && !contains(keys(module.server.compose.services["worker-in"].environment), "DEMO_RIDER_SIM")
    error_message = "Valkey keeps the event bus across restarts; no demo riders"
  }
  assert {
    condition     = strcontains(module.server.server_conf, "REGION='ap-south-1'\n") && strcontains(module.server.server_conf, "DATABASES='bhojango_in'\n") && strcontains(module.server.server_conf, "BUCKET='bhojango-production-in-backups'\n")
    error_message = "Server, database and backups all in ap-south-1"
  }
  assert {
    condition     = length(regexall("(?m)^(admin\\.|api\\.|rt\\.)?in\\.bhojango.com \\{", module.server.caddyfile)) == 4 && !strcontains(module.server.caddyfile, "redir")
    error_message = "Caddy serves in., admin.in., api.in. and rt.in.bhojango.com, no redirect host"
  }
  assert {
    condition     = length([for r in module.server.dns_records : r if r.type == "A"]) == 4 && length([for r in module.server.dns_records : r if r.type == "MX"]) == 1
    error_message = "4 A records and the SES MAIL FROM records"
  }
  assert {
    condition     = !strcontains(module.server.secrets_list, "PEER_TOTALS_SECRET") && !strcontains(module.server.secrets_list, "QA_FIXTURE_KEY") && strcontains(module.server.secrets_list, "in JWT_PRIVATE_KEY rsa\n")
    error_message = "The server makes its own keys; the peer key is set by a person (the same in both countries)"
  }
}

run "production_in_server" {
  command = plan
  module {
    source = "../modules/server"
  }
  variables {
    env               = "production-in"
    region            = "ap-south-1"
    vpc_cidr          = "10.0.0.0/16"
    valkey_persistent = true
    ses_domain        = "in.bhojango.com"
    backup_time_utc   = "21:30"
    web_settings      = { APP_ENV = "production" }
    generated_secrets = {}
    countries = {
      in = { code = "IN", domain = "in.bhojango.com", db = "bhojango_in", valkey = { core = 0, realtime = 3, bus = 5 }, redirect_host = "",
        hosts = { web = "in.bhojango.com", admin = "admin.in.bhojango.com", api = "api.in.bhojango.com", realtime = "rt.in.bhojango.com" },
      settings = { APP_ENV = "production" } }
    }
  }

  assert {
    condition     = aws_instance.server.instance_type == "t4g.medium" && length(aws_instance.server.instance_market_options) == 0 && aws_instance.server.disable_api_termination
    error_message = "On-demand t4g.medium with termination protection"
  }
  assert {
    condition     = !aws_instance.server.root_block_device[0].delete_on_termination && aws_instance.server.root_block_device[0].encrypted && aws_instance.server.root_block_device[0].volume_size == 20
    error_message = "The disk (Postgres) outlives the server; encrypted, 20 GB"
  }
  assert {
    condition     = aws_sesv2_email_identity.domain[0].email_identity == "in.bhojango.com" && aws_sesv2_email_identity_mail_from_attributes.domain[0].mail_from_domain == "mail.in.bhojango.com"
    error_message = "SES identity for in.bhojango.com in ap-south-1"
  }
  assert {
    condition     = aws_s3_bucket.backups.bucket == "bhojango-production-in-backups" && aws_s3_bucket.uploads.bucket == "bhojango-production-in-uploads"
    error_message = "Backups and uploads in the country's region"
  }
  assert {
    condition     = aws_instance.server.tags["deploy-target"] == "production-in" && length(aws_cloudwatch_metric_alarm.server) == 3
    error_message = "Tagged for its deploy role only; three alarms"
  }
  assert {
    condition     = length([for s in jsondecode(aws_iam_role_policy.server.policy).Statement : s if s.Sid == "SendMailAsOwnDomain"]) == 1
    error_message = "The server sends mail as its own domain only"
  }
}
