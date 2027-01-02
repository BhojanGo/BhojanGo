// The admin console's data beyond Markets (P21): the overview, orders, partners,
// rider documents, dispatch, refunds, rules, finance and admins. Everything goes
// through core_api (/api/user/*) or realtime (/api/realtime/*), and every
// endpoint checks the caller's role and scope; this file only shapes the data.
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";

import { adminApi } from "@/lib/api";
import { clockIn } from "@/lib/zone";

/** The scope in the URL (?scope=IN-TG-HYD), "*" when absent. */
export function useScope(): string {
  return useSearchParams().get("scope") ?? "*";
}

export { money } from "@/lib/money";

export function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const m = Math.round((Date.now() - Date.parse(iso)) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
}

/** "11:34 am MST": on the city's clock with its zone (R27: the order's `time_zone`), never the viewer's. */
export function clock(iso: string | null | undefined, zone?: string | null): string {
  return clockIn(iso, zone);
}

// ── overview ─────────────────────────────────────────────────────────────────

export interface Totals {
  live: number; today: number; gmv_today: string; median_delivery_min: number | null; on_time_pct: number | null;
  // R87: today's orders split; on_time_pct is of on_time_of delivered orders
  completed_today: number; cancelled_today: number; refunded_today: number; in_progress_today: number; on_time_of: number;
  completed_pct: number | null; refund_pct: number | null; waiting_for_rider: number; late: number; kitchens: number;
}
export interface OCity { code: string; name: string; status: string; timezone: string; totals: Totals }
export interface OState { code: string; name: string; totals: Totals; cities: OCity[] }
export interface Action { kind: string; label: string; detail: string; count: number; scope: string; urgent: boolean }
export interface OCountry {
  code: string; name: string; currency: string; timezone: string; tax: string; payments: string; compliance: string;
  totals: Totals; states: OState[]; needs_action: Action[];
}

export function useOverview(scope: string) {
  return useQuery({
    queryKey: ["ops", "overview", scope],
    queryFn: async () => (await adminApi.get<{ countries: OCountry[]; generated_at: string }>("/user/ops/overview", { params: { scope } })).data,
    refetchInterval: 30_000,
  });
}

/** R32: the last 24 hours' orders by how the delivery distance was measured (GET /ops/routing). */
export interface RoutingShare {
  hours: number; road: number; fallback: number; straight_line: number; pickup: number;
  road_pct: number | null; fallback_pct: number | null; alert_pct: number;
}

export function useRouting() {
  return useQuery({
    queryKey: ["ops", "routing"],
    queryFn: async () => (await adminApi.get<RoutingShare>("/user/ops/routing")).data,
    refetchInterval: 60_000,
  });
}

// ── orders ───────────────────────────────────────────────────────────────────

export interface OpsOrder {
  id: string; code: string; status: string; restaurant_name: string; market_city: string | null; customer: string; rider: string | null;
  total: string; currency: string; placed_at: string | null; estimated_delivery_time: string | null; minutes_late: number | null;
  waiting_for_rider_min: number | null; flags: string[]; pickup: [number, number] | null;
  /** The order's city zone (IANA): its times are shown on that clock. */
  time_zone?: string | null;
  /** R86: why a cancelled order was cancelled. */
  cancel_reason?: string | null;
}

export interface Past { date_from: string; date_to: string; status: "all" | "delivered" | "cancelled" }

export function useOpsOrders(scope: string, view: "live" | "attention" | "today" | "search" | "history", q?: string, past?: Past) {
  return useQuery({
    queryKey: ["ops", "orders", scope, view, q, past],
    queryFn: async () => (await adminApi.get<OpsOrder[]>("/user/ops/orders", { params: { scope, view, q, ...past, ...(past ? { limit: 300 } : {}) } })).data,
    refetchInterval: view === "search" || view === "history" ? false : 15_000,
    enabled: view !== "search" || Boolean(q && q.length >= 3),
  });
}

/** R86: a cancellation reason in the operator's words (the customer reads the same facts). */
export const CANCEL_WORDS: Record<string, string> = {
  customer_cancelled: "Customer cancelled", restaurant_cancelled: "Restaurant cancelled", driver_not_found: "No delivery partner found",
  payment_failed: "Payment failed", item_unavailable: "Restaurant out of an item", restaurant_closed: "Restaurant closed or closing",
  restaurant_busy: "Restaurant too busy", payment_timeout: "Not paid in time", restaurant_no_response: "Restaurant didn't answer",
  restaurant_offline: "Restaurant's tablet was offline", other: "Other",
};

// Alerts from Prometheus via Alertmanager (P23), firing in your scope.
export interface OpsAlert { id: string; name: string; status: string; severity: string; city: string | null; summary: string; description: string | null; starts_at: string }

export function useAlerts(scope: string) {
  return useQuery({
    queryKey: ["ops", "alerts", scope],
    queryFn: async () => (await adminApi.get<OpsAlert[]>("/user/ops/alerts", { params: { scope } })).data,
    refetchInterval: 15_000,
  });
}

// Support tickets (B3 call-back requests, B5 problem reports).
export interface OpsTicket {
  id: string; kind: "callback" | "problem" | string; status: string; topic: string; note: string | null; created_at: string;
  resolved_at: string | null; resolution: string | null; city: string | null; requester_name: string; requester_phone: string | null;
  requester_role: string; restaurant_id: string | null; restaurant_name: string | null; order_id: string | null; order_code: string | null;
  details: Record<string, unknown>;
}

export const TICKET_TOPIC: Record<string, string> = {
  order: "an order", payout: "a payout", menu: "the menu", account: "the account", other: "something else",
  missing_item: "missing items", wrong_item: "a wrong item", quality: "food that wasn't good", damaged_in_transit: "spilled or damaged food",
  late: "a very late order",
  // Help (F9): the topic a customer or visitor picked when writing to us
  orders: "an order", "payments-refunds": "payments or a refund", delivery: "a delivery", "kitchen-partners": "a restaurant partner question",
  "delivery-partners": "a delivery partner question",
  // R19: a reported chat message (quick messages between a customer and their delivery partner)
  abusive: "an abusive or offensive message", harassment: "harassment in messages", spam: "spam or a scam in messages",
  unsafe: "a message that made them feel unsafe",
};

export function useTickets(scope: string, state: "open" | "resolved") {
  return useQuery({
    queryKey: ["ops", "tickets", scope, state],
    queryFn: async () => (await adminApi.get<OpsTicket[]>("/user/ops/tickets", { params: { scope, state } })).data,
    refetchInterval: 15_000,
  });
}

export interface OrderDetail {
  id: string; status: string; restaurant_name: string; customer_id: string; driver_id: string | null; market_city: string | null;
  items: { name: string; quantity: number; unit_price: number; total: number; options?: string[]; menu_item_id: string }[];
  status_history: { status: string; at: string; by?: string }[]; total: number; currency: string; tip: number;
  delivery_address: Record<string, string>; special_instructions: string | null; estimated_delivery_time: string | null;
  placed_at: string | null; created_at: string; cancellation_reason?: string | null; rider?: { first_name?: string } | null;
  /** R51: the charge is in an open or lost chargeback: no refund can be sent. */
  payment_in_dispute?: boolean | null;
  /** The order's city zone (IANA): the timeline is on that clock. */
  time_zone?: string | null;
}

export interface Refund { id: string; amount: number; reason: string | null; fault?: string | null; status: string; created_at: string; lines?: unknown[] }

export const REFUND_REASONS: { value: string; label: string; fault: string }[] = [
  { value: "missing_item", label: "Missing item", fault: "kitchen" },
  { value: "wrong_item", label: "Wrong item", fault: "kitchen" },
  { value: "quality", label: "Quality", fault: "kitchen" },
  { value: "late", label: "Late", fault: "delivery" },
  { value: "damaged_in_transit", label: "Damaged in transit", fault: "delivery" },
  { value: "rider_issue", label: "Delivery partner issue", fault: "delivery" },
  { value: "goodwill", label: "Goodwill", fault: "platform" },
];

// ── dispatch ─────────────────────────────────────────────────────────────────

export interface MapRider { rider_id: string; lat: number; lng: number; at: string; km: number; status: string; order_id: string | null }
export interface Sos { id: string; rider_id: string; order_id: string | null; lat: number | null; lng: number | null; note: string | null; at: string }

export function useDispatch(city: string | null) {
  return useQuery({
    queryKey: ["dispatch", city],
    queryFn: async () => (await adminApi.get<{ centre: [number, number]; riders: MapRider[]; sos: Sos[] }>("/realtime/dispatch/riders", { params: { city } })).data,
    enabled: Boolean(city),
    refetchInterval: 10_000,
  });
}

// ── partners ─────────────────────────────────────────────────────────────────

export interface Kitchen {
  id: string; name: string; slug: string; city: string; country: string; status: string; cuisine_types: string[]; rating: number;
  currency?: string; fssai_number?: string | null; fssai_expires_on?: string | null; is_open?: boolean; created_at?: string; address?: Record<string, string>;
  is_test?: boolean; // R87: made by a test run (never listed to customers)
}

export interface RiderDoc {
  id: string; rider_id: string; rider_name: string; rider_phone: string | null; country: string; kind: string; status: string;
  file_key: string | null; note: string | null; submitted_at: string;
}

export const DOC_LABELS: Record<string, string> = { licence: "Driving licence", insurance: "Vehicle insurance", background_check: "Background check" };

/** A delivery partner's document named in the words of its country (a US partner sends a driver's license). */
export function docLabel(kind: string, country: string | null | undefined): string {
  if (kind === "licence" && country === "US") return "Driver's license";
  return DOC_LABELS[kind] ?? kind;
}

/** The kitchen's food licence column, named by the market's own settings (R80: never by its code): a food permit where
 *  Markets asks for permits, a food licence where it asks for a licence. */
export function foodLicenceLabel(settings: Record<string, unknown> | null | undefined): string {
  if (settings?.food_permit_required && !settings?.fssai_required) return "Food permit";
  if (settings?.fssai_required && !settings?.food_permit_required) return "Food licence";
  return "Food licence or permit";
}

// ── rules ────────────────────────────────────────────────────────────────────

export interface Rule {
  id: string; rule_key: string; version: number; family: string; template: string; key: string | null; slot: string; name: string | null;
  params: Record<string, unknown>; scope_level: string; scope_id: string; market_scope: string; status: string;
  effective_from: string; effective_to: string | null; created_by: string; created_at: string;
  paused_at?: string | null; paused_reason?: string | null; // B4: a kitchen's offer paused by an admin
  money?: boolean; // needs a second admin (money rules, batching)
}

export const FAMILIES: { key: string; label: string }[] = [
  { key: "delivery_fee", label: "Delivery fees" },
  { key: "customer_fee", label: "Customer fees" },
  { key: "fee", label: "Platform & card fees" },  // R29 fee model v2
  { key: "tax", label: "Taxes" },
  { key: "commission", label: "Commissions" },
  { key: "rider_pay", label: "Delivery partner pay" },
  { key: "business", label: "Business rules" },
  { key: "promotion", label: "Promotions" },
];

export function apiMessage(e: unknown): string {
  const err = e as { response?: { data?: { detail?: unknown } } };
  const d = err.response?.data?.detail;
  if (typeof d === "string") return d;
  if (d && typeof d === "object" && "message" in d) return String((d as { message: string }).message);
  if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg);
  return "Something went wrong. Try again.";
}
