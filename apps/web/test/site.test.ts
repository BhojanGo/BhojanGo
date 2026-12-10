// node --test: spec 03 section 5. The request's host picks the country; an unknown host is no site (the proxy's 404);
// the CSP of a page allows exactly its country's api and realtime.
import assert from "node:assert/strict";
import test from "node:test";

import { contentSecurityPolicy } from "@bhojango/ui/security-headers";

import { webCsp } from "../src/lib/csp.ts";
import { requestHost, siteOfHost } from "../src/lib/siteHost.ts";

test("the host picks the country: qa.bhojango.in is India", () => {
  assert.equal(siteOfHost("qa.bhojango.in", "qa")?.code, "IN");
  assert.equal(siteOfHost("qa.bhojango.com", "qa")?.code, "US");
  assert.equal(siteOfHost("www.bhojango.in", "production")?.code, "IN");
  assert.equal(siteOfHost("www.bhojango.com", "production")?.web, "https://www.bhojango.com");
});

test("an unknown host is no site: the proxy answers 404", () => {
  assert.equal(siteOfHost("evil.example.com", "production"), null);
  assert.equal(siteOfHost("admin.bhojango.in", "production"), null); // the admin host is not the website
  assert.equal(siteOfHost("qa.bhojango.in", "production"), null); // another environment's host
  assert.equal(siteOfHost(null, "qa"), null);
});

test("the forwarded host wins over the host behind a load balancer", () => {
  const h = (m: Record<string, string>) => ({ get: (k: string) => m[k] ?? null });
  assert.equal(requestHost(h({ host: "10.0.3.4:3000", "x-forwarded-host": "www.bhojango.in" })), "www.bhojango.in");
  assert.equal(requestHost(h({ host: "localhost:3000" })), "localhost:3000");
});

test("local: any host is the first country, with its servers", () => {
  const site = siteOfHost("localhost:3000", "development");
  assert.equal(site?.code, "US");
  assert.equal(site?.api, "http://localhost:8001");
  assert.equal(siteOfHost("web:3000", "test")?.code, "US");
});

test("the CSP for a host allows exactly that country's api and realtime", () => {
  const csp = (host: string) => contentSecurityPolicy(webCsp(siteOfHost(host, "production")!), "n0nce");
  const india = csp("www.bhojango.in");
  for (const allowed of ["https://api.bhojango.in", "https://rt.bhojango.in", "wss://api.bhojango.in", "wss://rt.bhojango.in"]) assert.ok(india.includes(allowed), allowed);
  assert.ok(!india.includes("bhojango.com"), "no US address on India's site");
  const us = csp("www.bhojango.com");
  assert.ok(us.includes("https://api.bhojango.com") && us.includes("https://rt.bhojango.com"));
  assert.ok(!us.includes("bhojango.in"), "no India address on the US site");
});
