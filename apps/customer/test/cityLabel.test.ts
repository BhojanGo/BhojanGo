// node --test: the home header's place never ends in a cut-off state.
import assert from "node:assert/strict";
import test from "node:test";

import { cityLabel } from "../lib/cityLabel.ts";

const place = (city: string, state: string) => `${city}, ${state}`;

test("room for the state: city and state", () => {
  assert.equal(cityLabel("Hyderabad", "TS", 1, place), "Hyderabad, TS");
  assert.equal(cityLabel("Boise", "ID", 1.15, place), "Boise, ID");
});

test("large text: the city alone, never a dangling comma", () => {
  assert.equal(cityLabel("Hyderabad", "TS", 1.3, place), "Hyderabad");
  assert.equal(cityLabel("Hyderabad", "TS", 2, place), "Hyderabad");
});

test("no state or no city", () => {
  assert.equal(cityLabel("Hyderabad", "", 1, place), "Hyderabad");
  assert.equal(cityLabel("Hyderabad", null, 1, place), "Hyderabad");
  assert.equal(cityLabel("", "TS", 1, place), null);
  assert.equal(cityLabel(undefined, "TS", 1, place), null);
});
