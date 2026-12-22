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

test("a phone in Hyderabad with a US IP address starts on India; Boise on the US", () => {
  assert.equal(detectSignInCountry({ codes: CODES, position: HYDERABAD, ip: "US", region: "US" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, timeZone: "Asia/Kolkata", ip: "US", region: "US" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, position: BOISE, ip: "IN", region: "IN" }), "US");
});

test("without a position or time zone it falls back to the IP hint, then the phone's region, then null", () => {
  assert.equal(detectSignInCountry({ codes: CODES, ip: "in", region: "US" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, ip: null, region: "IN" }), "IN");
  assert.equal(detectSignInCountry({ codes: CODES, ip: "GB", region: null }), null);
});
