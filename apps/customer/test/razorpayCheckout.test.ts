// node --test: Razorpay Checkout's options and what its answers mean (R71, lib/razorpayCheckout.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { checkoutError, checkoutErrorText, checkoutOptions, confirmPollMs, isRazorpayCheckout } from "../lib/razorpayCheckout.ts";

const C = {
  sdk: "razorpay_checkout", key_id: "rzp_test_x", order_id: "order_abc", amount: 37100, currency: "INR", name: "BhojanGo",
  prefill: { name: "Priya", email: "", contact: "+919000000102" },
  method: { upi: true, card: true, wallet: false, netbanking: true },
} as const;

test("only the server's razorpay_checkout with a key, an order and a whole-paise amount opens Checkout", () => {
  assert.equal(isRazorpayCheckout(C), true);
  assert.equal(isRazorpayCheckout({ ...C, sdk: "fake" }), false);
  assert.equal(isRazorpayCheckout({ ...C, order_id: "" }), false);
  assert.equal(isRazorpayCheckout({ ...C, amount: 371.5 }), false);
  assert.equal(isRazorpayCheckout(null), false);
});

test("Checkout gets exactly the server's order and amount (paise), the market's methods, no empty prefill", () => {
  const o = checkoutOptions(C, { description: "Banjara Dosa Co." });
  assert.equal(o.key, "rzp_test_x");
  assert.equal(o.order_id, "order_abc");
  assert.equal(o.amount, 37100);
  assert.equal(o.currency, "INR");
  assert.deepEqual(o.prefill, { name: "Priya", contact: "+919000000102" });
  assert.deepEqual(o.method, C.method);
  assert.equal(o.description, "Banjara Dosa Co.");
  assert.equal("method" in checkoutOptions({ ...C, method: { upi: false, card: false } }), false); // none listed: Razorpay's choice
});

test("closing Checkout is a cancel; an attempted payment goes to the server; nothing attempted is an error", () => {
  assert.equal(checkoutError({ code: 0, description: "Payment Cancelled" }), "cancelled");
  assert.equal(checkoutError({ code: 2, description: JSON.stringify({ error: { reason: "payment_cancelled" } }) }), "cancelled");
  const failed = { code: 2, description: JSON.stringify({ error: { code: "BAD_REQUEST_ERROR", description: "Payment failed", metadata: { payment_id: "pay_Q1w2E3r4T5y6U7" } } }) };
  assert.equal(checkoutError(failed), "tried");
  assert.equal(checkoutError({ code: 2, description: "Network error" }), "error");
  assert.equal(checkoutError(undefined), "error");
});

test("Razorpay's words, never a code", () => {
  assert.equal(checkoutErrorText({ description: JSON.stringify({ error: { description: "Your bank is down." } }) }), "Your bank is down.");
  assert.equal(checkoutErrorText({ description: "BAD_REQUEST_ERROR" }), "");
  assert.equal(checkoutErrorText({ description: "{broken" }), "");
});

test("a pending payment is asked about every 1 s, then 3 s, then 10 s: never given up", () => {
  assert.equal(confirmPollMs(0), 1000);
  assert.equal(confirmPollMs(45_000), 3000);
  assert.equal(confirmPollMs(10 * 60_000), 10_000);
});
