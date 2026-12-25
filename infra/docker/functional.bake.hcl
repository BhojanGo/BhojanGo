# R65: the functional-pages stack's five images, built once with a GitHub Actions layer cache and loaded under the names
# docker compose expects for project "bhojango-fn" (<project>-<service>), so `compose up --no-build` finds them.
# Same contexts and arguments as the build blocks in compose.yaml. Cache: type=gha, scoped per image; only the build job
# writes it (cache-to), the shards only read it.
variable "PROJECT" { default = "bhojango-fn" }

group "default" { targets = ["core-api", "realtime", "worker", "web", "admin"] }

target "backend" {
  context  = "backend"
  contexts = { config = "config" }
}

target "core-api" {
  inherits   = ["backend"]
  dockerfile = "core_api/Dockerfile"
  tags       = ["${PROJECT}-core-api"]
  cache-from = ["type=gha,scope=fn-core-api"]
}

target "realtime" {
  inherits   = ["backend"]
  dockerfile = "realtime/Dockerfile"
  tags       = ["${PROJECT}-realtime"]
  cache-from = ["type=gha,scope=fn-realtime"]
}

target "worker" {
  inherits   = ["backend"]
  dockerfile = "worker/Dockerfile"
  tags       = ["${PROJECT}-worker"]
  cache-from = ["type=gha,scope=fn-worker"]
}

target "next" {
  context    = "."
  dockerfile = "infra/docker/next-app.Dockerfile"
}

target "web" {
  inherits   = ["next"]
  args       = { APP = "@bhojango/web", APP_DIR = "apps/web" }
  tags       = ["${PROJECT}-web"]
  cache-from = ["type=gha,scope=fn-web"]
}

target "admin" {
  inherits   = ["next"]
  args       = { APP = "@bhojango/admin", APP_DIR = "apps/admin" }
  tags       = ["${PROJECT}-admin"]
  cache-from = ["type=gha,scope=fn-admin"]
}
