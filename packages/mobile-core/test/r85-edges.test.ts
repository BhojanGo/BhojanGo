// node --test: R85 pins. Nothing that scrolls or draws a map runs under a tablet's taskbar; the sign-in form re-anchors after the
// keyboard goes (it stayed scrolled with the country code under the header at text 2.0); the heart never sits on Back.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const src = (p: string) => readFileSync(new URL(`../../../${p}`, import.meta.url), "utf8");

test("R85: the anchor hook runs the closed rule on each layout for 3 s after the keyboard goes", () => {
  const hook = src("packages/mobile-core/src/ui/scroll-to-end-on-keyboard.ts");
  assert.match(hook, /closedAt\.current = Date\.now\(\);/);
  assert.match(hook, /if \(!Keyboard\.isVisible\(\) && Date\.now\(\) - closedAt\.current < 3000\) void toAnchor\(true\);/);
});

test("R85: maps and scrolls that reach the window's foot end above the system bar", () => {
  const map = src("apps/rider/lib/map.tsx");
  assert.match(map, /const foot = \(props\.visible \?\? props\.height\) >= props\.height \? insets\.bottom : 0;/);
  assert.match(map, /<MapCredit bottom=\{covered\} right/);
  const track = src("apps/customer/app/order/[id].tsx");
  assert.match(track, /sideBySide && \{ flexDirection: "row", paddingBottom: safeBottom \}/);
  assert.match(track, /const mapHeight = sideBySide \? screen - safeBottom : screen;/);
  assert.match(track, /backgroundColor: color\.white, paddingBottom: safeBottom \}/);
  assert.doesNotMatch(track, /paddingBottom: space\[6\], paddingHorizontal: space\[5\], paddingBottom: space\[6\] \+ safeBottom/);
  const menu = src("apps/customer/components/KitchenMenu.tsx");
  assert.equal((menu.match(/style=\{foot \? \{ marginBottom: foot \} : undefined\}/g) ?? []).length, 2);
});

test("R85: the rider's sheet leaves the map credit its corner; the dish heart stacks under Back on a narrow strip", () => {
  assert.match(src("apps/rider/app/(tabs)/drive.tsx"), /screenH - topH - touch\.min - lift\)/);
  const item = src("apps/customer/app/item.tsx");
  assert.match(item, /const stacked = wide && strip < 2 \* touch\.min \+ 3 \* space\[4\];/);
  assert.match(item, /left: space\[4\], top: space\[4\] \+ touch\.min \+ space\[2\]/);
});

test("R85: the phone/tablet lock is decided again when the screen's size changes (600 dp exactly stays a tablet)", () => {
  const src = readFileSync(new URL("../src/ui/orientation.ts", import.meta.url), "utf8");
  assert.match(src, /return Math\.min\(screen\.width, screen\.height\) < PHONE_MAX_DP \? "portrait" : "free";/);
  assert.match(src, /Dimensions\.addEventListener\("change", \(\{ screen \}: \{ screen: ScaledSize \}\) => apply\(screen\)\)/);
  assert.match(src, /return \(\) => sub\.remove\(\);/);
});
