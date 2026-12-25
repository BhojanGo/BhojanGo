import assert from "node:assert/strict";
import test from "node:test";

import { scrollForAnchor } from "../src/ui/keyboard-anchor.ts";

test("the input block always ends above the keyboard, even when the title must scroll away", () => {
  // viewport 300 above the keyboard; boxes 400-480, Verify to 560: the title (0) and "Sent to" (250) can't both show
  const y = scrollForAnchor(400, 560, 300, [0, 250]);
  assert.ok(560 - y + 16 <= 300 + 16 && y <= 400, `scroll ${y}`);
  assert.equal(y, 276, "no whole block fits: the least scroll that shows the input");
});

test("where there is room the scroll stops at a whole block's top, never cutting a line", () => {
  // viewport 400; boxes 300-380: need 0... a block at 0 fits
  assert.equal(scrollForAnchor(300, 380, 400, [0, 120]), 0);
  // need 96 (480+16-400): the "Sent to" block at 120 fits under the boxes' top
  assert.equal(scrollForAnchor(400, 480, 400, [0, 120]), 120);
});

test("never past the top of the input block", () => {
  assert.equal(scrollForAnchor(100, 900, 400, [0, 50]), 516, "a block taller than the window: its end shows");
  assert.ok(scrollForAnchor(500, 560, 400, [0, 600]) <= 500 - 8 + 1);
});
