# BhojanGo local development. Needs Docker (Desktop or Engine with Compose v2)
# and GNU make. Works on macOS/Linux, WSL2, and Windows Git Bash (install make
# with `winget install ezwinports.make`). See README, "Run it locally".
#
#   make dev     build and start everything (profile "all"), run migrations, seed
#   make observe make dev + Grafana, Prometheus, Alertmanager, Loki, Tempo (P23)
#   make seed    (re)load the Hyderabad + Boise seed data, then the demo data
#                (tools/seed/demo.py: 16 kitchens a city, orders); safe to run again
#   make test    backend pytest + JS lint/typecheck/test, inside Docker
#   make ci      everything GitHub CI runs (the merge gate), inside Docker
#   make web-third-city  launch a 3rd city in admin on a clean stack; the website must follow (not in ci)
#   make down    stop everything (keeps data)
#   make reset   wipe all data volumes, then `make dev` again
#
# Ports in use? Override them, e.g.  POSTGRES_PORT=15432 REDIS_PORT=16379 make dev

COMPOSE := docker compose
PROFILE ?= all
# Git Bash on Windows rewrites /srv/... arguments into Windows paths; stop it.
export MSYS_NO_PATHCONV := 1

.PHONY: help dev observe up seed test test-backend test-js ci ci-guard ci-photos ci-web-data ci-i18n ci-migrations ci-docker ci-e2e ci-terraform apk down reset logs ps web-third-city

help:
	@sed -n '1,15p' Makefile

dev: up seed
	@echo ""
	@echo "BhojanGo is running:"
	@echo "  core_api   http://localhost:$${CORE_API_PORT:-8001}/docs"
	@echo "  realtime   http://localhost:$${REALTIME_PORT:-8004}/docs"
	@echo "  worker     http://localhost:$${WORKER_PORT:-8006}/docs"
	@echo "  web        http://localhost:$${WEB_PORT:-3000}"
	@echo "  admin      http://localhost:$${ADMIN_PORT:-3001}"
	@echo "  mailpit    http://localhost:$${MAILPIT_PORT:-8025}  (every email the backend sends)"
	@echo "OTP codes, SMS and push: printed in the worker log (make logs). Seed phones use OTP 123456."
	@echo "Payments are faked: they succeed after 2 s; test card pm_card_chargeDeclined fails."
	@echo "Stop with 'make down'; wipe data with 'make reset'."

# --wait blocks until every service is healthy (core-api only turns healthy
# after `alembic upgrade head` has run in its container).
# R31: with road distances (OSRM, compose profile "routing"); ROUTING_PROVIDER=straight_line make dev skips it.
ROUTING_PROVIDER ?= osrm
ROUTING_PROFILE = $(if $(filter osrm,$(ROUTING_PROVIDER)),--profile routing,)
up:
	ROUTING_PROVIDER=$(ROUTING_PROVIDER) $(COMPOSE) --profile $(PROFILE) $(ROUTING_PROFILE) up -d --build --wait

# P23: `make dev` plus local monitoring (OpenTelemetry to Tempo, Prometheus and
# Alertmanager to the admin console, Loki, Grafana). Zero spend; see
# docs/runbooks/observe.md.
OBSERVE := $(COMPOSE) -f infra/docker/compose.yaml -f infra/docker/observe.compose.yaml
observe:
	$(OBSERVE) --profile all --profile observe up -d --build --wait
	$(OBSERVE) exec -T core-api python /srv/tools/seed/seed.py >/dev/null
	@echo ""
	@echo "Monitoring is running (on top of make dev):"
	@echo "  grafana       http://localhost:$${GRAFANA_PORT:-3300}  (Pilot KPIs, Service health; admin/admin)"
	@echo "  prometheus    http://localhost:$${PROMETHEUS_PORT:-9090}/alerts"
	@echo "  alertmanager  http://localhost:$${ALERTMANAGER_PORT:-9093}"
	@echo "Firing alerts also show in the admin console (Operations) and in the logs."

# The base seed, then the demo data on top (make dev and QA only: CI and G1 keep the base seed).
seed:
	ROUTING_PROVIDER=$(ROUTING_PROVIDER) $(COMPOSE) --profile backend up -d --wait core-api
	$(COMPOSE) exec -T core-api python /srv/tools/seed/seed.py
	$(COMPOSE) exec -T core-api python /srv/tools/seed/demo.py

test: test-backend test-js

# R42: the integration suite on a database of its own, made and dropped for the run (tools/test_db.py), against
# `make dev`'s Postgres; it proves the dev database came out untouched. Never run it on the dev database itself.
test-integration:
	cd backend && DATABASE_URL=postgresql+asyncpg://bhojango:bhojango_dev@localhost:$${POSTGRES_PORT:-5432}/bhojango \
	  REDIS_URL=redis://localhost:$${REDIS_PORT:-6379}/0 APP_ENV=development PAYMENT_PROVIDER=fake SMS_PROVIDER=log \
	  PUSH_PROVIDER=log EMAIL_PROVIDER=log ROUTING_PROVIDER=straight_line STORAGE_PROVIDER=local \
	  uv run python ../tools/test_db.py --prove-untouched -- python -m pytest core_api/integration -q

test-backend:
	docker build -f infra/docker/test.Dockerfile --target backend-test --no-cache-filter backend-test --progress=plain .

test-js:
	docker build -f infra/docker/test.Dockerfile --target js-test --no-cache-filter js-test --progress=plain .

# Everything .github/workflows runs on a PR and on dev: JS lint/typecheck/test,
# backend pytest, migrations up/down/up + alembic check + seed + integration
# tests, the three service images, the Phase 1 gate (G1) end to end on a
# throwaway stack, and terraform fmt/validate. Passing `make ci` is the merge gate.
ci: ci-secrets ci-guard ci-photos ci-web-data ci-i18n ci-observe test-backend test-js ci-migrations ci-docker ci-e2e ci-railway ci-terraform
	@echo ""
	@echo "make ci: all checks passed"

CI_COMPOSE := $(COMPOSE) -f infra/docker/ci.compose.yaml
ci-migrations:
	$(CI_COMPOSE) build migrations
	$(CI_COMPOSE) run --rm migrations; status=$$?; $(CI_COMPOSE) down -v --remove-orphans; exit $$status

# G1: the whole backend as its own compose project (no host ports), seeded; the
# runner orders, pays, dispatches, delivers and checks payouts and messages
# over HTTP (backend/e2e). Always torn down with its volumes.
E2E_COMPOSE := POSTGRES_DB=bhojango_g1_test $(COMPOSE) -p bhojango-g1 -f infra/docker/compose.yaml -f infra/docker/e2e.compose.yaml
ci-e2e:
	$(E2E_COMPOSE) --profile backend up -d --build --wait || { $(E2E_COMPOSE) --profile backend logs --tail 50; $(E2E_COMPOSE) --profile e2e --profile backend down -v --remove-orphans; exit 1; }
	$(E2E_COMPOSE) exec -T core-api python /srv/tools/seed/seed.py >/dev/null && 	$(E2E_COMPOSE) --profile e2e run --rm --build g1; status=$$?; 	[ $$status -eq 0 ] || $(E2E_COMPOSE) --profile backend logs --tail 80 realtime worker; 	$(E2E_COMPOSE) --profile e2e --profile backend down -v --remove-orphans; exit $$status

# G1 again on the backend as .railway/railway.ts runs it: Railway's Postgres
# image + PostGIS, no init script, migrations as a pre-deploy step, events on
# Redis Streams instead of SNS/SQS (infra/railway/sim.compose.yaml).
RW_COMPOSE := POSTGRES_DB=bhojango_railway_test $(COMPOSE) -p bhojango-railway -f infra/docker/compose.yaml -f infra/docker/e2e.compose.yaml -f infra/railway/sim.compose.yaml
ci-railway:
	$(RW_COMPOSE) --profile backend up -d --build --wait || { $(RW_COMPOSE) --profile backend logs --tail 50; $(RW_COMPOSE) --profile e2e --profile backend down -v --remove-orphans; exit 1; }
	$(RW_COMPOSE) exec -T core-api python /srv/tools/seed/seed.py >/dev/null && 	$(RW_COMPOSE) --profile e2e run --rm --build g1; status=$$?; 	[ $$status -eq 0 ] || $(RW_COMPOSE) --profile backend logs --tail 80 realtime worker; 	$(RW_COMPOSE) --profile e2e --profile backend down -v --remove-orphans; exit $$status

# Android debug APK for an Expo app, built in Linux (Windows path limits and
# OneDrive locks break React Native's CMake builds). Output: .apk/<app>-debug.apk
#   make apk APP=customer   then: adb -s emulator-5554 install -r .apk/customer-debug.apk
APP ?= customer
apk:
	docker run --rm -v "$(CURDIR):/src:ro" -v "$(CURDIR)/.apk:/out" -v bhojango-gradle:/root/.gradle 	  -v bhojango-pnpm-store:/pnpm-store reactnativecommunity/react-native-android:v22.0 sh /src/tools/android/build-apk.sh $(APP)

# Scanners: canaries first (planted findings each scanner must catch: gitleaks,
# semgrep), then gitleaks over every
# commit (default rules + bhojango-jwt; reviewed history in .gitleaksignore).
ci-secrets:
	sh tools/git-hooks/no-jwt.sh --self-test
	sh tools/security/scanner-canaries.sh gitleaks
	sh tools/security/scanner-canaries.sh semgrep
	MSYS_NO_PATHCONV=1 docker run --rm -v "$(CURDIR):/repo" zricethezav/gitleaks:v8.21.2 git /repo --config /repo/.gitleaks.toml --gitleaks-ignore-path /repo/.gitleaksignore --redact --no-banner

# A third city and a third country with no code change: a clean stack of its own (bhojango-3c, no host
# ports), Meridian launched in admin Markets, a kitchen approved; the website's
# directory, city page, sitemap, personal home and kitchen page must follow. Runs on GitHub (e2e.yml).
web-third-city:
	sh tools/web/third_city.sh

# Tests never write to QA or production: the shared guard's unit tests (tools/target_guard.py).
# Demo data never goes near production: the demo seed's guard and its order-history plan (no database);
# the full seed refuses production; the markets-only seed's data (R19); the IDENTITY_DATA_KEYS tool;
# web and admin images run `next start`, never `next dev` (R24).
ci-guard:
	python tools/target_guard_test.py
	python tools/sweep/routes.py --check
	python tools/sweep/functional/specs.py --check
	python tools/seed/demo_test.py
	python tools/seed/markets_test.py
	python tools/secrets/mask_test.py
	python tools/secrets/identity_data_keys_test.py
	python tools/web/dev_mode_check_test.py
	python tools/web/dev_mode_check.py --source

# Photo credits: apps/web/src/content/photo-credits.json matches docs/design/photos/LICENSES.md.
ci-photos:
	python tools/photos/credits.py --check

# The website names no seeded city, state or country: places come from Markets data.
ci-web-data:
	python tools/web/check_templates.py

# Every user-facing text (website/app messages, push/SMS/email, quick messages) in
# every language a live country lists in Markets; the self-test proves it fails.
# Wording (Round 8): no "rider" or old app name (BhojanGo Partner/Rider) in text a person
# reads, in any language: messages, backend texts, app names, app and website UI strings.
# R27: the apps' one-line labels (tabs, rail, short buttons) fit their box in every language;
# the website's pages are rendered in every language at 360 and 1440 px in e2e.yml (i18n_layout).
# R30: no "kitchen" a customer or restaurant reads, in any language (locales, app and backend strings, app
# names, help and legal text); code names (KitchenCard, kitchen_join, /kitchens/join) stay.
ci-i18n:
	python tools/i18n/check_locales.py --self-test
	python tools/i18n/check_locales.py
	python tools/i18n/check_wording_test.py
	python tools/i18n/check_wording.py
	python tools/i18n/check_app_lengths.py --self-test
	python tools/i18n/check_app_lengths.py
	PYTHONIOENCODING=utf-8 python tools/i18n/wording_scan.py --self-test
	PYTHONIOENCODING=utf-8 python tools/i18n/wording_scan.py

# Alert rules: valid, and the unit tests in alerts.test.yml (PaymentFailures fires on a rate).
ci-observe:
	MSYS_NO_PATHCONV=1 docker run --rm -v "$(CURDIR)/infra/observe/prometheus:/p" -w /p --entrypoint promtool prom/prometheus:v3.2.1 check rules alerts.yml
	MSYS_NO_PATHCONV=1 docker run --rm -v "$(CURDIR)/infra/observe/prometheus:/p" -w /p --entrypoint promtool prom/prometheus:v3.2.1 test rules alerts.test.yml

ci-docker:
	for svc in core_api realtime worker; do docker build -q -f backend/$$svc/Dockerfile --build-context config=config -t bhojango-$$svc:ci backend || exit 1; done

# Providers go to a cache inside the container, not the bind mount (which
# fails on OneDrive/Windows paths) and never into the repo. AWS (docs/launch/aws-plan.md): fmt, validate
# and `terraform test` (AWS provider mocked, no credentials) for infra/qa and infra/production (both regions).
TF := docker run --rm -v "$(CURDIR)/infra:/tf" -w /tf -e TF_DATA_DIR=/tmp/tfdata --entrypoint sh hashicorp/terraform:1.17.3 -c
ci-terraform:
	MSYS_NO_PATHCONV=1 $(TF) 'set -e; terraform fmt -recursive -check -diff; cd qa; rm -rf /tmp/tfdata; terraform init -backend=false -input=false >/dev/null; terraform validate; terraform test; cd ../production; rm -rf /tmp/tfdata; terraform init -backend=false -input=false >/dev/null; terraform validate; for c in us in; do terraform test -var-file=regions/$$c.tfvars -filter=tests/$$c.tftest.hcl; done'

down:
	$(COMPOSE) --profile all --profile routing down

reset:
	$(COMPOSE) --profile all --profile routing down -v
	$(MAKE) dev

logs:
	$(COMPOSE) --profile all logs -f --tail=100

ps:
	$(COMPOSE) --profile all ps
