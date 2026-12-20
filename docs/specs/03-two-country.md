# 03 Two countries, one deployment each (10 Dec 2026)

Srini's decisions of 10 Dec on top of `docs/launch/aws-plan.md`. If code and this file disagree, this file wins;
if this file is wrong, fix it in the same PR.

**The rule:** India's data lives only in the India deployment (ap-south-1), US data only in the US deployment
(us-west-2). The two deployments run the same code and images. Neither one ever stores, returns or forwards
another country's personal data. The only thing that crosses is totals (§6).

## 1. A deployment serves one country

- New setting **`DEPLOYMENT_COUNTRY`**: `US` or `IN`. Everything in this file keys off it.
- **Unset is allowed only for `APP_ENV` `local` and `test`.** It means "every country", so `make dev`, the unit
  and integration tests and the CI e2e stack keep one database with both demo countries.
- **QA, staging and production refuse to start without it.** core-api, realtime and worker all check this at
  start-up, next to the existing `core_api_production_problems`. If `countries` holds a non-draft country other
  than the deployment's own, the deployment also refuses to start.

## 2. Guards: another country's data never gets in

When `DEPLOYMENT_COUNTRY` is set, the API refuses every one of these with **HTTP 409** and the error code
`wrong_country`. The body is `{"code": "wrong_country", "country": "<the other>", "site": <that country's
entry from markets.json>}`, so a client can send the person to the right place. The body also carries
`detail` (`{"code": "wrong_country", "message": ...}`), the shape every other error has, for clients that read that.
The guard is `ensure_own_country` / `ensure_own_phone` in core-api's `markets/service/countries.py`:
- sending or checking a phone sign-in code for a phone number of another country;
- signing up with another country, by any route: phone, email, invitation, kitchen application or delivery
  partner application;
- creating or moving a restaurant, a city or a zone in another country;
- an admin creating or publishing a country other than the deployment's own;
- an order, quote or payment for a restaurant in another country (unreachable once the above hold; tested anyway).

GeoIP (core-api `GEOIP=1`) stays only a hint for which site to suggest. It never refuses anyone: travellers
exist.

**Tests:** one integration test per guard, run with `DEPLOYMENT_COUNTRY=US` and again with `IN`. Plus the
start-up check: no country set in QA, and a second country already in the table.

## 3. `config/markets.json`: where each country lives

One file in the repo, read by the apps at build time, the website and admin at start-up, and core-api (for the
`site` in §2 and the peers in §6). A test validates it. There is no second copy: the backend images are built from `backend/`, with `config/` as the named build context `config`
(`--build-context config=../config`; each Dockerfile copies `markets.json` to `/srv/config/`). `APP_ENV` picks the environment:
production names → `production`, `qa` → `qa`, anything else → `local`.

```json
{
  "qa": {
    "US": { "name": "United States", "phone_code": "+1", "currency": "USD",
            "web": "https://qa.bhojango.com", "admin": "https://admin.qa.bhojango.com",
            "api": "https://api.qa.bhojango.com", "realtime": "https://rt.qa.bhojango.com" },
    "IN": { "name": "India", "phone_code": "+91", "currency": "INR",
            "web": "https://qa.in.bhojango.com", "admin": "https://admin.qa.in.bhojango.com",
            "api": "https://api.qa.in.bhojango.com", "realtime": "https://rt.qa.in.bhojango.com" }
  },
  "production": { "US": { "...": "bhojango.com, admin., api., rt. (www. redirects)" }, "IN": { "...": "in.bhojango.com, admin.in., api.in., rt.in." } },
  "local": { "US": { "...": "localhost" }, "IN": { "...": "the same localhost" } }
}
```

**The validation test:**
- every environment has both countries;
- every address outside `local` is https on that country's own domain (`.com` for the US, `.in` for India);
- the US and India hosts never repeat.

## 4. The apps (customer, partner, rider)

- **The sign-in countries come from `markets.json` for the build's environment, not the Markets API.** Each
  server now only knows its own country.
- **The phone country picks the server.** On the sign-in screen, the phone country (the existing
  `PhoneCountryButton`) chooses which deployment's `api` and `realtime` the session uses. The choice is stored in
  SecureStore as `deployment_country` next to the tokens. Tokens belong to that server.
  - Changing country on the sign-in screen just picks another server.
  - A signed-in person can only change country by signing out.
- **Before sign-in** (the customer app browses before signing in): the country is the stored one, else the
  detected one (the current `useCountry` detection), else the first in the file.
- **A `wrong_country` answer moves the person to the right server and retries once.** Example: someone in India
  types a +1 number while India is picked. A second `wrong_country` shows the error.
- The production build guard (`store-config.js`) checks every production address in `markets.json` instead of
  `EXPO_PUBLIC_CORE_URL` and `EXPO_PUBLIC_REALTIME_URL`.
  - A local build may still override with `EXPO_PUBLIC_CORE_URL`, which then applies to both countries.

## 5. Website and admin

- **One web image and one admin image serve both countries. The request's host decides which country.** A host
  is looked up in `markets.json` for the image's `APP_ENV`: `qa.in.bhojango.com` is India.
  - Calls from the browser go to that country's `api` and `realtime`. The CSP allows exactly those.
  - Server-side calls use `CORE_INTERNAL_URLS`, a JSON map from country to internal address. On QA that is
    `{"US":"http://core-api-us:8001","IN":"http://core-api-in:8001"}`. In production there is only the
    deployment's own country.
  - A host not in the file gets 404.
- Canonical links, the sitemap and robots.txt are built from the request's country entry.
- **The other country:** the footer links to the other country's site by name ("BhojanGo India",
  "BhojanGo USA").
  - When GeoIP says the visitor is in the other country, a dismissible banner suggests that site.
  - Signing in on the wrong site gets `wrong_country`. The page then explains where to go, with a link.

## 6. The admin "all countries" view: totals only

- **Each deployment exposes `GET /internal/v1/totals?from=&to=`** (dates in the deployment's own time zone), on
  core-api's public address.
  - It is authenticated by an HMAC-SHA256 signature over `method, path, query, timestamp`, with a key only the two
    deployments share: **`PEER_TOTALS_SECRET`**, never `INTERNAL_SERVICE_SECRET`.
  - A timestamp more than 300 s off is refused. Without a valid signature the answer is 404, not 401.
- **It answers with numbers only:**
  - orders placed, delivered and cancelled;
  - order value, refunds and kitchen payouts, in the country's own currency, as integer minor units;
  - active kitchens, active delivery partners, and new customers.

  No ids, names, phone numbers, emails, addresses, cities or kitchens. The response schema is closed
  (`extra="forbid"`), and a test fails if any field other than those numbers ever appears.
- **The admin API gets `GET /api/v1/admin/all-countries/totals`**, for super-admin and finance roles only.
  - It returns its own totals plus each peer's. The peers are the other countries' `api` in `markets.json`, and
    `PEER_COUNTRIES` lists which to ask (in production, just the other country).
  - A peer that doesn't answer within 5 s shows as unavailable, never as zero.
  - Currencies are never added together and never converted.
- **The admin page "All countries"** shows one row per country: those numbers, the currency, and when they were
  fetched. There are no links into the other country.

## 7. Providers per country

| | US | India |
|---|---|---|
| Sign-in codes | `OTP_PROVIDER=twilio_verify` (as today) | `OTP_PROVIDER=local` + `SMS_PROVIDER=live`: core-api makes the code, the worker sends it via `Msg91Sms` (`shared/providers/sms.py`, DLT template ids in `MSG91_TEMPLATE_IDS`). Keys later |
| Email (SES) | `SES_REGION=us-west-2` | `SES_REGION=ap-south-1` |
| Payments, payouts | Stripe, Stripe Connect | Razorpay, Razorpay Route |
| QA | fakes; Stripe in **test mode** as today | fakes (`SMS_PROVIDER=log`, fake payments) |

The production start-up check refuses Twilio for `IN` and MSG91 for `US`. Both are checked with tests.

## 8. Seed and QA data

- **`tools/seed/seed.py --country US|IN`** seeds only that country: the Markets row, cities, zones, kitchens,
  menus, customers, partners and staff. Boise for the US, Hyderabad for India.
  - With no `--country` it seeds both, as today, for local and CI.
  - The QA reset job seeds each country's database with its own country.
- Staff accounts are per deployment. Admin and country-manager logins exist in each QA database, with their own
  passwords (the QA logins file gets a column per country).

## 9. Out of scope here

- Moving real data: there are no real customers yet.
- Converting currencies in the "all countries" view.
- Replicating anything between deployments other than the totals.
