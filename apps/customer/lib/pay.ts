// Paying for an order. GET /payments/provider says which checkout the server
// uses for the order's country:
// * "stripe" (a country whose server has Stripe keys): Stripe PaymentSheet (cards,
//   Google Pay, Apple Pay once configured; 3-D Secure inside the sheet). The order
//   is placed by Stripe's webhook; the app then waits for it.
// * "razorpay" (a market with Razorpay keys, R71): Razorpay Checkout (react-native-razorpay:
//   UPI apps, UPI ID, cards, netbanking, wallets). Razorpay's webhook places the order;
//   the app never calls the payment paid itself, it waits for the server.
// * otherwise (no live keys for that country, local): the app's own test
//   sheet, standing in for the provider; the chosen outcome travels as the
//   payment method id.
import { api, color, radius, space, unwrap } from "@bhojango/mobile-core";

import { payOutcome } from "./notices";
import { checkoutError, checkoutErrorText, checkoutOptions, isRazorpayCheckout } from "./razorpayCheckout";
import { isStripeCheckout, sheetParams } from "./stripeSheet";

/** The PaymentSheet drawn in the app's theme (kept out of stripeSheet.ts so node --test loads that file alone). */
const SHEET_APPEARANCE = {
  font: { scale: 1 },
  colors: { primary: color.peacock, componentBorder: color.lineStrong, error: color.chiliDeep },
  shapes: { borderRadius: space[3] },
  primaryButton: { shapes: { borderRadius: radius.pill } },
};

export type PayOutcome = "approve" | "decline";
export type Provider = "stripe" | "razorpay" | "fake";

export interface PayStatus {
  order_status: string;
  payment_status: string;
  failure_reason: string | null;
  can_retry: boolean;
  price_held_until: string | null;
  amount: number;
  currency: string;
}

export async function startPayment(orderId: string, method: "upi" | "card", outcome: PayOutcome): Promise<void> {
  unwrap(await api.core.POST("/api/v1/payments/initiate", {
    body: { order_id: orderId, payment_method_type: method, payment_method_id: outcome === "decline" ? "fake_decline" : "fake_ok" },
  }));
}

/** Which checkout the server opens for this country (decided by its keys, not by the app). */
export async function paymentProvider(country: string): Promise<Provider> {
  const r = unwrap(await api.core.GET("/api/v1/payments/provider", { params: { query: { country } } }));
  return r.provider;
}

type StripeSdk = typeof import("@stripe/stripe-react-native");
let sdk: StripeSdk | null | undefined;
/** The Stripe native module, or null in a build made before it was added (rebuild the APK). */
function stripeSdk(): StripeSdk | null {
  if (sdk === undefined) {
    try {
      // eslint-disable-next-line @typescript-eslint/no-require-imports
      sdk = require("@stripe/stripe-react-native") as StripeSdk;
    } catch {
      sdk = null;
    }
  }
  return sdk;
}

export type SheetResult = { kind: "paid" } | { kind: "cancelled" } | { kind: "failed"; message: string; code?: string } | { kind: "unavailable" };

/**
 * Stripe PaymentSheet for an order waiting for payment: initiate (the server
 * creates or reuses the PaymentIntent), open the sheet, and report what the
 * customer did. "paid" means Stripe accepted it; the webhook places the order.
 */
export async function payWithStripe(orderId: string, method: "upi" | "card", who: { name?: string; email?: string; phone?: string } = {}): Promise<SheetResult> {
  const stripe = stripeSdk();
  if (!stripe) return { kind: "unavailable" };
  const init = unwrap(await api.core.POST("/api/v1/payments/initiate", { body: { order_id: orderId, payment_method_type: method } }));
  const c = init.checkout as unknown;
  if (!isStripeCheckout(c)) return { kind: "unavailable" };
  await stripe.initStripe({ publishableKey: c.publishable_key, urlScheme: "bhojango" });
  const ready = await stripe.initPaymentSheet({ ...sheetParams(c, who), appearance: SHEET_APPEARANCE });
  if (ready.error) return { kind: "failed", message: ready.error.message };
  const r = await stripe.presentPaymentSheet();
  if (!r.error) return { kind: "paid" };
  if (r.error.code === "Canceled") return { kind: "cancelled" };
  // stripeErrorCode "payment_intent_authentication_failure": the bank's 3-D Secure check failed.
  return { kind: "failed", message: r.error.message, code: r.error.stripeErrorCode ?? undefined };
}

type RazorpaySdk = { open: (options: Record<string, unknown>) => Promise<unknown> };
let rzp: RazorpaySdk | null | undefined;
/** react-native-razorpay's Checkout, or null in a build made before it was added (update the app). */
function razorpaySdk(): RazorpaySdk | null {
  if (rzp === undefined) {
    try {
      // eslint-disable-next-line @typescript-eslint/no-require-imports
      const m = require("react-native-razorpay") as { default?: RazorpaySdk } & RazorpaySdk;
      rzp = (m.default ?? m) as RazorpaySdk;
      if (typeof rzp?.open !== "function") rzp = null;
    } catch {
      rzp = null;
    }
  }
  return rzp;
}

/** The Razorpay SDK is in this build (a build before R71 has only the test sheet). */
export const hasRazorpay = () => razorpaySdk() !== null;

/**
 * Razorpay Checkout for an order waiting for payment (R71): initiate (the server creates or reuses
 * Razorpay's order for exactly the order's total, in paise), open Checkout, and report what the
 * customer did. "done" means Checkout finished or a payment was attempted: the caller then waits for
 * the server's status (Razorpay's webhook places the order or marks the payment failed). The app never
 * marks a payment paid itself (no /razorpay/verify call from the app).
 */
export type RazorpayResult = { kind: "done" } | { kind: "cancelled" } | { kind: "error"; message: string } | { kind: "unavailable" };

export async function payWithRazorpay(orderId: string, method: "upi" | "card", description?: string): Promise<RazorpayResult> {
  const sdk = razorpaySdk();
  if (!sdk) return { kind: "unavailable" };
  const init = unwrap(await api.core.POST("/api/v1/payments/initiate", { body: { order_id: orderId, payment_method_type: method } }));
  const c = init.checkout as unknown;
  if (!isRazorpayCheckout(c)) return { kind: "unavailable" };
  try {
    await sdk.open(checkoutOptions(c, { description, color: color.peacock }));
    return { kind: "done" }; // Checkout finished; never "paid" until the server says so
  } catch (e) {
    const what = checkoutError(e);
    if (what === "tried") return { kind: "done" }; // a payment was attempted: the server's status decides
    if (what === "cancelled") return { kind: "cancelled" };
    return { kind: "error", message: checkoutErrorText(e) };
  }
}

export async function paymentStatus(orderId: string): Promise<PayStatus> {
  return unwrap(await api.core.GET("/api/v1/payments/orders/{order_id}/status", { params: { path: { order_id: orderId } } })) as unknown as PayStatus;
}

/** Wait until the payment settles (the provider's webhook places or fails the order). */
export async function waitForPayment(orderId: string, timeoutMs = 30000): Promise<PayStatus> {
  const end = Date.now() + timeoutMs;
  for (;;) {
    const s = await paymentStatus(orderId);
    if (payOutcome(s) !== "pending" || Date.now() > end) return s;
    await new Promise<void>((r) => setTimeout(r, 1000));
  }
}
