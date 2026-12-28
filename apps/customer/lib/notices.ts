// What the out-of-area and payment-failed screens say (R27), as pure functions.
// No React Native here: test/notices.test.ts runs them with `node --test`.

/** The drop point as the out-of-area screen knows it (lib/where.ts DropPoint). */
export interface PointLike {
  label?: string | null;
  city?: string | null;
}

/**
 * The place the out-of-area screen may name ("We're not in <place> yet"): only when
 * GET /markets/locate said this very point is outside every delivery zone. A point
 * inside a zone (a served neighbourhood), one not located yet, or no point at all (the
 * screen opened by a link) gets the generic "your area" wording: never a served
 * neighbourhood. The most specific name wins: "Home · <area>" -> "<area>".
 */
export function outOfAreaPlace(point: PointLike | null | undefined,
                               market: { serviceable?: boolean | null } | null | undefined): string | null {
  if (!point || market?.serviceable !== false) return null;
  const label = (point.label ?? "").trim();
  return label.split("· ")[1]?.trim() || label || point.city?.trim() || null;
}

/**
 * What a payment's status means for the customer:
 * - "paid": it went through (a partial refund later still counts);
 * - "failed": it didn't (the payment-failed screen: not charged, try again);
 * - "cancelled": the order was cancelled after a payment that went through (say the kitchen
 *   went offline meanwhile) and the money refunded. The order's own page says so; the
 *   payment-failed screen would wrongly say "your bank declined, you have not been charged";
 * - "pending": not settled yet.
 */
export function payOutcome(s: { payment_status?: string | null; order_status?: string | null }):
    "paid" | "failed" | "cancelled" | "pending" {
  if (s.payment_status === "succeeded" || s.payment_status === "partially_refunded") return "paid";
  if (s.payment_status === "failed") return "failed";
  if (s.order_status === "cancelled" || s.payment_status === "refunded") return "cancelled"; // charged, then refunded
  return "pending";
}

export type PayFailedKey = "checkout.bank_not_confirmed" | "app.payment_failed.declined_upi" | "app.payment_failed.declined_card" | "app.payment_failed.declined_any";

/**
 * The one sentence on the payment-failed screen: what the payment provider said on
 * the last try (it replaces ours, so the same news isn't told twice), else why
 * the bank stopped it, else the method's usual wording. The "not charged" note follows it.
 * R71: Razorpay Checkout lets the person pick the method (card, UPI, wallet...) inside it, so the app
 * doesn't know which one failed: a neutral "Your payment was declined." there.
 */
export function payFailedLine(o: { error?: string | null; reason?: string | null; method?: string | null; provider?: string | null }):
    { text: string } | { key: PayFailedKey } {
  if (o.error && o.error.trim()) return { text: o.error.trim() };
  if (o.reason === "authentication") return { key: "checkout.bank_not_confirmed" };
  if (o.provider === "razorpay") return { key: "app.payment_failed.declined_any" };
  return { key: o.method === "upi" ? "app.payment_failed.declined_upi" : "app.payment_failed.declined_card" };
}
