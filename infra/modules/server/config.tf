# What the server runs, written by Terraform:
#   SSM  /bhojango/<env>/<country>/<NAME>  non-secret settings per country stack (String)
#        /bhojango/<env>/web/<NAME>        settings of the one web and one admin container
#   S3   s3://<name>-backups/config/       compose.yml, Caddyfile, the scripts and the systemd timers
# Not here: secrets (/bhojango/<env>/secret/..., made on the server by files/deploy.sh or set by a person; never
# in Terraform state or GitHub) and image digests (/bhojango/<env>/deploy/<image>, written by deploy.yml).

locals {
  parameters = merge(
    merge([for c, v in var.countries : { for k, val in v.settings : "${c}/${k}" => val }]...),
    { for k, val in var.web_settings : "web/${k}" => val },
  )
}

resource "aws_ssm_parameter" "setting" {
  for_each = local.parameters
  name     = "${local.ssm_prefix}/${each.key}"
  type     = "String"
  value    = each.value
}

# --- docker compose, built here so tests can read it (output "compose") -----------------------------------

locals {
  logging = {
    driver  = "awslogs"
    options = { "awslogs-region" = var.region, "awslogs-group" = aws_cloudwatch_log_group.server.name, tag = "{{.Name}}" }
  }
  # Web and admin call core-api:8001 and realtime:8004 in their build-time rewrites: the first country answers.
  alias_country = [for c in ["us", "in"] : c if contains(keys(var.countries), c)][0]
  redis         = "redis://valkey:6379"

  country_services = merge([for c, v in var.countries : {
    "core-api-${c}" = {
      image       = "$${CORE_API_IMAGE}"
      restart     = "unless-stopped"
      depends_on  = ["postgres", "valkey"]
      env_file    = ["/etc/bhojango/${c}.env"]
      command     = ["sh", "core_api/start.sh"] # deploy.sh migrates first
      environment = { SERVICE_NAME = "core-api", PORT = "8001", REDIS_URL = "${local.redis}/${v.valkey.core}", EVENT_BUS_REDIS_URL = "${local.redis}/${v.valkey.bus}", JWKS_URL = "", WEB_CONCURRENCY = "1", DB_POOL_SIZE = "5", DB_MAX_OVERFLOW = "3" }
      mem_limit   = "580m"
      logging     = local.logging
      networks    = { default = { aliases = c == local.alias_country ? ["core-api"] : [] } }
    }
    "realtime-${c}" = {
      image       = "$${REALTIME_IMAGE}"
      restart     = "unless-stopped"
      depends_on  = ["valkey"]
      env_file    = ["/etc/bhojango/${c}.env"]
      environment = { SERVICE_NAME = "realtime", PORT = "8004", REDIS_URL = "${local.redis}/${v.valkey.realtime}", KITCHEN_LIVE_REDIS_URL = "${local.redis}/${v.valkey.core}", EVENT_BUS_REDIS_URL = "${local.redis}/${v.valkey.bus}" }
      mem_limit   = "290m"
      logging     = local.logging
      networks    = { default = { aliases = c == local.alias_country ? ["realtime"] : [] } }
    }
    "worker-${c}" = {
      image      = "$${WORKER_IMAGE}"
      restart    = "unless-stopped"
      depends_on = ["postgres", "valkey"]
      env_file   = ["/etc/bhojango/${c}.env"]
      environment = merge(
        { SERVICE_NAME = "worker", PORT = "8006", REDIS_URL = "${local.redis}/${v.valkey.core}", EVENT_BUS_REDIS_URL = "${local.redis}/${v.valkey.bus}", REALTIME_INTERNAL_URL = "http://realtime-${c}:8004", DB_POOL_SIZE = "5" },
        local.production ? {} : { DEMO_RIDER_SIM = "1" }, # QA only (worker/app/demo_sim)
      )
      mem_limit = "300m"
      logging   = local.logging
    }
  }]...)

  shared_services = merge({
    postgres = {
      # bhojango/postgres (infra/docker/postgres): PostgreSQL 16 + PostGIS for arm64 and amd64. One database
      # per country stack; the data stays on this server's disk.
      image       = "$${POSTGRES_IMAGE}"
      restart     = "unless-stopped"
      env_file    = ["/etc/bhojango/db.env"]
      command     = ["postgres", "-c", "shared_buffers=128MB", "-c", "max_connections=80", "-c", "work_mem=4MB"]
      volumes     = ["pgdata:/var/lib/postgresql/data"]
      healthcheck = { test = ["CMD", "pg_isready", "-U", "bhojango"], interval = "10s", timeout = "5s", retries = 6 }
      mem_limit   = length(var.countries) > 1 ? "640m" : "512m"
      shm_size    = "128m"
      logging     = local.logging
    }
    valkey = {
      # Cache and event bus (Redis Streams), each country on its own database numbers.
      image   = "valkey/valkey:8.0-alpine"
      restart = "unless-stopped"
      command = var.valkey_persistent ? ["valkey-server", "--appendonly", "yes", "--appendfsync", "everysec", "--maxmemory", "200mb"] : ["valkey-server", "--save", "", "--appendonly", "no", "--maxmemory", "200mb"]
      volumes = var.valkey_persistent ? ["valkey-data:/data"] : []
      # 256m: one country's measured peak is 29 MB; the cap only stops a runaway.
      mem_limit = "256m"
      logging   = local.logging
    }
    web = {
      image      = "$${WEB_IMAGE}"
      restart    = "unless-stopped"
      env_file   = ["/etc/bhojango/web.env"]
      depends_on = [for c in keys(var.countries) : "core-api-${c}"]
      mem_limit  = "400m"
      logging    = local.logging
    }
    admin = {
      image      = "$${ADMIN_IMAGE}"
      restart    = "unless-stopped"
      env_file   = ["/etc/bhojango/web.env"]
      depends_on = [for c in keys(var.countries) : "core-api-${c}"]
      mem_limit  = "310m"
      logging    = local.logging
    }
    caddy = {
      image     = "caddy:2.8-alpine"
      restart   = "unless-stopped"
      ports     = ["80:80", "443:443"]
      volumes   = ["./Caddyfile:/etc/caddy/Caddyfile:ro", "caddy-data:/data", "caddy-config:/config"]
      mem_limit = "128m"
      logging   = local.logging
    }
    }, var.osrm ? {
    osrm = {
      # Road distances (infra/docker/osrm), built by CI into bhojango/osrm: QA both maps, production its own.
      image     = "$${OSRM_IMAGE}"
      restart   = "unless-stopped"
      mem_limit = "480m"
      logging   = local.logging
    }
  } : {})

  compose = {
    name     = "bhojango"
    services = merge(local.shared_services, local.country_services)
    volumes  = merge({ pgdata = {}, caddy-data = {}, caddy-config = {} }, var.valkey_persistent ? { valkey-data = {} } : {})
  }

  caddyfile = templatefile("${path.module}/files/Caddyfile.tftpl", { countries = var.countries, tls_fallback_internal = var.tls_fallback_internal, brand_hosts = var.brand_hosts })

  # deploy.sh makes these once if missing: "<part> <NAME> <kind>".
  secrets_list = join("", concat(
    ["db POSTGRES_PASSWORD hex\n"],
    flatten([for part, names in var.generated_secrets : [for n in names :
      "${part} ${n} ${n == "JWT_PRIVATE_KEY" ? "rsa" : "token"}\n"
    ]]),
  ))

  timer   = <<-EOT
    [Unit]
    Description=BhojanGo %s

    [Timer]
    OnCalendar=%s
    Persistent=true
    RandomizedDelaySec=300

    [Install]
    WantedBy=timers.target
  EOT
  service = <<-EOT
    [Unit]
    Description=BhojanGo %s
    After=docker.service

    [Service]
    Type=oneshot
    ExecStart=/opt/bhojango/%s.sh
  EOT

  config_files = {
    "compose.yml"           = "# Written by Terraform (infra/modules/server/config.tf); changes come with the next deploy.\n${yamlencode(local.compose)}"
    "Caddyfile"             = local.caddyfile
    "deploy.sh"             = file("${path.module}/files/deploy.sh")
    "backup.sh"             = file("${path.module}/files/backup.sh")
    "restore-test.sh"       = file("${path.module}/files/restore-test.sh")
    "cloudwatch-agent.json" = file("${path.module}/files/cloudwatch-agent.json")
    "secrets.list"          = local.secrets_list
    # Changes to these reach a running server at its next deploy (user_data runs only once).
    "server.conf"                   = local.server_conf
    "sync.sh"                       = file("${path.module}/files/sync.sh")
    "systemd/bhojango-backup.timer" = format(local.timer, "daily pg_dump to S3", "*-*-* ${var.backup_time_utc}:00 UTC")
    # Sunday, two hours after the backup: restore the newest dump into a throwaway container and compare.
    "systemd/bhojango-restore-test.timer"   = format(local.timer, "weekly restore test", "Sun *-*-* ${format("%02d", (tonumber(split(":", var.backup_time_utc)[0]) + 2) % 24)}:${split(":", var.backup_time_utc)[1]}:00 UTC")
    "systemd/bhojango-backup.service"       = format(local.service, "daily pg_dump to S3", "backup")
    "systemd/bhojango-restore-test.service" = format(local.service, "weekly restore test", "restore-test")
  }
}

resource "aws_s3_object" "config" {
  for_each     = local.config_files
  bucket       = aws_s3_bucket.backups.id
  key          = "config/${each.key}"
  content      = each.value
  content_type = "text/plain"
}
