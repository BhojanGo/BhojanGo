// One site shows one country's cities, live first (the home "Where we deliver" block and /cities).
import assert from "node:assert/strict";
import test from "node:test";

import { ownDirectory, totalsLine } from "../src/components/discover/places.ts";

const city = (code: string, status: "live" | "soon") => ({ code, name: code, status, path: `/${code}`, restaurants: 0 });
const DIR = {
  countries: [
    { code: "US", name: "United States", live: 1, soon: 2, locales: ["en"], regions: [{ code: "ID", name: "Idaho", cities: [city("A", "soon"), city("B", "live"), city("C", "soon")] }] },
    { code: "IN", name: "India", live: 1, soon: 0, locales: ["en"], regions: [{ code: "TG", name: "Telangana", cities: [city("H", "live")] }] },
  ],
  totals: { countries: 2, live: 2, soon: 2, restaurants: 0 },
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
} as any;

test("a site lists only its own country, live cities first, and counts only those", () => {
  const us = ownDirectory(DIR, "US");
  assert.deepEqual(us.countries.map((k: { code: string }) => k.code), ["US"]);
  assert.deepEqual(us.countries[0].regions[0].cities.map((c: { code: string }) => c.code), ["B", "A", "C"]);
  assert.deepEqual(us.totals, { countries: 1, live: 1, soon: 2, restaurants: 0 });
  assert.deepEqual(ownDirectory(DIR, "IN").countries.map((k: { code: string }) => k.code), ["IN"]);
});

test("an unknown country shows everything, and the totals line has no country count", () => {
  assert.equal(ownDirectory(DIR, null).countries.length, 2);
  assert.equal(ownDirectory(DIR, "GB").countries.length, 2);
  const seen: string[] = [];
  totalsLine((k) => { seen.push(k); return k; }, ownDirectory(DIR, "US").totals);
  assert.ok(!seen.includes("cities.totals_countries"), seen.join());
});
