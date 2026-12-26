// node --test: R66 the responsive system (src/ui/responsive.ts) and its lint rule (eslint/no-raw-size.js).
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";

import { RuleTester } from "eslint";

import { columnsFor, measure, size, SIZE_RANGE, space, touch, windowClassFor } from "../src/ui/responsive";
import { setTypeWidth } from "../src/ui/type";

const require = createRequire(import.meta.url);
const plugin = require("../eslint/index.js");

test("window classes: compact < 600, medium 600-839, expanded >= 840; columns 1 / 2 / 3", () => {
  assert.deepEqual([360, 448, 599, 600, 701, 839, 840, 1097, 1280].map(windowClassFor),
    ["compact", "compact", "compact", "medium", "medium", "medium", "expanded", "expanded", "expanded"]);
  assert.deepEqual((["compact", "medium", "expanded"] as const).map((c) => columnsFor(c)), [1, 2, 3]);
});

test("spacing, tap targets and sizes grow on the type's curve: phone values at 360, 1.5x spacing from 840", () => {
  setTypeWidth(360);
  assert.deepEqual([space[1], space[2], space[3], space[4], space[5], space[6], space[8], space[12]], [4, 8, 12, 16, 20, 24, 32, 48]);
  assert.deepEqual([touch.min, touch.primary, touch.rider], [48, 56, 64]);
  assert.equal(size.icon, SIZE_RANGE.icon[0]);
  setTypeWidth(840);
  try {
    assert.deepEqual([space[4], space[5], space[8]], [24, 30, 48]);
    assert.deepEqual([touch.min, touch.primary, touch.rider], [56, 64, 72]);
    for (const k of Object.keys(SIZE_RANGE) as (keyof typeof SIZE_RANGE)[]) assert.equal(size[k], SIZE_RANGE[k][1], k);
    setTypeWidth(600);
    assert.ok(space[4] > 16 && space[4] < 24, `medium card padding ${space[4]}`);
    assert.ok(touch.min >= 48);
  } finally {
    setTypeWidth(360);
  }
});

const tester = new RuleTester({ languageOptions: { ecmaVersion: "latest", sourceType: "module", parserOptions: { ecmaFeatures: { jsx: true } } } });

test("no-raw-size: tokens, 0, 1, strings and computed pass; width/height literals and size props fail", () => tester.run("no-raw-size", plugin.rules["no-raw-size"], {
  valid: [
    `const s = { width: size.icon, minHeight: touch.min, maxWidth: size.form, height: "100%", flexBasis: 0, borderWidth: 2 };`,
    `const s = { width: 1, height: 0, minHeight: h - 8 };`,
    `<Icon size={size.iconSm} />`,
    `<Svg width={size.iconLg} height={size.iconLg} viewBox="0 0 24 24"><Rect width={10} height={4} /><Circle r={3} /></Svg>`,
  ],
  invalid: [
    { code: `const s = { width: 48 };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { minHeight: 56, maxWidth: 640 };`, errors: [{ messageId: "raw" }, { messageId: "raw" }] },
    { code: `const s = { height: wide ? 300 : size.map };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { flexBasis: 280 };`, errors: [{ messageId: "raw" }] },
    { code: `<Icon size={20} />`, errors: [{ messageId: "raw" }] },
    { code: `<PlateArt size={96} />`, errors: [{ messageId: "raw" }] },
    { code: `<Svg width={28} height={28} />`, errors: [{ messageId: "raw" }, { messageId: "raw" }] },
  ],
}));

test("the plugin turns no-raw-size on, and exempts only the size token file", () => {
  assert.equal(plugin.recommended.rules["bhojango-native/no-raw-size"], "error");
  assert.ok(plugin.recommended.ignores.some((g: string) => g.endsWith("src/ui/responsive.ts")));
});

test("measure: a page keeps its measure, centred; the default is the text page's", () => {
  setTypeWidth(360);
  assert.deepEqual(measure(size.form), { width: "100%", maxWidth: SIZE_RANGE.form[0], alignSelf: "center" });
  assert.equal(measure().maxWidth, SIZE_RANGE.content[0]);
  setTypeWidth(840);
  assert.equal(measure(size.form).maxWidth, SIZE_RANGE.form[1]);
});
