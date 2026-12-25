# Reviewer demo accounts

**A mechanism exists; production setup is still a to-do (not run yet).**

Sign-in is phone + SMS code, or email (password / email code)
(`apps/*/app/sign-in.tsx`). The fixed test code is disabled in production on purpose
(phone: `identity/service/otp.py:69`, `settings.is_production`; email: `email_codes.py:31`),
so a reviewer cannot use a phone number there. Instead, reviewers sign in with
**email and password**.

## How it works (built in R19/R20)

- `backend/tools/review_accounts.py` creates, once, in production: a hidden "App Review"
  city (open-sea zone, nobody real is inside), `review.customer@<domain>`,
  `review.kitchen@<domain>` (owner of "BhojanGo Review Restaurant", with a menu) and
  `review.delivery@<domain>` (approved rider). Run: `python tools/review_accounts.py --email-domain <domain>`
  inside the production core-api container. It refuses on QA and if run twice.
- Passwords are random and printed once; put them straight into App Store Connect and the
  password manager. Never commit them. (Secret holder: Srini's password manager.)
- The review customer's orders cost $0.00 and call no payment provider (`pricing/service/engine.py`
  review engine). With `REVIEW_SIM=1` on the production worker
  (`backend/worker/app/demo_sim/review.py`) the kitchen and rider are simulated, and the
  order reaches delivered in about 6 minutes. `REVIEW_SIM` is `"0"` by default: turn on
  while a build is in review, off after approval.
- Other environments: dev and QA seed phones use `OTP_FIXED_CODE` and
  `OTP_FIXED_CODE_PHONE_PREFIXES` (`backend/shared/config.py`); never production.
- The rider's real offers need real orders nearby, so the rider app notes should link a
  screen recording (see "App Review notes" in [../store/README.md](../store/README.md)).

## App Store Connect

For each app: App Review Information > Sign-in required, enter that app's email and
password, and paste the notes from [../store/README.md](../store/README.md) ("App Store
Connect App Review Information"). Not yet verified: that the accounts exist in
production (status unknown; the checklist item is still open).

## Not built

A phone-number + fixed-code reviewer login for production does not exist and is not
needed while email accounts are accepted. If Apple insists on phone sign-in, the design
would be: one allow-listed reviewer phone per app, set by config (secret name, e.g.
`REVIEW_PHONE_ALLOWLIST`), fixed code from a secret, bound to the review accounts above
only (no real money, no real kitchen), off by default. Follow-up; no code written.
