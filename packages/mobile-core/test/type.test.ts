// node --test: the apps' type scale (src/ui/type.ts) and the lint rule that keeps
// every font size on it (eslint/no-raw-font-size.js).
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { describe, it, test } from "node:test";

import { RuleTester } from "eslint";

import {
  BODY_FONT_SCALE, capForSize, CONTROL_FONT_SCALE, DENSE_FONT_SCALE, face, HEADING_FONT_SCALE, KITCHEN_FLOOR, kitchenStyleFor, kitchenStyles, familyFor, field, MIN_READABLE, num, scriptFor, setTypeScript, setTypeWidth, sizeAt, scaledText, lineRatioFor, textStyles, type,
  TYPE_RANGES, TYPE_ROLES, TYPE_SCALE, typeScript, typeStyleFor, typeWidth,
} from "../src/ui/type.ts";

const require = createRequire(import.meta.url);
const rule = require("../eslint/no-raw-font-size.js");
const plugin = require("../eslint/index.js");
const tokens = require("@bhojango/ui/tokens");

test("R66 the type scale: page title 22→30 bold, section 18→24, card 16→20, body 15→17, secondary 14→16, caption 12→14", () => {
  assert.deepEqual(Object.fromEntries(TYPE_ROLES.map((r) => [r, [...TYPE_RANGES[r]]])), {
    display: [22, 30], h1: [22, 30], h2: [18, 24], h3: [16, 20], bodyLg: [15.5, 18], body: [15, 17], label: [14, 16], small: [14, 16], caption: [12, 14],
  });
  const weights = Object.fromEntries(TYPE_ROLES.map((r) => [r, TYPE_SCALE[r].weight]));
  assert.deepEqual(weights, {
    display: "700", h1: "700", h2: "600", h3: "600", bodyLg: "400", body: "400", label: "600", small: "400", caption: "700",
  });
  assert.equal(MIN_READABLE, 12);
});

test("font-setting caps: body and secondary 2.0, headings and titles 1.3, buttons, chips, tab bar, search hint and captions 1.5", () => {
  assert.deepEqual(Object.fromEntries(TYPE_ROLES.map((r) => [r, TYPE_SCALE[r].cap])), {
    display: 1.3, h1: 1.3, h2: 1.3, h3: 1.3, bodyLg: 2, body: 2, label: 2, small: 2, caption: 1.5,
  });
  assert.equal(HEADING_FONT_SCALE, 1.3);
  assert.equal(BODY_FONT_SCALE, 2);
  assert.equal(CONTROL_FONT_SCALE, 1.5);
  assert.equal(DENSE_FONT_SCALE, 1.5);
  for (let w = 320; w <= 900; w += 7) {
    for (const r of TYPE_ROLES) assert.equal(capForSize(sizeAt(r, w), w), TYPE_SCALE[r].cap, `${r} at ${w}`);
  }
  assert.equal(capForSize(undefined), 2);
  assert.equal(capForSize(40), 1.3, "kitchen figures");
});

test("R66 fluid: min to 360 dp, max from 840 dp, linear between in 0.5 dp steps; a small phone, a Pixel 8 Pro and a tablet differ", () => {
  for (const r of TYPE_ROLES) {
    for (const w of [300, 359, 360]) assert.equal(sizeAt(r, w), TYPE_SCALE[r].min, `${r} at ${w}`);
    for (const w of [840, 1280]) assert.equal(sizeAt(r, w), TYPE_SCALE[r].max, `${r} at ${w}`);
    let last = 0;
    for (let w = 360; w <= 840; w += 10) {
      const s = sizeAt(r, w);
      assert.ok(s >= last, `${r} grows at ${w}`);
      assert.equal(s * 2, Math.round(s * 2), `${r} at ${w} is a 0.5 step`);
      last = s;
    }
  }
  assert.deepEqual([360, 448, 800].map((w) => sizeAt("body", w)), [15, 15.5, 17]);
  assert.deepEqual([360, 448, 800].map((w) => sizeAt("h1", w)), [22, 23.5, 29.5]);
  assert.ok(sizeAt("h1", 686) > sizeAt("h1", 448) && sizeAt("body", 686) > sizeAt("body", 360));
});

test("Inter for every role; caption is uppercase; the tokens follow the screen size", () => {
  setTypeScript("latin");
  assert.equal(type.display.fontFamily, "Inter_700Bold");
  assert.equal(type.h1.fontFamily, "Inter_700Bold");
  assert.equal(type.h2.fontFamily, "Inter_600SemiBold");
  assert.equal(type.h3.fontFamily, "Inter_600SemiBold");
  assert.equal(type.label.fontFamily, "Inter_600SemiBold");
  assert.equal(type.body.fontFamily, "Inter_400Regular");
  assert.equal(type.small.fontFamily, "Inter_400Regular");
  assert.equal(type.caption.fontFamily, "Inter_700Bold");
  assert.equal(type.caption.textTransform, "uppercase");
  assert.ok((type.caption.letterSpacing ?? 0) > 0);
  assert.equal(type.display.letterSpacing, -0.3);
  assert.equal(typeWidth(), 360);
  for (const r of TYPE_ROLES) {
    const s = type[r];
    assert.equal(s.fontSize, TYPE_SCALE[r].min, r);
    assert.ok((s.lineHeight ?? 0) >= (s.fontSize ?? 0), `${r} line height`);
    assert.ok((s.fontSize ?? 0) >= 12, `${r} is readable`);
  }
  setTypeWidth(840);
  try {
    for (const r of TYPE_ROLES) assert.equal(type[r].fontSize, TYPE_SCALE[r].max, r);
    const s = textStyles({ title: ["h3"] });
    assert.equal(s.title.fontSize, 20);
    assert.equal(field.h1.fontSize, 30);
  } finally {
    setTypeWidth(360);
  }
  assert.equal(type.h3.fontSize, 16);
});

test("an Indian-script language gets its Noto Sans face for every role", () => {
  assert.equal(scriptFor("hi"), "devanagari");
  assert.equal(scriptFor("mr"), "devanagari");
  assert.equal(scriptFor("te"), "telugu");
  assert.equal(scriptFor("ta"), "tamil");
  assert.equal(scriptFor("kn"), "kannada");
  assert.equal(scriptFor("bn"), "bengali");
  assert.equal(scriptFor("en"), "latin");
  assert.equal(scriptFor("es"), "latin");
  assert.equal(scriptFor(null), "latin");
  assert.equal(familyFor("telugu", "600"), "NotoSansTelugu_600SemiBold");

  setTypeScript("devanagari");
  try {
    assert.equal(typeScript(), "devanagari");
    assert.equal(type.h1.fontFamily, "NotoSansDevanagari_700Bold");
    assert.equal(type.body.fontFamily, "NotoSansDevanagari_400Regular");
    assert.equal(type.caption.fontFamily, "NotoSansDevanagari_700Bold");
    assert.equal(type.h1.letterSpacing, undefined, "no tracking on Indic scripts");
    assert.ok((type.body.lineHeight ?? 0) > (typeStyleFor("body", "latin").lineHeight ?? 0), "more leading for matras");
    assert.equal(face("700").fontFamily, "NotoSansDevanagari_700Bold");
    // textStyles and field follow the script too
    const s = textStyles({ title: ["h3", { color: "#000" }] });
    assert.equal(s.title.fontFamily, "NotoSansDevanagari_600SemiBold");
    assert.equal(s.title.color, "#000");
    assert.equal(field.body.fontFamily, "NotoSansDevanagari_400Regular");
  } finally {
    setTypeScript("latin");
  }
});

test("textStyles keeps view styles and resolves text styles at read time", () => {
  const s = textStyles({ card: { padding: 8 } }, { title: ["h3"], amount: ["label", num] });
  assert.deepEqual(s.card, { padding: 8 });
  assert.equal(s.title.fontSize, 16);
  assert.deepEqual(s.amount.fontVariant, ["tabular-nums"]);
  setTypeScript("tamil");
  try {
    assert.equal(s.title.fontFamily, "NotoSansTamil_600SemiBold");
  } finally {
    setTypeScript("latin");
  }
  assert.equal(s.title.fontFamily, "Inter_600SemiBold");
  assert.equal(field.bodyLg.lineHeight, undefined, "inputs centre their line themselves");
});

// ── the lint rule ───────────────────────────────────────────────────────────

RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;
const tester = new RuleTester({
  languageOptions: { ecmaVersion: "latest", sourceType: "module", parserOptions: { ecmaFeatures: { jsx: true } } },
});

tester.run("no-raw-font-size", rule, {
  valid: [
    "const a = <Text style={[type.small, { color: c }]} />;",
    "const s = { title: { fontSize: type.h3.fontSize, color: c } };",
    "const a = <SvgText fontSize={type.h3.fontSize} />;",
    "const s = { fontSize: big ? type.display.fontSize : type.h3.fontSize };",
    "const s = { caption: { fontSize: type.caption.fontSize } };",
    "const s = { input: { fontSize: field.body.fontSize } };",
    "const s = { lineHeight: 20, letterSpacing: 1 };",
  ],
  invalid: [
    { code: "const s = StyleSheet.create({ x: { fontSize: 16 } });", errors: [{ messageId: "raw" }] },
    { code: "const a = <Text style={[textFont('700'), { fontSize: 15, color: c }]} />;", errors: [{ messageId: "raw" }] },
    { code: "const a = <Text style={{ fontSize: 12 }} />;", errors: [{ messageId: "raw" }] },
    { code: "const a = <Text style={{ fontSize: 13 }} />;", errors: [{ messageId: "raw" }] },
    { code: "const s = { payee: { fontSize: 11, textTransform: 'uppercase' } };", errors: [{ messageId: "tooSmall" }] },
    { code: "const s = { fontSize: big ? 52 : 20 };", errors: [{ messageId: "raw" }] },
    { code: "const s = { fontSize: wide ? 18 : 11 };", errors: [{ messageId: "tooSmall", data: { size: "11" } }] },
    { code: "const s = { fontSize: Math.round(size * 0.36) };", errors: [{ messageId: "raw" }] },
    { code: "const s = { fontSize: size };", errors: [{ messageId: "raw" }] },
    { code: "const s = { 'fontSize': 18 };", errors: [{ messageId: "raw" }] },
    { code: "const s = { ['fontSize']: 18 };", errors: [{ messageId: "raw" }] },
    { code: "const a = <SvgText fontSize={18} />;", errors: [{ messageId: "raw" }] },
    { code: "const a = <SvgText fontSize=\"9\" />;", errors: [{ messageId: "tooSmall", data: { size: "9" } }] },
    { code: "const s = { fontSize: other.h3.fontSize };", errors: [{ messageId: "raw" }] },
  ],
});

test("the plugin's flat config turns the rule on and spares only the token file", () => {
  assert.equal(plugin.recommended.rules["bhojango-native/no-raw-font-size"], "error");
  assert.ok(plugin.recommended.ignores.some((g: string) => g.endsWith("src/ui/type.ts")));
  assert.equal(plugin.rules["no-raw-font-size"], rule);
});

test("R54: the kitchen's sizes never go under their floor, on any tablet, in any script", () => {
  for (const width of [360, 600, 834, 1024, 1440]) {
    for (const script of ["latin", "telugu"] as const) {
      const body = kitchenStyleFor("bodyLg", KITCHEN_FLOOR.text, script, width);
      const big = kitchenStyleFor("h2", KITCHEN_FLOOR.big, script, width);
      assert.ok((body.fontSize as number) >= 18, `${script} ${width}: ${body.fontSize}`);
      assert.ok((big.fontSize as number) >= 24, `${script} ${width}: ${big.fontSize}`);
      assert.ok((body.lineHeight as number) > (body.fontSize as number));
    }
  }
  // above the floor the scale's own size stands (h1 is 30 on a tablet)
  assert.equal(kitchenStyleFor("h1", KITCHEN_FLOOR.big, "latin", 1440).fontSize, 30);
  setTypeWidth(834);
  const k = kitchenStyles({ body: ["bodyLg", KITCHEN_FLOOR.text, { color: "#111418" }] });
  assert.equal(k.body.fontSize, 21.5);
  assert.equal(k.body.color, "#111418");
  setTypeWidth(360);
});

test("R66: the kitchen floors grow with the window: a tablet's order text is larger than the small phone's", () => {
  const at = (w: number) => kitchenStyleFor("bodyLg", KITCHEN_FLOOR.text, "latin", w).fontSize as number;
  assert.equal(at(360), 18);
  assert.ok(at(600) > at(360));
  assert.equal(at(840), 21.5);
  assert.equal(at(1440), 21.5);
});

// ── R59E: every Text comes from mobile-core and has a role ─────────────────

test("no-native-text: Text is imported from mobile-core, and a Text outside another Text needs a style", () => {
  const rule2 = require("../eslint/no-native-text.js");
  const t2 = new RuleTester({ languageOptions: { ecmaVersion: "latest", sourceType: "module", parserOptions: { ecmaFeatures: { jsx: true } } } });
  t2.run("no-native-text", rule2, {
    valid: [
      "import { Text } from '@bhojango/mobile-core'; const a = <Text style={type.body}>x</Text>;",
      "import { View } from 'react-native'; const a = <View />;",
      "const a = <Text style={type.body}>a <Text>nested</Text></Text>;",
      "const a = <Txt variant='body'>a <Text>nested</Text></Txt>;",
      "const a = <Text {...rest}>x</Text>;",
    ],
    invalid: [
      { code: "import { Text, View } from 'react-native';", errors: [{ messageId: "native" }] },
      { code: "const a = <Text>no role</Text>;", errors: [{ messageId: "noRole" }] },
    ],
  });
});

test("the plugin turns no-native-text on", () => {
  assert.equal(plugin.recommended.rules["bhojango-native/no-native-text"], "error");
});

test("R61: line height is a ratio of the scaled size: body 1.4+, Indian scripts 1.55+, never under the glyphs", () => {
  for (const r of TYPE_ROLES) {
    const sc = TYPE_SCALE[r];
    assert.ok(sc.lineHeight >= (sc.cap === 2 ? 1.4 : 1.3), `${r} ${sc.lineHeight}`);
    for (const script of ["devanagari", "telugu", "tamil", "kannada", "bengali"] as const) assert.ok(lineRatioFor(r, script) >= 1.5, `${r} ${script}`);
  }
  for (const [fs, cap, ratio] of [[1, 1.3, 1.3], [1.3, 1.3, 1.3], [2, 1.3, 1.3], [2, 2, 1.5], [1.15, 2, 1.45], [2, 1.5, 1.4]] as const) {
    const o = scaledText(16, ratio, fs, cap);
    assert.equal(o.fontSize, 16 * Math.min(fs, cap), `size at ${fs}/${cap}`);
    assert.ok(o.lineHeight >= o.fontSize * ratio - 0.01 && o.lineHeight >= o.fontSize * 1.3, `line at ${fs}/${cap}: ${o.lineHeight}`);
  }
  assert.ok(scaledText(14, undefined, 1, 2).lineHeight >= 14 * 1.4, "no line height asked: still 1.4");
  assert.ok(scaledText(14, 1.2, 1, 2, "telugu").lineHeight >= 14 * 1.55, "Indian script: at least 1.55 whatever the style asked");
  assert.equal(scaledText(14, 1.5, 0.85, 2).fontSize, 14, "a text size below 1 never shrinks the text");
});
