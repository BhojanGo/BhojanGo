// node --test: spec 03 section 4. Which server a session talks to, and the retry once on wrong_country.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { ApiError } from "@bhojango/api-client";

import { chooseDeployment, deploymentsFor, marketsKey, withCountryRetry, wrongCountryTarget, type MarketsFile } from "../src/deployment.ts";

const entry = (name: string, tld: string, code: string) => ({
  name, phone_code: code, currency: "X", web: `https://www.b.${tld}`, admin: `https://admin.b.${tld}`, api: `https://api.b.${tld}`, realtime: `https://rt.b.${tld}`,
});
const FILE: MarketsFile = {
  production: { US: entry("United States", "com", "+1"), IN: entry("India", "in", "+91") },
  qa: { US: entry("United States", "qa.com", "+1"), IN: entry("India", "qa.in", "+91") },
  local: { US: { ...entry("United States", "x", "+1"), api: "http://localhost:8001", realtime: "http://localhost:8004" },
    IN: { ...entry("India", "x", "+91"), api: "http://localhost:8001", realtime: "http://localhost:8004" } },
};
const wrongCountry = (country: string, api: string) =>
  new ApiError(409, "wrong", "wrong_country", { code: "wrong_country", country, site: { api }, detail: { code: "wrong_country", message: "wrong" } });

test("the build's environment picks the section: production names, qa, else local", () => {
  assert.equal(marketsKey("production"), "production");
  assert.equal(marketsKey("prod"), "production");
  assert.equal(marketsKey("qa"), "qa");
  for (const v of ["local", "development", "", "staging"]) assert.equal(marketsKey(v), "local");
  assert.deepEqual(deploymentsFor(FILE, "qa").map((d) => [d.code, d.api]), [["US", "https://api.b.qa.com"], ["IN", "https://api.b.qa.in"]]);
});

test("a local build may override both countries; a QA or production build never", () => {
  const over = { core: "http://10.0.2.2:9001", realtime: "http://10.0.2.2:9004" };
  assert.deepEqual(deploymentsFor(FILE, "local", over).map((d) => [d.api, d.realtime]), [["http://10.0.2.2:9001", "http://10.0.2.2:9004"], ["http://10.0.2.2:9001", "http://10.0.2.2:9004"]]);
  assert.equal(deploymentsFor(FILE, "production", over)[1]!.api, "https://api.b.in");
  assert.equal(deploymentsFor(FILE, "qa", over)[0]!.realtime, "https://rt.b.qa.com");
});

test("before sign-in: the stored country, else the detected one, else the first", () => {
  const list = deploymentsFor(FILE, "production");
  assert.equal(chooseDeployment(list, { stored: "IN", detected: "US" }).code, "IN");
  assert.equal(chooseDeployment(list, { stored: null, detected: "IN" }).code, "IN");
  assert.equal(chooseDeployment(list, { stored: null, detected: "in" }).code, "IN");
  assert.equal(chooseDeployment(list, { detected: "GB" }).code, "US"); // not a country of ours
  assert.equal(chooseDeployment(list, {}).code, "US");
});

test("wrong_country names the deployment to move to; any other error names none", () => {
  const list = deploymentsFor(FILE, "production");
  assert.equal(wrongCountryTarget(wrongCountry("US", "https://api.b.com"), list)?.code, "US");
  assert.equal(wrongCountryTarget(new ApiError(409, "x", "wrong_country", { site: { api: "https://api.b.in" } }), list)?.code, "IN"); // by its site
  assert.equal(wrongCountryTarget(new ApiError(409, "x", "OTHER", {}), list), null);
  assert.equal(wrongCountryTarget(new ApiError(422, "x", "wrong_country", { country: "US" }), list), null);
  assert.equal(wrongCountryTarget(new Error("boom"), list), null);
});

test("the phone country picks the server", async () => {
  const list = deploymentsFor(FILE, "production");
  const seen: string[] = [];
  const r = await withCountryRetry(list, "IN", async (d) => (seen.push(d.api), "ok"));
  assert.deepEqual(seen, ["https://api.b.in"]);
  assert.equal(r.deployment.code, "IN");
});

test("a wrong_country answer moves to its site and retries once", async () => {
  const list = deploymentsFor(FILE, "production");
  const seen: string[] = [];
  const r = await withCountryRetry(list, "IN", async (d) => {
    seen.push(d.code);
    if (d.code === "IN") throw wrongCountry("US", "https://api.b.com");
    return "sent";
  });
  assert.deepEqual(seen, ["IN", "US"]);
  assert.equal(r.value, "sent");
  assert.equal(r.deployment.code, "US"); // the session stays on the server that took it
});

test("a second wrong_country is the error; other errors are not retried", async () => {
  const list = deploymentsFor(FILE, "production");
  const calls: string[] = [];
  await assert.rejects(
    withCountryRetry(list, "IN", async (d) => {
      calls.push(d.code);
      throw wrongCountry(d.code === "IN" ? "US" : "IN", "x");
    }),
    (e: unknown) => e instanceof ApiError && e.code === "wrong_country",
  );
  assert.deepEqual(calls, ["IN", "US"]); // exactly two tries, not a loop
  let n = 0;
  await assert.rejects(withCountryRetry(list, "US", async () => { n++; throw new ApiError(429, "slow", "TOO_MANY_CODES", {}); }));
  assert.equal(n, 1);
  // a wrong_country naming the country already tried is no move
  n = 0;
  await assert.rejects(withCountryRetry(list, "US", async () => { n++; throw wrongCountry("US", "x"); }));
  assert.equal(n, 1);
});

test("the checked-in config/markets.json: every environment has the countries the apps list", () => {
  const file = JSON.parse(readFileSync(new URL("../../../config/markets.json", import.meta.url), "utf8")) as MarketsFile;
  for (const env of ["production", "qa", "local"]) assert.deepEqual(deploymentsFor(file, env).map((d) => d.code), ["US", "IN"]);
});
