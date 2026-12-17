# AWS for both countries: plan and price (16 Dec 2026)

**Decisions (Srini).** 9 Dec: BhojanGo runs on AWS only; Railway is gone. 10 Dec: QA in us-west-2. 16 Dec: aligned
with SaaradhiGo's live AWS setup; India and US production launch together, applied only when Srini says go.

- **Same AWS account as SaaradhiGo (668506406280), BhojanGo kept apart.** Every resource is named `bhojango-*` and
  tagged in SaaradhiGo's keys: `project=bhojango`, `environment=qa|production`, `market=us|in` (production),
  `managed_by`. Each environment has its own Terraform state bucket. BhojanGo has its own deploy roles, which reuse
  the account's one GitHub OIDC provider and can touch only `bhojango-*` / `project=bhojango` resources
  (`infra/bootstrap/github-oidc.yml`).
- **Data stays in its country.** India only in ap-south-1 Mumbai (DR copies ap-south-2 Hyderabad); US only in
  us-west-2 Oregon (DR copies us-east-2 Ohio). QA (us-west-2) holds test data only and serves both countries.
- **Domains:** `bhojango.com` (US), `bhojango.in` (India). **Reviewer:** GitHub account `deeptricsllc` on the
  `production-us` and `production-in` environments (main only); `qa` deploys from dev.

Srini's steps are in `docs/runbooks/aws-qa.md`. The two-country rules are in `docs/specs/03-two-country.md`.

## 1. What runs where

| | QA (one, us-west-2) | Production, per country |
|---|---|---|
| Servers | **One t4g.medium**: both country stacks (core-api, realtime, worker per country; one web and one admin that pick the country by host), Valkey, OSRM, Caddy (Let's Encrypt) for the 8 hosts | App group 2 x **t4g.medium** (core-api, realtime, web, admin; scales to 4) and 1 x **t4g.small** worker |
| Edge | Caddy routes by host | ALB with host rules, WAF (3 AWS managed rule groups), ACM certificate |
| Database | RDS PostgreSQL 16 **db.t4g.micro**, 20 GB, two databases (`bhojango_us`, `bhojango_in`), 7-day PITR | RDS PostgreSQL 16 + PostGIS **db.t4g.small** Single-AZ, 20 GB gp3, 7-day PITR, deletion protection, backups copied to the DR region |
| Cache, event bus | Valkey container | ElastiCache Valkey **cache.t4g.micro** |
| Uploads | one private bucket, a prefix per country | private bucket in the country's region |
| Email | none (`EMAIL_PROVIDER=log`) | SES in the country's own region (`bhojango.com` in us-west-2, `bhojango.in` in ap-south-1) |
| Images | `bhojango-qa/*` in us-west-2, built on every dev commit (amd64 + arm64) | `bhojango/*` in the country's region: backend digests copied from QA byte for byte; web and admin built for production |
| Alarms | server status, memory, disk 80%, database CPU and storage | ALB 5xx, unhealthy hosts, database CPU and storage, worker running, disk 80% per group, SES |
| Money brake | the budget's 100% action stops the QA server | never stopped by the budget |

**Release rules (as SaaradhiGo):** QA deploys from `dev` after the checks (`deploy-qa`). Production deploys from `main`
only (`main` takes merges from `dev` only), per country, after `deeptricsllc` approves the environment
(`deploy-production`): copy the digests that passed QA, Terraform apply, snapshot before migrating (last 7 kept),
migrate, roll the worker then the app group, smoke test `https://api.<domain>/health/ready`, and roll back to the
previous digests if the rollout or the smoke test fails. Until an environment has `DEPLOY_ENABLED=true` its jobs skip.

## 2. Taken from SaaradhiGo, and the deliberate differences

Reused (SaaradhiGo `origin/dev`, 8–16 Dec): the bootstrap template's shape (permissions boundaries, QA denied
production by tag and by name, no Secrets Manager for QA); **size caps** (t4g.micro/small/medium only, no spot, no
resizing to a larger type, small databases and caches, at most 8 servers per group, QA without load balancer, cache,
WAF or NAT); the **budget stop action** on QA; tag keys `project/environment/market/managed_by`; **state bucket per
environment with the S3 lock file** (`ensure-state.sh`, no DynamoDB); registries created by script
(`ensure-registry.sh`) with QA and production apart; QA applied by CI from dev; the production release job
(snapshot, migrate on the worker, `roll-group.sh`, smoke, rollback); disk alarms at 80%; per-country tfvars.

Deliberate differences:
- **SES per country region.** SaaradhiGo sends all mail through SES Mumbai; BhojanGo keeps US mail in us-west-2 and
  India mail in ap-south-1, so US addresses never pass through India (and the reverse).
- **No OIDC provider and no account-wide settings.** SaaradhiGo's stack created the provider; BhojanGo's takes its
  ARN as a parameter and its guard rails deny the provider, users and keys, registry replication, EBS/IMDS defaults,
  the S3 account block, SES account settings, CloudTrail and Organizations, and every resource tagged with another
  project.
- **QA keeps RDS (db.t4g.micro).** SaaradhiGo runs Postgres in a container; BhojanGo's two country stacks already use
  the QA server's 4 GiB, and a micro RDS ($13.98) costs less than the next server size.
- **One QA for two countries, production for both at once**, with one production role for both environments (IAM
  cannot tie a region to a GitHub environment inside one role, so both need the reviewer).
- **Lock files committed** (`.terraform.lock.hcl`); SaaradhiGo ignores them.

## 3. Plan summary (mocked `terraform plan`, 16 Dec)

`terraform validate` and `terraform test` (AWS mocked) pass for all three; CI runs them on every infra change.

| Environment | Resources | Main ones |
|---|---|---|
| QA us-west-2 | 118 | 1 EC2 t4g.medium (30 GB gp3) + Elastic IP; RDS db.t4g.micro; VPC, 4 subnets, 2 security groups; 1 S3 bucket; 5 alarms, 1 SNS topic, 1 log group; 2 IAM roles (server, budget stop); 1 budget action; 69 SSM parameters (both countries); random secrets and 2 JWT keys |
| production-us | 90 | 2 auto-scaling groups and launch templates (t4g.medium app, t4g.small worker); ALB, 4 target groups, 5 host rules, WAF; ACM certificate; RDS db.t4g.small + DR backup replication + KMS key (us-east-2); Valkey cache.t4g.micro; 1 S3 bucket; SES identity and configuration set; 10 alarms; 25 SSM parameters |
| production-in | 90 | the same in ap-south-1, DR in ap-south-2 |

## 4. Monthly price

Public AWS Price List (`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/<region>/index.csv`),
fetched 16 Dec 2026: on-demand, USD, 730 hours, no tax, no free tier.

| Environment | Month (USD) |
|---|---|
| QA (us-west-2) | **49.36** |
| production-us (us-west-2, DR us-east-2) | **168.20** |
| production-in (ap-south-1, DR ap-south-2) | **170.78** |
| **All three** | **388.34** |

**Budget `bhojango-monthly`** (filtered on `project=bhojango`; emails at 50/80/100% actual and 100% forecast; QA
stopped at 100% actual): **$60** while only QA runs (QA x1.2), **$470** from the month production is applied (all three
x1.2). If AWS India (AISPL) bills the account, 18% GST comes on top.

Assumptions: 1 ALB LCU; production 20 GB uploads, 5 GB logs, 30 GB internet egress, 2 million WAF requests,
10,000 emails, 150 GB a month of backup replication to the DR region and 20 GB of backup storage there; QA 3 GB S3,
3 GB logs, 6 GB egress. Free or near zero and left out: SSM standard parameters, SNS email, Budgets actions,
Performance Insights (7-day free tier), state buckets (a few KB), same-AZ traffic.

### QA, us-west-2

| Item | SKU | Usage type | Price | Quantity | Month |
|---|---|---|---|---|---|
| EC2 t4g.medium Linux on-demand x1 | 38UAGGZF2TPDQSYB | USW2-BoxUsage:t4g.medium | $0.0336/hr | 730 hr | $24.53 |
| EBS gp3 storage | BB8UJWJ4XPFJB95G | USW2-EBS:VolumeUsage.gp3 | $0.08/GB-mo | 30 GB-mo | $2.40 |
| Public IPv4 in use | NBHXEKTE88TJDDQF | USW2-PublicIPv4:InUseAddress | $0.005/addr-hr | 730 addr-hr | $3.65 |
| RDS PostgreSQL db.t4g.micro Single-AZ | CT79XNCJJGH56FA8 | USW2-InstanceUsage:db.t4g.micro | $0.016/hr | 730 hr | $11.68 |
| RDS gp3 storage (PostgreSQL) | W2B5U7TQ8BTUD7C8 | USW2-RDS:GP3-Storage | $0.115/GB-mo | 20 GB-mo | $2.30 |
| RDS backup storage above free | PAHDKG6EF4XSHYXC | USW2-RDS:ChargedBackupUsage | $0.095/GB-mo | 0 GB-mo | $0.00 |
| S3 Standard storage | Z3FQZG73HYSPVABR | USW2-TimedStorage-ByteHrs | $0.023/GB-mo | 3 GB-mo | $0.07 |
| S3 PUT/COPY/POST/LIST requests | D4PMUVH6F64HK2D6 | USW2-Requests-Tier1 | $0.000005/req | 100000 req | $0.50 |
| S3 GET and other requests | E77AQEM2DC4VV3FC | USW2-Requests-Tier2 | $0.0000004/req | 1e+06 req | $0.40 |
| CloudWatch standard alarms | SJTFAZNHSW2WVZB2 | USW2-CW:AlarmMonitorUsage | $0.1/alarm | 5 alarm | $0.50 |
| CloudWatch Logs ingestion | CWY7X4MZ4F3MP5SD | USW2-DataProcessing-Bytes | $0.5/GB | 3 GB | $1.50 |
| CloudWatch Logs storage | MN45SJANDTCPR9QA | USW2-TimedStorage-ByteHrs | $0.03/GB-mo | 3 GB-mo | $0.09 |
| CloudWatch custom metrics | CN6TP6ZEVS58RK7M | USW2-CW:MetricMonitorUsage | $0.3/metric | 2 metric | $0.60 |
| ECR storage | 2BSQ677HKG6WUUKA | USW2-TimedStorage-ByteHrs | $0.1/GB-mo | 6 GB-mo | $0.60 |
| Internet egress (first tier) | 5M4327XEUKBBTWAT | USW2-DataTransfer-Out-Bytes | $0.09/GB | 6 GB | $0.54 |
| **Month** | | | | | **$49.36** |

### production-us, us-west-2 (DR us-east-2)

| Item | SKU | Usage type | Price | Quantity | Month |
|---|---|---|---|---|---|
| EC2 t4g.medium Linux on-demand x2 | 38UAGGZF2TPDQSYB | USW2-BoxUsage:t4g.medium | $0.0336/hr | 1460 hr | $49.06 |
| EC2 t4g.small Linux on-demand x1 | NTSJZ6S2KD2YFRVB | USW2-BoxUsage:t4g.small | $0.0168/hr | 730 hr | $12.26 |
| EBS gp3 storage | BB8UJWJ4XPFJB95G | USW2-EBS:VolumeUsage.gp3 | $0.08/GB-mo | 60 GB-mo | $4.80 |
| Public IPv4 in use | NBHXEKTE88TJDDQF | USW2-PublicIPv4:InUseAddress | $0.005/addr-hr | 3650 addr-hr | $18.25 |
| ALB hours | 7AKU6NT3G9ZEJTB5 | USW2-LoadBalancerUsage | $0.0225/hr | 730 hr | $16.43 |
| ALB LCU (1 LCU) | 2ETY8Y426S4237JU | USW2-LCUUsage | $0.008/LCU-hr | 730 LCU-hr | $5.84 |
| RDS PostgreSQL db.t4g.small Single-AZ | VNDRBDV7GJ67Z9MK | USW2-InstanceUsage:db.t4g.small | $0.032/hr | 730 hr | $23.36 |
| RDS gp3 storage (PostgreSQL) | W2B5U7TQ8BTUD7C8 | USW2-RDS:GP3-Storage | $0.115/GB-mo | 20 GB-mo | $2.30 |
| ElastiCache Valkey cache.t4g.micro | X5WHBDYWUZSHWBHU | USW2-NodeUsage:cache.t4g.micro | $0.0128/hr | 730 hr | $9.34 |
| S3 Standard storage | Z3FQZG73HYSPVABR | USW2-TimedStorage-ByteHrs | $0.023/GB-mo | 20 GB-mo | $0.46 |
| S3 PUT/COPY/POST/LIST requests | D4PMUVH6F64HK2D6 | USW2-Requests-Tier1 | $0.000005/req | 200000 req | $1.00 |
| S3 GET and other requests | E77AQEM2DC4VV3FC | USW2-Requests-Tier2 | $0.0000004/req | 2e+06 req | $0.80 |
| WAF web ACL | P8U9MVA785NR2FUT | USW2-WebACLV2 | $5/ACL-mo | 1 ACL-mo | $5.00 |
| WAF rules | 73K9RZT9KZG9E9XH | USW2-RuleV2 | $1/rule-mo | 3 rule-mo | $3.00 |
| WAF requests (Tier1) | 93YRDG35W885ZZ7A | USW2-RequestV2-Tier1 | $0.0000006/req | 2e+06 req | $1.20 |
| CloudWatch standard alarms | SJTFAZNHSW2WVZB2 | USW2-CW:AlarmMonitorUsage | $0.1/alarm | 10 alarms | $1.00 |
| CloudWatch Logs ingestion | CWY7X4MZ4F3MP5SD | USW2-DataProcessing-Bytes | $0.5/GB | 5 GB | $2.50 |
| CloudWatch Logs storage | MN45SJANDTCPR9QA | USW2-TimedStorage-ByteHrs | $0.03/GB-mo | 5 GB-mo | $0.15 |
| CloudWatch custom metrics | CN6TP6ZEVS58RK7M | USW2-CW:MetricMonitorUsage | $0.3/metric | 2 metric | $0.60 |
| Secrets Manager secret | DWJP9S4V3HP98UNC | USW2-AWSSecretsManager-Secrets | $0.4/secret | 1 secret | $0.40 |
| Secrets Manager API calls | AEBQHWFEG8Q4Y7AT | USW2-AWSSecretsManagerAPIRequest | $0.000005/req | 10000 req | $0.05 |
| ECR storage | 2BSQ677HKG6WUUKA | USW2-TimedStorage-ByteHrs | $0.1/GB-mo | 8 GB-mo | $0.80 |
| Internet egress (first tier) | 5M4327XEUKBBTWAT | USW2-DataTransfer-Out-Bytes | $0.09/GB | 30 GB | $2.70 |
| SES outbound email | 77JYSDZS6S87V5VK | USW2-Recipients-EC2 | $0.0001/email | 10000 email | $1.00 |
| KMS CMK in DR region us-east-2 | FEMX7ZQ4DJ6QE2KP | us-east-2-KMS-Keys | $1/key | 1 key | $1.00 |
| Inter-region transfer us-west-2 to us-east-2 (RDS backup replication) | 6NWTCSQZSRK6ZHTN | USW2-USE2-AWS-Out-Bytes | $0.02/GB | 150 GB | $3.00 |
| RDS backup storage in DR us-east-2 (ChargedBackupUsage) | HQRQUXJ6DAN3XS6X | USE2-RDS:ChargedBackupUsage | $0.095/GB-mo | 20 GB-mo | $1.90 |
| **Month** | | | | | **$168.20** |

### production-in, ap-south-1 (DR ap-south-2)

| Item | SKU | Usage type | Price | Quantity | Month |
|---|---|---|---|---|---|
| EC2 t4g.medium Linux on-demand x2 | CZCTHCVW44E95CJ5 | APS3-BoxUsage:t4g.medium | $0.0224/hr | 1460 hr | $32.70 |
| EC2 t4g.small Linux on-demand x1 | QC5GYPK39D34P95P | APS3-BoxUsage:t4g.small | $0.0112/hr | 730 hr | $8.18 |
| EBS gp3 storage | D7RMW443YWTMZ4V5 | APS3-EBS:VolumeUsage.gp3 | $0.0912/GB-mo | 60 GB-mo | $5.47 |
| Public IPv4 in use | H6SHSM3KDNNZRM9E | APS3-PublicIPv4:InUseAddress | $0.005/addr-hr | 3650 addr-hr | $18.25 |
| ALB hours | WJ2MHASNP2ZNKFXX | APS3-LoadBalancerUsage | $0.0239/hr | 730 hr | $17.45 |
| ALB LCU (1 LCU) | HFFD75W4GFXQPHZR | APS3-LCUUsage | $0.008/LCU-hr | 730 LCU-hr | $5.84 |
| RDS PostgreSQL db.t4g.small Single-AZ | YA9RJG9UAYJKR7G8 | APS3-InstanceUsage:db.t4g.small | $0.042/hr | 730 hr | $30.66 |
| RDS gp3 storage (PostgreSQL) | 7Z4F2SQPHDHNHDBP | APS3-RDS:GP3-Storage | $0.131/GB-mo | 20 GB-mo | $2.62 |
| ElastiCache Valkey cache.t4g.micro | E68VEE3CY86GR977 | APS3-NodeUsage:cache.t4g.micro | $0.016/hr | 730 hr | $11.68 |
| S3 Standard storage | USGUTP2JY23N9GH2 | APS3-TimedStorage-ByteHrs | $0.025/GB-mo | 20 GB-mo | $0.50 |
| S3 PUT/COPY/POST/LIST requests | UJ844B8DVMQUFJQP | APS3-Requests-Tier1 | $0.000005/req | 200000 req | $1.00 |
| S3 GET and other requests | SF3QQQMZGA3PPF33 | APS3-Requests-Tier2 | $0.0000004/req | 2e+06 req | $0.80 |
| WAF web ACL | TRJYTKTETA9WUKK7 | APS3-WebACLV2 | $5/ACL-mo | 1 ACL-mo | $5.00 |
| WAF rules | 48J4NPVJFBA6562W | APS3-RuleV2 | $1/rule-mo | 3 rule-mo | $3.00 |
| WAF requests (Tier1) | GN9XURKGE95YGPNF | APS3-RequestV2-Tier1 | $0.0000006/req | 2e+06 req | $1.20 |
| CloudWatch standard alarms | MBFPHE42AKJWSCZH | APS3-CW:AlarmMonitorUsage | $0.1/alarm | 10 alarms | $1.00 |
| CloudWatch Logs ingestion | JBQP6QEETS2BK5DQ | APS3-DataProcessing-Bytes | $0.67/GB | 5 GB | $3.35 |
| CloudWatch Logs storage | M9PG5USRE2QBB6FU | APS3-TimedStorage-ByteHrs | $0.03/GB-mo | 5 GB-mo | $0.15 |
| CloudWatch custom metrics | WJAN9NR7AQ8KWB2U | APS3-CW:MetricMonitorUsage | $0.3/metric | 2 metric | $0.60 |
| Secrets Manager secret | AET58EC77HZBS8AB | APS3-AWSSecretsManager-Secrets | $0.4/secret | 1 secret | $0.40 |
| Secrets Manager API calls | MU5JA4VMFRFD3S2W | APS3-AWSSecretsManagerAPIRequest | $0.000005/req | 10000 req | $0.05 |
| ECR storage | WRGBK4S2T45GRPMB | APS3-TimedStorage-ByteHrs | $0.1/GB-mo | 8 GB-mo | $0.80 |
| Internet egress (first tier) | UKQ34C8EAAJUUK8Q | APS3-DataTransfer-Out-Bytes | $0.1093/GB | 30 GB | $3.28 |
| SES outbound email | UZ7FV2X9TEDY6Z82 | APS3-Recipients-EC2 | $0.0001/email | 10000 email | $1.00 |
| KMS CMK in DR region ap-south-2 | S5B9SZ8YXV74GJYV | ap-south-2-KMS-Keys | $1/key | 1 key | $1.00 |
| Inter-region transfer ap-south-1 to ap-south-2 (RDS backup replication) | ND48V2C39XARMPZH | APS3-APS5-AWS-Out-Bytes | $0.086/GB | 150 GB | $12.90 |
| RDS backup storage in DR ap-south-2 (ChargedBackupUsage) | 66GRV2WD2KWDYEYN | APS5-RDS:ChargedBackupUsage | $0.095/GB-mo | 20 GB-mo | $1.90 |
| **Month** | | | | | **$170.78** |

India's replication transfer ($0.086/GB to Hyderabad) is the main reason India costs more than the US despite cheaper
servers. Cheapest later upgrades: Multi-AZ database, a third app server.

## 5. Before production goes live (open items)

- **SES without keys:** the worker still requires `SES_ACCESS_KEY_ID`/`SES_SECRET_ACCESS_KEY` for `EMAIL_PROVIDER=ses`
  (`backend/worker/app/main.py`, `shared/providers/email.py`). On AWS it should send with the instance role (the guard
  rails forbid IAM users and keys): a small backend change before the first production release.
- **Database password rotation:** RDS rotates its managed master password (7 days by default); the instances read it
  at boot. Either refresh it on rotation or set a long rotation schedule before go-live.
- **Web images:** QA's web and admin bundles are still built with the US QA addresses (`images` job); production builds
  its own with the country's addresses.
