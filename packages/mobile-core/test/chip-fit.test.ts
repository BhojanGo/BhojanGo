import assert from "node:assert/strict";
import test from "node:test";

import { fitChips } from "../src/ui/chip-fit.ts";
import { withoutBottom } from "../src/ui/safe-area-pad.ts";

test("R84: every chip shows when the row has room (no More)", () => {
  assert.equal(fitChips([200, 100, 100, 120], 600, 90, 8), 4);
  assert.equal(fitChips([200, 100, 100, 120], 544, 90, 8), 4, "exactly the width, gaps included");
});

test("R84: chips that don't fit whole wait behind More, in order; the status always shows", () => {
  // room 500, More 90: 200 + 8 + 100 + 8 + 90 = 406; + 8 + 100 = 514 > 500
  assert.equal(fitChips([200, 100, 100, 120], 500, 90, 8), 2);
  assert.equal(fitChips([700, 100], 500, 90, 8), 1, "a status wider than the row still shows (it wraps its words)");
  assert.equal(fitChips([], 500, 90, 8), 0);
});

test("R84: with the keyboard up a screen drops only its bottom inset", () => {
  assert.deepEqual(withoutBottom(["top", "right", "bottom", "left"]), ["top", "right", "left"]);
  assert.deepEqual(withoutBottom(["top", "left"]), ["top", "left"]);
});
