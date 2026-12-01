# Launch rehearsal, round 48 (QA)

Every role played through the real screens on QA (Railway), with real accounts made for the rehearsal:
- **Boise:** 2026-11-30, 10:40 am–12:15 pm local.
- **Hyderabad:** 2026-12-01, 7:55 am–11:10 am local (IST), after #244 was merged and deployed to QA.

**How it was driven:**
- **Website and admin console:** Playwright, a phone-sized window for customers and a desktop window for the owner
  and admins.
- **The three apps:** development builds on the Android emulator, pointed at QA's API. Each app's code came from this
  round's branch, so the fixes below were used as soon as they were written.
- **Times:** the column below is machine time (the script typing and waiting for the servers), not how long a person
  would take. A person would need several times longer.
- **Screenshots:** every screen is in `qa-artifacts/r48/rehearsal/` (`shots/` for the website and admin, `app-shots/`
  for the apps).

**Payments:**
- **Boise:** QA charges US cards through Stripe in test mode, so the customer paid with card 4242 4242 4242 4242.
- **Hyderabad:** QA's India payments are the test stand-in ("Pay (test mode)": Approve or Decline); the customers paid by UPI.
- **Payouts:** onboarding goes to Stripe Connect in test mode.

**Result:**
- **Boise:** the whole path went from sign-up to a delivered order, a pickup order and a refund. It got there only with
  five workarounds, for problems that would have stopped a real restaurant, delivery partner or customer. All five are
  fixed in this round.
- **Hyderabad:** the same path, on the merged code. It found **2 more blockers** on the restaurant tablet (orders lost
  while the owner was on another screen, and while the tablet silently couldn't reach the server), both fixed in
  #245, and 9 smaller issues (4 fixed).
- **Payout run:** the weekly run for the rehearsal week can only be prepared once the week has ended (Monday
  7 December). The preview for that week matches the orders to the cent.

## Steps: Boise

| # | Step | Role | Result | Time | Issue |
|---|---|---|---|---|---|
| 1 | Sign up on the website: Add your restaurant, the form, Create account | restaurant owner | PASS | 7 s | — |
| 2 | The emailed code; the application opens | restaurant owner | PASS (workaround) | 8 s | Leaving the page to read the email lost the code screen; the whole form had to be typed again. **Fixed.** |
| 3 | Application: business details (address, cuisines, "use my location") | restaurant owner | PASS | 19 s | — |
| 4 | Application: food permit (number, expiry, photo) | restaurant owner | PASS (workaround) | 12 s | QA's US market didn't ask for the permit at all: its countries predate R39, and no admin screen can turn the setting on. Turned on through the admin API. |
| 5 | Application: tax and bank | restaurant owner | PASS | 9 s | Marked done without any tax ID; nothing in the application asks for the EIN. |
| 6 | Admin reviews the application; approves the food permit | city ops | PASS | 9 s | The documents list said the permit was "not collected" right above the submitted permit. **Fixed.** |
| 7 | Tablet: sign in; the application's menu step | restaurant owner | PASS (after fix) | 67 s | **Blocker:** no screen let a restaurant add its menu before approval, and approval needs 5 dishes. **Fixed:** Set up your menu. |
| 8 | Tablet: 3 categories, 8 dishes | restaurant owner | PASS | 7 min | The keyboard covers the whole Categories sheet on a landscape tablet. |
| 9 | Tablet: an option group; one dish served 07:00–11:00; opening hours | restaurant owner | PASS (after fix) | 3 min | **Blocker:** no screen set opening hours. **Fixed:** Edit hours. A US menu showed every dish as non-veg. **Fixed** on the tablet. |
| 10 | Tablet: a dish photo (picker, preview, save) | restaurant owner | PASS | 104 s | The preview and the website show non-veg marks on US dishes. |
| 11 | Admin approves and switches it live | city ops | PASS | 13 s | Approved with "Bank account: pending". |
| 12 | Tablet: Orders; Pickup on | restaurant owner | PASS | 43 s | A red "customers couldn't order … this tablet wasn't connected" for a time before the restaurant was live. |
| 13 | Delivery app: sign up (phone, code, name, city, date of birth, car) | delivery partner | PASS | 140 s | "Phone and identity: Verified" when only the phone was checked; "we'll let you know by SMS" though production sends no SMS. |
| 14 | Delivery app: licence and insurance photos, Send for review | delivery partner | PASS (after fix) | 4 min | **Blocker:** every upload failed ("Unsupported FormDataPart implementation"). **Fixed.** |
| 15 | Delivery app: payout account (Stripe test mode) | delivery partner | **FAIL on QA** | 58 s | **Blocker:** a partner who signed up by phone has no email, and Stripe needs one. The app said "check your connection". **Fixed** in this round (the app asks for an email); on QA after deploy. |
| 16 | Admin reviews the partner's documents; approves each | country manager | PASS | 14 s | City ops saw the documents with no Approve buttons and no reason why. |
| 17 | Delivery app: approved; Go online in Boise | delivery partner | PASS | 70 s | — |
| 18 | Customer: sign up on the website with +1 208 555 0650 | customer | PASS | 11 s | — |
| 19 | Customer: finds the new restaurant by search | customer | PASS | 9 s | The Boise FAQ ($3.50 delivery, 10% fee) disagrees with the "real Boise bill" beside it, captioned "priced with today's rules". |
| 20 | Customer: Butter Chicken (Size: Full) and Samosa Chaat | customer | PASS | 11 s | — |
| 21 | Customer: delivery address | customer | PASS (2 workarounds) | 44 s | Three problems, below (the address control, street search and the ZIP). **Fixed.** |
| 22 | Customer: pay $39.15 with a $3.00 tip (card 4242) | customer | PASS | 24 s | — |
| 23 | Tablet: the order rings; Accept; Mark ready | restaurant owner | PASS | 42 s | The order card names the customer "BhojanGo". |
| 24 | Delivery app: online; the waiting order is offered ($6.50); Accept; Picked up | delivery partner | PASS | 60 s | The drop-off says "Near Apt 4"; "$195.00/hr" for a 2-minute trip. |
| 25 | Delivery app: Hand over with the customer's PIN; Complete delivery | delivery partner | PASS | 43 s | — |
| 26 | Customer: Delivered; the receipt | customer | PASS | 11 s | — |
| 27 | Second customer: sign up; Paneer Tikka and Mango Lassi; Pickup | second customer | PASS | 8 s | — |
| 28 | Second customer: pay $18.01 (card 4242) | second customer | PASS (workaround) | 33 s | **Blocker:** paying for pickup crashed ("Cannot read properties of null") for a customer who had never set a location. **Fixed.** |
| 29 | Tablet: accept, Mark ready; at the counter a wrong code, then the customer's code | restaurant owner, second customer | PASS | 87 s | After pickup the customer's page says "Delivered" and asks about "the delivery". |
| 30 | Customer reports Samosa Chaat missing | customer | PASS | 15 s | — ($7.95 is over Boise's $5.00 automatic limit, so support checks it.) |
| 31 | Support: the ticket; refund the item (charged to the restaurant); resolve | city ops | PASS | 14 s | — |
| 32 | The restaurant's statement for the week shows the refund | finance | PASS (preview) | 5 s | The run waits for the week to end (Monday 7 December). Admin Finance has no screen for the preview. |

**Numbers checked against the API:**
- **Bill:**
  - Lines: $28.00 food, $3.50 delivery, $2.80 platform fee, $1.85 Idaho tax (6% of food and fee), $3.00 tip.
  - Total: **$39.15**.
- **Delivery partner's offer:** $3.50 + $3.00 = **$6.50**.
- **Pickup bill:** $16.00 food, $0.99 fee, $1.02 tax, total **$18.01**.
- **Refund:** $7.50 + $0.45 tax = **$7.95**.
- **Restaurant's week:**

  | Order | Food | Card fee (2.9% + $0.30 of the whole charge) | Refund | Net |
  |---|---|---|---|---|
  | Delivery, charged $39.15 | $28.00 | −$1.44 | −$7.50 (Samosa Chaat missing; the restaurant's) | **$19.06** |
  | Pickup, charged $18.01 | $16.00 | −$0.82 | — | **$15.18** |
  | **Week** | | | | **$34.24** |

- **Delivery partner's week:** $6.50.

## Where a real owner, partner or customer would get stuck

**Blockers: nobody gets through without help.** Each is fixed in this round, with a test.

| # | Who | What happened | Fix (this round) |
|---|---|---|---|
| B1 | Restaurant | A new restaurant could add its menu nowhere: the tablet showed only the application before approval, the admin console has no menu editor, and approval needs 5 dishes. The application said "with your BhojanGo account manager". | The application's menu step has **Set up your menu**, which opens the tablet's menu editor before go-live (Menu only, "Back to your application"). The website and tablet say so in all 8 languages. Test: `r48-menu-before-live-us`. |
| B2 | Restaurant | No screen set opening hours (only the API). A new restaurant had none, so it would take orders whenever the city delivers (08:00–23:00). | **Edit hours** on Menu & store: each day open or closed, one or two time ranges, "Same as Monday, every day". Test: `r48-hours-us/-in`. |
| B3 | Delivery partner | Every photo upload from the Delivery app failed ("Unsupported FormDataPart implementation"), so no licence or insurance could be sent. The customer app's problem photos had the same bug. Round 39 had fixed it in the restaurant app only, and the delivery app's "upload" test only opened the sheet. | One upload helper in `mobile-core` for all three apps. The test row now really uploads: `r48-documents-in`. |
| B4 | Delivery partner | Payout set-up failed for anyone who signed up with a phone number (no email): Stripe requires a contact email. The app said "check your connection". | The API answers `EMAIL_NEEDED`. The Payouts screen asks for an email and passes it to Stripe, and other errors show the real reason. Integration test `test_a_delivery_partner_without_an_email_gives_one_for_stripe`. |
| B5 | US customer | A new customer without a saved address couldn't pay. An area has no ZIP, Stripe Tax needs one, and Pay never enabled. Seed customers have saved addresses, so no test saw it. | The website's checkout asks for the ZIP (US). The app's cart asks for the street and ZIP when its place has none. Tests: `new-customer-zip`, `r48-bag-address-us`. |
| B6 | Customer | Paying for pickup crashed for a customer who had never set a location. | No delivery address is built for pickup. Test: `new-customer-pickup`. |
| B7 | Customer, on a phone | Checkout said "set your address at the top of the page", but nothing at the top of a phone checkout sets it. The city and restaurant pages have none either; only Home does. | The checkout has its own **Set your delivery address**. |

**Smaller problems: confusing, or a workaround needed.**

| # | Who | What | Status |
|---|---|---|---|
| S1 | Owner | Leaving the page to read the email lost the code screen. | **Fixed:** the tab remembers the email; Send a new code goes back to the form when the details are gone. |
| S2 | Customer | "Enter your delivery address" refused a street ("No area by that name"): it takes areas and cities, and the street comes at checkout. | **Fixed (R49):** street search (OpenStreetMap's, within its policy; no paid API): the street, in its delivery area, fills the street and ZIP. |
| S3 | Owner | The "real Boise bill" on Add your restaurant came from an order with a restaurant's own 15% commission, beside "Commission: 0%". | **Fixed (R49):** a recent order's cart priced now with today's rules ("A real Boise order at today's prices"). |
| S4 | Admin | The application's documents said "food permit: not collected" above the submitted permit. | **Fixed.** |
| S5 | Owner (US) | Every US dish is saved as non-veg (no switch outside India). The tablet list, the photo preview and the website showed the red non-veg mark (Paneer Tikka, Chana Masala). | **Fixed (R49):** no veg / non-veg value is sent where the market doesn't use the marks (API, website, app, tablet preview). |
| S6 | Owner | Landscape tablet: the keyboard covers the whole Categories sheet. | **Fixed (R49):** with the keyboard up the sheet sits above it; Save stays in sight. |
| S7 | Owner | Red "Customers couldn't order from 10:42 to 10:59: this tablet wasn't connected" for a time before the restaurant was live or open. | **Fixed (R49):** the note counts only time after go-live (`restaurants.live_since`) and inside opening and delivery hours. |
| S8 | Owner | The order card names the customer "BhojanGo" (phone sign-ups have no name). | **Fixed (R49):** the name, or "Customer ···1234". |
| S9 | Partner | Checklist: "Phone and identity: Verified" (only the phone is checked); "we'll let you know by SMS" (production sends none). | **Fixed (R49):** "Phone number: Verified"; "the result shows here" (no SMS is sent). |
| S10 | Partner | Offer: "Near Apt 4" (the flat number, not the area); "$195.00/hr" on a 2-minute trip. | **Fixed (R49):** the area or the street's name, never the flat; no hourly rate on trips under 10 minutes. |
| S11 | Admin | City ops sees the partner's documents but no Approve button, and no reason (country managers approve). | **Fixed (R49):** where an admin can't approve, the page says who can. |
| S12 | Admin | Approved with "Bank account: pending"; no tax ID (EIN) is collected anywhere. | Decision for Srini (Stripe collects it at onboarding in live mode). |
| S13 | Admin | No screen turns on "food permit required" for a country. QA's US market lacked it. | **Fixed (R49):** Markets has a Food permit switch for the country and each state. |
| S14 | Customer | After pickup: "Delivered. Enjoy your meal." and "How were the food and the delivery?". | **Fixed (R49):** "Picked up. Enjoy your meal." and "How was the food?". |
| S15 | Finance | The weekly run can't be prepared before the week ends, and admin Finance has no week-so-far preview. | **Preview fixed (R49):** "Week so far · Not final" in admin Finance and on the tablet. The run itself: Monday 7 December. |

## Hyderabad

Run on QA on 2026-12-01 (IST) on the merged code (#244). Owner `r48.owner.hyd@example.com` (+91 90000 06481),
"Rehearsal Kitchen Hyderabad R48", Jubilee Hills; delivery partner Ravi Rehearsal (+91 90000 06491, motorcycle);
customers +91 90000 06501 (delivery) and +91 90000 06502 (pickup).

| # | Step | Role | Result | Time | Issue |
|---|---|---|---|---|---|
| 1 | Sign up on the website; the emailed code; the application opens | restaurant owner | PASS | 8 s | — (the code screen now survives leaving the page) |
| 2 | Application: business details | restaurant owner | PASS | 10 s | — |
| 3 | Application: FSSAI licence (14 digits, expiry, certificate) | restaurant owner | PASS | 11 s | — |
| 4 | Application: GSTIN and bank | restaurant owner | PASS | 15 s | "Check the GSTIN: 15 characters…" shows in the error style before anything is typed. |
| 5 | Tablet: sign in; Set up your menu | restaurant owner | PASS | 95 s | — |
| 6 | Tablet: 3 categories, 8 dishes (veg / non-veg) | restaurant owner | PASS | 10 min | — |
| 7 | Tablet: option group (Size: Half / Full +₹60); Masala Dosa served 07:00–11:00; opening hours 11:00–22:00 | restaurant owner | PASS | 4 min | Back from the menu, the application still said "0 of at least 5 dishes" with 8 saved. **Fixed** (it reloads). |
| 8 | Tablet: a dish photo (Paneer 65) | restaurant owner | PASS | 115 s | Android's crop screen stayed blank for one gallery photo (Back and a second pick worked; the system's screen, not ours). |
| 9 | Admin approves and switches it live (FSSAI certificate, GSTIN, bank shown) | city ops | PASS | 11 s | India's city ops saw the US "Food permits to review" box, naming Boise's health district. **Fixed.** PAN: "not collected in the application". |
| 10 | Tablet: Orders; Pickup on | restaurant owner | PASS | 44 s | — |
| 11 | Delivery app: sign up (phone, code, name, Hyderabad, motorcycle) | delivery partner | PASS | 129 s | — |
| 12 | Delivery app: licence and insurance photos (the R48 upload fix, on QA) | delivery partner | PASS | 109 s | — |
| 13 | Delivery app: payout account | delivery partner | PASS | 63 s | READY at once, with no bank or UPI details asked: QA's India payout provider is a stand-in. |
| 14 | Admin approves the licence, insurance and background check | country manager | PASS | 14 s | — |
| 15 | Delivery app: Go online in Hyderabad | delivery partner | PASS | 48 s | — |
| 16 | Customer: sign up with +91 90000 06501; finds the restaurant by search | customer | PASS | 26 s | It showed "Closed · opens 11:00 am": the owner's breakfast dish (07:00–11:00) could never be ordered. |
| 17 | Tablet: opening hours changed to 07:00–23:00 | restaurant owner | PASS (workaround) | 3 min | No warning that a dish's hours fall outside the opening hours. The keyboard covers Save on the hours sheet. |
| 18 | Customer: Hyderabadi Chicken Dum Biryani (Size: Full) and Masala Dosa | customer | PASS | 11 s | — |
| 19 | Customer: checkout's own "Set your delivery address" (Jubilee Hills, flat), ₹20 tip | customer | PASS | 20 s | — (the R48 checkout fix, on QA) |
| 20 | Customer: pay ₹662.76 by UPI | customer | PASS | 23 s | — |
| 21 | Tablet: the order rings; Accept; Mark ready | restaurant owner | **PASS on the third order** | 200 s | **Blocker B8:** the first order was cancelled after 3 minutes unanswered: the tablet was on Menu & store, and a small dot on Orders was the only sign. **Blocker B9:** the second was cancelled because every request from the tablet timed out while its socket kept answering, so neither the tablet nor the server noticed. Both **fixed** in #245. |
| 22 | Delivery app: the offer (₹50.00); Accept; Picked up | delivery partner | PASS | 109 s | — |
| 23 | Delivery app: Hand over with the customer's PIN | delivery partner | PASS | 74 s | — |
| 24 | Customer: Delivered; the receipt (₹662.76) | customer | PASS | 20 s | — |
| 25 | Second customer: sign up; Paneer Butter Masala and Filter Coffee; Pickup; pay ₹377.06 by UPI (never set a location) | second customer | PASS | 39 s | — (the R48 pickup fix, on QA) |
| 26 | Tablet on Menu & store: the new bar after 4 s; tap; Accept; Mark ready; a wrong code refused; code 4613: handed over | restaurant owner, second customer | PASS | 87 s | The pickup card said "Delivery · paid" above "CUSTOMER PICKUP". **Fixed.** |
| 27 | Customer reports Masala Dosa missing | customer | PASS | 20 s | — (₹126 is over the ₹100 automatic limit, so support checks it) |
| 28 | Support: the ticket; refund the item (charged to the restaurant); resolve | city ops | PASS | 32 s | — |
| 29 | The restaurant's week (payout preview) | finance | PASS (preview) | 5 s | The run waits for the week's end. TDS 0% and no GST TCS: confirm with the accountant before India launch. |

**Retries, not counted above:**
- Two admin sign-ins failed because the same authenticator code was used twice in one 30-second window.
- Several page loads timed out from the test machine, while QA answered in 0.1–0.4 s at the same time.
- Three more test orders were lost to the test set-up: the tablet still ran JavaScript from before the fix, and one
  check was too slow.
- Each lost order was a test-mode order and was refunded automatically.

**Numbers checked against the API:**
- **Bill:** ₹520.00 food (biryani Full ₹400 + dosa ₹120), ₹30.00 delivery, ₹52.00 platform fee, ₹26.00 GST on food
  (5%), ₹14.76 GST on fees (18% of ₹82), ₹20.00 tip: **₹662.76**.
- **Delivery partner's offer:** ₹30.00 + ₹20.00 tip = **₹50.00**.
- **Pickup bill:** ₹340.00 food, ₹17.00 fee, ₹17.00 GST on food, ₹3.06 GST on the fee: **₹377.06**.
- **Refund:** ₹120.00 + 5% GST = **₹126.00**.
- **Restaurant's week (preview):** ₹520.00 + ₹340.00 food − ₹120.00 refunded dosa = **₹740.00**. There's no commission
  (0%) and no card fee on UPI; the GST goes to the government, not the restaurant. Saved as
  `qa-artifacts/r48/rehearsal/in-payout-preview.json`.

**New blockers (Hyderabad):**

| # | Who | What happened | Fix |
|---|---|---|---|
| B8 | Restaurant | A new order rang while the owner was on Menu & store. The only sign on that screen was a 10-pixel dot on Orders, and the order was cancelled unanswered after 3 minutes. | A red bar across every kitchen screen, "New order waiting: tap here to accept it" (8 languages), opening Orders. Seen working on the tablet: the bar 4 s after payment (`app-shots/in-d3-01-bar-on-menu.png`). #245 |
| B9 | Restaurant | For about 25 minutes every request from the tablet timed out, while its realtime socket kept answering pings. The tablet counted itself connected, so no "Not receiving orders" banner. The server counted it connected too, so it kept taking orders, and one was cancelled unanswered. A restart fixed it. The cause wasn't proven (it began around QA's redeploy). | The tablet is offline when no board update has succeeded for 45 s, whatever the socket says (`liveness.test.ts`). #245. **Round 49:** the server should also pause a restaurant whose tablet answers pings but stopped fetching orders. **Server side fixed (R49):** such a restaurant is paused ("Restaurant temporarily unavailable"), city ops are alerted, and 2 good fetches resume it. |

**New smaller issues (Hyderabad):**

| # | Who | What | Status |
|---|---|---|---|
| S16 | Owner | Back from the menu, the application said "0 of at least 5 dishes" with 8 saved. | **Fixed:** it reloads on return. |
| S17 | Admin | India's city ops saw the US "Food permits to review" box, with Boise's health district. | **Fixed:** only for markets that ask for the permit. |
| S18 | Owner | A dish served at hours when the restaurant is closed (Masala Dosa 07:00–11:00, opening 11:00) gets no warning. | **Fixed (R49):** a warning on the dish, its editor and Edit hours. |
| S19 | Owner | On the opening-hours sheet the keyboard covers Save (like S6). | **Fixed (R49)**, with S6. |
| S20 | Owner | The GST step shows "Check the GSTIN…" in the error style before anything is typed. | **Fixed (R49):** a grey hint until the field is left. |
| S21 | Owner | The pickup card said "Delivery · paid". | **Fixed.** |
| S22 | Partner (India) | QA's India payouts are READY with no bank or UPI details. | Production India needs a real payout provider and its onboarding (Srini: choose one). |
| S23 | Admin (India) | PAN is "not collected in the application". | **Prepared (R49):** the application asks for the PAN; admin shows it. TDS stays off until the accountant confirms. |
| S24 | Finance (India) | TDS 0% and no GST TCS on the restaurant's statement. | **Prepared (R49):** the TDS rule (0% now, ready for 0.1%) with a higher rate without a PAN (only when TDS is on). TCS: accountant. |

## Clean-up

Done on QA on 2026-12-01 with the apps' own features:
- **Customers:** the four rehearsal customers (Boise and Hyderabad, delivery and pickup) deleted their accounts
  (Account › Profile › Delete my account); each was signed out everywhere.
- **Restaurants:** city ops paused both rehearsal restaurants (Incidents › Pause a restaurant: "Closed for now"); the
  website shows them closed.
- **Delivery partners:** Ravi (Hyderabad) went offline in the app. The Boise partner was still "available" from the
  day before (S25) and was taken offline with the call the app's Go offline button makes.
- **Unpaid orders:** the two Boise orders left unpaid cancelled themselves (`payment_timeout`).
- **Not yet:** the owner and partner accounts can't be deleted while a payout is owed (`MONEY_OWED`). They go after
  the rehearsal week's payout run on Monday 7 December (round 49).

| # | Who | What | Status |
|---|---|---|---|
| S25 | Delivery partner | The Boise partner stayed "available" for about 9 hours after closing the app, with no location: the server never times out a silent partner, so an order could be offered to someone who isn't there. | **Fixed (R49):** offline after the city's limit (default 5 minutes) without a location, with a push. |
