# Production configuration (dry run, 2026-11-19; updated in round 19)

Every variable and secret production needs, per service. Nothing here was created, bought or deployed.
Production does not exist yet. No value is written here: only names, where each comes from, and what kind of
value QA has.

Round 19 applied Srini's decisions: production is **Boise (US) only** (India's markets are kept, switched off);
email through **Amazon SES**; phone sign-in codes through **Twilio Verify** (no sender number, no A2P 10DLC);
order updates by **push**, not SMS; **Sentry** (free plan) now; a **markets-only seed**. Since then (2026-12) the
platform is AWS, one deployment per country ([aws-plan.md](aws-plan.md), spec
[03](../specs/03-two-country.md)); this page lists what the code needs, and each deployment sets its own values
(how and where: aws-plan.md). What is left is values from Srini's accounts
([the list](#secrets-from-srinis-accounts)), and the app store build inputs.

How this list was made:

- the backend settings in [`backend/shared/config.py`](../../backend/shared/config.py) (one Settings class, every
  field is an environment variable of the same name) and its production checks: `refuse_fakes_in_production`
  (every service) and `core_api_production_problems` (core-api: the public https addresses, `IDENTITY_DATA_KEYS`, a
  way to send sign-in codes);
- the worker's start-up check ([`worker/app/main.py`](../../backend/worker/app/main.py) `production_missing`), the
  providers, internal auth, two-step secrets, payments;
- `process.env` reads in web and admin, `EXPO_PUBLIC_*` reads in the apps, and
  [`infra/docker/next-app.Dockerfile`](../../infra/docker/next-app.Dockerfile).

The go-live steps are in [go-live.md](go-live.md).

## How to read the tables

- **Required:** *yes* = production refuses to start, or a launch feature breaks, without it. *Opt* = a feature
  stays off without it. *No* = leave unset.
- **From:** the account that issues it (Srini opens the account), *generated* (Claude Code makes it once, for
  production only), *environment config* (a plain value each deployment sets), or an AWS service's address.
- **Sealed:** kept in the deployment's secret store (docs/launch/aws-plan.md), never in the repo, an image or a log.
- **QA:** what kind of value QA has. Never the value.

## Accounts Srini needs

| Account | For | Cost note |
|---|---|---|
| Domain registrar and DNS | website, admin, API and realtime names; SES domain records (DKIM, SPF, DMARC) | readiness item 2 |
| Stripe, live mode (DeepTrics LLC) | payments, Connect payouts, Stripe Tax | per use |
| AWS (Amazon SES) | email: codes, receipts, password reset (an IAM user allowed `ses:SendEmail` only) | per email; out of the SES sandbox first |
| Twilio (Verify) | phone sign-in codes; Verify sends from Twilio's own numbers, so no 10DLC or toll-free registration | per verification |
| Expo (EAS) | store builds and push for the three apps (order updates go by push) | free tier first |
| Firebase project (Google) | the FCM V1 key that Expo push on Android needs (uploaded to EAS) | free |
| Apple Developer (DeepTrics LLC) | iOS builds, APNs key (uploaded to EAS), Apple Pay merchant id | $99 a year |
| Google Play Console (DeepTrics LLC) | Android builds | $25 once |
| Sentry | error tracking for the backends, website, admin and apps | free plan |
| Google Cloud OAuth client | Sign in with Google (optional) | free |
| AWS | the platform (one account setup, both countries): docs/launch/aws-plan.md | usage |

No longer needed for Boise: SendGrid (SES instead), a Twilio sender number with A2P 10DLC (Verify instead), and a
Firebase service account on the worker (the apps use Expo push tokens).

## Production domains

Production and QA run on AWS, one deployment per country ([aws-plan.md](aws-plan.md)); the names per country are in
[`config/markets.json`](../../config/markets.json) (`bhojango.com` for the US, `in.bhojango.com` for India; `qa.`,
`admin.qa.`, `api.qa.` and `rt.qa.` for QA). DNS, certificates and the load balancers are described in aws-plan.md.
Set the public addresses before the first production frontend build: `NEXT_PUBLIC_CORE_URL` and
`NEXT_PUBLIC_REALTIME_URL` are baked into the bundle.

## All three backends (core-api, realtime, worker)

Every deployment gives these to all three.

| Variable | Required | From | Sealed | QA |
|---|---|---|---|---|
| `APP_ENV` | yes (`production`) | environment config | no | `qa` |
| `DATABASE_URL` | yes (core-api, worker; realtime doesn't use it) | the database's address and password | the password is sealed | reference |
| `REDIS_URL` | yes | the Redis address (`/0` core-api and worker, `/3` realtime) | no | reference |
| `EVENT_BUS`, `EVENT_BUS_REDIS_URL` | yes (`redis`, `/5`) | environment config | no | same |
| `INTERNAL_SERVICE_SECRET` | yes, the same on all three | generated (32 random bytes, hex) | yes | sealed, QA's own |
| `DEPLOYMENT_COUNTRY` | yes (spec 03: all three refuse to start without it in QA, staging and production; core-api also when the `countries` table has another open country) | `US` or `IN`, the deployment's one country | no | set per deployment (spec 03) |
| `CORE_API_URL`, `JWKS_URL` | yes (realtime, worker) | environment config (private address) | no | internal URL |
| `CORS_ORIGINS` | yes (core-api, realtime) | the custom web and admin domains, as a JSON list. Since R22 it is also the CSRF list: a change made with a session cookie must come from one of these origins, so the admin domain must be in it | no (not secret) | the web and admin addresses |
| `PHOTO_HOSTS` | only if dish, cover or logo photos are served from a CDN host (R22, S13) | a JSON list of https hosts, e.g. `["photos.bhojango.com"]`; our own API (`PUBLIC_API_URL`) and `AWS_CLOUDFRONT_URL` are always accepted | no | unset |
| `CLIENT_IP_HEADER` | yes (`X-Real-IP`) | environment config | no | same |
| `LOG_FORMAT` | no (json is the production default) | environment config | no | `json` |
| `PAYMENT_PROVIDER` | yes, must be `live` | environment config | no | `fake` by default; QA's core-api has `auto` set by hand (round 10) |
| `PAYOUT_PROVIDER` | yes, not `fake` | environment config | no | as above |
| `EMAIL_PROVIDER` | yes (worker), `ses` | environment config | no | `log` |
| `SMS_PROVIDER` | yes (worker), `off` (no SMS: order updates by push, codes by Verify) or `live` | environment config | no | `log` |
| `PUSH_PROVIDER` | yes (worker), `live` (Expo push) | environment config | no | `log` |
| `OTP_FIXED_CODE` | yes, must be `""` | environment config | no | default fixed code for seed phones |
| `ROUTING_PROVIDER` | yes (`osrm`, R32) | environment config | no | same |
| `OSRM_URL` | yes (the routing service's private address, R32) | environment config | no | same |
| `ROAD_FACTOR` | yes (`1.3`, the fallback detour factor) | environment config | no | same |
| `SERVICE_NAME`, `PORT` | yes | environment config | no | same |
| `SENTRY_DSN` | yes (Srini's decision; errors only, off when unset) | Sentry, one backend project | yes | not set |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | opt | a tracing vendor | no | not set |

## core-api

core-api refuses to start in production (`ProductionConfigError`, naming the variable) when `PUBLIC_WEB_URL` or
`PUBLIC_API_URL` is missing, not `https://`, or points at localhost, 127.0.0.1 or the private network; when
`IDENTITY_DATA_KEYS` is empty; or when no path sends sign-in codes (`OTP_PROVIDER=twilio_verify` without its three
Twilio values, or local codes with SMS off).

| Variable | Required | From | Sealed | QA |
|---|---|---|---|---|
| `JWT_PRIVATE_KEY` | yes | generated (RSA 2048 PEM, new for production) | yes | sealed, QA's own key |
| `JWKS_URL` | yes, `""` (core-api signs) | environment config | no | `""` |
| `IDENTITY_DATA_KEYS` | yes (start-up check; admins' two-step secrets) | generated: `python tools/secrets/identity_data_keys.py` | yes | not set by default |
| `PUBLIC_WEB_URL` | yes (start-up check; password-reset links, Stripe return URL) | `https://<domain>` | no | set by hand (web's address) |
| `PUBLIC_API_URL` | yes (start-up check; Stripe payout onboarding links) | `https://api.<domain>` | no | set by hand (round 10) |
| `OTP_PROVIDER` | yes, `twilio_verify` (US); India: `local` with `SMS_PROVIDER=live` (MSG91), spec 03 section 7 | environment config | no | default `local` |
| `PEER_TOTALS_SECRET` | only for admin's "All countries" view (spec 03 section 6); the same on both countries' core-api, at least 32 characters, never `INTERNAL_SERVICE_SECRET` | generated (32 random bytes, hex) | yes | not set |
| `PEER_COUNTRIES` | with `PEER_TOTALS_SECRET`: the other country, as a JSON list (`["IN"]` on the US deployment) | config/markets.json gives its address | no | not set |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | yes (Verify) | Twilio | yes | not set |
| `TWILIO_VERIFY_SERVICE_SID` | yes (Verify) | Twilio Verify service (`VA...`) | yes | not set |
| `STRIPE_SECRET_KEY` | yes | Stripe live | yes | Stripe test-mode key, sealed, set by hand |
| `STRIPE_PUBLISHABLE_KEY` | yes (handed to web and app checkouts by the API) | Stripe live | yes (not secret, kept with the rest) | test-mode key, set by hand |
| `STRIPE_WEBHOOK_SECRET` | yes (payments endpoint) | Stripe live webhook | yes | test-mode signing secret, by hand |
| `STRIPE_CONNECT_WEBHOOK_SECRET` | yes (Connect endpoint) | Stripe live webhook | yes | by hand |
| `STRIPE_PAYOUTS_WEBHOOK_SECRET` | yes (transfers endpoint) | Stripe live webhook | yes | by hand |
| `TAX_PROVIDER` | yes, `stripe_tax` | environment config | no | `auto`, by hand |
| `STORAGE_PROVIDER` | yes (`s3`) | environment config | no | `s3` |
| `UPLOADS_BUCKET`, `AWS_ENDPOINT_URL`, `AWS_REGION`, `S3_ADDRESSING_STYLE` | yes | the uploads bucket (production's own) | no | QA bucket's |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | yes (the bucket; not SES) | the uploads bucket's access key | yes | sealed, QA's own |
| `ALERT_WEBHOOK_TOKEN` | yes once alerts post to core-api | generated | yes | sealed |
| `GEOIP` | no (build arg: the free DB-IP file) | environment config | no | `1` |
| `GOOGLE_WEB_CLIENT_ID` | opt (website's Google button; hidden without it) | Google Cloud OAuth client | no | not set |
| `APPLE_CLIENT_ID`, `APPLE_CLIENT_IDS` (+ team, key) | opt (Sign in with Apple) | Apple Developer | key: yes | not set |
| `FAKE_PAYMENT_*` | **no** (the fake gateway only) | — | — | set |
| `RAZORPAY_*` | no for Boise (India) | Razorpay | yes | not set |

### core-api processes and the database (R22)

Production runs **2 core-api replicas**, so a deploy or a crashed container never
takes the API down. Each replica starts with [`core_api/start.sh`](../../backend/core_api/start.sh) (the image's
command): one uvicorn process per CPU the container may use, read from its cgroup
limit (`/sys/fs/cgroup/cpu.max`, not the host's core count), at most `WEB_CONCURRENCY_MAX`.
`WEB_CONCURRENCY` overrides the count. QA (capped at 1 vCPU) gets 1 process; staging runs 1 replica.

| Variable (core-api) | Value | Why |
|---|---|---|
| `WEB_CONCURRENCY_MAX` | `2` | a container may see many vCPUs; 2 processes per replica cover 3x launch with room (load-test.md, R22) |
| `DB_POOL_SIZE` | `8` | per process |
| `DB_MAX_OVERFLOW` | `4` | per process: 12 connections at most |

Postgres allows 100 connections (`max_connections`; 3 are kept for superusers). The worst case:

```
core-api   2 replicas x 2 processes x (8 + 4)       = 48
worker     1 process  x (5 + 20, the default overflow) = 25
pre-deploy migration, a psql or backup tunnel       ~  3
                                              total = 76 of 97
```

realtime has no database pool. Since R22 a request no longer holds a connection while it queues for the CPU
for long, and the load test's peaks are in [load-test.md](load-test.md).

Not changed by this: each uvicorn process has its own Prometheus counters, so `/metrics` answers for the process
that took the scrape. Nothing scrapes production's `/metrics` today (Grafana is the local `make observe` stack).

The load test's measured CPU and memory, for sizing the tasks: [load-test.md](load-test.md).

## realtime

Only the shared variables above, with `REDIS_URL` on database 3. No provider keys.

## worker

With the Redis event bus the worker sends every email and push (core-api only queues them). It refuses to start in
production unless `EMAIL_PROVIDER` is `ses` (or `sendgrid`), `PUSH_PROVIDER` is `live` and `SMS_PROVIDER` is `off`
(or `live`), and the chosen providers' keys are set: for SES `SES_REGION`, `SES_ACCESS_KEY_ID`,
`SES_SECRET_ACCESS_KEY`, `EMAIL_FROM` ([`worker/app/main.py`](../../backend/worker/app/main.py)
`_REQUIRED_PROD_SETTINGS`). No SMS or Firebase credentials are needed.

| Variable | Required | From | Sealed | QA |
|---|---|---|---|---|
| `SES_REGION` | yes | where the domain is verified in SES (`us-west-2`) | no | not set |
| `SES_ACCESS_KEY_ID`, `SES_SECRET_ACCESS_KEY` | yes | AWS IAM user allowed `ses:SendEmail` only | yes | not set (email to the log) |
| `EMAIL_FROM` | yes (an address on the SES-verified domain, e.g. `orders@<domain>`) | Srini's choice | no | not set (`SENDGRID_FROM_EMAIL` default) |
| `EMAIL_FROM_NAME` | yes | environment config (`BhojanGo`) | no | default |
| `SES_CONFIGURATION_SET` | opt (bounce and complaint events) | SES | no | not set |
| `EXPO_ACCESS_TOKEN` | opt (needed if Expo "enhanced push security" is on) | Expo | yes | not set |
| `APNS_*`, `FIREBASE_*` | no (only for raw device tokens; the apps register Expo tokens) | Apple / Firebase | key: yes | not set |
| `APNS_SANDBOX` | no (must stay false) | — | — | default false |
| `DEMO_RIDER_SIM` | **no** (refused in production) | — | — | `1` |
| `REVIEW_SIM` | no: `"0"` (off); `"1"` only while a build is in store review (R20) | environment config | no | not set |
| `DB_POOL_SIZE`, `REALTIME_INTERNAL_URL` | yes | environment config | no | same |
| `TWILIO_*`, `SENDGRID_*`, `MSG91_*` | no (SMS off; email through SES) | — | — | not set |

## web and admin (Next.js)

`NEXT_PUBLIC_*` are baked into the browser bundle at build time (build args in the Dockerfile). `APP_ENV` is a
build argument and a run-time variable: it turns off the test-site banner and noindex, and reaches the browser as
`NEXT_PUBLIC_APP_ENV` (next.config.mjs).

| Variable | Service | Required | From | Sealed | QA |
|---|---|---|---|---|---|
| `APP`, `APP_DIR`, `PORT` | both | yes | environment config | no | same |
| `APP_ENV` | both | yes (`production`) | environment config | no | `qa` |
| `CORE_API_URL`, `REALTIME_URL` | both | yes (the image turns them into `USER_SVC_URL` etc.; admin's build fails without them) | environment config | no | internal URLs |
| `CORE_API_INTERNAL_URL` | web | yes | environment config | no | internal URL |
| `NEXT_PUBLIC_CORE_URL`, `NEXT_PUBLIC_REALTIME_URL` | both | yes | the services' public addresses | no | reference |
| `NEXT_PUBLIC_APP_URL` | web | yes | the website's custom domain | no | reference |
| `NEXT_PUBLIC_PAYMENTS_PROVIDER` | web | yes, `stripe` | environment config | no | not set (`fake`) |
| `NEXT_PUBLIC_SENTRY_DSN` | both | yes (Srini's decision; off when unset) | Sentry (a web and an admin project, or one) | yes | not set |
| `NEXT_PUBLIC_WORKER_URL` | web | no (no call uses it) | — | — | image default |

## postgres, redis, bucket

| Variable | Service | Required | From | Sealed | QA |
|---|---|---|---|---|---|
| `POSTGRES_USER`, `POSTGRES_DB`, `PGDATA` | postgres | yes | environment config | no | same |
| `POSTGRES_PASSWORD` | postgres | yes | generated (24 random bytes, hex) | yes | sealed, QA's own |
| `REDIS_URL` and the rest | redis | — | the deployment's Redis | the secret store | the secret store |
| bucket credentials | uploads | — | the bucket's access key, copied into core-api (above) | keys: yes | QA bucket's |

Not variables: custom domains, and database backups (aws-plan.md).

## Database backups

Backups and restores on AWS are described in [aws-plan.md](aws-plan.md) and [incident-plan.md](incident-plan.md#database-restore).

## The three app builds (customer, partner, rider)

Set at build time. Expo bakes `EXPO_PUBLIC_*` into the bundle. The apps get the Stripe
publishable key from the API, so no Stripe variable is needed in a build. No app offers Google sign-in today.
(`eas.json`, the production profile and push token registration are another round-19 branch.)

| Variable or input | Apps | Required | From | Secret | QA | Production today |
|---|---|---|---|---|---|---|
| `EXPO_PUBLIC_APP_ENV` | all | yes (`production`; a release build without it also counts as production) | build profile | no | `qa` (env-profile.sh) | **no production profile** |
| `EXPO_PUBLIC_CORE_URL`, `EXPO_PUBLIC_REALTIME_URL` | all | yes | the API and realtime domains | no | QA's addresses (`api.qa`, `rt.qa`) | **no production profile** |
| `EXPO_PUBLIC_WEB_URL` | customer, partner | yes | the website's domain | no | QA's web domain | **no production profile** |
| `EXPO_PUBLIC_SENTRY_DSN` | all | yes (Srini's decision; off when unset) | Sentry (one project per app, or one for the three) | no (a DSN is public in an app) | not set | **not in a profile yet** |
| `EXPO_PUBLIC_ENV` | all | no (older name) | — | — | `qa` | — |
| `EXPO_PUBLIC_WORKER_URL`, `EXPO_PUBLIC_FONT_AUDIT` | all | no (must stay unset) | — | — | unset | — |
| EAS project id (`extra.eas.projectId`) | all | yes | Expo | no | placeholder | **placeholder** in each `app.json` |
| `eas.json` build profiles | all | yes | Claude Code writes them | no | none | **missing** |
| `google-services.json` | all | yes for Android push | Firebase | no (not secret, kept out of git) | absent | absent |
| FCM V1 service account key, uploaded to EAS | all | yes for Expo push on Android | Firebase → Expo | yes | none | none |
| APNs key, uploaded to EAS | all | yes for iOS push | Apple Developer → Expo | yes | none | none |
| Signing: Android upload key, Apple distribution certificate | all | yes | EAS-managed credentials | yes | debug builds only | none |
| Apple Pay merchant id (`merchantIdentifier`) | customer | opt (Apple Pay in the iOS app) | Apple Developer | no | none | none |

## What production needs from Srini and what it already gets right

### Secrets from Srini's accounts

What only Srini can get. Each goes into the production deployment's secret store (aws-plan.md), pasted straight
from the provider's page. Never in the repo, a chat or
a log.

| Variable | Service(s) | Account | Where to get it |
|---|---|---|---|
| `STRIPE_SECRET_KEY` | core-api | Stripe, live mode | Developers → API keys: the secret key, or a restricted key (`rk_live_`) covering every call |
| `STRIPE_PUBLISHABLE_KEY` | core-api | Stripe, live mode | Developers → API keys (`pk_live_`) |
| `STRIPE_WEBHOOK_SECRET` | core-api | Stripe, live mode | Developers → Webhooks → the payments endpoint (`/api/v1/payments/stripe/webhook`) → signing secret |
| `STRIPE_CONNECT_WEBHOOK_SECRET` | core-api | Stripe, live mode | the Connect endpoint (`/api/v1/finance/stripe/connect/webhook`, events on connected accounts) → signing secret |
| `STRIPE_PAYOUTS_WEBHOOK_SECRET` | core-api | Stripe, live mode | the account endpoint (`/api/v1/finance/stripe/webhook`, `transfer.*`) → signing secret |
| `TWILIO_ACCOUNT_SID` | core-api | Twilio | Console → Account Info |
| `TWILIO_AUTH_TOKEN` | core-api | Twilio | Console → Account Info (or an API key pair in its place) |
| `TWILIO_VERIFY_SERVICE_SID` | core-api | Twilio | Verify → Services → create "BhojanGo" (code length 6, SMS channel) → Service SID (`VA...`) |
| `SES_ACCESS_KEY_ID` | worker | AWS | IAM → Users → a user for SES with a policy allowing only `ses:SendEmail` (on the domain identity) → Security credentials → access key |
| `SES_SECRET_ACCESS_KEY` | worker | AWS | the same access key (shown once) |
| `SENTRY_DSN` | core-api, realtime, worker | Sentry | a backend (Python/FastAPI) project → Settings → Client Keys (DSN) |
| `NEXT_PUBLIC_SENTRY_DSN` | web, admin | Sentry | a JavaScript/Next.js project (one for both, or one each) → Client Keys (DSN) |

Outside the deployment, also from Srini's accounts: `EXPO_PUBLIC_SENTRY_DSN` (a React Native project) in the app build
profiles (each app's `eas.json`); the store ids in `config/store.json` (the three EAS project ids, the three App Store
Connect app ids, the Apple team id, the Apple Pay merchant id, the Play service account key); `google-services.json` and the FCM V1 key (Firebase → EAS); the APNs key
(Apple → EAS).

The other values set by hand need no account of Srini's: addresses once the domain is bought (`CORS_ORIGINS`,
`PUBLIC_WEB_URL`, `PUBLIC_API_URL`, `NEXT_PUBLIC_APP_URL`, `EMAIL_FROM`), generated ones (`POSTGRES_PASSWORD`,
`INTERNAL_SERVICE_SECRET`, `JWT_PRIVATE_KEY`, `IDENTITY_DATA_KEYS`, `ALERT_WEBHOOK_TOKEN`) and the bucket's
access key.

### What production gets right today

- `APP_ENV=production`, `PAYMENT_PROVIDER=live`, `PAYOUT_PROVIDER=live`, `PUSH_PROVIDER=live`,
  `EMAIL_PROVIDER=ses`, `SMS_PROVIDER=off`, `OTP_PROVIDER=twilio_verify`, `TAX_PROVIDER=stripe_tax`
  (each deployment's configuration).
- `OTP_FIXED_CODE=""` on all three backends. (Delivery PINs have no setting since R27: always random.)
- `DEMO_RIDER_SIM` and the fake payment settings only outside production.
- `REVIEW_SIM` on the worker `"0"`, except while a build is in store review: it then plays the review kitchen and
  delivery partner for orders in the hidden review city only ([store/README.md](store/README.md#reviewer-access)).
- Every secret is set by hand in the secret store, never written in a file in the repo.
- core-api and the worker refuse to start with a missing or local public address, no two-step key, no code sender,
  or a provider without its keys; the website fails closed without a payment provider.
- Postgres has no public port in production; web and admin don't sleep in production.
- The test-site banner and noindex follow `APP_ENV`, which production sets on web and admin (build and run time).
- The demo seed and the full seed refuse production; production's base data is the markets-only seed
  ([`tools/seed/markets.py`](../../tools/seed/markets.py)).

### Gaps found on 2026-11-19, and what round 19 did

1. **Stripe live keys** (5): defined for production (sealed). Values: Srini's Stripe account.
2. **`PUBLIC_WEB_URL` and `PUBLIC_API_URL`**: defined; core-api now refuses to start in production when either is
   missing, not https, or local ([`config.py`](../../backend/shared/config.py) `public_url_problem`).
3. **`IDENTITY_DATA_KEYS`**: defined; generated once with
   [`tools/secrets/identity_data_keys.py`](../../tools/secrets/identity_data_keys.py) (stdout only; refuses to write
   into a file); core-api refuses to start without it.
4. **Worker provider keys**: the worker no longer needs SendGrid, Twilio or Firebase. Email is SES (`SesEmail`, the
   SES v2 API through boto3); SMS is off; sign-in codes go through Twilio Verify in core-api
   ([`twilio_verify.py`](../../backend/core_api/modules/identity/service/twilio_verify.py)). With no Firebase app, an
   FCM token now counts as not sent in production (so it isn't reported as delivered).
5. **`NEXT_PUBLIC_PAYMENTS_PROVIDER`**: `stripe` for production, and now a Dockerfile build arg (before, setting it
   in the environment wouldn't have reached the bundle). Without it production shows "Payments aren't available in this city
   yet" ([`lib/payments.ts`](../../apps/web/src/lib/payments.ts)).
6. **Sentry**: `sentry-sdk` (backends), `@sentry/nextjs` (web, admin), `@sentry/react-native` (apps); each off with
   no DSN (no init, no network).
7. **Fake payment settings**: QA and staging only.
8. `DEMO_RIDER_SIM`, `OTP_FIXED_CODE`, the test-site banner, `SEED_PASSWORDS`: were already
   right for production, unchanged.
9. **Production seed**: [`tools/seed/markets.py`](../../tools/seed/markets.py), markets only (countries, states,
   cities, zones, rules, help articles, Terms and Privacy as drafts; Boise live, India switched off; no users,
   kitchens, orders or payout accounts). It only adds what's missing, so it's safe to run again. CI runs it twice on
   a fresh database with production settings. The full seed now refuses production.
10. **First admin**: `python -m core_api.modules.identity.first_admin --email ... --name ...` (refused when any super
    admin exists); nothing secret is printed: the password is set from the website's reset email, and the
    authenticator is enrolled at first sign-in.

Still open (not this branch): 11 (push token registration in the apps), 12 (alerting), 13 (store
builds: `eas.json`, a production profile, the EAS project ids).

### Decisions for Srini

Made (round 19): Boise only, India kept and switched off; markets-only seed; SES for email; Twilio Verify for
sign-in codes; push for order updates; Sentry now.

Still open:

- **Domains:** which names (e.g. `bhojango.com`, `admin.`, `api.`, `rt.`). And whether the browser and apps use the
  custom API domains (`NEXT_PUBLIC_CORE_URL`).
  Recommended: custom domains everywhere, so Stripe webhooks and app builds never change.
- **Email sender** address and name (`EMAIL_FROM`, `EMAIL_FROM_NAME` = BhojanGo), on the domain verified in SES.
- **SES region**: `us-west-2` (`SES_REGION`); change it if the domain is verified elsewhere.
- **Sentry projects**: one per surface (backend, web, admin, each app) or fewer; the free plan's event quota is
  shared.
- **Alerts:** where they go (email, SMS, a paging app), and whether to run Prometheus/Alertmanager on AWS
  (usage cost) or use simpler uptime checks plus Sentry alerts.
