# Configuration from SSM Parameter Store (spec 03): /bhojango/qa/<us|in>/<NAME> per country stack,
# /bhojango/qa/web/<NAME> for the one web and one admin container, /bhojango/qa/db/ADMIN_URL for
# creating the two databases. files/deploy.sh turns each path into an env file. CI records the image
# digests in /bhojango/qa/deploy/<image> (not Terraform: an apply must not roll images back).
# QA secrets are random values generated here and kept as SecureString (QA test data only); the state
# bucket is encrypted and readable by the QA deploy role only.

resource "random_password" "internal" {
  for_each = local.countries
  length   = 48
  special  = false
}

resource "random_password" "fake_payment_webhook" {
  for_each = local.countries
  length   = 48
  special  = false
}

resource "random_password" "alert_webhook" {
  for_each = local.countries
  length   = 48
  special  = false
}

# spec 03 §6: one key the two deployments share for the totals endpoint, never INTERNAL_SERVICE_SECRET.
resource "random_password" "peer_totals" {
  length  = 48
  special = false
}

resource "tls_private_key" "jwt" {
  for_each  = local.countries
  algorithm = "RSA"
  rsa_bits  = 2048
}

locals {
  db_base = "${aws_db_instance.main.username}:${random_password.db.result}@${aws_db_instance.main.address}:5432"

  backend_config = {
    for c, v in local.countries : c => {
      APP_ENV            = "qa"
      DEPLOYMENT_COUNTRY = v.code
      PEER_COUNTRIES     = v.other
      EVENT_BUS          = "redis"
      CORE_API_URL       = "http://core-api-${c}:8001"
      JWKS_URL           = "http://core-api-${c}:8001/.well-known/jwks.json"
      CORS_ORIGINS       = jsonencode(["https://${local.hosts[c].web}", "https://${local.hosts[c].admin}"])
      PUBLIC_WEB_URL     = "https://${local.hosts[c].web}"
      PUBLIC_API_URL     = "https://${local.hosts[c].api}"
      # Fakes and test senders only (spec 03 §7, QA row).
      PAYMENT_PROVIDER                   = "fake"
      PAYOUT_PROVIDER                    = "fake"
      SMS_PROVIDER                       = "log"
      PUSH_PROVIDER                      = "log"
      EMAIL_PROVIDER                     = "log"
      FAKE_PAYMENT_WEBHOOK_URL           = "http://core-api-${c}:8001/api/v1/payments/fake/webhook"
      FAKE_PAYMENT_AUTO_COMPLETE_SECONDS = "2"
      ROUTING_PROVIDER                   = "osrm"
      OSRM_URL                           = "http://osrm:5000"
      ROAD_FACTOR                        = "1.3"
      LOG_FORMAT                         = "json"
      # Caddy sets X-Real-IP to the client's address and overwrites one a client sends (files/Caddyfile.tftpl).
      CLIENT_IP_HEADER = "X-Real-IP"
      # Uploads through the server's instance role (no keys): one bucket, this country's prefix.
      STORAGE_PROVIDER    = "s3"
      UPLOADS_BUCKET      = aws_s3_bucket.uploads.bucket
      UPLOADS_PREFIX      = "${c}/"
      S3_ADDRESSING_STYLE = "virtual"
      AWS_REGION          = var.region
    }
  }

  backend_secrets = {
    for c, v in local.countries : c => {
      DATABASE_URL                = "postgresql+asyncpg://${local.db_base}/${v.db}?ssl=require"
      INTERNAL_SERVICE_SECRET     = random_password.internal[c].result
      FAKE_PAYMENT_WEBHOOK_SECRET = random_password.fake_payment_webhook[c].result
      ALERT_WEBHOOK_TOKEN         = random_password.alert_webhook[c].result
      PEER_TOTALS_SECRET          = random_password.peer_totals.result
      # One line in an env file: the app turns the literal \n back into newlines (shared/jwt_keys.py).
      JWT_PRIVATE_KEY = replace(trimspace(tls_private_key.jwt[c].private_key_pem), "\n", "\\n")
    }
  }

  # spec 03 §5: one web and one admin for both countries; the request's host picks the country, and
  # server-side calls go to that country's core-api through CORE_INTERNAL_URLS.
  web_config = {
    APP_ENV                = "qa"
    PORT                   = "3000"
    CORE_INTERNAL_URLS     = jsonencode({ for c, v in local.countries : v.code => "http://core-api-${c}:8001" })
    REALTIME_INTERNAL_URLS = jsonencode({ for c, v in local.countries : v.code => "http://realtime-${c}:8004" })
  }

  backend_parameters = merge(concat(
    [for c, kv in local.backend_config : { for k, val in kv : "${c}/${k}" => { value = val, secure = false } }],
    [for c, kv in local.backend_secrets : { for k, val in kv : "${c}/${k}" => { value = val, secure = true } }],
  )...)
}

resource "aws_ssm_parameter" "backend" {
  for_each = local.backend_parameters
  name     = "${local.ssm_prefix}/${each.key}"
  type     = each.value.secure ? "SecureString" : "String"
  value    = each.value.value
}

resource "aws_ssm_parameter" "web" {
  for_each = local.web_config
  name     = "${local.ssm_prefix}/web/${each.key}"
  type     = "String"
  value    = each.value
}

# The master connection, for files/deploy.sh to create bhojango_us and bhojango_in (psql on the host).
resource "aws_ssm_parameter" "db_admin_url" {
  name  = "${local.ssm_prefix}/db/ADMIN_URL"
  type  = "SecureString"
  value = "postgresql://${local.db_base}/postgres?sslmode=require"
}
