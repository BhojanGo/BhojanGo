# AWS: Srini's steps (QA now, production when you say go)

Plan, prices and what runs where: `docs/launch/aws-plan.md`. Account **668506406280** (shared with SaaradhiGo).
No AWS access keys are created at any point: GitHub signs in through the account's existing GitHub OIDC provider.
Nothing in AWS changes until step 1; nothing is applied until you set `DEPLOY_ENABLED=true` (steps 4 and 6).

## 0. One-click checks (no change)

- **Cost allocation tag `project`:** Billing and Cost Management > **Cost allocation tags** > search `project`.
  If its status is **Active**, nothing to do. SaaradhiGo's resources carry `project`, but its docs never activated
  the tag (its budget is not tag-filtered), so it is likely **Inactive**: select it > **Activate**. AWS applies it
  within 24 hours; until then `bhojango-monthly` shows $0.
- **SaaradhiGo's budget:** Budgets > `saaradhigo-monthly` > Edit > Budget scope. If it covers **all services, no
  filter**, BhojanGo's spend counts toward it and its 100% action will stop SaaradhiGo's QA server. Add the filter
  Tag `project` = `saaradhigo` there (one change, SaaradhiGo's side).
- **Hyderabad (ap-south-2)** is already enabled for SaaradhiGo; nothing to do.

## 1. The bootstrap stack: the only console step

1. Console region **US West (Oregon) us-west-2** (IAM is global; the region only holds the stack).
2. CloudFormation > **Create stack** > With new resources > **Upload a template file** >
   `infra/bootstrap/github-oidc.yml` (from `dev` after this PR merges).
3. Stack name **`bhojango-github-deploy`**. Parameters, exactly:

   | Parameter | Value |
   |---|---|
   | `GitHubOidcProviderArn` | `arn:aws:iam::668506406280:oidc-provider/token.actions.githubusercontent.com` |
   | `GitHubRepo` | `BhojanGo/BhojanGo` |
   | `BudgetAmountUsd` | `60` (QA only; `470` when production is applied, step 6) |
   | `BudgetEmail` | `<Srini's email>` |

4. Next, Next; tick **"I acknowledge that AWS CloudFormation might create IAM resources with custom names"**; Submit.
   It creates two roles, two permissions boundaries, the guard-rail policy and the budget `bhojango-monthly`.
   It never creates an OIDC provider and changes no account-wide setting.

The role ARNs are fixed by their names (no need to copy them from Outputs):

| GitHub environment | `AWS_DEPLOY_ROLE_ARN` |
|---|---|
| `qa` | `arn:aws:iam::668506406280:role/bhojango-github-deploy-qa` |
| `production-us`, `production-in` | `arn:aws:iam::668506406280:role/bhojango-github-deploy-prod` |

To change the budget later: CloudFormation > `bhojango-github-deploy` > Update > Use existing template > change
`BudgetAmountUsd` > Next to the end > tick the IAM box > Submit.

## 2. GitHub environment variables (Settings > Environments)

| Environment | Branches / reviewer | Variables |
|---|---|---|
| `qa` (spelled `QA` in the repo; the same environment) | `dev` | `AWS_DEPLOY_ROLE_ARN` (above), `AWS_REGION=us-west-2`, `DEPLOY_ENABLED=false`, `ALERT_EMAIL` (optional) |
| `production-us` | `main`, `deeptricsllc` | `AWS_DEPLOY_ROLE_ARN` (prod), `AWS_REGION=us-west-2`, `DEPLOY_ENABLED=false`, `CERT_VALIDATED=false`, `ALERT_EMAIL`, `NEXT_PUBLIC_SENTRY_DSN` |
| `production-in` | `main`, `deeptricsllc` | the same with `AWS_REGION=ap-south-1` |

## 3. Plans (no change to resources)

Actions > **AWS** > Run workflow > branch `dev` > target `qa`, then `production-us`, then `production-in`. Each run
creates that environment's state bucket (`bhojango-tfstate-<environment>-668506406280`, a few KB) and runs
`terraform plan` only; the summary lists what would be created. Production runs wait for `deeptricsllc`.

## 4. QA go

Set `DEPLOY_ENABLED=true` on `qa`. The next push to `dev` builds the images into `bhojango-qa/*`, applies `infra/qa`
(server, database, alarms, the budget's stop action), and deploys both countries. QA needs no secrets from you:
Terraform generates QA's keys and every provider is a fake or a log.

## 5. QA DNS (after the first QA apply)

The run summary lists the Elastic IP. Add **A records, TTL 600**, all to that one address:

| Domain | Names |
|---|---|
| `bhojango.com` (GoDaddy) | `qa`, `admin.qa`, `api.qa`, `rt.qa` |
| `bhojango.in` | `qa`, `admin.qa`, `api.qa`, `rt.qa` |

Remove any old record with the same name first (a name cannot be both CNAME and A). CAA records, if any, must allow
`letsencrypt.org`. Caddy gets the certificates by itself within minutes. Check
`https://api.qa.bhojango.com/health/ready` and `https://api.qa.bhojango.in/health/ready`.

## 6. Production go (both countries together, when you say so)

**a. Secrets** (SSM SecureString, before the first production deploy). AWS CloudShell in the country's region:

```
aws ssm put-parameter --region <us-west-2|ap-south-1> --type SecureString \
  --name /bhojango/production-<us|in>/backend/<NAME> --value '<value>'
```

| Name (`/bhojango/production-<us|in>/backend/...`) | US | India | Who |
|---|---|---|---|
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_CONNECT_WEBHOOK_SECRET`, `STRIPE_PAYOUTS_WEBHOOK_SECRET` | yes | — | **Srini** (Stripe live, DeepTrics LLC) |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | — | yes | **Srini** (Razorpay live) |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_VERIFY_SERVICE_SID` | yes | — | **Srini** (Twilio Verify) |
| `MSG91_AUTH_KEY`, `MSG91_TEMPLATE_IDS` | — | yes | **Srini** (MSG91, DLT templates) |
| `SENTRY_DSN` (and the variable `NEXT_PUBLIC_SENTRY_DSN`, step 2) | yes | yes | **Srini** (Sentry) |
| `EMAIL_FROM` (e.g. `orders@bhojango.com` / `orders@bhojango.in`) | yes | yes | **Srini** (choice) |
| `EXPO_ACCESS_TOKEN` (only if Expo enhanced push security is on) | opt | opt | **Srini** (Expo) |
| `JWT_PRIVATE_KEY` (`openssl genrsa 2048`, newlines as `\n`) | yes | yes | generated, each country its own |
| `INTERNAL_SERVICE_SECRET`, `ALERT_WEBHOOK_TOKEN` (`openssl rand -hex 32`) | yes | yes | generated, each country its own |
| `IDENTITY_DATA_KEYS` (`python tools/secrets/identity_data_keys.py`) | yes | yes | generated, each country its own |
| `PEER_TOTALS_SECRET` (`openssl rand -hex 32`) | yes | yes | generated, **the same value** in both |

SES needs no key: the instances send with their role (see aws-plan.md §5 for the backend change this needs).
Terraform writes every non-secret setting; the database password is RDS-managed.

**b. Switch on:** budget to `470` (step 1); `DEPLOY_ENABLED=true` on `production-us` and `production-in`; merge the
`dev` → `main` PR; approve both environments as `deeptricsllc`. Each country: promote images, apply, snapshot,
migrate, roll out.

**c. DNS** from each run summary (`bhojango.com` from production-us, `bhojango.in` from production-in):
CNAME `www`, `admin`, `api`, `rt` to the ALB; the ACM validation CNAMEs; three SES DKIM CNAMEs; MAIL FROM `mail`
MX and TXT; the apex as ALIAS/ANAME or forwarding to `https://www.<domain>`. Once ACM shows the certificate
**Issued**, set `CERT_VALIDATED=true` on that environment and re-run the job: HTTPS, host rules and the smoke test
come on.

**d. SES:** request SES production access in us-west-2 and in ap-south-1 (each region has its own sandbox).

## What the roles can do (and cannot)

- **`bhojango-github-deploy-qa`** (environment `qa`, us-west-2 only): EC2 only tagged `project=bhojango`,
  `environment=qa`; RDS (db.t4g.micro only), S3, SSM, alarms by `bhojango-qa-*` and `/bhojango/qa/*`; images
  `bhojango-qa/*`; its state bucket; server roles `bhojango-qa-*` with the QA boundary; the stop action on
  `bhojango-monthly`. Denied: anything production (by tag and by name), Secrets Manager, load balancers, caches,
  WAF, NAT.
- **`bhojango-github-deploy-prod`** (environments `production-us`, `production-in`): the same pattern with
  `bhojango-prod-*` in us-west-2 and ap-south-1, DR copies in us-east-2 and ap-south-2; reads `bhojango-qa/*` to copy
  digests. Denied: anything tagged `environment=qa`.
- **Both** (`bhojango-deploy-guardrails`): denied every resource tagged with another project, tagging for another
  project, removing the `project` tag, account-wide settings (OIDC provider, users and keys, registry replication,
  EBS/IMDS defaults, S3 account block, SES account settings, CloudTrail, Organizations), any budget but
  `bhojango-monthly` and changing its amount, servers larger than t4g.medium or spot, loosening a boundary, and
  changing either deploy role.
