// node --test: the room every tab screen leaves for the floating tab bar (pure
// numbers, no React Native). The Maestro flow apps/customer/.maestro/tabbar-clearance.yaml
// checks the same thing on a phone.
import assert from "node:assert/strict";
import test from "node:test";

import {
  aboveTabBar, sceneEndSpace, TAB_BAR_BREATHING, TAB_BAR_GAP, TAB_BAR_HEIGHT, TAB_BAR_INSET_GAP, TAB_BAR_LIFT, tabBarBottom, tabBarClearance, tabBarZone, navZone, usesNavRail,
} from "../src/tabbar.ts";

test("the bar floats at the design's lift, higher only where the system navigation needs it", () => {
  assert.equal(tabBarBottom(0), TAB_BAR_LIFT);
  assert.equal(tabBarBottom(16), TAB_BAR_LIFT); // gesture navigation: 16 + 8 < 24
  assert.equal(tabBarBottom(48), 48 + TAB_BAR_INSET_GAP); // three-button navigation
  assert.equal(tabBarBottom(Number.NaN), TAB_BAR_LIFT);
  assert.equal(tabBarBottom(-5), TAB_BAR_LIFT);
});

test("the clearance is the bar's top edge plus breathing room, so the last row ends above the bar", () => {
  for (const inset of [0, 16, 24, 34, 48]) {
    const barTop = tabBarBottom(inset) + TAB_BAR_HEIGHT; // distance of the bar's top from the bottom edge
    const clearance = tabBarClearance(inset);
    assert.equal(clearance, barTop + TAB_BAR_BREATHING);
    assert.ok(clearance > barTop, `inset ${inset}: the end of the scroll sits above the bar`);
  }
  assert.equal(tabBarClearance(0), 24 + 64 + 24);
});

test("floating buttons stacked above the bar add their height and a gap", () => {
  assert.equal(tabBarClearance(0, [48]), tabBarClearance(0) + 48 + TAB_BAR_GAP);
  assert.equal(tabBarClearance(0, [48, 40]), tabBarClearance(0) + 48 + 40 + 2 * TAB_BAR_GAP);
  assert.equal(tabBarClearance(0, [0, Number.NaN]), tabBarClearance(0)); // nothing showing adds nothing
});

test("a floating button above the bar sits clear of it and inside the clearance", () => {
  for (const inset of [0, 24, 48]) {
    const pill = 48;
    const pillBottom = aboveTabBar(inset);
    assert.equal(pillBottom, tabBarBottom(inset) + TAB_BAR_HEIGHT + TAB_BAR_GAP);
    assert.ok(pillBottom + pill <= tabBarClearance(inset, [pill]), "the pill's top is within the room the scroll leaves");
  }
});

test("R8: screens end above the bar's band, so nothing sits under the bar at rest", () => {
  for (const inset of [0, 16, 24, 34, 48]) {
    const zone = tabBarZone(inset);
    assert.equal(zone, tabBarBottom(inset) + TAB_BAR_HEIGHT, "the band reaches the bar's top edge");
    // The screen's end space plus the band is the same room as before: the last row still ends above the bar.
    assert.equal(sceneEndSpace() + zone, tabBarClearance(inset));
    assert.equal(sceneEndSpace([48]) + zone, tabBarClearance(inset, [48]));
  }
  assert.equal(sceneEndSpace(), TAB_BAR_BREATHING);
  assert.equal(sceneEndSpace([48]), TAB_BAR_BREATHING + 48 + TAB_BAR_GAP);
});

test("R67: a rail replaces the bar on medium and expanded windows, and reserves no bottom band", () => {
  assert.equal(usesNavRail("compact"), false);
  assert.equal(usesNavRail("medium"), true);
  assert.equal(usesNavRail("expanded"), true);
  assert.equal(navZone("compact", 0), tabBarZone(0));
  assert.equal(navZone("medium", 34), 0);
  assert.equal(navZone("expanded", 0), 0);
});
