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
    assert.match(code, /ref=\{anchorRef\} onLayout=\{relayout\} style=\{\[styles\.boxes/, app);
    assert.match(code, /ref=\{scrollRef\} onLayout=\{onScrollLayout\}/, app);
  }
});

test("legal links wrap their note instead of squeezing the link into Priv/acy/policy", () => {
  const account = read("packages/mobile-core/src/account.tsx");
  assert.match(account, /row: \{[^}]*flexWrap: "wrap"/);
  assert.doesNotMatch(account, /color: c\.link, flex: 1 \}/);
});


test("R64: every sign-in and code screen keeps its input block (field + submit) above the keyboard", () => {
  for (const app of ["customer", "rider"]) {
    const s = read(`apps/${app}/app/sign-in.tsx`);
    assert.match(s, /useScrollToAnchorOnKeyboard\(\)/, `${app} sign-in`);
    assert.match(s, /ref=\{anchorRef\} onLayout=\{relayout\}/, `${app} sign-in`);
    assert.doesNotMatch(s, /scrollToEnd|useScrollToEndOnKeyboard/, `${app} sign-in`);
    const c = read(`apps/${app}/app/code.tsx`);
    assert.match(c, /ref=\{submitRef\}/, `${app} code: the in-page Verify belongs to the block`);
  }
  assert.match(read("apps/partner/lib/split.tsx"), /useScrollToAnchorOnKeyboard\(\)/);
  for (const screen of ["sign-in", "code"]) assert.match(read(`apps/partner/app/${screen}.tsx`), /<SplitInput>/, `partner ${screen}`);
});

test("R83: city search with the keyboard up: room after a short list, so the scroll stops at the search block's top (Moto g31, v9)", () => {
  const hook = read("packages/mobile-core/src/ui/scroll-to-end-on-keyboard.ts");
  assert.match(hook, /if \(to === "field"\) setTail\(Math\.max\(viewport\.current, 1\)\)/); // a whole scroll view of room while it is up
  assert.match(hook, /keyboardDidHide", \(\) => \{ keyboardUp\.current = false; setTail\(0\); \}/); // and none once it is down
  const where = read("apps/customer/app/where.tsx");
  assert.match(where, /blockRef: searchBlock, tail \} = useScrollToEndOnKeyboard\("field"\)/);
  assert.match(where, /\{tail \? <View testID="where-keyboard-room" style=\{\{ height: tail \}\} \/> : null\}\s*<\/ScrollView>/);
});
