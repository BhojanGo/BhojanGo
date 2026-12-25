// node --test: R59G layout fixes that the screenshot run found, pinned in source so they cannot quietly come back.
// (The screenshots themselves are the proof; these fail fast in CI when a one-line rule is dropped.)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (p: string) => readFileSync(new URL(`../../../${p}`, import.meta.url), "utf8");

test("customer home: the city name is one line with an ellipsis; the search hint wraps to two lines, never cut, capped below 1.3x", () => {
  const home = read("apps/customer/app/(tabs)/home.tsx");
  assert.match(home, /testID="location-city" longText numberOfLines=\{1\} ellipsizeMode="tail"/); // R63: a place name is long free text
  assert.match(home, /numberOfLines=\{2\} maxFontSizeMultiplier=\{HINT_FONT_SCALE\}[^>]*>\{t\("app\.home\.search_hint"\)\}/); // R63
  const cap = Number(/const HINT_FONT_SCALE = ([\d.]+);/.exec(home)?.[1]);
  assert.ok(cap >= 1 && cap <= 1.3, `hint cap ${cap}`);
});

test("customer cart: the payment bar is one line (its explanation is in the page, where it cannot hide the tip)", () => {
  const bag = read("apps/customer/app/bag.tsx");
  assert.match(bag, /numberOfLines=\{1\}[^>]*>\{t\(`checkout\.method_\$\{method\}`\)\}<\/Text>/);
  assert.match(bag, /testID="method-note"/);
  assert.doesNotMatch(bag, /\{t\(`checkout\.method_\$\{method\}_sub`\)\}<\/Text>\s*<\/Text>/);
});

test("customer and rider code screens keep the boxes above the keyboard (scroll the boxes into view)", () => {
  for (const app of ["customer", "rider"]) {
    const code = read(`apps/${app}/app/code.tsx`);
    assert.match(code, /useScrollToAnchorOnKeyboard\(\)/, app);
    assert.match(code, /onLayout=\{onAnchorLayout\} style=\{\[styles\.boxes/, app);
    assert.match(code, /ref=\{scrollRef\} onLayout=\{onScrollLayout\}/, app);
  }
});

test("legal links wrap their note instead of squeezing the link into Priv/acy/policy", () => {
  const account = read("packages/mobile-core/src/account.tsx");
  assert.match(account, /row: \{[^}]*flexWrap: "wrap"/);
  assert.doesNotMatch(account, /color: c\.link, flex: 1 \}/);
});

