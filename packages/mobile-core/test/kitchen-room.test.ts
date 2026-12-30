// node --test: R80 the kitchen's text on a short window (a 7" tablet on its side, 1130 x 600 dp): it takes a share of
// its size so an order card fits its column, never below the readable minimum; a tall window is unchanged.
import assert from "node:assert/strict";
import { test } from "node:test";

import { KITCHEN_FLOOR, KITCHEN_ROOM, kitchenRoom, kitchenStyleFor, MIN_READABLE } from "../src/ui/type";

test("R80: kitchenRoom is 1 on a tall window, KITCHEN_ROOM.least on a short one, straight in between", () => {
  assert.equal(kitchenRoom(0), 1);
  assert.equal(kitchenRoom(834), 1);
  assert.equal(kitchenRoom(720), 1);
  assert.equal(kitchenRoom(540), KITCHEN_ROOM.least);
  assert.equal(kitchenRoom(400), KITCHEN_ROOM.least);
  const mid = kitchenRoom(600);
  assert.ok(mid > KITCHEN_ROOM.least && mid < 1);
});

test("R80: a 7in tablet on its side gets smaller kitchen text than the same width upright; never under the readable minimum", () => {
  const tall = kitchenStyleFor("h2", KITCHEN_FLOOR.big, "latin", 600, kitchenRoom(1130));
  const short = kitchenStyleFor("h2", KITCHEN_FLOOR.big, "latin", 600, kitchenRoom(600));
  assert.ok((short.fontSize as number) < (tall.fontSize as number), `${short.fontSize} < ${tall.fontSize}`);
  assert.equal(short.lineHeight, Math.round((short.fontSize as number) * ((tall.lineHeight as number) / (tall.fontSize as number))));
  const tiny = kitchenStyleFor("caption", 10, "latin", 360, 0.5);
  assert.ok((tiny.fontSize as number) >= MIN_READABLE);
});
