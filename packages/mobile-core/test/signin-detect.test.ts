// node --test: R59 item 4. The sign-in phone country follows the detected market (Hyderabad -> +91, Boise -> +1).
import assert from "node:assert/strict";
import test from "node:test";

import { countryOfPoint, countryOfTimeZone, detectSignInCountry } from "../src/signin-detect.ts";

const CODES = ["US", "IN"];
const HYDERABAD = { lat: 17.385, lng: 78.4867 };
const BOISE = { lat: 43.615, lng: -116.2023 };

test("a position in Hyderabad is India, in Boise the US, in the ocean neither", () => {
  assert.equal(countryOfPoint(HYDERABAD, CODES), "IN");
  assert.equal(countryOfPoint(BOISE, CODES), "US");
  assert.equal(countryOfPoint({ lat: 0, lng: -30 }, CODES), null);
  assert.equal(countryOfPoint(HYDERABAD, ["US"]), null);
  assert.equal(countryOfPoint(null, CODES), null);
});

test("time zones map to their country, only among the build's countries", () => {
  assert.equal(countryOfTimeZone("Asia/Kolkata", CODES), "IN");
  assert.equal(countryOfTimeZone("America/Boise", CODES), "US");
  assert.equal(countryOfTimeZone("Europe/Paris", CODES), null);
  assert.equal(countryOfTimeZone("Asia/Kolkata", ["US"]), null);
});

test("signed out in India: GPS in Hyderabad wins over a US locale, a US SIM and a US IP -> IN +91", () => {
  assert.equal(detectSignInCountry({ codes: CODES, position: HYDERABAD, sim: "US", region: "US", ip: "US" }), "IN");
});

test("signed out in the US: GPS in Boise wins over an IN locale and IP -> US +1", () => {
  assert.equal(detectSignInCountry({ codes: CODES, position: BOISE, sim: "IN", region: "IN", ip: "IN" }), "US");
});

test("without GPS: the SIM, then the device locale, then the IP hint; the time zone never decides", () => {
  assert.equal(detectSignInCountry({ codes: CODES, sim: "in", region: "US", ip: "US" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, sim: "US", region: "IN", ip: "IN" }), "US");
  assert.equal(detectSignInCountry({ codes: CODES, sim: null, region: "IN", ip: "US" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, region: "US", ip: "IN" }), "US");
  assert.equal(detectSignInCountry({ codes: CODES, ip: "in" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, ip: null, region: null }), null);
  assert.equal(detectSignInCountry({ codes: CODES, ip: "GB", region: "GB" }), null);
  // an out-of-area SIM or position falls through to the next signal
  assert.equal(detectSignInCountry({ codes: CODES, position: { lat: 0, lng: -30 }, sim: "GB", region: "IN" }), "IN");
});
