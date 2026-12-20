# AWS for both countries: lean plan and price (17 Dec 2026)

**Decisions (Srini, 17 Dec).** BhojanGo runs in its **own AWS member account** in Srini's AWS Organization (root
e-mail bhojango.in@gmail.com), set up exactly like NivasGo: one bootstrap template deployed as a StackSet, then every
change from GitHub Actions through OIDC, no AWS keys anywhere. **Lean:** each environment is **one small server
running docker compose**. Targets: QA at most USD 15 a month (both countries), each production at most USD 30 until
there is real order volume.

- **Data stays in its country.** US production in us-west-2 (Oregon), India production in ap-south-1 (Mumbai): the
  Indian server, Postgres, backups bucket and SES identity are all in ap-south-1. QA (us-west-2) holds test data only
  and serves both countries.
- **Domains:** `bhojango.com` (US), `in.bhojango.com` (India). **Reviewer:** `deeptricsllc` on the `production-us` and
  `production-in` environments (main only); `qa` deploys from dev.
- Setup steps: [docs/runbooks/aws-setup.md](../runbooks/aws-setup.md). Two-country rules: `docs/specs/03-two-country.md`.

## 1. What runs where

| | QA (us-west-2) | Production US (us-west-2) | Production India (ap-south-1) |
|---|---|---|---|
| Server | **t4g.medium Spot** (4 GiB, arm64), 30 GB gp3 (Srini 18 Dec), 2 GB swap, Elastic IP | **t4g.medium on-demand**, 20 GB gp3, 1 GB swap, Elastic IP | same as US |
| Containers | core-api, realtime, worker **per country** (us, in); one web and one admin (the host picks the country); Postgres + PostGIS (`bhojango_us`, `bhojango_in`); Valkey; OSRM; Caddy | core-api, realtime, worker, web, admin, Postgres + PostGIS (`bhojango_us`), Valkey (append-only), Caddy | same, `bhojango_in` |
| Hosts (Caddy, Let's Encrypt) | `qa.`, `admin.qa.`, `api.qa.`, `rt.qa.` on `bhojango.com` and on `in.bhojango.com` (8) | `bhojango.com` (the website), `admin.`, `api.`, `rt.bhojango.com`; `www.` redirects to the bare domain | `in.bhojango.com`, `admin.in.`, `api.in.`, `rt.in.bhojango.com` (no redirect host) |
| Routing | OSRM (Boise and Hyderabad roads, image `osrm-<hash>`) | OSRM, **Boise roads only** (`osrm-us-<hash>`; Srini 17 Dec; +320 MB, fits; `routing_provider = "straight_line"` turns it off) | OSRM, **Hyderabad roads only** (`osrm-in-<hash>`) |
| E-mail | none (`EMAIL_PROVIDER=log`) | SES us-west-2 | SES ap-south-1 |
| Backups | daily `pg_dump` per database to `bhojango-<env>-backups` (same region), 30-day lifecycle; a dump before every migration; **weekly restore test** | same | same |
| Alerts (e-mail) | server down, memory > 90%, disk >= 80% (3 alarms per server, 9 in all: inside the 10 free); backup or restore-test failure (the server e-mails itself); hourly outside ping (`uptime.yml`, opens an issue) | same | same |

**Not used:** RDS, load balancers, NAT, ElastiCache, multi-AZ, cross-region copies. **Images:** one registry,
`bhojango/<image>` in us-west-2 (immutable tags, scan on push); QA builds amd64 + arm64 on every dev commit,
production deploys the backend digests QA ran and builds its own web and admin (their public URLs are baked in).
Postgres is our own `bhojango/postgres` (postgres:16 + PostGIS 3 from Debian; `postgis/postgis` has no arm64 build).
**Budget:** one for the account, e-mail only (50/80/100% actual, 100% forecast): USD 20 while only QA runs, 80 once
both productions run. Nothing is stopped by the budget.

### Why these servers

Measured memory peaks per country stack on the old QA (MB): core-api 386, realtime 191, worker 198, web 262, admin
207, OSRM 320, Postgres 369, Redis 29.

- **QA** = 2 x (386 + 191 + 198) + web 262 + admin 207 + OSRM 320 + Postgres ~450 (two databases) + Valkey 29 +
  Caddy ~30 = **about 2.85 GB**, plus about 0.35 GB for the OS, Docker, SSM and CloudWatch agents: **4 GiB needed**.
  A t4g.small (2 GiB) would live in swap.
- **Production** = 386 + 191 + 198 + 262 + 207 + 369 + 29 + 30 = **about 1.67 GB** + 0.35 GB = **about 2.0 GB**:
  a t4g.small (2 GiB) has no headroom, so t4g.medium, with about 1.7 GB spare. With OSRM (chosen 17 Dec, one
  city's roads, under the 320 MB of both) about 2.3 GB, 1.4 GB spare. Cost unchanged.
- **EC2 vs Lightsail at 4 GiB:** Lightsail's 4 GB bundle (2 vCPU x86, 80 GB, public IPv4 included) is USD 23.54 a
  month in both regions. EC2 t4g.medium + 20 GB + IPv4 is 29.78 (us-west-2) and 21.82 (ap-south-1) on-demand, and
  14.74 as Spot (QA). Lightsail is cheaper only for US production (by 6.24), and it **does not fit the method**: a
  Lightsail instance cannot have an IAM role, so it needs a long-lived access key on the server (the bootstrap denies
  IAM users and keys), it has no SSM Run Command (deploys would need SSH keys in GitHub) and no Spot. EC2 everywhere.
- **CPU:** t4g bursts. QA runs `cpu_credits = standard` (never billed for bursts; slows to the 20% baseline if it
  runs out); production runs `unlimited` (never slowed; sustained use above 20% is billed at USD 0.04 per vCPU-hour,
  a trigger for a bigger server below).

## 2. Release (deploy.yml + infra/scripts/release.sh, the same on every server)

1. QA: every dev commit builds the images and records their **digests** in `/bhojango/qa/deploy/<image>`.
   Production: every push to main (a dev merge), per country, after `deeptricsllc` approves: the backend digests of
   the dev commit QA ran, web and admin built for that country.
2. The server (through SSM Run Command, no SSH): syncs its files, makes missing generated secrets, **pg_dump of every
   database to S3** (`pre-migrate/`), `alembic upgrade head` with the new core-api image, **then swaps the
   containers** and waits for core-api `/health/ready`.
3. GitHub smoke-tests the public URLs (once `DNS_READY=true`).
4. On failure the previous digests are recorded again: a failed migration never swapped (and if the schema had moved
   part-way the server restored that database from the step-2 dump); a failed health check or smoke test swaps back
   to the previous digests without migrating. After a successful migration the database is not rolled back
   (migrations only add), so an older release runs on the newer schema.

Infrastructure changes are separate: `infra.yml` on main (`plan-*` is plan-only; `apply-production-*` waits for the
production reviewer). Nothing applies unless the environment has `DEPLOY_ENABLED=true`.

## 3. Monthly price

Public AWS Price List (`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/<region>/index.csv`,
services AmazonEC2, AmazonVPC, AmazonS3, AmazonCloudWatch, AmazonSES, AmazonECR, AWSDataTransfer, AmazonLightsail,
AmazonRDS, AmazonElastiCache, AWSELB), published 17 Dec 2026: USD, 730 hours, no tax, **no credits**. Spot from AWS's
public Spot price feed (`website.spot.ec2.aws.a2z.com/spot.js`, 17 Dec; it moves). "est." marks usage estimates.

**Account-wide free tier used (always free, not credits):** 100 GB a month of internet data out (all regions,
PB257JUQ8U6E6UPM); CloudWatch 10 alarms, 10 custom metrics, 5 GB logs (we use 9 alarms, 6 metrics, about 3.5 GB
est.); SNS 1,000 e-mails; 2 budgets; SSM standard parameters. Beyond them: data out USD 0.09/GB us-west-2
(5M4327XEUKBBTWAT), 0.1093/GB ap-south-1 (UKQ34C8EAAJUUK8Q); alarm 0.10 (SJTFAZNHSW2WVZB2 / MBFPHE42AKJWSCZH); metric
0.30 (CN6TP6ZEVS58RK7M / WJAN9NR7AQ8KWB2U); logs 0.50/GB us-west-2 (CWY7X4MZ4F3MP5SD), 0.67/GB ap-south-1
(JBQP6QEETS2BK5DQ).

### QA (us-west-2)

| Item | SKU | Rate | Month |
|---|---|---|---|
| t4g.medium **Spot** (Linux) | Spot feed | 0.0130/h | 9.49 |
| EBS gp3 30 GB | BB8UJWJ4XPFJB95G | 0.08/GB-mo | 2.40 |
| Public IPv4 (Elastic IP, in use) | NBHXEKTE88TJDDQF | 0.005/h | 3.65 |
| S3 backups + uploads, ~3 GB est. + requests | Z3FQZG73HYSPVABR, D4PMUVH6F64HK2D6 | 0.023/GB-mo, 0.005/1k PUT | 0.07 |
| Data transfer out, ~5 GB est. | PB257JUQ8U6E6UPM | free tier | 0.00 |
| CloudWatch: 3 alarms, 2 metrics, ~1.5 GB logs (7 days) | see above | free tier | 0.00 |
| SES | - | not used | 0.00 |
| **QA** | | | **15.61** |

### Production US (us-west-2)

| Item | SKU | Rate | Month |
|---|---|---|---|
| t4g.medium on-demand (Linux, shared) | 38UAGGZF2TPDQSYB | 0.0336/h | 24.53 |
| EBS gp3 20 GB | BB8UJWJ4XPFJB95G | 0.08/GB-mo | 1.60 |
| Public IPv4 | NBHXEKTE88TJDDQF | 0.005/h | 3.65 |
| S3 backups (30 daily + pre-migrate) + uploads, ~3.2 GB est. | Z3FQZG73HYSPVABR, D4PMUVH6F64HK2D6 | 0.023/GB-mo | 0.08 |
| Data transfer out, ~20 GB est. | PB257JUQ8U6E6UPM | free tier | 0.00 |
| CloudWatch: 3 alarms, 2 metrics, ~1 GB logs (30 days) | see above | free tier | 0.00 |
| SES, ~3,000 e-mails est. | BMP354H7K8TRWPN3 | 0.0001/recipient | 0.30 |
| **Production US** | | | **30.16** |

### Production India (ap-south-1)

| Item | SKU | Rate | Month |
|---|---|---|---|
| t4g.medium on-demand (Linux, shared) | CZCTHCVW44E95CJ5 | 0.0224/h | 16.35 |
| EBS gp3 20 GB | D7RMW443YWTMZ4V5 | 0.0912/GB-mo | 1.82 |
| Public IPv4 | H6SHSM3KDNNZRM9E | 0.005/h | 3.65 |
| S3 backups + uploads, ~3.2 GB est. | USGUTP2JY23N9GH2, UJ844B8DVMQUFJQP | 0.025/GB-mo | 0.09 |
| Image pulls from us-west-2, ~8 GB est. | 8UW4N2NE9BX8WJH7 | 0.02/GB | 0.16 |
| Data transfer out, ~20 GB est. | PB257JUQ8U6E6UPM | free tier | 0.00 |
| CloudWatch | see above | free tier | 0.00 |
| SES, ~3,000 e-mails est. | NFPBUCR79VXFBPC3 | 0.0001/recipient | 0.30 |
| **Production India** | | | **22.37** |

### Shared and totals

| | Month |
|---|---|
| ECR `bhojango/*`, ~10 GB est. (2BSQ677HKG6WUUKA, 0.10/GB-mo); budget, OIDC, state bucket: 0 | 1.00 |
| **While only QA runs** (QA + shared) | **16.61** (budget 20) |
| **QA + both productions + shared** | **69.14** (budget 80) |

**Against the targets.** QA 15.61 (30 GB disk, Srini 18 Dec; 14.81 with 20 GB) is about 15 only as Spot (on-demand would be 30.65). US production 30.16 is 0.16 over
30 (that is the SES estimate); India 22.37 meets it.

**Options** (month, same line items):

| Option | QA | Production US | Production India | Note |
|---|---|---|---|---|
| **Chosen** (Srini, 17 Dec): QA Spot, production on-demand, no commitment | 15.61 | 30.16 | 22.37 | Spot QA stops on an interruption (t4g.medium us-west-2: 15-20% a month in AWS's Spot advisor) and starts again by itself; disk and data stay |
| On-demand QA, stopped 8 h every night | ~21.7 | - | - | 16 h a day x 0.0336; the IPv4 and disk are still paid |
| On-demand QA all day | 30.65 | - | - | |
| 1-year Reserved Instance / Savings Plan, no upfront (t4g.medium 0.0211/h US, 0.0142/h India) | - | **21.03** | **16.39** | a commitment; recommended once real orders show the server stays |
| t4g.small (2 GiB) + swap (0.0168/h US, 0.0112/h India; NTSJZ6S2KD2YFRVB / QC5GYPK39D34P95P) | 17.58 (too small) | 17.89 | 14.20 | **not recommended**: ~2.0 GB working set on 2 GiB means swapping under load |
| Lightsail 4 GB (BundleUsage:4GB, BTVA32PFERPAU8PB / M5DQWH9VSHR9E2C7) | 23.61 | 23.92 | 23.93 | needs a stored access key and SSH deploys (section 1) |

**Recommendation:** as chosen. Start production on-demand; once a month of real orders shows the size is right,
buy a 1-year no-upfront Compute Savings Plan for the two t4g.medium (US 30.16 -> 21.03, India 22.37 -> 16.39).

### Free credits and trials (not in the numbers above)

- **New-account credits:** AWS gives USD 100 at sign-up (and up to 100 more for activities) to customers new to AWS.
  A member account created inside an existing Organization is on the paid plan and may or may not show credits;
  check Billing and Cost Management > Credits in the BhojanGo account after it is created. Do not plan on them.
- **EC2 t4g.small free trial:** 750 hours a month until **31 Dec 2026**, shared by the whole Organization (NivasGo
  and SaaradhiGo already draw on it), and t4g.small only. It does not cover the t4g.medium servers here and ends two
  weeks from now.

## 4. When to upgrade

Watch: the weekly restore-test report (`s3://bhojango-<env>-backups/restore-test/`: restore time and rows), the
memory and disk alarms, CloudWatch CPU and CPU credits, and orders a day in admin. Each step's monthly cost is the
on-demand list price (section 3 method).

| Step | Trigger (any one) | US us-west-2 | India ap-south-1 |
|---|---|---|---|
| **Bigger server** t4g.large (8 GiB, 30% CPU baseline) | memory alarm more than once a week, or `mem_used_percent` > 80% at the daily peak for a week; CPU > 20% average over the busiest hour for a week (burst charges); orders > ~300 a day | +24.53 (49.06 instead of 24.53) | +16.35 (32.70 instead of 16.35) |
| **Postgres to RDS** (db.t4g.micro Single-AZ + 20 GB gp3; db.t4g.small when it needs > 1 GiB) | losing up to 24 h of orders (the daily dump) is no longer acceptable: **expected at the first steady paid volume, ~50 orders a day**; database > 5 GB; a dump > 10 min or the restore test > 20 min; Postgres > 600 MB RAM | micro +13.98 (0.016/h + 0.115/GB), small +25.66 | micro +17.95 (0.021/h + 0.131/GB), small +33.28 |
| **Second app server + load balancer** (ALB, 1 LCU est.) | the bigger server is past its triggers; orders > ~1,000 a day; deploys must have no downtime. Needs RDS and managed Valkey first (state off the server) | server +29.78, ALB +22.27 (0.0225/h + 0.008/LCU-h) | server +21.82, ALB +23.29 (0.0239/h + LCU) |
| **Managed Valkey** (ElastiCache cache.t4g.micro) | before a second app server; Valkey > 150 MB | +9.34 (0.0128/h) | +11.68 (0.016/h) |

RDS SKUs: CT79XNCJJGH56FA8 / 8Q2AP43F7BYSGB57 (us-west-2 micro/small), 8CZTD56E3JP3Y3B5 / URPGPYXRJEHCT95J (ap-south-1),
storage W2B5U7TQ8BTUD7C8 / 7Z4F2SQPHDHNHDBP. ALB 7AKU6NT3G9ZEJTB5 / WJ2MHASNP2ZNKFXX, LCU 2ETY8Y426S4237JU / HFFD75W4GFXQPHZR.
Valkey X5WHBDYWUZSHWBHU / E68VEE3CY86GR977. t4g.large WTMXZWHJP89E49UK / PT79HTD5NPVS84HP.

How: a bigger server is `instance_type` in `infra/production` (stop/start, about 2 minutes down). RDS: create it,
take the site down for a few minutes, `pg_dump` from the server and restore into RDS, point `DATABASE_URL` at it and
drop the `postgres` service. The orders-a-day figures are rough guides; the metric triggers decide.
