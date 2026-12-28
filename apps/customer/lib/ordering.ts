// R19: when a dish can't go in the bag, and how checkout may take payment.
// Pure (no React Native): test/ordering.test.ts.

/** Why nothing can be added now: an incident pause first, then a closed kitchen, then (R27) a
 *  kitchen whose tablet isn't connected ("Not taking orders right now"). Message keys. */
export type BlockKey = "kitchen.bag_paused" | "kitchen.bag_closed_for_now" | "kitchen.not_taking_orders";

export function orderingBlock(k: { paused: boolean; closedForNow?: boolean | null; isOpen?: boolean | null; notTaking?: boolean | null }): BlockKey | null {
  if (k.paused) return "kitchen.bag_paused";
  if (k.closedForNow || k.isOpen === false) return "kitchen.bag_closed_for_now";
  if (k.notTaking) return "kitchen.not_taking_orders";
  return null;
}

/** What GET /restaurants/{id}/availability says (R27): open now, and if not, why and when orders can next come in. */
export interface Availability {
  open_now: boolean;
  /** inactive | closed_for_now | unavailable | paused | closed | closed_today | outside_delivery_hours | not_taking_orders | tablet_not_fetching */
  reason_code?: string | null;
  /** The next moment an order can be placed (inside the kitchen's hours and the city's delivery hours). */
  next_open_at?: string | null;
  /** The kitchen's city zone (IANA): times are on its clock. */
  timezone?: string | null;
  closed_for_now?: boolean;
  back_at?: string | null;
  /** Open by its hours, but its tablet isn't connected ("Not taking orders right now"). */
  not_taking_orders?: boolean;
  /** R49: of those, its tablet answers but can't fetch orders ("Restaurant temporarily unavailable"). */
  temporarily_unavailable?: boolean;
  closed_note?: string | null;
}

/** R27/R49: open by its hours but not taking orders: the tablet isn't connected, or it can't fetch its orders. */
export function notTakingKey(a: Pick<Availability, "reason_code" | "not_taking_orders" | "temporarily_unavailable"> | null | undefined,
  fallback = false): "kitchen.not_taking_orders" | "kitchen.temporarily_unavailable" | null {
  if (a?.temporarily_unavailable || a?.reason_code === "tablet_not_fetching") return "kitchen.temporarily_unavailable";
  if (a?.not_taking_orders || a?.reason_code === "not_taking_orders" || fallback) return "kitchen.not_taking_orders";
  return null;
}

/** The kitchen's closing words ("Closed · opens 6:30 am", "Deliveries start 8:00 am", "This kitchen is closed now"),
 *  or null while it takes orders. `opens` is useI18n().opens (the weekday in the app's language). */
export function closedWords(
  a: Pick<Availability, "open_now" | "reason_code" | "next_open_at" | "timezone"> | null | undefined,
  opens: (iso: string | null | undefined, zone?: string | null, keys?: { today: string; day: string }) => string | null,
  t: (key: string) => string,
): string | null {
  // no tablet, or one that can't fetch orders (R49): "Not taking orders right now" / "Restaurant temporarily unavailable"
  if (!a || a.open_now || a.reason_code === "not_taking_orders" || a.reason_code === "tablet_not_fetching") return null;
  const keys = a.reason_code === "outside_delivery_hours"
    ? { today: "kitchen.deliveries_start", day: "kitchen.deliveries_start_day" } : undefined;
  return opens(a.next_open_at, a.timezone, keys) ?? t("kitchen.bag_closed");
}

/** What GET /payments/provider said: a provider, "error" (no answer or refused), null (still asking). */
export type ProviderAnswer = "stripe" | "razorpay" | "fake" | "error" | null;

/**
 * How checkout takes the payment. Production fails closed: only a live provider the app
 * can open (Stripe PaymentSheet; Razorpay Checkout since R71, when this build has its SDK) pays; the test sheet never shows there. R28: a lookup that
 * got no answer is "retry" (Pay stays off, the button says so and asks again), never
 * "Payments aren't available in this city yet": that is only when the server's answer is
 * that the country has no provider the app can open in production.
 */
export type PayMode = "stripe" | "razorpay" | "test" | "unavailable" | "loading" | "retry";

/** R28: a provider lookup that failed is asked again after these waits (then on Retry). */
export const PROVIDER_RETRY_MS = [2000, 5000, 15000];

export function payMode(answer: ProviderAnswer, production: boolean, razorpaySdk = true): PayMode {
  if (answer === null) return "loading";
  if (answer === "stripe") return "stripe";
  if (answer === "razorpay" && razorpaySdk) return "razorpay";
  if (answer === "error") return "retry";
  if (production) return "unavailable";
  return "test"; // local and QA: the app's test sheet stands in for the provider
}

/**
 * R20: an order with nothing to pay (an app store review order in its review city: the
 * server prices it at 0 and places it as soon as it is made). No checkout opens: the
 * button places the order. Anything above zero, or no price yet, goes through payment.
 */
export function isFreeOrder(total: string | number | null | undefined): boolean {
  if (total === null || total === undefined || total === "") return false;
  const n = Number(total);
  return Number.isFinite(n) && Math.abs(n) < 0.005;
}

/**
 * R28: a bag holds one kitchen. Adding from another kitchen while the bag has dishes asks first:
 * this is the kitchen whose bag would be cleared (its name), or null when nothing would be lost
 * (an empty bag, or the same kitchen).
 */
export function bagConflict(bag: { restaurantId: string | null; restaurantName: string | null; lines: readonly unknown[] },
  restaurantId: string): string | null {
  if (!bag.lines.length || !bag.restaurantId || bag.restaurantId === restaurantId) return null;
  return bag.restaurantName ?? "";
}
