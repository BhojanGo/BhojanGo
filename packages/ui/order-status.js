// R44: an order's status as the tracking screens show it (website and customer app). An order only moves forward, so
// of the status the API returned and the one the live socket last said, the screen shows the later one.
//
// R44 bug (customer app, round 44's run): realtime sends "eta_update" with the status it computed the ETA for; one for
// "preparing" arrived after "ready", and the socket's status always won over the order's, so a ready pickup order showed
// "Ready in about 20 min" and "Cooking" next to its pickup code until the next socket message.

/** The order of an order's life; cancelled (and pending_payment's end) are handled separately. */
export const STATUS_STEPS = ["pending_payment", "placed", "accepted", "preparing", "almost_ready", "ready", "picked_up", "delivered"];

/** Where a status is in the order's life (-1 if unknown). */
export function statusStep(status) {
  return STATUS_STEPS.indexOf(status ?? "");
}

/**
 * The status to show: cancelled wins; otherwise the later of the order's (API) and the live one. Unknown live values
 * never replace a known order status.
 */
export function shownStatus(orderStatus, liveStatus) {
  if (orderStatus === "cancelled" || liveStatus === "cancelled") return "cancelled";
  if (!liveStatus) return orderStatus ?? "placed";
  if (!orderStatus) return liveStatus;
  return statusStep(liveStatus) > statusStep(orderStatus) ? liveStatus : orderStatus;
}

/**
 * The order to keep when a GET /orders/{id} answer arrives: never an older copy of the order. A refresh that started
 * before the customer cancelled can come back after the cancel's own answer (website e2e, 19 Dec: the track page
 * showed "25 min" again after "Yes, cancel order"); orders only move forward, so the later status wins and cancelled
 * stays cancelled.
 */
export function laterOrder(current, incoming) {
  if (!current || !incoming) return incoming ?? current ?? null;
  if (current.status === "cancelled" && incoming.status !== "cancelled") return current;
  if (incoming.status === "cancelled") return incoming;
  return statusStep(incoming.status) < statusStep(current.status) ? current : incoming;
}

/** The live status after a socket message: never backwards (a late message for an earlier step is ignored). */
export function nextLiveStatus(current, incoming) {
  if (!incoming) return current ?? null;
  if (!current || incoming === "cancelled") return incoming;
  if (current === "cancelled") return current;
  return statusStep(incoming) >= statusStep(current) ? incoming : current;
}

/**
 * R54 (the r53 review): the words a customer sees for an order's state (account.status.*). A delivery order never
 * shows a restaurant-side status: "ready" (food on the counter) is "Waiting for your delivery partner" for a
 * delivery and "Ready to collect" for a pickup; a collected pickup is "Collected", not "Delivered".
 */
export function customerStatusKey(status, fulfillment) {
  const pickup = fulfillment === "pickup";
  if (status === "ready") return pickup ? "account.status.ready_pickup" : "account.status.ready_delivery";
  if (status === "delivered" && pickup) return "account.status.collected";
  return `account.status.${status ?? "placed"}`;
}

/**
 * R55 (the r54 review): the tracking step list, the same on the website and in the customer app. Each step is one real
 * status; the current step is the order's status, earlier steps are done, later ones are to come.
 *   delivery: Placed → Accepted → Preparing → Waiting for delivery partner → Picked up → On the way → Delivered
 *   pickup:   Placed → Accepted → Preparing → Ready for pickup → Picked up
 * "Picked up" is only done once the partner (or, for a pickup, the counter) confirmed it: status picked_up (delivered for
 * a pickup). While a delivery is picked_up it is on its way, so "On the way" is the current step. A delivered order has
 * every step done. Labels are i18n keys (track.steps.*); `at` is the status that stamps the step's time. R59: with a partner
 * `assigned`, the "Waiting for delivery partner" step reads "Partner on the way to restaurant" once a partner is assigned.
 */
const DELIVERY_TRACK = [
  { key: "placed", states: ["pending_payment", "placed"], at: "placed" },
  { key: "accepted", states: ["accepted"], at: "accepted" },
  { key: "preparing", states: ["preparing", "almost_ready"], at: "preparing" },
  { key: "waiting_partner", states: ["ready"], at: "ready" },
  { key: "picked_up", states: [], at: "picked_up" },
  { key: "on_the_way", states: ["picked_up"], at: null },
  { key: "delivered", states: [], at: "delivered" },
];
const PICKUP_TRACK = [
  { key: "placed", states: ["pending_payment", "placed"], at: "placed" },
  { key: "accepted", states: ["accepted"], at: "accepted" },
  { key: "preparing", states: ["preparing", "almost_ready"], at: "preparing" },
  { key: "ready_pickup", states: ["ready"], at: "ready" },
  { key: "collected", states: [], at: "delivered" },
];

/**
 * The steps for an order: [{ key, label, state: "done" | "current" | "todo", at: ISO time | null }]. A cancelled order
 * has no steps (it shows "Cancelled" with its reason instead). `history` is the order's status_history.
 */
export function trackingSteps(status, fulfillment, history, assigned = false) {
  if (status === "cancelled") return [];
  const steps = fulfillment === "pickup" ? PICKUP_TRACK : DELIVERY_TRACK;
  const current = status === "delivered" ? steps.length : Math.max(0, steps.findIndex((s) => s.states.includes(status ?? "placed")));
  const stamp = (st) => (st && (history ?? []).find((h) => h && h.status === st)?.at) || null;
  return steps.map((s, i) => ({
    key: s.key,
    // R59: a partner who is assigned is already driving to the restaurant: that step is no longer "Waiting for delivery partner"
    label: `track.steps.${s.key === "waiting_partner" && assigned ? "partner_heading" : s.key}`,
    state: i < current ? "done" : i === current ? "current" : "todo",
    at: i <= current ? stamp(s.at) : null,
  }));
}

/**
 * R55: the cancel note, worded the same on the website and in the app. Before the kitchen accepts, until it starts
 * cooking; after it accepted, by a time (the API's `until`) and never once it's cooking.
 */
export function cancelNote(cancel) {
  if (!cancel) return null;
  return cancel.until ? ["track.cancel_until_cooking", { until: cancel.until }] : ["track.cancel_before_accept"];
}

/** R55: why an order was cancelled, in the customer's words (track.cancel_reason.*); unknown reasons read as "other". */
const CANCEL_REASONS = ["customer_cancelled", "restaurant_cancelled", "driver_not_found", "payment_failed", "item_unavailable",
  "restaurant_closed", "payment_timeout", "restaurant_no_response", "restaurant_offline", "restaurant_busy", "other"];
export function cancelReasonKey(reason) {
  return `track.cancel_reason.${CANCEL_REASONS.includes(reason) ? reason : "other"}`;
}
