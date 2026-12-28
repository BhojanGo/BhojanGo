# QA on AWS us-west-2 (docs/launch/aws-plan.md; spec docs/specs/03-two-country.md): ONE t4g.medium Spot server
# running BOTH country stacks (core-api, realtime and worker per country; one web and one admin that pick the
# country by host), Postgres with bhojango_us and bhojango_in, Valkey, OSRM, and Caddy for the 8 hosts. Test data
# only. Applied by .github/workflows/infra.yml (plan-qa / apply-qa) through bhojango-github-infra; the code is
# deployed by deploy.yml from dev.
terraform {
  required_version = ">= 1.11.0" # terraform test: override_during
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.73, < 7.0"
    }
  }
  # bucket bhojango-tfstate-<account> (us-west-2), key qa/terraform.tfstate: -backend-config in infra.yml.
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "us-west-2"
  default_tags {
    tags = { project = "bhojango", environment = "qa", managed_by = "terraform" }
  }
}

variable "alert_email" {
  description = "Where the QA alarms, backup and restore-test failures are e-mailed (infra secret ALERT_EMAIL)."
  type        = string
  default     = ""
}

variable "spot" {
  description = "Spot (about USD 9.50 a month for the server instead of 24.53; aws-plan.md). false: on-demand."
  type        = bool
  default     = true
}

locals {
  # spec 03 §3 markets.json "qa": web, admin, api and realtime per country: 8 hosts.
  countries = {
    us = { code = "US", other = "IN", domain = "bhojango.com", db = "bhojango_us", valkey = { core = 0, realtime = 3, bus = 5 } }
    in = { code = "IN", other = "US", domain = "in.bhojango.com", db = "bhojango_in", valkey = { core = 1, realtime = 4, bus = 6 } }
  }
  hosts = { for c, v in local.countries : c => {
    web = "qa.${v.domain}", admin = "admin.qa.${v.domain}", api = "api.qa.${v.domain}", realtime = "rt.qa.${v.domain}"
  } }
}

module "server" {
  source        = "../modules/server"
  env           = "qa"
  region        = "us-west-2"
  vpc_cidr      = "10.60.0.0/16"
  instance_type = "t4g.medium"
  spot          = var.spot
  cpu_credits   = "standard" # QA never pays for bursts
  volume_gb     = 30         # Srini 18 Dec: room for both countries' images, OSRM and 30 days of logs
  swap_mb       = 2048
  osrm          = true
  # All 8 QA A records point here: real Let's Encrypt certificates only, no internal fallback (checks are strict).
  tls_fallback_internal = false
  # R69b: the Play listings' account-deletion, privacy and terms URLs on the public domains, until production launches
  brand_hosts = { us = ["bhojango.com", "www.bhojango.com"], in = ["in.bhojango.com"] }
  alert_email = var.alert_email
  # 10:00 UTC: 2-3 a.m. Pacific, 15:30 India (test data; either is fine).
  backup_time_utc    = "10:00"
  log_retention_days = 7

  countries = { for c, v in local.countries : c => {
    code   = v.code
    domain = v.domain
    db     = v.db
    valkey = v.valkey
    hosts  = local.hosts[c]
    settings = {
      APP_ENV            = "qa"
      DEPLOYMENT_COUNTRY = v.code
      PEER_COUNTRIES     = jsonencode([v.other]) # a list setting: JSON (pydantic)
      EVENT_BUS          = "redis"
      CORE_API_URL       = "http://core-api-${c}:8001"
      JWKS_URL           = "http://core-api-${c}:8001/.well-known/jwks.json"
      CORS_ORIGINS       = jsonencode(["https://${local.hosts[c].web}", "https://${local.hosts[c].admin}"])
      PUBLIC_WEB_URL     = "https://${local.hosts[c].web}"
      PUBLIC_API_URL     = "https://${local.hosts[c].api}"
      # Test senders only (spec 03 §7, QA row). Payments: the real gateway in TEST mode where the stack has keys
      # (US Stripe, India Razorpay; put by infra.yml qa-payment-keys), the fake where it has none.
      PAYMENT_PROVIDER = "auto"
      # Payouts stay fake: real test payouts need every QA kitchen and partner onboarded at Stripe Connect /
      # Razorpay Route first (tools/stripe_e2e proves Connect payouts on a throwaway stack).
      PAYOUT_PROVIDER = "fake"
      # The local tax stand-in, as before the keys: bills don't change (Stripe Tax needs dashboard setup).
      TAX_PROVIDER = "local"
      SMS_PROVIDER = "log"
      # R59: real push through Firebase (project bhojango-app). Keyless: the worker proves itself with this
      # server's AWS role (Workload Identity Federation, pool aws-qa); the config below holds no secret.
      PUSH_PROVIDER                      = "live"
      FIREBASE_PROJECT_ID                = "bhojango-app"
      FIREBASE_CREDENTIALS_CONFIG_B64    = "ew0KICAidW5pdmVyc2VfZG9tYWluIjogImdvb2dsZWFwaXMuY29tIiwNCiAgInR5cGUiOiAiZXh0ZXJuYWxfYWNjb3VudCIsDQogICJhdWRpZW5jZSI6ICIvL2lhbS5nb29nbGVhcGlzLmNvbS9wcm9qZWN0cy8yNjMwODE0NzY2MzAvbG9jYXRpb25zL2dsb2JhbC93b3JrbG9hZElkZW50aXR5UG9vbHMvYXdzLXFhL3Byb3ZpZGVycy9xYS1zZXJ2ZXIiLA0KICAic3ViamVjdF90b2tlbl90eXBlIjogInVybjppZXRmOnBhcmFtczphd3M6dG9rZW4tdHlwZTphd3M0X3JlcXVlc3QiLA0KICAidG9rZW5fdXJsIjogImh0dHBzOi8vc3RzLmdvb2dsZWFwaXMuY29tL3YxL3Rva2VuIiwNCiAgImNyZWRlbnRpYWxfc291cmNlIjogew0KICAgICJlbnZpcm9ubWVudF9pZCI6ICJhd3MxIiwNCiAgICAicmVnaW9uX3VybCI6ICJodHRwOi8vMTY5LjI1NC4xNjkuMjU0L2xhdGVzdC9tZXRhLWRhdGEvcGxhY2VtZW50L2F2YWlsYWJpbGl0eS16b25lIiwNCiAgICAidXJsIjogImh0dHA6Ly8xNjkuMjU0LjE2OS4yNTQvbGF0ZXN0L21ldGEtZGF0YS9pYW0vc2VjdXJpdHktY3JlZGVudGlhbHMiLA0KICAgICJyZWdpb25hbF9jcmVkX3ZlcmlmaWNhdGlvbl91cmwiOiAiaHR0cHM6Ly9zdHMue3JlZ2lvbn0uYW1hem9uYXdzLmNvbT9BY3Rpb249R2V0Q2FsbGVySWRlbnRpdHkmVmVyc2lvbj0yMDExLTA2LTE1IiwNCiAgICAiaW1kc3YyX3Nlc3Npb25fdG9rZW5fdXJsIjogImh0dHA6Ly8xNjkuMjU0LjE2OS4yNTQvbGF0ZXN0L2FwaS90b2tlbiINCiAgfSwNCiAgInNlcnZpY2VfYWNjb3VudF9pbXBlcnNvbmF0aW9uX3VybCI6ICJodHRwczovL2lhbWNyZWRlbnRpYWxzLmdvb2dsZWFwaXMuY29tL3YxL3Byb2plY3RzLy0vc2VydmljZUFjY291bnRzL3FhLXB1c2gtc2VuZGVyQGJob2phbmdvLWFwcC5pYW0uZ3NlcnZpY2VhY2NvdW50LmNvbTpnZW5lcmF0ZUFjY2Vzc1Rva2VuIg0KfQ=="
      EMAIL_PROVIDER                     = "log"
      FAKE_PAYMENT_WEBHOOK_URL           = "http://core-api-${c}:8001/api/v1/payments/fake/webhook"
      FAKE_PAYMENT_AUTO_COMPLETE_SECONDS = "2"
      ROUTING_PROVIDER                   = "osrm"
      OSRM_URL                           = "http://osrm:5000"
      ROAD_FACTOR                        = "1.3"
      LOG_FORMAT                         = "json"
      # Caddy sets X-Real-IP to the client's address and overwrites one a client sends.
      CLIENT_IP_HEADER = "X-Real-IP"
      # Uploads through the server's instance role (no keys): one bucket, this country's prefix.
      STORAGE_PROVIDER    = "s3"
      UPLOADS_BUCKET      = "bhojango-qa-uploads"
      UPLOADS_PREFIX      = "${c}/"
      S3_ADDRESSING_STYLE = "virtual"
      AWS_REGION          = "us-west-2"
    }
  } }

  # spec 03 §5: one web and one admin for both countries; the host picks the country.
  web_settings = {
    APP_ENV                = "qa"
    PORT                   = "3000"
    CORE_INTERNAL_URLS     = jsonencode({ for c, v in local.countries : v.code => "http://core-api-${c}:8001" })
    REALTIME_INTERNAL_URLS = jsonencode({ for c, v in local.countries : v.code => "http://realtime-${c}:8004" })
  }

  # Made on the server (deploy.sh). PEER_TOTALS_SECRET is shared by the two countries (spec 03 §6). QA_FIXTURE_KEY (R60,
  # QA only, never production): the QA screen fixtures' key (docs/qa-screen-links.md).
  generated_secrets = {
    us     = ["INTERNAL_SERVICE_SECRET", "FAKE_PAYMENT_WEBHOOK_SECRET", "ALERT_WEBHOOK_TOKEN", "JWT_PRIVATE_KEY"]
    in     = ["INTERNAL_SERVICE_SECRET", "FAKE_PAYMENT_WEBHOOK_SECRET", "ALERT_WEBHOOK_TOKEN", "JWT_PRIVATE_KEY"]
    shared = ["PEER_TOTALS_SECRET", "QA_FIXTURE_KEY"]
  }
}

output "dns_records" {
  description = "A records Srini adds at each domain's registrar: the 8 QA hosts and the 3 public-domain hosts to the Elastic IP."
  value       = module.server.dns_records
}

output "instance_id" {
  value = module.server.instance_id
}

output "backups_bucket" {
  value = module.server.backups_bucket
}
