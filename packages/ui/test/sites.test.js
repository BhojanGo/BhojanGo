// node --test: spec 03 section 5. The request's host picks the country, from config/markets.json for APP_ENV.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");

const { connectFor, internalCoreUrl, marketsKey, siteFor } = require("../sites.js");
const { contentSecurityPolicy } = require("../security-headers.js");

const root = join(__dirname, "..", "..", "..", "config", "markets.json");
const markets = JSON.parse(readFileSync(root, "utf8"));

test("the copy in this package equals config/markets.json", () => {
  assert.deepEqual(require("../sites.js").markets, markets);
  assert.equal(readFileSync(join(__dirname, "..", "markets.json"), "utf8"), readFileSync(root, "utf8"));
});

test("APP_ENV picks the section", () => {
  assert.equal(marketsKey("production"), "production");
  assert.equal(marketsKey("qa"), "qa");
  for (const v of ["development", "test", "local", undefined, ""]) assert.equal(marketsKey(v), "local");
});

test("qa.bhojango.in is India, qa.bhojango.com the US; the admin hosts too", () => {
  assert.equal(siteFor(markets, "qa", "qa.bhojango.in")?.code, "IN");
  assert.equal(siteFor(markets, "qa", "qa.bhojango.com")?.code, "US");
  assert.equal(siteFor(markets, "qa", "QA.BhojanGo.IN:443")?.code, undefined); // a port is not part of a production host
  assert.equal(siteFor(markets, "qa", "admin.qa.bhojango.in", "admin")?.code, "IN");
  assert.equal(siteFor(markets, "production", "www.bhojango.in")?.code, "IN");
  assert.equal(siteFor(markets, "production", "www.bhojango.com, 10.0.0.4")?.code, "US"); // a forwarded list: the first
});

test("an unknown host is no site (404), in qa and production; the admin host is not the web's", () => {
  for (const env of ["qa", "production"]) {
    assert.equal(siteFor(markets, env, "evil.example.com"), null);
    assert.equal(siteFor(markets, env, ""), null);
    assert.equal(siteFor(markets, env, null), null);
  }
  assert.equal(siteFor(markets, "production", "admin.bhojango.in", "web"), null);
  assert.equal(siteFor(markets, "production", "www.bhojango.in", "admin"), null);
  assert.equal(siteFor(markets, "production", "bhojango.in"), null);
});

test("a local environment serves any host as the first country, localhost or not", () => {
  for (const h of ["localhost:3000", "127.0.0.1:3000", "web:3000", ""]) assert.equal(siteFor(markets, "development", h)?.code, "US");
  assert.equal(siteFor(markets, undefined, "localhost:3001", "admin")?.admin, "http://localhost:3001");
});

test("the site carries its servers and the other country's site", () => {
  const india = siteFor(markets, "qa", "qa.bhojango.in");
  assert.equal(india.api, "https://api.qa.bhojango.in");
  assert.equal(india.realtime, "https://rt.qa.bhojango.in");
  assert.deepEqual(india.others.map((o) => [o.code, o.label, o.web]), [["US", "USA", "https://qa.bhojango.com"]]);
  assert.deepEqual(siteFor(markets, "qa", "qa.bhojango.com").others.map((o) => o.label), ["India"]);
});

test("a local build may override both servers; QA and production never", () => {
  const over = { core: "http://localhost:9001", realtime: "http://localhost:9004" };
  assert.equal(siteFor(markets, "development", "localhost:3000", "web", over).api, "http://localhost:9001");
  assert.equal(siteFor(markets, "qa", "qa.bhojango.com", "web", over).api, "https://api.qa.bhojango.com");
  assert.equal(siteFor(markets, "production", "www.bhojango.in", "web", over).realtime, "https://rt.bhojango.in");
});

test("the CSP of a host allows exactly its country's api and realtime", () => {
  const csp = (host) => contentSecurityPolicy({ connect: connectFor(siteFor(markets, "production", host)) });
  const india = csp("www.bhojango.in");
  assert.match(india, /connect-src 'self' https:\/\/api\.bhojango\.in https:\/\/rt\.bhojango\.in wss:\/\/api\.bhojango\.in wss:\/\/rt\.bhojango\.in/);
  assert.doesNotMatch(india, /bhojango\.com/);
  const us = csp("www.bhojango.com");
  assert.match(us, /https:\/\/api\.bhojango\.com https:\/\/rt\.bhojango\.com/);
  assert.doesNotMatch(us, /bhojango\.in/);
});

test("server-side calls: CORE_INTERNAL_URLS by country, else the one internal address, else the public one", () => {
  const both = JSON.stringify({ US: "http://core-api-us:8001", IN: "http://core-api-in:8001" });
  assert.equal(internalCoreUrl("IN", { CORE_INTERNAL_URLS: both }, "https://api.bhojango.in"), "http://core-api-in:8001");
  assert.equal(internalCoreUrl("US", { CORE_INTERNAL_URLS: both }, "https://api.bhojango.com"), "http://core-api-us:8001");
  // production: only the deployment's own country; the other has nothing internal
  assert.equal(internalCoreUrl("IN", { CORE_INTERNAL_URLS: '{"US":"http://x:1"}' }, "https://api.bhojango.in"), "https://api.bhojango.in");
  // unset: local
  assert.equal(internalCoreUrl("US", { CORE_API_URL: "http://core-api:8001" }, "http://localhost:8001"), "http://core-api:8001");
  assert.equal(internalCoreUrl("US", { CORE_API_INTERNAL_URL: "http://a:1", CORE_API_URL: "http://b:2" }, "x"), "http://a:1");
  assert.equal(internalCoreUrl("US", {}, "http://localhost:8001"), "http://localhost:8001");
  assert.throws(() => internalCoreUrl("US", { CORE_INTERNAL_URLS: "{nope" }, "x"), /CORE_INTERNAL_URLS/);
});
