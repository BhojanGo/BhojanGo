// node --test: how much of the screen a soft keyboard covers (R58: it hid the phone field and Send code on a Pixel 7).
import assert from "node:assert/strict";
import test from "node:test";

import { keyboardOverlap } from "../src/ui/keyboard-overlap.ts";

test("a keyboard over the bottom of the app covers that many pixels", () => {
  assert.equal(keyboardOverlap(252, 2148, 1630), 770);
});

test("a window the system already resized has nothing left to pad", () => {
  assert.equal(keyboardOverlap(0, 1630, 1630), 0);
  assert.equal(keyboardOverlap(0, 1000, 1630), 0);
});

test("fractions round to a whole pixel", () => {
  assert.equal(keyboardOverlap(0, 2400.4, 1630), 770);
});
