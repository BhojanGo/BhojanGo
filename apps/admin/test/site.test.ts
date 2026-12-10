// node --test: spec 03 section 5 for the console. The host picks the country (404 for an unknown host), and with
// CORE_INTERNAL_URLS the console's /api calls go to that country's core-api.
import assert from "node:assert/strict";
import test from "node:test";

import { apiTarget, requestHost, siteOfHost } from "../src/lib/siteHost.ts";

test("the admin host picks the country", () => {
  assert.equal(siteOfHost("admin.qa.bhojango.in", "qa")?.code, "IN");
  assert.equal(siteOfHost("admin.qa.bhojango.com", "qa")?.code, "US");
  assert.equal(siteOfHost("admin.bhojango.in", "production")?.code, "IN");
});

test("an unknown host is no site: the proxy answers 404; the website's host is not the console's", () => {
  assert.equal(siteOfHost("qa.bhojango.in", "qa"), null);
  assert.equal(siteOfHost("admin.example.com", "production"), null);
  assert.equal(siteOfHost("", "production"), null);
});

test("local: any host is the first country", () => {
  assert.equal(siteOfHost("localhost:3001", "development")?.code, "US");
  assert.equal(siteOfHost("admin:3000", undefined)?.code, "US");
});

test("the forwarded host wins behind a load balancer", () => {
  assert.equal(requestHost({ get: (k) => ({ host: "10.0.0.2", "x-forwarded-host": "admin.bhojango.in" })[k] ?? null }), "admin.bhojango.in");
});

test("/api calls: this country's core-api by CORE_INTERNAL_URLS; unset leaves them to next.config.mjs", () => {
  const india = siteOfHost("admin.qa.bhojango.in", "qa")!;
  const env = { CORE_INTERNAL_URLS: JSON.stringify({ US: "http://core-api-us:8001", IN: "http://core-api-in:8001" }) };
  assert.equal(apiTarget(india, "/api/user/finance/payout-runs", "?country=IN", env)?.href, "http://core-api-in:8001/api/v1/finance/payout-runs?country=IN");
  assert.equal(apiTarget(siteOfHost("admin.qa.bhojango.com", "qa")!, "/api/order/orders/1", "", env)?.href, "http://core-api-us:8001/api/v1/orders/1");
  assert.equal(apiTarget(india, "/api/realtime/delivery/map", "", env)?.href, "https://rt.qa.bhojango.in/api/v1/delivery/map"); // realtime: its public address
  assert.equal(apiTarget(india, "/overview", "", env), null); // a page, not an API call
  assert.equal(apiTarget(india, "/api/user/admin/me", "", {}), null); // unset: the rewrites
});
