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

test("R81: the scroll never stops inside a heading: it goes away whole when the input still shows", () => {
  // viewport 500; heading 20-120 (two lines at the largest text); input block 300-600: need 116 cuts the heading
  assert.equal(scrollForAnchor(300, 600, 500, [{ y: 20, h: 100 }]), 120);
  // a heading that can't go away whole (the input would go past the top): the input's top at the edge (R84: not 16 dp past it,
  // the block is exactly the room; its margin goes, never its top)
  assert.equal(scrollForAnchor(100, 600, 500, [{ y: 20, h: 100 }]), 100);
});

test("R81: nothing to scroll for: the top, not a block's top below it", () => {
  assert.equal(scrollForAnchor(300, 380, 400, [{ y: 20, h: 60 }]), 0);
  assert.equal(scrollForAnchor(300, 380, 400, [20]), 0);
});

test("R84: a field that fits the room but not with its 16 dp margin keeps its top whole (never under the header)", () => {
  // the 7" tablet on its side at text 1.0: 62 dp of room, the note field 56 dp at y 400: the margin goes, not its top
  assert.equal(scrollForAnchor(400, 456, 62, []), 400);
  assert.equal(scrollForAnchor(400, 456, 100, []), 372, "room for the margin: the least scroll, as before");
});
