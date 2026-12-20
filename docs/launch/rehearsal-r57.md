# Launch rehearsal, round 57 (AWS QA)

The round-48 rehearsal again, on AWS QA (`qa.in.bhojango.com` Hyderabad, `qa.bhojango.com` Boise), run by the new
`qa-rehearsal` job in `.github/workflows/deploy.yml` (dispatch only, dev only, environment `qa`):
`gh workflow run deploy.yml --ref dev -f qa_task=rehearsal-hyd` (also `rehearsal-boi`, `rehearsal-payout-hyd|boi`,
`rehearsal-cleanup`; `state_run=<run id>` resumes or cleans up the restaurant of an earlier run).

**Runs that count:** Hyderabad run 50640146484 (orders placed 2026-12-20 15:0x UTC, before the India week ends at 18:30 UTC);
Boise run 50646983541 (2026-12-20 15:5x UTC, before 21 December 07:00 UTC). Both 26 of 26 steps PASS.

## How it was driven (read this before the tables)

- **Real screens (Playwright, Chromium on the runner):** the restaurant owner's sign-up and the whole application
  (business details with "use my location", FSSAI licence or food permit with a photo, GSTIN/PAN and bank), customer 1
  and customer 2 (phone-sized window): sign-up, restaurant page, the dish option sheet, checkout's own "Set your delivery
  address", the tip chip, "Pay (test mode)" then Approve, pickup.
- **Same calls the apps and the admin console make, not their screens:** the restaurant tablet (menu, hours, photo,
  Pickup, accept/ready, counter code), the delivery app (sign-up, documents, payout account, go online, accept the offer,
  pick up, PIN hand-over) and the admin console (approve the restaurant and documents, support refund). **No Android
  emulator and no Maestro was run in this round**; I judged the emulator driving would not fit before the India deadline.
  Screen-level problems of the three apps and of the admin pages are therefore **not covered** here (round 48 covered them).
- **Tablet heartbeat:** a kitchen takes orders only while its tablet is live (`shared/kitchen_live.py`). The harness polls
  the owner's board every 5 s, as the tablet does; without it customers see "Not taking orders right now".
- **Admin logins:** copied from the QA server over SSM to a 0600 file outside the workspace, every password and
  authenticator key masked first, deleted at the end of the job; none is printed or in the artifact.
- Times are machine time. Payments and payouts on QA are the fake provider ("Pay (test mode)", payout account READY).

## Hyderabad

Owner `r57.owner.hyd.78964@example.com`, "Rehearsal Kitchen Hyderabad R57-78964", Jubilee Hills; partner +91 90000 07165
(motorcycle); customers `r57.cust1.hyd.78964@` (delivery) and `r57.cust2.hyd.78964@` (pickup).

| # | Step | Role | Result | Time | What the screens/API showed |
|---|---|---|---|---|---|
| 1 | Sign up on the website: Add your restaurant, the form, Create account | restaurant owner | PASS | 2 s |  |
| 2 | The emailed code; the application opens | restaurant owner | PASS | 0 s |  |
| 3 | Application: business details (address, cuisines, use my location) | restaurant owner | PASS | 4 s |  |
| 4 | Application: FSSAI licence (India) / food permit (US): number, expiry, photo | restaurant owner | PASS | 5 s |  |
| 5 | Application: tax and bank (payout set-up) | restaurant owner | PASS | 7 s | payout account: active |
| 6 | Tablet: menu (3 categories, 9 dishes, an option group, a dish with limited hours) | restaurant owner | PASS | 0 s | 3 categories, 9 dishes, an option group (Size), Masala Dosa served 07:00-11:00 (9 listed) |
| 7 | Tablet: opening hours | restaurant owner | PASS | 0 s | open every day 00:30-23:30 (7 day rows) |
| 8 | Tablet: a dish photo (upload, save) | restaurant owner | PASS | 0 s | Paneer Tikka has a photo |
| 9 | Tablet: Pickup on | restaurant owner | PASS | 0 s |  |
| 10 | Admin reviews the application and documents; approves; switches it live | city ops / country manager | PASS | 0 s | approved by city ops (active) |
| 11 | Delivery app: sign up (phone, code, name, city, date of birth, vehicle) | delivery partner | PASS | 0 s |  |
| 12 | Delivery app: licence and insurance photos, Send for review | delivery partner | PASS | 0 s | Phone number: done; Driving licence: in_review; Bank account for payouts: needed; Vehicle RC and insurance: in_review; Background check: in_review |
| 13 | Delivery app: payout account (email asked) | delivery partner | PASS | 0 s | payout account: [{'id': '4a97a469-59e8-4a91-9724-812b54d8051c', 'payee_type': 'rider', 'payee_id': '80ec1689-29b8-429a-8e76-0e92f1e359f4 |
| 14 | Admin approves the partner's licence and insurance | country manager | PASS | 0 s | 3 documents approved; ready=True: Phone number: done; Driving licence: done; Bank account for payouts: done; Vehicle RC and insurance: done; Backgroun |
| 15 | Delivery app: Go online | delivery partner | PASS | 0 s | online: {'state': {'status': 'offered', 'order_id': 'd5f424a4-8e20-439f-9d8e-b180b152ee1f'}, 'offer': {'order_id': 'd5f424a4-8e20-439f-9d8e-b180b152ee |
| 16 | Customer 1: sign up on the website | customer | PASS | 2 s |  |
| 17 | Customer 1: finds the new restaurant | customer | PASS | 1 s | found by search (API) and the restaurant page opens |
| 18 | Customer 1: delivery order with a tip (3 dishes, Full size), pay (test mode: Approve) | customer | PASS | 8 s | order 3e730cb6 placed and paid (test mode), tip ₹20 |
| 19 | Tablet: the order rings; Accept; Mark ready | restaurant owner | PASS | 0 s | accepted, preparing, almost ready, ready |
| 20 | Delivery app: offer, Accept, Picked up; Hand over with the customer's PIN | delivery partner | PASS | 4 s | offer accepted, picked up, handed over with PIN 7193 |
| 21 | Customer 1: Delivered; the bill checks | customer | PASS | 0 s | delivered; bill lines add to the total (₹1176.68) |
| 22 | Customer 2: sign up; pickup order (Paneer Tikka, Mango Lassi); pay (test mode) | customer 2 | PASS | 7 s | pickup order 8ef8ce85 placed and paid (test mode) |
| 23 | Tablet: accept, Mark ready; at the counter a wrong code, then the customer's code | restaurant owner / customer 2 | PASS | 0 s | accept, ready; a wrong code refused; code 2462: handed over |
| 24 | Customer 1 reports one item missing | customer | PASS | 0 s | outcome ticket ₹399.00 (limit ₹100); ticket 25b59ee8-44b4-443c-9880-76fb7153f233 |
| 25 | Support: the ticket; refund the item (partial); resolve | support agent | PASS | 0 s | refunded: {"id": "bd8d4110-7a5c-490b-94c6-1300741768a5", "order_id": "3e730cb6-922a-41bb-b52b-0fd821cf472e", "amount": 39900, "currency": "INR", "kind |
| 26 | Record every amount and check it against the API | finance | PASS | 0 s |  |

**Numbers (checked against the API, to the paisa):**

- Offers for other (left-over) orders passed: ['d5f424a4-8e20-439f-9d8e-b180b152ee1f', '327d3f51-9f34-4b71-bd50-652a0652b194']
- Order 1 bill: food ₹960.00, delivery ₹30.00, platform fee ₹96.00, tax ₹70.68, tip ₹20.00, discount ₹0, total ₹1176.68
- Order 1 platform fee is 10.0% of food (model: 10% on delivery)
- Order 2 (pickup) bill: food ₹360.00, platform fee ₹18.00, tax ₹21.24, total ₹399.24
- Order 2 bill lines: Food ₹360.00; Platform fee ₹18.00; GST on food ₹18.00; GST on fees ₹3.24
- Problem report (Butter Chicken missing): outcome ticket, amount ₹399.00, limit ₹100
- Expected partner offer (delivery fee + tip, 100% to the partner): ₹50.00
- Expected restaurant food total (0% commission): ₹1320.00; the refund comes off the restaurant
- Restaurant week lines: food_sales ₹1320.00, card_fees ₹0.00, refunds ₹-380.00, disputes ₹0.00, carried_in ₹0.00, total ₹940.00
- Expected card fee ₹0; the statement says ₹0.00; refund line ₹-380.00 (problem report amount ₹380.00)
- Expected restaurant net so far: ₹940.00; the screen says ₹940.00
- Delivery partner's offer on the offer screen: `rider_pay` ₹50.00 (= ₹30.00 delivery + ₹20.00 tip, 100% to the partner); the partner's week-so-far shows ₹50.00.
- Refund: ₹399.00 = ₹380.00 Butter Chicken + ₹19.00 GST, charged to the restaurant (`fault: restaurant`); the restaurant's refund line is the food only, −₹380.00.
- Restaurant's week so far: food ₹1,320.00 (₹960.00 + ₹360.00), commission ₹0.00, card fee ₹0.00 (UPI), refund −₹380.00, **net ₹940.00**, as the tablet and the API both say.

## Boise

Owner `r57.owner.boi.82266@example.com`, "Rehearsal Kitchen Boise R57-82266", Downtown; partner +1 208 555 0917 (car);
customers `r57.cust1.boi.82266@` and `r57.cust2.boi.82266@`.

| # | Step | Role | Result | Time | What the screens/API showed |
|---|---|---|---|---|---|
| 1 | Sign up on the website: Add your restaurant, the form, Create account | restaurant owner | PASS | 4 s |  |
| 2 | The emailed code; the application opens | restaurant owner | PASS | 1 s |  |
| 3 | Application: business details (address, cuisines, use my location) | restaurant owner | PASS | 4 s |  |
| 4 | Application: FSSAI licence (India) / food permit (US): number, expiry, photo | restaurant owner | PASS | 5 s |  |
| 5 | Application: tax and bank (payout set-up) | restaurant owner | PASS | 4 s | payout account: active |
| 6 | Tablet: menu (3 categories, 9 dishes, an option group, a dish with limited hours) | restaurant owner | PASS | 4 s | 3 categories, 9 dishes, an option group (Size), Masala Dosa served 07:00-11:00 (9 listed) |
| 7 | Tablet: opening hours | restaurant owner | PASS | 1 s | open every day 00:30-23:30 (7 day rows) |
| 8 | Tablet: a dish photo (upload, save) | restaurant owner | PASS | 1 s | Paneer Tikka has a photo |
| 9 | Tablet: Pickup on | restaurant owner | PASS | 1 s |  |
| 10 | Admin reviews the application and documents; approves; switches it live | city ops / country manager | PASS | 3 s | food permit approved; approved by city ops (active) |
| 11 | Delivery app: sign up (phone, code, name, city, date of birth, vehicle) | delivery partner | PASS | 1 s |  |
| 12 | Delivery app: licence and insurance photos, Send for review | delivery partner | PASS | 2 s | Phone number: done; Driver's licence: in_review; Payout account: needed; Vehicle insurance: in_review; Background check: in_review |
| 13 | Delivery app: payout account (email asked) | delivery partner | PASS | 1 s | payout account: [{'id': '58a328ce-91cb-4037-80a8-1838b3278c44', 'payee_type': 'rider', 'payee_id': '3b4f3ab1-695a-4fe7-b44f-3363e2cf101e |
| 14 | Admin approves the partner's licence and insurance | country manager | PASS | 2 s | 3 documents approved; ready=True: Phone number: done; Driver's licence: done; Payout account: done; Vehicle insurance: done; Background check: done |
| 15 | Delivery app: Go online | delivery partner | PASS | 3 s | online: {'state': {'status': 'available', 'order_id': ''}, 'offer': None, 'location': {'driver_id': '3b4f3ab1-695a-4fe7-b44f-3363e2cf101e', 'lat': 43. |
| 16 | Customer 1: sign up on the website | customer | PASS | 3 s |  |
| 17 | Customer 1: finds the new restaurant | customer | PASS | 2 s | found by search (API) and the restaurant page opens |
| 18 | Customer 1: delivery order with a tip (3 dishes, Full size), pay (test mode: Approve) | customer | PASS | 10 s | order 548ac118 placed and paid (test mode), tip $3 |
| 19 | Tablet: the order rings; Accept; Mark ready | restaurant owner | PASS | 2 s | accepted, preparing, almost ready, ready |
| 20 | Delivery app: offer, Accept, Picked up; Hand over with the customer's PIN | delivery partner | PASS | 4 s | offer accepted, picked up, handed over with PIN 2092 |
| 21 | Customer 1: Delivered; the bill checks | customer | PASS | 1 s | delivered; bill lines add to the total ($57.80) |
| 22 | Customer 2: sign up; pickup order (Paneer Tikka, Mango Lassi); pay (test mode) | customer 2 | PASS | 11 s | pickup order 2e48ed32 placed and paid (test mode) |
| 23 | Tablet: accept, Mark ready; at the counter a wrong code, then the customer's code | restaurant owner / customer 2 | PASS | 3 s | accept, ready; a wrong code refused; code 5078: handed over |
| 24 | Customer 1 reports one item missing | customer | PASS | 0 s | outcome ticket $16.96 (limit $5); ticket 263b7a1d-1239-401f-b0ae-c757bc0c162f |
| 25 | Support: the ticket; refund the item (partial); resolve | support agent | PASS | 2 s | refunded: {"id": "02636ddc-f71d-450a-bbcd-48e7f634da30", "order_id": "548ac118-38be-4d94-af30-99f3a75cbc5a", "amount": 1696, "currency": "USD", "kind" |
| 26 | Record every amount and check it against the API | finance | PASS | 1 s |  |

**Numbers (checked against the API, to the cent):**

- Order 1 bill: food $44.00, delivery $3.50, platform fee $4.40, tax $2.90, tip $3.00, discount $0, total $57.80
- Order 1 platform fee is 10.00% of food (model: 10% on delivery)
- Order 2 (pickup) bill: food $17.00, platform fee $0.99, tax $1.08, total $19.07
- Order 2 bill lines: Food $17.00; Platform fee $0.99; Idaho sales tax $1.08
- Order 2 platform fee is 5.82% of food (model: 5% on pickup; a city's minimum fee can make it more)
- Problem report (Butter Chicken missing): outcome ticket, amount $16.96, limit $5
- Expected partner offer (delivery fee + tip, 100% to the partner): $6.50
- Expected restaurant food total (0% commission): $61.00; the refund comes off the restaurant
- Restaurant week lines: food_sales $61.00, card_fees $-2.83, refunds $-16.00, disputes $0.00, carried_in $0.00, total $42.17
- Expected card fee $2.83; the statement says $2.83; refund line $-16.00 (problem report amount $16.00)
- Expected restaurant net so far: $42.17; the screen says $42.17
- Delivery partner's offer on the offer screen: `rider_pay` $6.50 (= $3.50 delivery + $3.00 tip); the partner's week-so-far shows $6.50.
- Refund: $16.96 = $16.00 Butter Chicken + $0.96 Idaho tax, charged to the restaurant; the restaurant's refund line is the food only, −$16.00.
- Restaurant's week so far: food $61.00 ($44.00 + $17.00), commission $0.00, card fee **−$2.83** (2.9% + $0.30 of each charge: $57.80 → $1.98, $19.07 → $0.85), refund −$16.00, **net $42.17**.

## Findings

No blocker in the product: every step of both cities could be done. For the round:

| # | Who | What | Status |
|---|---|---|---|
| F1 | Pricing (needs your look) | Boise's pickup platform fee is **$0.99 on $17.00 food (5.82%)**, not 5%: the city has a $0.99 minimum fee (also in round 48). Delivery is exactly 10% in both cities, Hyderabad pickup exactly 5% (₹18.00 on ₹360.00). | Not changed (pricing). Confirm the minimum is intended against "5% pickup". |
| F2 | Harness | A kitchen with no tablet heartbeat is closed to customers (by design). The rehearsal stands in for the tablet with a board poll. | Documented above. |
| F3 | Harness | A delivery partner near a kitchen is offered every order still waiting for a rider, also left-over ones of an earlier restaurant of the rehearsal; the harness passes them. | Dispatch works as designed. |
| F4 | Harness | Support's own refund of ₹399 / $16.96 went through although the customer's automatic limit is ₹100 / $5 (the limit is for the customer's own report; support agents refund past it). | As designed (R48 saw the same). |
| F5 | Admin/API | After approval, `GET /restaurants/{id}` can still show `pending_approval` for a moment (cached); the application page and the customer pages are right. | Noted, not changed. |

## Left on QA

- The rehearsal restaurants, partners and customers stay until the weekly payout run is done: an owner or partner with
  money owed cannot delete their account. Then run `rehearsal-cleanup` with `state_run=50640146484,50646983541`
  (restaurant off and hidden, customers deleted, partner offline; money records stay).
- Not in that state: the two restaurants of my dry runs ("Rehearsal Kitchen Hyderabad R57-72182", "Rehearsal Kitchen Boise
  R57-79189"), which hold a few extra test orders in the same week, and a few `r57.probe.*@example.com` customers. City ops can switch the two
  restaurants off in Incidents; their orders are test-mode.
- **Payout run:** `rehearsal-payout-hyd` (after Monday 21 December 00:00 IST) and `rehearsal-payout-boi` (after 21 December 07:00 UTC)
  with `state_run`, `period_start=2026-12-14`, `period_end=2026-12-21`: finance prepares, the country manager (a second
  admin) approves. That step was not run. The run lists every restaurant's statement of that week, including the
  extra test orders of the two dry-run restaurants above, so check the rehearsal ones by name.
