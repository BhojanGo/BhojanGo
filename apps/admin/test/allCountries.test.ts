// node --test: the "All countries" page's rows (spec 03 section 6): the nine numbers in each country's own
// currency, an unavailable country shown as such and never as zeros.
import assert from "node:assert/strict";
import test from "node:test";

import { COLUMNS, defaultPeriod, rowView, type CountryRow } from "../src/lib/allCountries.ts";

const totals = { orders_placed: 1204, orders_delivered: 1100, orders_cancelled: 40, order_value_minor: 2_345_678, refunds_minor: 12_050,
  kitchen_payouts_minor: 1_900_000, active_kitchens: 31, active_delivery_partners: 77, new_customers: 412 };
const row = (over: Partial<CountryRow>): CountryRow => ({ country: "US", name: "United States", currency: "USD", fetched_at: "2026-12-10T10:00:00Z",
  source: "own", status: "ok", totals, ...over });

test("there are nine numbers", () => {
  assert.equal(COLUMNS.length, 9);
  assert.deepEqual(COLUMNS.map((c) => c.key).sort(), Object.keys(totals).sort());
});

test("a country that answered: counts, and money in its own currency from minor units", () => {
  const us = rowView(row({}));
  assert.equal(us.unavailable, false);
  assert.deepEqual(us.cells, ["1,204", "1,100", "40", "$23,456.78", "$120.50", "$19,000.00", "31", "77", "412"]);
  const india = rowView(row({ country: "IN", currency: "INR", source: "peer" }));
  assert.equal(india.cells[3], "₹23,456.78"); // paise: /100, India's grouping; never converted to dollars
});

test("an unavailable country has no numbers at all, not zeros", () => {
  for (const v of [rowView(row({ status: "unavailable", totals: null })), rowView(row({ status: "ok", totals: null }))]) {
    assert.equal(v.unavailable, true);
    assert.deepEqual(v.cells, []);
  }
});

test("the period opens on the month so far", () => {
  assert.deepEqual(defaultPeriod(new Date("2026-12-10T15:00:00Z")), { from: "2026-12-01", to: "2026-12-10" });
});
