// The "All countries" page (spec 03 section 6): one row per country, from GET /api/v1/admin/all-countries/totals.
// Totals only. A country that didn't answer is "unavailable", never zeros; currencies are never added or converted.
import { money } from "./money.ts";

/** CountryTotals (backend: finance/api/v1/totals.py): exactly these numbers; money in integer minor units. */
export interface CountryTotals {
  orders_placed: number;
  orders_delivered: number;
  orders_cancelled: number;
  order_value_minor: number;
  refunds_minor: number;
  kitchen_payouts_minor: number;
  active_kitchens: number;
  active_delivery_partners: number;
  new_customers: number;
}
/** CountryRow: one country; `totals` is absent when it is unavailable. */
export interface CountryRow {
  country: string;
  name: string;
  currency: string;
  fetched_at: string;
  source: "own" | "peer";
  status: "ok" | "unavailable";
  totals?: CountryTotals | null;
}

/** The numbers, in the order the page shows them: [key, column label, kind]. Money is integer minor units. */
export const COLUMNS: { key: keyof CountryTotals; label: string; /** the shorter column head, where the table has columns */ head?: string; money: boolean }[] = [
  { key: "orders_placed", label: "Orders placed", head: "Placed", money: false },
  { key: "orders_delivered", label: "Delivered", money: false },
  { key: "orders_cancelled", label: "Cancelled", money: false },
  { key: "order_value_minor", label: "Order value", money: true },
  { key: "refunds_minor", label: "Refunds", money: true },
  { key: "kitchen_payouts_minor", label: "Restaurant payouts", head: "Payouts", money: true },
  { key: "active_kitchens", label: "Active restaurants", head: "Restaurants", money: false },
  { key: "active_delivery_partners", label: "Active delivery partners", head: "Delivery partners", money: false },
  { key: "new_customers", label: "New customers", money: false },
];

/** A day as YYYY-MM-DD in UTC. */
const iso = (d: Date) => d.toISOString().slice(0, 10);

/** The page opens on the month so far: the 1st to today. */
export function defaultPeriod(now: Date = new Date()): { from: string; to: string } {
  return { from: iso(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1))), to: iso(now) };
}

/** One cell: a count, or an amount in the country's own currency (minor units / 100). */
export function cell(totals: CountryTotals, key: keyof CountryTotals, currency: string): string {
  const col = COLUMNS.find((c) => c.key === key);
  const n = totals[key];
  return col?.money ? money(n / 100, currency, 2) : n.toLocaleString("en-US");
}

/** The row as the page prints it: a country that answered shows its nine numbers; one that didn't shows none. */
export function rowView(row: CountryRow): { unavailable: boolean; cells: string[] } {
  if (row.status !== "ok" || !row.totals) return { unavailable: true, cells: [] };
  return { unavailable: false, cells: COLUMNS.map((c) => cell(row.totals!, c.key, row.currency)) };
}
