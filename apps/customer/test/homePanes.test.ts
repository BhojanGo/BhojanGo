// node --test: R80 the home's two panes need a phone-wide menu pane (a 7" tablet upright opens the full restaurant page).
import assert from "node:assert/strict";
import { test } from "node:test";

import { homePanes, MENU_PANE_MIN, MENU_SHARE } from "../lib/homePanes.ts";

test("R80: a 7in tablet upright (600 dp, 80 dp rail) is one pane; an 8in+ upright (768 dp) and any expanded window split", () => {
  assert.equal(homePanes("medium", 600, 80, false), false);
  assert.equal(homePanes("medium", 768, 80, false), true);
  assert.equal(homePanes("expanded", 900, 80, false), true);
  assert.equal(homePanes("compact", 411, 0, false), false);
});

test("R80: the split happens exactly where the menu pane reaches a phone's width; large text keeps one pane", () => {
  const edge = Math.ceil(MENU_PANE_MIN / MENU_SHARE) + 80;
  assert.equal(homePanes("medium", edge, 80, false), true);
  assert.equal(homePanes("medium", edge - 2, 80, false), false);
  assert.equal(homePanes("medium", 800, 80, true), false);
});
