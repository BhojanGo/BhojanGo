# Boise launch readiness

Where BhojanGo stands before the first real order in Boise, Idaho (round 38, 2026-11-24; updated in round 39; **re-marked in round 48,
2026-11-30, after a launch rehearsal on QA** ([rehearsal-r48.md](rehearsal-r48.md)): every role played through the real screens,
from a restaurant's sign-up to a delivered order, a pickup and a refund). The US business is
DeepTrics LLC. **Money model (fee model v2, rounds 29–32):** restaurant commission 0%; the customer pays a platform fee of 10% of the food (delivery) or 5% (pickup), at
least $0.99; the restaurant pays the card processing fee; the delivery fee is set by distance band and 100% of it
goes to the delivery partner.
Production does not exist yet: everything marked READY is built and tested in CI and on QA (Railway), and waits only for an account, a decision or a payment. (This replaces the round 23 checklist;
its costs are carried into "What must be paid for at launch".)

**Marks:** **READY**: built and tested; nothing left but switching it on. **GAP**: missing or partial, but it doesn't
stop the first order (or has a workaround). **BLOCKER**: no real Boise order can go through until it's done.

## Payments

| Item | Mark | Evidence |
|---|---|---|
| Stripe live mode | BLOCKER | Test mode passes 13/13 (`tools/stripe_e2e`, CI job "Payments e2e (Stripe test mode)"); DeepTrics LLC's live account isn't activated, so there are no live keys (`STRIPE_SECRET_KEY` "not set" in [production-config.md](production-config.md)). |
| Stripe Connect payouts to restaurants and delivery partners | READY | Express onboarding and payout runs through Connect (`backend/core_api/integration/test_connect_payouts.py`, `test_payout_providers.py`); needs live mode above. R48: a delivery partner who signed up by phone (no email) couldn't open a Stripe account (Stripe needs a contact email): fixed, the app asks for one (`test_a_delivery_partner_without_an_email_gives_one_for_stripe`). |
| Payout schedule | READY | Weekly, Monday to Sunday in the payout time zone (admin Markets ▸ Payout provider; `finance/service/payouts.py`; `test_payouts.py::test_payout_run_end_to_end`). R48 rehearsal: the restaurant's week previews to the cent (34.24); the run waits for the week's end. |
| Week-so-far preview for finance | READY | R48: the API has it (`GET /finance/payout-preview/restaurants/{id}`), admin Finance has no screen; finance sees a week only once it has ended. R49: "Week so far · Not final" in admin Finance and on the restaurant's tablet, from the payout run's own code. |
| Refunds | READY | R48 rehearsal: an item reported missing, refunded by item from the support ticket, charged to the restaurant's week. Full, per item and per amount, with limits per role (`payments/service/refunds.py`, `test_payments_refunds.py`); a BhojanGo-funded offer's cost goes back to its budget (R38, `test_r38_offer_returns.py`). |
| Disputes (chargebacks) | READY | R39: `charge.dispute.created/updated/closed` (`payments/service/disputes.py`): the order's dispute is recorded, ops are alerted (Operations page + paging), the restaurant's share is held from its next payout; admin Finance > Chargebacks takes evidence and sends it to Stripe; won releases the hold, lost is borne per the agreement (food quality: the restaurant bears the food; fraud and the rest: BhojanGo). `test_r39_disputes.py`; Stripe test cards in `tools/stripe_e2e`. The live webhook must subscribe to the three dispute events (go-live). |

## Tax

| Item | Mark | Evidence |
|---|---|---|
| Idaho seller's permit / marketplace facilitator registration | BLOCKER | Not registered; BhojanGo collects and remits Idaho sales tax as the marketplace facilitator. The permit is free. |
| US checkout without a saved address | READY | R48 (rehearsal blocker): an area address had no ZIP, so Stripe Tax couldn't price the bill and Pay never enabled for a new customer. Fixed: the website's checkout asks for the ZIP, the app's cart for street and ZIP (`new-customer-zip`, `r48-bag-address-us`). |
| Stripe Tax live configuration | BLOCKER | The engine asks Stripe Tax for every US bill (`tax:external` rule, `pricing/service/quotes.py` `_with_tax`) with Idaho's taxable lines (R33, `test_tax.py`); the Idaho registration in Stripe Tax can only be added after the permit, in live mode. |

## Routing

| Item | Mark | Evidence |
|---|---|---|
| OSRM in production | READY | `ROUTING_PROVIDER=osrm`, `OSRM_URL=http://osrm.railway.internal:5000` in [production-config.md](production-config.md) (R32); the same service runs on QA. |
| Fallback alerting | READY | When OSRM doesn't answer, prices use straight-line distance x the road factor and an ops alert fires above the threshold (`pricing/service/routing_stats.py` `raise_alert`, R32). |

## Delivery partners

| Item | Mark | Evidence |
|---|---|---|
| Sign-up | READY | Website "Deliver with BhojanGo" and the app (`/riders/apply`, `test_signup.py` `test_rider_signs_up_and_lands_in_onboarding`; Maestro rider `signup`, `onboarding`). |
| Document upload (licence, insurance, delivery photos) | READY | R48 (rehearsal blocker): every upload from the Delivery app failed ("Unsupported FormDataPart implementation"); its test only opened the sheet. Fixed (one upload helper for all apps); the test now uploads (`r48-documents-in`). |
| Document approval | READY | Country managers approve; city ops see the documents with no Approve button and no reason (R48 rehearsal). Wording. R49: where an admin can't approve, the page says who can ("A country manager approves delivery partners' documents"). |
| Identity and background check | BLOCKER | Onboarding asks for a `background_check` document (`markets/service/delivery.py`), but no check vendor is connected (Checkr, Certn or Sterling): an admin can only look at an upload. |
| Driving record (MVR) | BLOCKER | A driving licence upload only (`driving_licence`); no motor vehicle record check through a vendor. Comes with the background-check vendor. |
| Vehicle insurance proof | READY | `vehicle_insurance` document, reviewed in admin Partners ▸ Delivery partner documents (`test_deliver.py`). |
| 1099 tax information | GAP | Stripe Connect collects payees' tax details and can file 1099-NEC/1099-K (about $3 federal + $1.50 state per form a year), but it isn't switched on, and nothing in our code checks a payee's tax info is complete before paying. |
| SOS | READY | In-app SOS with the location to ops (Maestro rider `sos`, 10/10 in R34). |

## Restaurants

| Item | Mark | Evidence |
|---|---|---|
| Onboarding | READY | "Add your restaurant" (`/kitchens/apply`, `test_signup.py` `test_kitchen_applies_and_waits_for_approval`), documents per country, admin approval. R48: the email-code screen survives leaving the page (`code-after-reload`). |
| Menu setup before approval | READY | R48 (rehearsal blocker): no screen let a new restaurant add its menu, and approval needs 5 dishes. Fixed: the application's "Set up your menu" opens the tablet's menu editor (`r48-menu-before-live-us`). |
| Menu setup | READY | Restaurant app menu editor and photos (Maestro partner `menu`; `catalog` tests); R48: several dishes at once (move, hide, show: `r48-bulk-us/-in`). |
| Opening hours | READY | R48 (rehearsal blocker): no screen set them, so a new restaurant took orders whenever the city delivered. Fixed: Edit hours on the tablet (`r48-hours-us/-in`). |
| Veg / non-veg marks in the US | READY | R48: US dishes default to non-veg and the website shows the red mark on every one (Paneer Tikka). Gone from the tablet's list; the website, app and photo preview next (round 49). R49: no veg / non-veg value is sent in the US (API, website, app, tablet preview). |
| Tax ID (EIN) | GAP | Nothing in the application asks for it; Stripe Connect collects it at onboarding in live mode. Decide whether that is enough. |
| Tablet app | READY | Orders, accept and ready, pause, pickup (Maestro partner `orders`, `pickup`). Tablets aren't bought ($150-250 each). |
| New-order alert away from Orders | READY | R48 Hyderabad rehearsal (blocker): an order rang while the owner was on Menu & store, with only a dot on Orders, and was cancelled unanswered. Fixed: a red "New order waiting" bar on every kitchen screen (#245; seen on the tablet). |
| Tablet that can't fetch orders | READY | R48 Hyderabad rehearsal (blocker): every request timed out while the socket answered, so no "Not receiving orders" banner and the server kept taking orders. Fixed on the tablet (no good poll for 45 s is offline, #245). Left: the server should pause such a restaurant too (round 49). R49: the server side too: a live, open restaurant whose tablet answers but hasn't fetched orders for 60 s is paused ("Restaurant temporarily unavailable"), city ops are alerted, and 2 good fetches resume it. |
| Silent delivery partner | READY | R48: a partner stayed "available" for 9 hours after closing the app, with no location; orders could be offered to them. Round 49: offline after N minutes without a location. R49: offline after the city's limit (default 5 minutes, a Markets setting) without a location, with a push; no offers meanwhile. |
| Payout statements | READY | Weekly statements; a negative week is carried, never written off (R23; `finance` tests; restaurant app Payouts). |
| Sign-up terms (restaurant agreement) | BLOCKER | Sign-up accepts the general Terms only (`tools/seed/legal/US-terms.md`); there is no restaurant agreement (commission, payouts, food-safety duties). Needs a lawyer. |

## Customers

| Item | Mark | Evidence |
|---|---|---|
| Ordering on the website | READY | R48 rehearsal: search, options, tip, card, tracking, PIN, receipt, and pickup with its code. Fixed on the way: the checkout's own "Set your delivery address" (a phone had none), and pickup paid without a location (it crashed). R49: the address box finds streets too (with the ZIP), from OpenStreetMap's free search within its policy. |
| Sign-up | READY | Phone (Twilio Verify in production), email, Google optional; US numbers checked and shown the US way (R38: `backend/shared/phone.py`, `packages/i18n/phone.js`). |
| Support chat | READY | Live chat and call-back requests to ops (Maestro `messages`; "Live chat check x50" in CI). Who answers and when isn't decided (see Operations). |
| Refunds | READY | Problem reports refund automatically up to the city's limit, else a ticket (`test_report_problem.py`, `test_support_tickets.py`). |
| Accessibility basics | READY | axe checks on every page in the Playwright runs (`tools/a11y`): no serious or critical issues; font sizes and contrast checked (R9 onwards). |

## Legal

| Item | Mark | Evidence |
|---|---|---|
| US Terms | BLOCKER | `tools/seed/legal/US-terms.md` is a draft with placeholders; a US lawyer must review it. |
| US Privacy policy | BLOCKER | `tools/seed/legal/US-privacy.md`, a draft; same review. |
| Delivery partner agreement | BLOCKER | Doesn't exist (only the general Terms): independent-contractor terms, insurance duties and pay. |
| Restaurant agreement | BLOCKER | Doesn't exist (see Restaurants). |
| Food safety | READY | R48: QA's US market had the setting off (its countries predate R39) and no admin screen can switch it (turned on for QA through the API; a fresh production seed has it). R39: US restaurants give the health-district food permit (number, expiry, upload) at onboarding (website and app); an admin reviews it (Partners > Applications > Food permits); no go-live without an approved one; reminder 30 days before expiry; an expired permit pauses the listing (`catalog/service/permits.py`, `test_r39_permits.py`). Markets setting `food_permit_required` (US, from the seed). Whether Central District Health also wants a home-kitchen or cottage rule is the lawyer's question. |
| Alcohol is off | READY | "Alcohol, tobacco and other age-restricted products are not sold on BhojanGo" (`US-terms.md` line 70); the catalog has no age-restricted category or age check, so nothing can be sold as alcohol. |

## Operations

| Item | Mark | Evidence |
|---|---|---|
| Admin roles | READY | Super admin, country manager, city ops, finance, support, viewer, scoped by market (`shared/authz.py`; `test_zz_access_sweep.py` checks every route). |
| Incidents | READY | Pause a restaurant, a city, a country or everywhere; bulk refunds and messages (`test_incident_tools.py`; [incident-plan.md](incident-plan.md)). |
| Monitoring and alerts | GAP | R39: everything is wired; only two values are missing: the Sentry DSNs and `PAGING_WEBHOOK_URL` ([monitoring.md](monitoring.md)). Critical alerts and chargebacks page through the webhook; admin Settings > Monitoring > "Send test alert" checks both (`test_observe.py` with a mock webhook). |
| Railway spend | READY | R48: the daily QA health check reads the workspace's spend: an issue (email) at 80% of the hard limit, urgent at 95%, closed under 80%. Needs the `RAILWAY_SPEND_TOKEN` secret. Production must not share a hard limit with test projects: reaching it stops every project in the workspace (2026-11-29). |
| Backups | READY | Daily and weekly volume backups and an hourly copy to its own bucket on QA; restore drill passed (R23, [incident-plan.md](incident-plan.md#database-restore)); production repeats it at go-live. |
| On-call | BLOCKER | Nobody is on call: [incident-plan.md](incident-plan.md) names "a Claude Code session started by Srini; later an on-call engineer", and the phone numbers aren't filled in. |

## Infrastructure: what must be paid for at launch

Under the zero-spend rule nothing is paid today (QA on Railway is the one exception). Production needs these
(rough monthly estimates; check with each vendor before buying):

| What | Why | Estimate |
|---|---|---|
| Railway Pro (production) | app servers, database, Redis, OSRM, backups | about $37 a month at launch, $58 in a busy month ([load-test.md](load-test.md#what-production-costs-on-railway-r22)) |
| Domain | website, admin and API addresses, TLS | $10-20 a year (about $1-2 a month) |
| Twilio Verify | sign-in codes by SMS | about $0.05 a code: about $25 a month at 500 sign-ins |
| Amazon SES | emails | about $0.10 per 1,000 emails: under $1 a month |
| Stripe | card payments, Connect payouts, Stripe Tax | per use: 2.9% + $0.30 a card payment; $2 a month per active payee + 0.25% + $0.25 a payout; Stripe Tax 0.5% a transaction |
| Apple Developer Program | iOS apps | $99 a year (about $8 a month) |
| Google Play Console | Android apps | $25 once |
| Background checks and MVR | delivery partner checks | per check: about $30-40 background, $5-15 MVR |
| Business insurance | general liability, delivery auto cover | about $140-425 a month (quotes vary widely) |
| Sentry | error tracking | $0 on the free tier ($26 a month on Team) |
| Map tiles | the live tracking map | $0 (OpenFreeMap, `apps/web/src/app/orders/[id]/track/LiveMap.tsx`) |

Before the first order there are also one-off costs: a US lawyer for the Terms, Privacy and the two agreements
($1,500-5,000) and a tablet per restaurant ($150-250 each). The monthly total is about $200-550, most of it
insurance, plus per-order payment fees.

## App stores

| Item | Mark | Evidence |
|---|---|---|
| iOS and Android builds | GAP | `eas.json` in all three apps; development builds run on emulators (Maestro); no store builds yet, because there are no store accounts. |
| Store listings | READY | Text, privacy answers, permissions and screenshot sizes in [store/](store/README.md) (customer, restaurant, delivery). |
| Review requirements | READY | In-app account deletion, location disclosure, privacy links, chat report and block, reviewer accounts in a review-only city (R19-R21); [store/play-location-declaration.md](store/play-location-declaration.md). |
| Apple and Google developer accounts | BLOCKER | Not opened (Apple needs a D-U-N-S number for DeepTrics LLC). |

## What's left (round 48; updated in round 49)

**Needs Srini** (an account, a payment, a signature or a decision):
1. **Stripe live mode for DeepTrics LLC** (business details, bank account): no money moves without it.
2. **Idaho seller's permit**, then the Idaho registration in Stripe Tax: no taxed US bill can be charged.
3. **A US lawyer**: Terms and Privacy reviewed; a restaurant agreement and a delivery partner agreement written.
4. **Background check and MVR vendor** (Checkr, Certn or Sterling): pick one and open the account.
5. **Business insurance** (general liability, delivery auto cover).
6. **Production on Railway**: a domain, the 12 secrets, and **its own workspace (or a hard limit for production alone)**,
   so a test project can never stop it.
7. **On-call and support hours**, with phone numbers in [incident-plan.md](incident-plan.md).
8. **Apple and Google developer accounts** (a D-U-N-S number for Apple).
9. **Sentry DSNs and the paging webhook** ([monitoring.md](monitoring.md)).
10. **`RAILWAY_SPEND_TOKEN`**: a Railway workspace token as a repository secret, so the daily spend warning reads the
    real spend (`gh secret set RAILWAY_SPEND_TOKEN --repo BhojanGo/BhojanGo`).
11. **Tax ID**: decide whether Stripe's onboarding is enough or the application should ask for the EIN.

**Done in round 49:** the rehearsal's server-side gaps (B9, S25) and its smaller fixes (S2-S25, apart from the
decisions below), a week-so-far preview, and India's PAN and TDS prepared (off).

**Claude Code can do** (proposed round 50):
1. **The rehearsal week's payout run** (Monday 7 December): prepare it, approve it with a second admin, and check the
   restaurant's and the partner's statements against the orders to the cent; then close the rehearsal accounts.
2. **A repeatable rehearsal**: the round 48 driver (website and admin through Playwright, the apps through Maestro,
   against QA) kept as `tools/rehearsal/`, for a rehearsal before launch and on production with internal orders.
3. **Go-live switches** once Srini's items 1-2 are done: Stripe Tax's Idaho switch, the live webhook subscribed to the
   dispute events, and the live checks.
4. **Production environment** once Srini's item 6 is done: the environment, DNS, TLS, backups and a restore rehearsal
   ([go-live.md](go-live.md)).
5. **Background-check integration** in delivery-partner onboarding, once Srini's item 4 is done.
6. **Store builds and submissions**, once Srini's item 8 is done.
7. **India's TDS and TCS switched on** once the accountant confirms the rates (a Markets/rules change, no code).
