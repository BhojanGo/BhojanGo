# Production on AWS, one server per country (docs/launch/aws-plan.md; spec docs/specs/03-two-country.md):
#   us  us-west-2 Oregon, bhojango.com      in  ap-south-1 Mumbai, in.bhojango.com
# ONE t4g.medium on-demand server running the country's stack under docker compose (core-api, realtime, worker,
# web, admin, Postgres, Valkey, Caddy). India's server, database, backups bucket and SES identity are all in
# ap-south-1. Select the country with -var-file=regions/<us|in>.tfvars and its own state key
# (production-<us|in>/terraform.tfstate). Applied only by .github/workflows/infra.yml on main, after deeptricsllc
# approves the GitHub environment production-<country> in that run, once it has DEPLOY_ENABLED=true.
terraform {
  required_version = ">= 1.11.0" # terraform test: override_during
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.73, < 7.0"
    }
  }
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "bhojango", environment = "production", market = var.country, managed_by = "terraform" }
  }
}

variable "country" {
  description = "us | in (spec 03 §1)."
  type        = string
  validation {
    condition     = contains(["us", "in"], var.country)
    error_message = "country must be us or in."
  }
}

variable "region" {
  type = string
  validation {
    condition     = contains(["us-west-2", "ap-south-1"], var.region)
    error_message = "US production is in us-west-2, India production in ap-south-1."
  }
}

variable "vpc_cidr" {
  type = string
}

variable "backup_time_utc" {
  description = "About 3 a.m. where the country's users are."
  type        = string
}

variable "instance_type" {
  type    = string
  default = "t4g.medium"
}

variable "routing_provider" {
  description = "osrm (Srini, 17 Dec: road distances in production, each country only its own map, image osrm-<c>-*; +320 MB, fits) or straight_line (x ROAD_FACTOR)."
  type        = string
  default     = "osrm"
}

variable "alert_email" {
  type    = string
  default = ""
}

locals {
  env    = "production-${var.country}"
  code   = upper(var.country)
  domain = { us = "bhojango.com", in = "in.bhojango.com" }[var.country] # the web host is the domain itself
  hosts  = { web = local.domain, admin = "admin.${local.domain}", api = "api.${local.domain}", realtime = "rt.${local.domain}" }

  # Non-secret values Terraform knows. Secrets live in /bhojango/production-<c>/secret/: the server makes its own
  # (generated_secrets below); provider keys and PEER_TOTALS_SECRET (the same in both countries) are set by a
  # person (docs/launch/production-config.md). Terraform and its role never read them.
  settings = merge({
    APP_ENV            = "production"
    DEPLOYMENT_COUNTRY = local.code
    PEER_COUNTRIES     = jsonencode([local.code == "US" ? "IN" : "US"]) # a list setting: JSON (pydantic)
    EVENT_BUS          = "redis"
    CORE_API_URL       = "http://core-api-${var.country}:8001"
    JWKS_URL           = "http://core-api-${var.country}:8001/.well-known/jwks.json"
    CORS_ORIGINS       = jsonencode(["https://${local.hosts.web}", "https://${local.hosts.admin}"])
    PUBLIC_WEB_URL     = "https://${local.hosts.web}"
    PUBLIC_API_URL     = "https://${local.hosts.api}"
    PAYMENT_PROVIDER   = "live"
    PAYOUT_PROVIDER    = "live"
    PUSH_PROVIDER      = "live"
    EMAIL_PROVIDER     = "ses"
    SES_REGION         = var.region                # spec 03 §7: each country's own SES region
    EMAIL_FROM         = "noreply@${local.domain}" # an address on this country's SES identity
    EMAIL_FROM_NAME    = "BhojanGo"
    STORAGE_PROVIDER   = "s3"
    UPLOADS_BUCKET     = "bhojango-${local.env}-uploads"
    AWS_REGION         = var.region
    ROUTING_PROVIDER   = var.routing_provider
    ROAD_FACTOR        = "1.3"
    LOG_FORMAT         = "json"
    CLIENT_IP_HEADER   = "X-Real-IP"
    }, var.routing_provider == "osrm" ? { OSRM_URL = "http://osrm:5000" } : {},
    local.code == "US" ? {
      OTP_PROVIDER = "twilio_verify"
      SMS_PROVIDER = "off"
      } : {
      OTP_PROVIDER = "local" # core-api makes the code, the worker sends it through MSG91 (spec 03 §7)
      SMS_PROVIDER = "live"
  })
}

module "server" {
  source             = "../modules/server"
  env                = local.env
  region             = var.region
  vpc_cidr           = var.vpc_cidr
  instance_type      = var.instance_type
  spot               = false
  volume_gb          = 20
  swap_mb            = 1024
  osrm               = var.routing_provider == "osrm"
  valkey_persistent  = true
  ses_domain         = local.domain
  alert_email        = var.alert_email
  backup_time_utc    = var.backup_time_utc
  log_retention_days = 30

  countries = {
    (var.country) = {
      code          = local.code
      domain        = local.domain
      db            = "bhojango_${var.country}"
      valkey        = { core = 0, realtime = 3, bus = 5 }
      hosts         = local.hosts
      redirect_host = var.country == "us" ? "www.${local.domain}" : "" # permanent redirect to the web host
      settings      = local.settings
    }
  }

  web_settings = {
    APP_ENV            = "production"
    PORT               = "3000"
    CORE_INTERNAL_URLS = jsonencode({ (local.code) = "http://core-api-${var.country}:8001" }) # spec 03 §5: own country only
  }

  generated_secrets = {
    (var.country) = ["INTERNAL_SERVICE_SECRET", "ALERT_WEBHOOK_TOKEN", "JWT_PRIVATE_KEY"]
  }
}

output "dns_records" {
  description = "Records for this country's domain at its registrar: the 5 site hosts to the Elastic IP, SES DKIM and MAIL FROM."
  value       = module.server.dns_records
}

output "instance_id" {
  value = module.server.instance_id
}

output "backups_bucket" {
  value = module.server.backups_bucket
}
