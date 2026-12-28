// What Razorpay Checkout (react-native-razorpay, the official SDK: UPI apps, UPI ID,
// cards, netbanking, wallets) is opened with, from POST /payments/initiate's
// `checkout` (sdk "razorpay_checkout", the same options the website's pay.ts opens
// checkout.js with), and what its answer means. Pure: no React Native, so node --test
// can check it.
//
// R71: the app never decides a payment went through. Whatever Checkout says, the
// order is placed (or the payment marked failed) by Razorpay's webhook on the server;
// the app then reads the payment's status from the server.

export interface RazorpayCheckout {
  sdk: "razorpay_checkout";
  key_id: string;
  order_id: string;
  amount: number; // paise
  currency: string;
  name?: string;
  prefill?: { name?: string; email?: string; contact?: string };
  method?: { upi?: boolean; card?: boolean; wallet?: boolean; netbanking?: boolean };
}

export function isRazorpayCheckout(c: unknown): c is RazorpayCheckout {
  const x = c as Partial<RazorpayCheckout> | null;
  return !!x && x.sdk === "razorpay_checkout" && !!x.key_id && !!x.order_id && Number.isInteger(x.amount) && (x.amount ?? 0) > 0;
}

/** The options react-native-razorpay's open() takes (Razorpay's standard checkout options). */
export function checkoutOptions(c: RazorpayCheckout, opts: { description?: string; color?: string } = {}) {
  const prefill = Object.fromEntries(Object.entries(c.prefill ?? {}).filter(([, v]) => typeof v === "string" && v.trim()));
  // Only the methods the market allows (Markets: payment_methods); none listed: Razorpay's own choice.
  const method = c.method && Object.values(c.method).some(Boolean) ? c.method : undefined;
  return {
    key: c.key_id,
    order_id: c.order_id,
    amount: c.amount,
    currency: c.currency,
    name: c.name || "BhojanGo",
    ...(opts.description ? { description: opts.description } : {}),
    prefill,
    ...(method ? { method } : {}),
    ...(opts.color ? { theme: { color: opts.color } } : {}), // the brand's peacock (lib/pay.ts passes color.peacock)
    retry: { enabled: true }, // a failed try can be retried inside the sheet, as on the website
  };
}

/** Android Checkout.PAYMENT_CANCELED: the person closed the sheet (back button, "x"). */
const PAYMENT_CANCELED = 0;

/**
 * What Checkout's error means (R71):
 * - "cancelled": closed without paying (back button, "x"): stay on the bag;
 * - "tried": a payment was attempted (Razorpay's error names its pay_ id): only the server's status,
 *   set by Razorpay's webhook, says whether it failed (a UPI request can still be approved late);
 * - "error": nothing was attempted (a network error, Checkout didn't load): say so on the bag.
 * Android puts Razorpay's JSON error inside `description` as a string; both shapes are read.
 */
export function checkoutError(e: unknown): "cancelled" | "tried" | "error" {
  const x = (e ?? {}) as { code?: unknown };
  const all = JSON.stringify(e ?? {}).toLowerCase();
  if (x.code === PAYMENT_CANCELED || /payment_cancelled|cancelled by user|canceled by user/.test(all)) return "cancelled";
  if (/pay_[a-z0-9]{8,}/.test(all)) return "tried";
  return "error";
}

/** Razorpay's own words for an error (shown on the bag when nothing was attempted), or "". */
export function checkoutErrorText(e: unknown): string {
  const x = (e ?? {}) as { description?: unknown; error?: { description?: unknown } };
  let d: unknown = x.error?.description ?? x.description;
  if (typeof d === "string" && d.trim().startsWith("{")) {
    try {
      d = (JSON.parse(d) as { error?: { description?: unknown } }).error?.description;
    } catch {
      d = "";
    }
  }
  return typeof d === "string" && !/^[a-z0-9_.:-]+$/i.test(d.trim()) ? d.trim() : "";
}

/**
 * How often to ask the server about a payment still pending (R71): every second for the first
 * 30 s (the Pay button spins), then every 3 s, then every 10 s after two minutes, while the
 * "Still confirming your payment" screen is open. Never "declined" until the provider says so.
 */
export function confirmPollMs(elapsedMs: number): number {
  if (elapsedMs < 30_000) return 1000;
  if (elapsedMs < 120_000) return 3000;
  return 10_000;
}
