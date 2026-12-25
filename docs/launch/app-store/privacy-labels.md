# App Privacy answers (App Store Connect)

Derived from code on 2026-12-24. Tracking: **No** for all three apps (no ad SDK, no
cross-app identifiers, no App Tracking Transparency prompt; no `NSUserTrackingUsageDescription`).
"Linked" = tied to the signed-in account. Check each answer again if an SDK or field is added.

Third-party SDKs in the apps: Sentry (`@sentry/react-native`, crash reports,
`tracesSampleRate: 0`, no `setUser` call found; `app/_layout.tsx` in each app), Stripe
(customer only, `@stripe/stripe-react-native`), MapLibre (map tiles), Expo push.
No analytics, ads or Firebase Analytics SDK in the apps.

## BhojanGo (customer)

| Apple data type | Collected | Linked | Purpose | Derived from |
|---|---|---|---|---|
| Name | Yes | Yes | App functionality | `users.full_name` (`backend/core_api/modules/identity/models/user.py`) |
| Phone number | Yes | Yes | App functionality (sign-in, delivery contact) | `users.phone` (same) |
| Email address | Yes (optional sign-in) | Yes | App functionality | `users.email` |
| Physical address | Yes | Yes | App functionality | saved addresses (`identity/models/address.py`) |
| Precise location | Yes | Yes | App functionality (finding nearby restaurants; coordinates are sent with the delivery address) | `apps/customer/lib/where.ts:66`; saved as `lat`/`lng` on the address |
| Purchases (order history) | Yes | Yes | App functionality | `backend/core_api/modules/orders/models/order.py` |
| Payment info | **Not collected by us**, see note | - | - | card entered in Stripe's sheet (`apps/customer/lib/stripeSheet.ts`); we keep only token, brand, last4, expiry (`payments/models/payment_method.py`) |
| Photos | Yes (only if a problem is reported) | Yes | App functionality | `app/report/[id].tsx` |
| Other user content (chat with the rider, ratings, reviews) | Yes | Yes | App functionality | `orders/models/message.py`, `catalog/models/review.py` |
| User ID / Device ID (push token) | Yes | Yes | App functionality (notifications) | `users.fcm_token`, `POST /api/v1/me/devices` (`push.ts`) |
| Crash data / Performance data | Yes | No (no user set in Sentry) | App functionality, analytics of crashes | Sentry init, `app/_layout.tsx:24` |

Note on payment: Apple says data handled only by a third party and never reaching us is
not "collected". Card numbers do not touch our servers (comment in `payment_method.py`;
Stripe sheet). Brand and last four are stored. Conservative choice: also tick "Other
financial info" if legal wants it; not decided here.

## BhojanGo Delivery (rider)

Same as customer for name, phone, email, push token, crash data, plus:

| Apple data type | Collected | Linked | Purpose | Derived from |
|---|---|---|---|---|
| Precise location (incl. background) | Yes | Yes | App functionality (offers, live tracking for customers). Only while online. | `apps/rider/lib/location.ts`; held in Redis with a time-to-live (`backend/realtime/app/services/dispatch.py:287`) |
| Government ID / sensitive info (licence, insurance photos, date of birth, vehicle) | Yes | Yes | App functionality (partner approval) | `identity/models/rider.py`; deleted with the account (`../store/README.md` item 1) |
| Photos (proof of delivery) | Yes | Yes | App functionality | `app/delivery/[id].tsx:155` |
| Emergency (SOS) location and note | Yes | Yes | App functionality / safety | `app/sos.tsx:27` |
| Payment/payout details | Uncertain: check `app/payouts.tsx` and the payout provider before answering | - | - | - |

## BhojanGo Restaurant (partner)

Name, phone, email, push token, crash data as above, plus: business and kitchen details
and dish photos (Photos / Other user content, linked, app functionality), orders handled
(Purchases, linked). No location, no payment card data. Payout bank details: uncertain,
check `apps/partner/app/(kitchen)/payouts.tsx` and finance models before answering.

## Open points

- Whether Sentry events carry any user identity in production: none set in code, but
  verify in the Sentry project settings before answering "not linked".
- Retention of order and chat data: take from the published privacy policy.
