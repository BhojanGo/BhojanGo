# AWS for both countries: Phase 0 plan and price (9 Dec 2026)

**Decision (Srini, 9 Dec):** BhojanGo moves completely to AWS. Railway is no longer the production plan, and Railway QA
is turned off once QA runs on AWS (Phase 6). **Data stays in its country:** Indian customers', kitchens' and delivery
partners' data lives only in **ap-south-1 Mumbai**, US data only in **us-west-2 Oregon**. QA holds test data only.

**Approved with changes (Srini, 10 Dec).** These win over anything below:
1. **Same AWS account as SaaradhiGo, kept apart:**
   - Every resource is named `bhojango-*` and tagged `project=bhojango` and `env=<qa|production-us|production-in>`.
   - Each environment has its own Terraform state: its own S3 key and its own lock table.
   - BhojanGo has its own GitHub deploy roles, allowed to touch `bhojango-*` only. They reuse the account's one
     GitHub OIDC provider, which SaaradhiGo's stack created.
   - Nothing touches SaaradhiGo resources.
   - An AWS Budget is filtered on the tag `project=bhojango`, with email alerts at 50%, 80% and 100% of the QA
     estimate.
2. **QA is in us-west-2 Oregon** (not ap-south-1). It holds test data only and serves both countries:
   - US: `qa.`, `admin.qa.`, `api.qa.` and `rt.qa.bhojango.com`;
   - India: the same four hosts on `bhojango.in`.
3. **Two-country code is ready now:** `docs/specs/03-two-country.md`. Production Terraform for us-west-2 and
   ap-south-1 (DR copies to Hyderabad) is written and checked with `terraform validate`, `terraform test` and
   `terraform plan`. It is **never applied** in this stage.
4. **India sign-in codes go through MSG91** behind the existing SMS interface (keys later). The US stays on Twilio
   Verify. QA uses test senders and fakes.

**Order:**
- Phase 1 (foundation) and Phase 3 (two-country code) now, with no spend.
- Phase 2 (QA on AWS) after Phase 1 merges. The Terraform plan summary and the monthly cost go to Srini before the
  first apply.
- Then a full fresh functional run against AWS QA for both countries.
- Then switch the QA domains to AWS, keep Railway QA 7 days as a fallback, back up its Postgres, and remove the
  BhojanGo services from Railway.

This follows the SaaradhiGo plan (`saaradhigo-internal-docs/reports/launch-readiness/AWS-BOTH-COUNTRIES-PLAN.md`,
8–9 Dec), so both products run on the same pattern and the same CI shape. This document changes nothing in AWS.
Prices are the public AWS Price List figures SaaradhiGo fetched on 3 Dec 2026 (on-demand, USD, no tax, no free
tier), for the same SKUs in the same regions.

## 1. The shape: one deployment per country

Today BhojanGo is one deployment holding every country: the `countries` table (Markets) decides who can sign up,
and US and India rows sit in the same database. To keep data in its country, that becomes **two independent
deployments with the same code and images**:

| | India deployment | US deployment |
|---|---|---|
| Region | ap-south-1 Mumbai | us-west-2 Oregon |
| Database rows | India only | US only |
| Domains | `bhojango.in`: www., admin., api., rt. | `bhojango.com`: www., admin., api., rt. |
| DR copy (stays in country) | ap-south-2 Hyderabad | us-east-2 Ohio |
| Email (SES) | identity in ap-south-1 | identity in us-west-2 (as today) |
| Payments | Razorpay (provider already in `finance/service/providers.py`) | Stripe (as today) |

What has to be true in code (Phase 3):
- **Each deployment serves one country.** A new setting `DEPLOYMENT_COUNTRY` (`IN` or `US`). core-api refuses to
  start if the `countries` table has a live country other than its own. Sign-up, phone sign-in, new kitchens and
  orders for any other country are refused. Tests prove each rule.
- **The apps pick the server by country, before sign-in.** Today a build has one API address. The customer, partner
  and rider apps get both countries' addresses in the build (`markets.json`). The phone country chosen on the
  sign-in screen picks the server, and the choice is remembered. Riders and kitchens never see a server address.
- **Websites:** `bhojango.in` and `bhojango.com` are separate deployments of the same web app, each talking to its
  own API. A visitor on the wrong site gets a link to the other one.
- **Admin:** one admin console per country, each with its own staff accounts. An "all countries" view shows only
  totals (orders, GMV, payouts), fetched from the other deployment over a signed internal endpoint. No personal
  data crosses.
- **Data already in the database:** there are no real customers yet, so nothing is moved. QA is reseeded per
  country (the Boise demo city in US QA, the Hyderabad demo city in India QA).

Outside providers still receive what they need to do their job. These are open decisions for Srini, not blockers:
- **Sign-in codes:** Twilio Verify processes Indian phone numbers in the US. MSG91 keeps them in India (the SMS
  provider already supports it; DLT registration needed).
- **Error reports (Sentry):** US or EU hosting only. Phase 3 adds a test that no personal data reaches it.
- **Push (Expo, Apple, Google):** outside both countries by design. Push texts carry no personal data.

## 2. What each environment runs

BhojanGo has five long-running processes: core-api (port 8001), realtime (websockets, 8004), worker (background
jobs and timers), web and admin (Next.js). Production routing uses straight-line distances, so OSRM runs in QA only.

| | Production, per country | QA (one, us-west-2) |
|---|---|---|
| App | 2 x **t4g.medium** (4 GiB), each running core-api, realtime, web and admin as containers; scales to 4 | **One t4g.medium** running both country stacks (`qa-in`, `qa-us`: core-api, realtime, worker, web, admin each), one Valkey, OSRM, and Caddy for TLS |
| Worker | 1 x t4g.small | on the one server |
| Edge | ALB with host rules: `api.` → core-api, `rt.` → realtime (websockets), `www.` → web, `admin.` → admin; WAF with 3 AWS managed rule groups | No ALB or WAF. Caddy gets Let's Encrypt certificates and routes by host the same way |
| Database | RDS PostgreSQL 16 with PostGIS, **db.t4g.small** Single-AZ, 20 GB gp3, encrypted, 7-day point-in-time restore, deletion protection | RDS **db.t4g.micro**, two databases (`bhojango_in`, `bhojango_us`) |
| Cache and event bus | ElastiCache **Valkey** cache.t4g.micro (Redis Streams work unchanged) | Valkey container |
| Uploads | Private S3 bucket in the country's region | one bucket, a prefix per country |
| Backups | as SaaradhiGo: PITR, daily snapshot copy to the in-country DR region, snapshot before every migration | PITR only |

QA peaks measured on Railway (30 Nov) add up to about 1.6 GB per country stack, so two stacks fit on 4 GiB with room
to spare. If they don't, QA moves to a t4g.large (price checked before the change).

**One build path.** CI builds each image once per commit for `linux/amd64` and `linux/arm64`, and pushes it to ECR in
us-west-2 by digest. India's production copies the same digests to ECR in ap-south-1 (pushed to each region, not
replicated: registry replication is an account-wide setting, and the account is shared with SaaradhiGo). QA deploys
from `dev`. Production deploys from `main` by the same image
digest, so what passed QA is what ships. The release rules stay as they are: Srini approves, a snapshot is taken
before migrating, there is a smoke test, and rollback means going back to the previous digest.

**Branches:** `dev` deploys to QA, `main` deploys to production. `main` takes pull requests from `dev` only: a
required `source branch` check refuses any other branch, as in SaaradhiGo.

## 3. Monthly price

Assumptions per month, as SaaradhiGo: 730 hours; 1 ALB LCU; 20 GB uploads and 5 GB logs in production (2 GB and
3 GB in QA); 30 GB internet egress in production; 2 million WAF requests; 5 GB of daily DR changes. RDS backups up to
the storage size are free.

| Item | India production | US production | QA (us-west-2) |
|---|---|---|---|
| EC2 app 2 x t4g.medium | 32.70 | 49.06 | 24.53 (1 server) |
| EC2 worker 1 x t4g.small | 8.18 | 12.26 | — |
| EBS gp3 (3 x 20 GB; QA 30 GB) | 5.47 | 4.80 | 2.40 |
| Public IPv4 (5 in production: 3 instances, 2 ALB; QA 1) | 18.25 | 18.25 | 3.65 |
| ALB hours and 1 LCU | 23.29 | 22.27 | — |
| RDS db.t4g.small (QA micro), 20 GB, pre-migration snapshots | 33.75 | 26.13 | 13.98 |
| Valkey cache.t4g.micro | 11.68 | 9.34 | — |
| S3 uploads and requests | 1.40 | 1.36 | 0.95 |
| WAF (ACL, 3 managed groups, requests) | 9.20 | 9.20 | — |
| CloudWatch alarms, logs and 2 agent metrics | 4.50 | 3.65 | 2.69 |
| Secrets Manager (database password; QA keeps it in SSM) | 0.40 | 0.40 | — |
| ECR (five images, two architectures, last 10; QA holds the shared us-west-2 copies) | 0.80 | 0.80 | 0.60 |
| Internet egress | 3.28 | 2.70 | 0.54 |
| DR snapshot copy, transfer and storage | 2.33 | 2.00 | — |
| **Month** | **155.23** | **162.22** | **49.34** |

**All three: $366.79 a month.** The budget alert for all three is **$445** (plus 20%, rounded up). Until the first
production country is built, the `bhojango-monthly` budget is the QA estimate, **$50**, with emails at 50%, 80% and
100% of actual spend (`infra/bootstrap/github-oidc.yml`, parameter `BudgetAmountUsd`).

**QA moved to us-west-2 (10 Dec): the line items.** Public AWS Price List, us-west-2 offer files fetched
10 Dec 2026 (on-demand, USD, no tax, no free tier), 730 hours:

| QA item | SKU | Price | Quantity | Month |
|---|---|---|---|---|
| EC2 t4g.medium, Linux, shared (`USW2-BoxUsage:t4g.medium`) | 38UAGGZF2TPDQSYB | $0.0336/h | 730 h | 24.53 |
| EBS gp3 (`USW2-EBS:VolumeUsage.gp3`) | BB8UJWJ4XPFJB95G | $0.08/GB-month | 30 GB | 2.40 |
| Public IPv4 in use (the Elastic IP) | NBHXEKTE88TJDDQF | $0.005/h | 730 h | 3.65 |
| RDS db.t4g.micro PostgreSQL Single-AZ (`USW2-InstanceUsage:db.t4g.micro`) | CT79XNCJJGH56FA8 | $0.016/h | 730 h | 11.68 |
| RDS gp3 storage, PostgreSQL (`USW2-RDS:GP3-Storage`) | W2B5U7TQ8BTUD7C8 | $0.115/GB-month | 20 GB | 2.30 |
| RDS backups up to 20 GB (7-day PITR) | K6337BXDXM2J8JYF | $0.095/GB-month above the free allowance | 0 GB | 0.00 |
| S3 Standard storage | Z3FQZG73HYSPVABR | $0.023/GB-month | 2 GB | 0.05 |
| S3 PUT, COPY, POST, LIST | D4PMUVH6F64HK2D6 | $0.005 per 1,000 | 100,000 | 0.50 |
| S3 GET and other requests | E77AQEM2DC4VV3FC | $0.0004 per 1,000 | 1,000,000 | 0.40 |
| CloudWatch alarms, standard resolution | SJTFAZNHSW2WVZB2 | $0.10/alarm-month | 5 | 0.50 |
| CloudWatch Logs ingestion, standard class | CWY7X4MZ4F3MP5SD | $0.50/GB | 3 GB | 1.50 |
| CloudWatch Logs storage (14-day retention) | MN45SJANDTCPR9QA | $0.03/GB-month | 3 GB | 0.09 |
| CloudWatch custom metrics (agent: memory, disk) | CN6TP6ZEVS58RK7M | $0.30/metric-month | 2 | 0.60 |
| ECR storage (layers shared across tags) | 2BSQ677HKG6WUUKA | $0.10/GB-month | 6 GB | 0.60 |
| Internet egress | 5M4327XEUKBBTWAT | $0.09/GB | 6 GB | 0.54 |
| **QA month** | | | | **49.34** |

Free or rounding to zero, so not in the total: SSM standard parameters and SecureString with the AWS-managed key,
the Terraform state (a few KB in S3) and its DynamoDB lock table (on-demand, a few hundred requests: $0.625 per
million writes, SKU 4G4G98VBTENWGY5R), and EC2-to-RDS traffic (same Availability Zone). If the two stacks outgrow
4 GiB, a t4g.large is the next step (price checked before the change).

Compared with SaaradhiGo, the app servers are t4g.medium rather than t4g.small. Each BhojanGo app server runs
four containers instead of two. The cheaper upgrades in SaaradhiGo's §6 (Multi-AZ, a third app server) apply here
unchanged.

## 4. What happens to the existing `infra/terraform`

The current Terraform (ECS Fargate, staging and prod, both in us-east-1, one state bucket) was never applied. It is
replaced, not changed:
- us-east-1 is neither country's region, and one state for both countries mixes them.
- Fargate costs more than EC2 at this size, and SaaradhiGo's EC2 modules are already reviewed.
- There is no staging. QA is the only test environment, as today.

Phase 1 moves to SaaradhiGo's layout: `infra/production` with `regions/in.tfvars` and `regions/us.tfvars`, plus
`infra/qa` for the single server. Each environment gets its own state in its own region. The old modules went to
`archive/infra-terraform-ecs/` in the Phase 1 PR. Railway files (`.railway/`, `infra/railway/`, `tools/railway/`) stay until Phase 6.

## 5. Phases and effort (hours)

| Phase | Hours | Main work | Costs money |
|---|---|---|---|
| 0 Plan and price | 3 | this document | no |
| 1 AWS foundation (code only) | 12–15 | Terraform for both countries and QA; GitHub OIDC deploy roles with permission boundaries (QA, production-in, production-us); multi-arch image builds with an arm64 test run; deploy workflows by digest; `source branch` check; ECR lifecycle; budget | no |
| 2 QA on AWS | 12–16 | apply QA; Caddy and DNS for both country hosts; reseed both stacks; tester app builds; full regression with screenshots | from here, about $45 a month |
| 3 Two-country code | 30–40 | `DEPLOYMENT_COUNTRY` guards and start-up check; country picks the server in the three apps; per-country websites and admin; totals-only "all countries" view; per-country providers (SES region, OTP, payments); PII test for Sentry | no |
| 4 First production country | 10–12 | apply; configuration; staff invites; health, storage, alarm and restore-drill proofs; DNS; go-live checklist moved off Railway | about $155–162 a month |
| 5 Second production country | 6–8 | as Phase 4, that country's configuration only | about $155–162 a month |
| 6 Leave Railway | 3–4 | final QA backup; stop services; delete the database after 7 days; remove Railway files, workflows and tokens | saves about $10 a month |
| **Total** | **76–98** | | |

Each phase starts only after Srini has reviewed the one before it. Phases 1 and 3 change no AWS resources, so they
can run in parallel once this plan is approved.

## 6. What Srini decides or does

**Decisions before Phase 1:**
1. **Which country launches first**, India or the US (Boise)? Phase 4 builds that one.
2. **`bhojango.in`:** is the domain registered? If not, register it (GoDaddy, where `bhojango.com` is).
3. **AWS account:** a new account just for BhojanGo, under the same AWS Organization as SaaradhiGo (recommended:
   separate bills, budgets and permissions), or SaaradhiGo's account.
4. **India sign-in codes:** MSG91 (stays in India) or Twilio Verify (as in the US).

**AWS steps for Phase 1** (as SaaradhiGo §9, in the BhojanGo account):
- **A. Billing:** activate the cost allocation tag `project` and open Cost Explorer once. The budget
  `bhojango-monthly` ($50, emails at 50/80/100%) is created by the bootstrap stack in step C
  (`docs/runbooks/aws-qa.md`).
- **B. Regions:** enable **Asia Pacific (Hyderabad) ap-south-2**, an opt-in region, for India's DR copies.
  Ohio is on by default.
- **C. Deploy roles:** after the Phase 1 PR merges, create the stack `bhojango-github-deploy` from
  `infra/bootstrap/github-oidc.yml` in CloudFormation, us-west-2, with the existing GitHub OIDC provider's ARN
  (SaaradhiGo's; this stack never creates one). Then send Claude the role ARNs from its Outputs tab. They are not
  secrets. Exact steps: `docs/runbooks/aws-qa.md`.
- **D. GitHub:** add yourself as the required reviewer on the `production-in` and `production-us` environments.

No AWS access keys are created at any point: CI signs in with the roles.
