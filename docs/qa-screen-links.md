# QA screen links and fixtures (R60)

Every screen and state of the three Expo apps can be opened directly in a **QA or local build**, with exactly the
data it needs, so the screen-capture pipeline never taps through the apps or depends on leftover test data.
Two parts: a **fixture endpoint** on core_api that makes the data and a session, and a **test link** the app
opens. Neither exists in production.

## 1. Fixture endpoint (core_api, test environments only)

| Call | Answer |
|---|---|
| `GET /qa/fixtures` | `{"fixtures": [{"name", "app", "screen"}]}` |
| `POST /qa/fixtures/{name}` body `{"market": "us" \| "in"}` | `201 {"fixture_id", "app", "screen", "access_token", "refresh_token", "link", "ids": {...}}` |
| `DELETE /qa/fixtures/{fixture_id}` | `200 {"fixture_id", "removed": {"users", "orders"}}`; `404` if unknown or already gone |

Every call needs the header `X-QA-Fixture-Key`. The rules:

- **Production never has the routes.** The router is mounted only when `APP_ENV` is one of `qa`, `local`, `test`,
  `development` or `dev`. Production, staging and any other name get no routes at all, so they answer 404 with or
  without a key. Code: `backend/core_api/modules/qa_fixtures/main.py`, `ALLOWED_ENVS`.
- **Wrong, missing or unconfigured key → 401.** The key is compared in constant time. If `QA_FIXTURE_KEY` is empty,
  every call is refused.
- **Market must match the server.** Ask the server of the market you want: US is `api.qa.bhojango.com`, India is
  `api.qa.in.bhojango.com`. Any other market gets 409.
- **Data expires after 2 hours.** Every POST, and a loop every 10 minutes, removes whatever fixtures made more than
  two hours ago. Fixture accounts are found by their e-mail marker in Postgres, so this works even if the Redis
  record of the fixture is lost.

### What a fixture makes, and why it never touches a real person

- **People.** Each fixture makes new accounts named "QA Fixture …":
  - e-mail `qa-fixture-<id>-<n>@example.com`;
  - phone in the fixed-code test ranges: +1 208 555 04xx–05xx or +91 90000 4xxxx (code 123456 outside production).
  - Fixture delivery partners are in dispatch pool `qa_fixture`, so realtime never offers them a real order.
- **Kitchens.** Fixtures use the seeded demo kitchens, owned by a seed account in the seed phone ranges. The
  `partner-*` fixtures sign in as that seed owner. DELETE revokes only that fixture's session (its refresh family);
  the access token runs out after 15 minutes.
- **Orders.**
  - Every order belongs to a fixture customer and is written straight to the table. There is no outbox event, so
    nobody is notified, and no payment row, so nothing is charged or refunded.
  - From `accepted` onwards a fixture delivery partner is assigned, so dispatch never pages a rider.
  - The offer order has no pickup point, so realtime never dispatches it.
  - Payment and accept deadlines are the real ones (10 minutes, 3 minutes), so a tablet signed in to the same demo
    kitchen counts down from about 3:00. The timeout sweeper skips fixture customers' orders (their test e-mail), so it
    never cancels a fixture order (which would notify someone). (R80; before, a 2.5-hour deadline showed "149:45".)
- **`restaurant-closed`.** Pauses the last demo kitchen. Every other fixture uses the first one. The pause has
  `paused_until` set to 2 hours, so the kitchen reopens by itself. DELETE reopens it as soon as no other live
  fixture still needs it closed.
- **Rider offer and current delivery.** Written to the realtime Redis keys (`offer:<order>`, `rider:<id>:state`)
  with a 2-hour lifetime.

### Fixtures (names are the contract)

| Fixture | App | Default screen | Data |
|---|---|---|---|
| customer-signed-in | customer | home | a signed-in customer |
| cart-with-items | customer | bag | customer and a saved address; the link carries `restaurant` and `items` (2 dishes) |
| checkout | customer | checkout | as cart-with-items |
| empty-orders | customer | orders-empty | customer with no orders |
| restaurant-closed | customer | restaurant-closed | customer; demo kitchen paused (`id` = restaurant) |
| payment-failed | customer | payment-failed | order `pending_payment` |
| order-placed … order-cancelled | customer | tracking-placed … tracking-cancelled | one order at that status (`id` = order) |
| rider-onboarding-step-1 … 5 | rider | onboarding-step-1 … 5 | applicant whose next step is N (1 licence, 2 licence in review, 3 payout pending, 4 insurance in review, 5 background check in review) |
| rider-signed-in | rider | drive | approved delivery partner (every step done) |
| rider-online-with-offer | rider | drive-offer | approved partner with an open offer (order `ready`) |
| rider-on-delivery | rider | drive-on-delivery | approved partner carrying a `picked_up` order |
| partner-apply | partner | apply | a fresh signed-in account that may open Apply |
| partner-signed-in | partner | orders | the demo kitchens' seed owner |
| partner-new-order | partner | orders-new | seed owner, with a new `placed` order at the kitchen |
| partner-board | partner | orders-board | seed owner, two `preparing` orders and one `ready` (no rider yet) at the kitchen |
| partner-menu | partner | menu | seed owner |

`ids` always has `user_id`. Depending on the fixture it may also have `order_id`, `restaurant_id`, `rider_id` and
`menu_item_ids`.

## 2. Test link (apps, QA and local builds only)

```
<scheme>://qa/open?screen=<screen-id>&token=<access>&refresh=<refresh>&net=online|offline
                   [&country=US|IN][&id=<uuid>][&restaurant=<uuid>&items=<uuid>,<uuid>]
```

- **Schemes:** `bhojango` (customer), `bhojango-rider`, `bhojango-partner`.
- **Screen ids:** the `id`s in `tools/mobile/screens.json`.
  - Each entry has `fixture` (null before sign-in) and `link_screen` (the route, with `{id}` where the link's id
    goes).
  - Each app's `lib/qa-routes.ts` holds the same map, and a mobile-core test checks the two agree.
- **What the link does:**
  - The fixture's `link` opens its default screen. Change `screen=` to open any other screen of the same app with
    that session.
  - Add `net=offline` for the offline states. The app is then held offline: every API call fails as with no network.
- **What the app does, in order:**
  1. stores the session through the normal sign-in path, with `country` as its market (the server that issued the
     fixture's tokens; R61: the market is stored with the tokens and the phone's region never changes it). A link
     without a session picks `country` on the sign-in screen instead;
  2. fills the bag for `restaurant`/`items`;
  3. applies `net`;
  4. navigates.
- **Production builds.** The handler is compiled in only when `EXPO_PUBLIC_APP_ENV` is `qa` or `local`:
  - The guard sits at module level in `packages/mobile-core/src/qa-link.ts`, so a production bundle has no route
    that accepts a token.
  - `app/+native-intent.tsx` sends `qa/open` to the start route, so in production the link only opens the app.
  - Tests: `packages/mobile-core/test/qa-link.test.ts`.

## 3. How the pipeline uses it

1. **Where the key lives.** It is made on the QA server and never seen by a person or written to a log:
   - SSM SecureString `/bhojango/qa/secret/shared/QA_FIXTURE_KEY`;
   - listed in `infra/qa/main.tf` `generated_secrets`, and made by `infra/scripts/qa-fixtures.sh key` before every
     QA release;
   - `files/deploy.sh` loads it into both countries' env files as `QA_FIXTURE_KEY`.

   The env variable name must be the SSM leaf name, so the path is `secret/shared/QA_FIXTURE_KEY`, not
   `secret/qa_fixture_key`.
2. **How the pipeline gets the key.** It reads the GitHub secret `QA_FIXTURE_KEY`, which is set once:
   1. Run `deploy.yml` with qa_task `fixtures-key-handback` and `public_key` = base64 of a one-time RSA public key.
   2. The run prints the key only encrypted (RSA-OAEP SHA-256).
   3. Decrypt it locally and pipe it straight into `gh secret set QA_FIXTURE_KEY`.

   The key never goes into an APK and never appears in a log.
3. **For each screen:**
   1. `POST /qa/fixtures/<fixture>` with the market's API;
   2. `adb shell am start -a android.intent.action.VIEW -d '<link>'` (replace `screen=` as needed);
   3. capture;
   4. `DELETE /qa/fixtures/<fixture_id>`.
4. **What the pipeline must not do:**
   - Don't write tokens into logs or artifacts. The link carries a live session, so mask it, for example with
     `::add-mask::`.
   - Don't pass the link to tools that log their arguments (Maestro `-e` writes every value to its logs:
     PLAYBOOK 63).
5. **Proof after each QA release.** Deploy job step "QA screen fixtures answer", or qa_task `fixtures-proof`:
   - no key → 401;
   - POST → 201;
   - DELETE → 200;
   - DELETE again → 404.

   It prints HTTP codes only.
