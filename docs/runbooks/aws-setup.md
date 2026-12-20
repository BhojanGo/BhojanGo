# AWS setup and day to day (BhojanGo's own account, NivasGo's method)

The plan and the prices: [docs/launch/aws-plan.md](../launch/aws-plan.md). Terraform: `infra/` (`bootstrap`,
`shared`, `qa`, `production`, `modules/server`, `modules/deploy-role`). Nothing has been applied yet; Claude never
runs `terraform apply` by hand: every change runs in GitHub Actions.

**How it works.** No AWS key lives on any PC, server or in GitHub. Srini deploys one CloudFormation template once,
as a StackSet from the management account. It makes the GitHub OIDC provider, the Terraform state bucket and the
role `bhojango-github-infra`. After that, `.github/workflows/infra.yml` (main only, GitHub environment `infra`) applies
`infra/shared` (images, deploy roles, budget), `infra/qa` and `infra/production`, and `deploy.yml` deploys code with
each environment's own deploy role. Srini signs in to the management account as root; root cannot "Switch role", so
no step needs a role switch or an IAM user.

## 1. Srini, in the AWS console (once)

1. **Create the account** (management account, AWS Organizations > AWS accounts > **Add an AWS account** > Create an
   AWS account): account name `BhojanGo`, e-mail `bhojango.in@gmail.com`, IAM role name
   `OrganizationAccountAccessRole` (the default) > Create. When it shows as Active, send Claude the 12-digit account
   id and the OU it sits in (the Root `r-xxxx` unless you move it next to NivasGo's).
2. **Trusted access** (already on for NivasGo; check): Organizations > Services: **CloudFormation StackSets** and
   **AWS Account Management** both say *Access enabled*. If not: Enable trusted access on each.
3. **Deploy the bootstrap as a StackSet.** Region selector > **US West (Oregon)** > CloudFormation > StackSets >
   **Create StackSet**:
   - Permissions: **Service-managed permissions**. Template is ready > Upload a template file >
     `infra/bootstrap/github-infra.yml` > Next.
   - StackSet name `bhojango-github-infra`; leave both parameters at their defaults > Next.
   - Options: leave as is; Execution configuration **Inactive** > Next.
   - Deployment targets: **Deploy to organizational units** > the OU id from step 1 > Account filter type
     **Intersection** > the BhojanGo account id. **Automatic deployment: Deactivated.**
   - Regions: **US West (Oregon)** only. Deployment options: defaults > Next.
   - Tick "I acknowledge that AWS CloudFormation might create IAM resources with custom names" > Submit.
   - Tab **Stack instances**: wait for `<account> / us-west-2` = **CURRENT** (if OUTDATED, send Claude the Status
     reason). It makes the OIDC provider, the bucket `bhojango-tfstate-<account>` and the role
     `bhojango-github-infra`.
4. **Cost allocation tags** (management account, a day after the first apply, when the keys appear): Billing and Cost
   Management > Cost allocation tags > User-defined > tick `project`, `environment`, `market` > **Activate**. The budget
   covers the whole BhojanGo account without them; the tags split the bill by environment and country.
5. **E-mail confirmations:** after Claude's apply-qa (and each production apply), click "Confirm subscription" in the
   AWS Notifications e-mail at the alert address. Budget e-mails need no confirmation.
6. **DNS at the registrars:** the A records the apply prints (8 for QA: `qa`, `admin.qa`, `api.qa`, `rt.qa` on
   bhojango.com, including the `in.` names, TTL 600). For production also the SES DKIM CNAMEs and the `mail` MX/TXT records.

## 2. Claude, after step 3 (in this order)

1. GitHub OIDC subject with the workflow (the trust policies expect it; without it every assume fails with "Not
   authorized to perform sts:AssumeRoleWithWebIdentity"):
   `gh api -X PUT repos/BhojanGo/BhojanGo/actions/oidc/customization/sub --input - <<< '{"use_default":false,"include_claim_keys":["repo","context","job_workflow_ref"]}'`,
   then check `gh api repos/BhojanGo/BhojanGo/actions/oidc/customization/sub`.
2. GitHub environment `infra`: deployment branches **main only**; variable `AWS_INFRA_ROLE_ARN` =
   `arn:aws:iam::<account>:role/bhojango-github-infra`, `BUDGET_USD` = `20`; secret `ALERT_EMAIL`. `DEPLOY_ENABLED=true`
   when Srini says apply.
3. `infra.yml` must be on main: it arrives with the next dev -> main release PR.
4. `gh workflow run infra.yml --ref main -f task=<task>` in this order: `check`, `plan-shared`, `apply-shared`; set
   `AWS_DEPLOY_ROLE_ARN` on the environments `qa`, `production-us`, `production-in` from the `deploy_role_arns` output
   (`status` task); `plan-qa`, `apply-qa` (prints the 8 A records for Srini's step 6).
5. Environment `qa`: `DEPLOY_ENABLED=true`. The next dev push builds the images and deploys; once DNS resolves set
   `DNS_READY=true` (public smoke test) and the repository variable `UPTIME_QA=true` (hourly ping).
6. Production, when Srini says go: `plan-production-us` / `-in`, `apply-production-us` / `-in` (deeptricsllc approves
   each in the run; the environment needs `DEPLOY_ENABLED=true`), `BUDGET_USD=80` and `apply-shared`, ask SES for
   production access, and the provider secrets below. Then a dev -> main merge deploys both countries.

## 3. Secrets

`/bhojango/<env>/secret/<part>/<NAME>` (SecureString). Never in Terraform, its state, GitHub or a log.

- **Made by the server** on its first deploy (`infra/modules/server/files/deploy.sh`, `secrets.list`): the Postgres
  password, `INTERNAL_SERVICE_SECRET`, `ALERT_WEBHOOK_TOKEN`, `JWT_PRIVATE_KEY` per country; on QA also
  `FAKE_PAYMENT_WEBHOOK_SECRET` and the shared `PEER_TOTALS_SECRET`. The server may create a missing one, never
  overwrite one.
- **Set by a person (production):** provider keys (payments, OTP, SMS, push, Sentry) and `PEER_TOTALS_SECRET`, the same
  value in both countries (`docs/launch/production-config.md`), at
  `/bhojango/production-<c>/secret/<c>/<NAME>` (web ones under `secret/web/`), in the country's region. Sign in to the
  BhojanGo account as its root user (bhojango.in@gmail.com; "Forgot password" the first time) > Systems Manager >
  Parameter Store > Create parameter > SecureString. The infra role cannot read or write them.

## 4. Day to day

- **QA:** merge into dev. **Production:** merge dev into main, approve `production-us` and `production-in`.
- **A release** (`infra/scripts/release.sh`): dump, migrate, swap, smoke; on failure it swaps back to the previous
  digests by itself (aws-plan.md section 2). A failed migration never swaps.
- **Shell on a server:** EC2 console > the instance > Connect > Session Manager (no SSH). Files in `/opt/bhojango`;
  `docker compose ps` there. Logs: CloudWatch > Log groups > `/bhojango/<env>`, one stream per container.
- **Backups:** `s3://bhojango-<env>-backups/daily/<db>/` (30 days), `pre-migrate/<db>/` before each migration.
  Weekly restore test report in `restore-test/`; a failure e-mails the alert address.
- **Restore** (on the server, as root, into a new database first; never the live one unless you mean it):
  `aws s3 cp s3://bhojango-<env>-backups/daily/<db>/<file>.dump - | docker exec -i bhojango-postgres-1 pg_restore -U bhojango -d <new db> --no-owner`
  after `docker exec bhojango-postgres-1 createdb -U bhojango <new db>`.
- **QA Spot interruption:** the server stops and AWS starts it again when capacity returns (the status alarm
  e-mails meanwhile). For an always-on QA set `spot = false` in `infra/qa` (about 15 more a month).
- **Server changes** (compose, Caddyfile, scripts) are Terraform objects in S3: `apply-qa` / `apply-production-*`
  writes them, the next deploy syncs them. The server itself is never replaced by such a change.
