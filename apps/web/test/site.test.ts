// node --test: spec 03 section 5. The request's host picks the country; an unknown host is no site (the proxy's 404);
// the CSP of a page allows exactly its country's api and realtime.
import assert from "node:assert/strict";
import test from "node:test";

import { contentSecurityPolicy } from "@bhojango/ui/security-headers";

import { webCsp } from "../src/lib/csp.ts";
import { requestHost, siteOfHost } from "../src/lib/siteHost.ts";

test("the host picks the country: qa.in.bhojango.com is India", () => {
  assert.equal(siteOfHost("qa.in.bhojango.com", "qa")?.code, "IN");
  assert.equal(siteOfHost("qa.bhojango.com", "qa")?.code, "US");
  assert.equal(siteOfHost("in.bhojango.com", "production")?.code, "IN");
  assert.equal(siteOfHost("bhojango.com", "production")?.web, "https://bhojango.com");
});

test("an unknown host is no site: the proxy answers 404", () => {
  assert.equal(siteOfHost("evil.example.com", "production"), null);
  assert.equal(siteOfHost("admin.in.bhojango.com", "production"), null); // the admin host is not the website
  assert.equal(siteOfHost("qa.in.bhojango.com", "production"), null); // another environment's host
  assert.equal(siteOfHost(null, "qa"), null);
});

test("the forwarded host wins over the host behind a load balancer", () => {
  const h = (m: Record<string, string>) => ({ get: (k: string) => m[k] ?? null });
  assert.equal(requestHost(h({ host: "10.0.3.4:3000", "x-forwarded-host": "in.bhojango.com" })), "in.bhojango.com");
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
  const india = csp("in.bhojango.com");
  for (const allowed of ["https://api.in.bhojango.com", "https://rt.in.bhojango.com", "wss://api.in.bhojango.com", "wss://rt.in.bhojango.com"]) assert.ok(india.includes(allowed), allowed);
  assert.ok(!india.includes("//api.bhojango.com") && !india.includes("//rt.bhojango.com"), "no US address on India's site");
  const us = csp("bhojango.com");
  assert.ok(us.includes("https://api.bhojango.com") && us.includes("https://rt.bhojango.com"));
  assert.ok(!us.includes("in.bhojango.com"), "no India address on the US site");
});
