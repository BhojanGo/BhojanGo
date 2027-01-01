// node --test: R80 the kitchen's text on a short window (a 7" tablet on its side, 1130 x 600 dp): it takes a share of
// its size so an order card fits its column, never below the readable minimum; a tall window is unchanged.
import assert from "node:assert/strict";
import { test } from "node:test";

import { readFileSync } from "node:fs";

import { KITCHEN_FLOOR, KITCHEN_ROOM, kitchenRoom, kitchenStyleFor, MIN_READABLE, TYPE_SCALE, type TypeRole } from "../src/ui/type";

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

test("R83: a board card's text is never over its role's tablet size on the fluid scale, at every width and height", () => {
  const roles: [TypeRole, number][] = [["bodyLg", KITCHEN_FLOOR.text], ["label", KITCHEN_FLOOR.text], ["h2", KITCHEN_FLOOR.big], ["h3", KITCHEN_FLOOR.big], ["h1", KITCHEN_FLOOR.big]];
  for (const [role, floor] of roles) {
    for (const width of [360, 600, 686, 800, 1024, 1440]) {
      for (const height of [540, 600, 720, 1280]) {
        const card = kitchenStyleFor(role, floor, "latin", width, kitchenRoom(height), true).fontSize as number;
        const board = kitchenStyleFor(role, floor, "latin", width, kitchenRoom(height)).fontSize as number;
        assert.ok(card <= TYPE_SCALE[role].max, `${role} ${width}x${height}: ${card} > ${TYPE_SCALE[role].max}`);
        assert.ok(card <= board && card >= MIN_READABLE, `${role} ${width}x${height}`);
      }
    }
  }
});

test("R83: the board's columns each scroll on their own and its cards use the capped text (kc)", () => {
  const board = readFileSync(new URL("../../../apps/partner/app/(kitchen)/orders.tsx", import.meta.url), "utf8");
  assert.match(board, /<ScrollView testID=\{testID \? `\$\{testID\}-scroll` : undefined\} style=\{\{ flex: 1, minHeight: 0 \}\}/);
  assert.match(board, /col: \{ flex: 1, minWidth: 0, minHeight: 0,/);
  for (const card of ["CookingCard", "PickupReadyCard", "ReadyCard"]) {
    const body = board.slice(board.indexOf(`function ${card}(`), board.indexOf("\n}\n", board.indexOf(`function ${card}(`)));
    assert.doesNotMatch(body, /[^\w.]k\.(text|muted|label|code|item)\b/, card);
  }
  const cards = readFileSync(new URL("../../../apps/partner/lib/orderCards.tsx", import.meta.url), "utf8");
  assert.match(cards, /export const kc = kitchenStyles\(KITCHEN_TEXT, \{ cap: true \}\)/);
  assert.match(cards, /const tx = big \? k : kc;/);
});

test("R84: a short window keeps the three columns under a one-row header (chips whole, the rest behind More); R83 rail and count", () => {
  const board = readFileSync(new URL("../../../apps/partner/app/(kitchen)/orders.tsx", import.meta.url), "utf8");
  assert.match(board, /const tabs = !expanded;/);
  assert.match(board, /if \(short && !phone\) \{[\s\S]*?testID="header-row"[\s\S]*?<ChipRow items=\{\[\["status"/);
  assert.match(board, /fitChips\(items\.map/);
  assert.match(board, /testID="header-more"/);
  // a tablet upright: the order tabs wrap, each whole (never cut at the edge); a phone keeps the one scrolling row
  assert.match(board, /\? <View accessibilityRole="tablist" testID="order-tabs" style=\{\[tabsStyle, \{ flexWrap: "wrap", flexGrow: 0 \}\]\}>/);
  assert.match(board, /<Text style=\{\[k\.label, \{ flexShrink: 1 \}\]\}>\{title\}<\/Text>\s*<View style=\{\{ flexShrink: 0 \}\}><Count/);
  const shell = readFileSync(new URL("../../../apps/partner/app/(kitchen)/_layout.tsx", import.meta.url), "utf8");
  assert.match(shell, /style=\{\[s\.rail, \{ width: size\.column \+ space\[2\] \+ insets\.left \}, hide\]\}/);
});
