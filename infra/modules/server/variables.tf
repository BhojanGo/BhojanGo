variable "env" {
  description = "qa, production-us or production-in: names, the SSM prefix /bhojango/<env> and the deploy-target tag."
  type        = string
  validation {
    condition     = contains(["qa", "production-us", "production-in"], var.env)
    error_message = "env is qa, production-us or production-in."
  }
}

variable "region" {
  type = string
}

variable "vpc_cidr" {
  type = string
}

variable "countries" {
  description = <<-EOT
    The country stacks on this server (spec 03): QA has us and in, a production server has its own country only.
    Per country: code (US/IN), domain, the Postgres database, the Valkey database numbers, its hosts and the
    non-secret settings Terraform writes to /bhojango/<env>/<country>/<NAME>.
  EOT
  type = map(object({
    code          = string
    domain        = string
    db            = string
    valkey        = object({ core = number, realtime = number, bus = number })
    hosts         = object({ web = string, admin = string, api = string, realtime = string })
    redirect_host = optional(string, "") # production US: www.<domain>, permanently redirected to the web host
    settings      = map(string)
  }))
}

variable "web_settings" {
  description = "Settings of the one web and one admin container (/bhojango/<env>/web/<NAME>)."
  type        = map(string)
}

variable "generated_secrets" {
  description = <<-EOT
    Secrets the server makes itself on first deploy if missing (files/deploy.sh), never in Terraform or GitHub:
    part => names, stored as SecureString /bhojango/<env>/secret/<part>/<NAME>. Parts: a country, or `shared`
    (read by every country stack). POSTGRES_PASSWORD is always made (secret/db/).
  EOT
  type        = map(list(string))
}

variable "instance_type" {
  description = "Graviton (arm64). t4g.medium (4 GiB): the measured peaks need about 2.9 GB for QA, 2.0 GB per production country."
  type        = string
  default     = "t4g.medium"
  validation {
    condition     = contains(["t4g.small", "t4g.medium", "t4g.large", "t4g.xlarge"], var.instance_type)
    error_message = "A t4g size (docs/launch/aws-plan.md, When to upgrade)."
  }
}

variable "spot" {
  description = "Run as a persistent Spot instance that stops (not terminates) on interruption. QA only."
  type        = bool
  default     = false
}

variable "cpu_credits" {
  description = "t4g burst mode: standard (QA: never billed beyond the hour price, slows to the 20% baseline when out of credits) or unlimited (production: never slowed; sustained use above baseline is billed per vCPU-hour)."
  type        = string
  default     = "unlimited"
  validation {
    condition     = contains(["standard", "unlimited"], var.cpu_credits)
    error_message = "standard or unlimited."
  }
}

variable "volume_gb" {
  description = "Root gp3 disk: OS, images (current and previous), Postgres data. Backups live in S3."
  type        = number
  default     = 20
}

variable "swap_mb" {
  type    = number
  default = 1024
}

variable "brand_hosts" {
  description = <<-EOT
    QA before launch (R69b): the public domains (bhojango.com, in.bhojango.com) per country, served here only for the
    pages the Play listings link to: /account/delete, /privacy and /terms redirect to that country's web host; every
    other path says "coming soon". Production takes these hosts over at launch (remove them here first).
  EOT
  type        = map(list(string))
  default     = {}
}

variable "tls_fallback_internal" {
  description = "QA: when Let's Encrypt can't issue (DNS not pointing here yet), Caddy uses its own internal certificate."
  type        = bool
  default     = false
}

variable "osrm" {
  description = "Run the OSRM road-distance container (ROUTING_PROVIDER=osrm). QA (both maps) and production (its own country's map only)."
  type        = bool
  default     = false
}

variable "valkey_persistent" {
  description = "Keep Valkey's data across restarts (append-only file): production's event bus."
  type        = bool
  default     = false
}

variable "ses_domain" {
  description = "Production: the domain whose SES identity lives in this region (spec 03 §7). Empty: no SES."
  type        = string
  default     = ""
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "backup_days" {
  description = "Daily and pre-migration pg_dump files in S3 expire after this many days."
  type        = number
  default     = 30
}

variable "backup_time_utc" {
  description = "systemd OnCalendar time (UTC) of the daily pg_dump: about 3 a.m. where the users are."
  type        = string
  default     = "10:00"
}

variable "alert_email" {
  description = "Where the alarms, backup failures and restore-test failures are e-mailed. Empty: no subscriber."
  type        = string
  default     = ""
}
