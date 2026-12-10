# AWS QA: Srini's steps (Phase 1 → Phase 2)

What exists after the Phase 1 PR: code only. `infra/bootstrap/github-oidc.yml` (deploy roles and the budget),
`infra/qa` (QA in us-west-2), `infra/production` (per country, never applied in this phase) and the `AWS`
workflow (`.github/workflows/deploy.yml`). Nothing in AWS changes until the steps below. The plan and prices:
`docs/launch/aws-plan.md`; the two-country rules: `docs/specs/03-two-country.md`.

The account is SaaradhiGo's. Every BhojanGo resource is named `bhojango-*` and tagged `project=bhojango`; the
BhojanGo roles cannot touch anything else (see "What the roles can do" below). No AWS access keys are created at
any point: GitHub signs in through the account's existing GitHub OIDC provider.

## 1. Cost allocation tag `project` (Billing console, once)

1. Billing and Cost Management > **Cost allocation tags** > User-defined.
2. Find the key **`project`**. SaaradhiGo uses the same key, so it may already be **Active**: then there is
   nothing to do. If it is Inactive, select it and **Activate**. If it is not listed yet, do step 2 first (the stack
   creates tagged roles) and come back the next day; AWS lists a key up to 24 hours after it first appears.
3. Activation takes up to 24 hours to apply. Until then the budget below shows $0.

## 2. The bootstrap stack (CloudFormation, once)

1. IAM > **Identity providers** > `token.actions.githubusercontent.com` (SaaradhiGo created it). Copy its **ARN**:
   `arn:aws:iam::<account>:oidc-provider/token.actions.githubusercontent.com`. Check that its audience list
   includes `sts.amazonaws.com`. Do not create a second provider: the stack refuses to and takes this ARN instead.
2. Switch the console to **US West (Oregon) us-west-2**.
3. CloudFormation > **Create stack** > With new resources > **Upload a template file** >
   `infra/bootstrap/github-oidc.yml` (from `dev` after the PR merges).
4. Stack name: **`bhojango-github-deploy`**. Parameters:

   | Parameter | Value |
   |---|---|
   | `GitHubOidcProviderArn` | the ARN from 2.1 |
   | `GitHubRepo` | `BhojanGo/BhojanGo` (default) |
   | `BudgetAmountUsd` | `50` (default: the us-west-2 QA estimate, aws-plan.md §3) |
   | `BudgetEmail` | where the budget emails go |

5. Next, Next; tick **"I acknowledge that AWS CloudFormation might create IAM resources with custom names"**;
   Submit. It creates two roles, two permissions boundaries, one guard-rail policy and the budget
   `bhojango-monthly` (emails at 50%, 80% and 100% of actual spend on `project=bhojango`).
6. **Outputs** tab: send Claude `QaRoleArn` and `ProdRoleArn`. They are not secrets.

## 3. GitHub environments and variables (repository Settings > Environments)

| Environment | Deployment branches | Reviewers | Variables |
|---|---|---|---|
| `qa` | `dev` | none | `AWS_DEPLOY_ROLE_ARN` = `QaRoleArn`; `DEPLOY_ENABLED` = `false` (Phase 2 sets `true`); `ALERT_EMAIL` (optional, for the 5 QA alarms) |
| `production-us` | `dev` and `main` until Phase 4, then `main` only | **Srini (required)** | `AWS_DEPLOY_ROLE_ARN` = `ProdRoleArn`; `ALERT_EMAIL` (optional) |
| `production-in` | the same | **Srini (required)** | `AWS_DEPLOY_ROLE_ARN` = `ProdRoleArn`; `ALERT_EMAIL` (optional) |

- The repository already has an environment called **`QA`** (Railway's deployments). GitHub environment names
  ignore case, so `qa` **is** that environment: add the variables there. The QA role accepts both spellings.
- Branch protection on `main`: require the check **`source branch`** (`.github/workflows/main-source.yml`), so
  `main` takes pull requests from `dev` only.

As soon as `AWS_DEPLOY_ROLE_ARN` is set on `qa`, every push to `dev` builds the five images (and QA's road map,
OSRM) for amd64 and arm64 and pushes them to ECR us-west-2 by digest. Until the QA apply (step 5) creates the
repositories, those jobs skip with a notice.

## 4. The first plan (no changes to resources)

Actions > **AWS** > Run workflow > branch `dev` > target `qa`. The job creates the state bucket
`bhojango-tfstate-us-west-2-<account>` and the lock table `bhojango-tflock-qa` if they don't exist (fractions of a
cent a month), then runs `terraform plan` only. Its summary lists every resource it would create; Claude sends it
to Srini with the monthly cost before the first apply (aws-plan.md, Order). `production-us` and `production-in`
plan the same way (each waits for Srini's approval); there is no apply for production.

## 5. Phase 2: apply QA, then DNS

The apply itself is Phase 2's PR, after Srini has seen the plan. After it, the plan's output `dns_records` lists the
Elastic IP. Add **A records, TTL 600**, all to that one address:

| Registrar | Domain | Names |
|---|---|---|
| GoDaddy | `bhojango.com` | `qa`, `admin.qa`, `api.qa`, `rt.qa` |
| bhojango.in's registrar | `bhojango.in` | `qa`, `admin.qa`, `api.qa`, `rt.qa` |

- `bhojango.in` needs **no nameserver change**: the records go into the DNS it already uses at its registrar.
- `bhojango.com`'s four QA names point at Railway today (CNAMEs). Replacing them **is** the switch to AWS QA
  (Phase 2's last step); Railway QA stays 7 days as the fallback. Remove each old CNAME when adding its A record (a
  name cannot have both).
- If either domain has CAA records, they must allow `letsencrypt.org`.
- Caddy on the server gets a Let's Encrypt certificate for each name a few minutes after it resolves; nothing else
  to do. Check: `https://api.qa.bhojango.in/health/ready` and `https://api.qa.bhojango.com/health/ready`.

Then set `DEPLOY_ENABLED` = `true` on `qa`: every push to `dev` records the new digests and runs the server's
deploy (both databases migrated first, then the containers swapped).

## What the roles can do

- **`bhojango-github-deploy-qa`** (environment `qa` only, us-west-2 only): create and change EC2 resources only when
  tagged `project=bhojango` and `env=qa`; RDS, S3, SSM, alarms and topics only by the names `bhojango-qa-*` and
  `/bhojango/qa/*`; images `bhojango/*`; its own state key and lock table; server roles `bhojango-qa-*` only, and
  only with the `bhojango-qa-boundary`. Denied: anything tagged `env=production-*`, any production name, Secrets
  Manager.
- **`bhojango-github-deploy-prod`** (environments `production-us` and `production-in`): the same pattern with
  `bhojango-prod-*`, in us-west-2 and ap-south-1, plus the database backup copies (and their KMS key) in us-east-2
  and ap-south-2. One role for both countries: IAM cannot tie a region to a GitHub environment inside one role, so
  both environments need Srini's approval.
- **Both** (policy `bhojango-deploy-guardrails`): denied anything tagged with another project (SaaradhiGo's
  `project=saaradhigo`), tagging anything for another project, removing the `project` tag, every account-wide
  setting (ECR registry replication and policies, EBS and instance-metadata defaults, the S3 account block, SES
  account settings, the OIDC provider, users and access keys, budgets, CloudTrail, Organizations), loosening a
  permissions boundary, creating managed policies, and changing either deploy role.
