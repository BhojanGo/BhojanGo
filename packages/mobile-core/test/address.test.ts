import assert from "node:assert/strict";
import test from "node:test";

import { addressLine, formatAddress } from "../src/address";

test("a label and one address, the street once", () => {
  assert.equal(addressLine("Home", "QA Fixture, 1 Test Street"), "Home · QA Fixture, 1 Test Street");
  assert.equal(addressLine("Home", "1 Test Street", "QA Fixture, 1 Test Street"), "Home · 1 Test Street, QA Fixture");
});

test("a segment inside another is shown once; the city adds itself", () => {
  assert.equal(formatAddress("12 Road No. 3, Banjara Hills", "Hyderabad"), "12 Road No. 3, Banjara Hills, Hyderabad");
  assert.equal(formatAddress("Flat 4, 12 Main St", "12 Main St", "Boise"), "Flat 4, 12 Main St, Boise");
  assert.equal(formatAddress("1 Test Street", "QA Fixture, 1 Test Street, Hyderabad"), "1 Test Street, QA Fixture, Hyderabad");
});

test("no label, no address, or a label the address already names", () => {
  assert.equal(addressLine(null, "1 Main St"), "1 Main St");
  assert.equal(addressLine("Home"), "Home");
  assert.equal(addressLine("Madhapur", "Road 5, Madhapur"), "Road 5, Madhapur");
});
