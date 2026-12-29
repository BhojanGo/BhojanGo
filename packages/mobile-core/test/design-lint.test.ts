// node --test: the round-58 design-token lint rules (eslint/no-raw-color.js, no-raw-spacing.js,
// no-raw-font-style.js) catch every raw pattern and leave the tokens alone.
import { createRequire } from "node:module";
import { test } from "node:test";

import { RuleTester } from "eslint";

const require = createRequire(import.meta.url);
const plugin = require("../eslint/index.js");

const tester = new RuleTester({
  languageOptions: { ecmaVersion: "latest", sourceType: "module", parserOptions: { ecmaFeatures: { jsx: true } } },
});

test("no-raw-color: tokens pass; hex, rgb(), named colours in colour slots fail", () => tester.run("no-raw-color", plugin.rules["no-raw-color"], {
  valid: [
    `const s = { backgroundColor: color.peacock, color: dark.text };`,
    "const s = { backgroundColor: `${color.white}D9` };",
    `const s = { backgroundColor: "transparent", borderColor: "transparent" };`,
    `<Path stroke={color.kohl} fill="none" />`,
    `const t = "Order #123 is ready", u = "#abc is a ticket";`,
    `const s = { color: c ? color.kohl : color.white };`,
  ],
  invalid: [
    { code: `const s = { backgroundColor: "#FBF1DC" };`, errors: [{ messageId: "raw" }] },
    { code: `const VEG = "#2E7D32";`, errors: [{ messageId: "raw" }] },
    { code: `const s = { scrim: "rgba(17,20,24,0.4)" };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { color: "hsl(10, 20%, 30%)" };`, errors: [{ messageId: "raw" }] },
    { code: `<Path stroke="#fff" />`, errors: [{ messageId: "raw" }] },
    { code: `<Circle fill="white" />`, errors: [{ messageId: "raw" }] },
    { code: `const s = { color: "white" };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { borderColor: ok ? "#fff" : color.line };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { shadowColor: "#111418" };`, errors: [{ messageId: "raw" }] },
  ],
}));

test("no-raw-spacing: tokens, 0, 1, strings and computed pass; literals fail, near ones autofix", () => tester.run("no-raw-spacing", plugin.rules["no-raw-spacing"], {
  valid: [
    `const s = { padding: space[4], gap: space[2], borderRadius: radius.card };`,
    `const s = { margin: 0, marginTop: 1, borderRadius: 0 };`,
    `const s = { width: "50%", marginTop: "auto", paddingHorizontal: "5%" };`,
    `const s = { paddingBottom: bottom + space[2], marginLeft: -space[2] };`,
    `const s = { paddingTop: space[8] + space[2], paddingBottom: space[12] * 3 };`,
    `const s = { width: 44, height: 44, top: 6, left: 10, borderWidth: 2 };`,
    `const s = { borderRadius: size / 2 };`,
  ],
  invalid: [
    { code: `const s = { padding: 12 };`, output: `const s = { padding: space[3] };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { marginTop: 6 };`, output: `const s = { marginTop: space[2] };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { gap: 14, rowGap: 10 };`, output: `const s = { gap: space[4], rowGap: space[3] };`, errors: 2 },
    { code: `const s = { borderRadius: 16 };`, output: `const s = { borderRadius: radius.card };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { borderRadius: 999 };`, output: `const s = { borderRadius: radius.pill };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { borderTopLeftRadius: 12 };`, output: `const s = { borderTopLeftRadius: space[3] };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { paddingTop: big ? 20 : 4 };`, output: `const s = { paddingTop: big ? space[5] : space[1] };`, errors: 2 },
    // more than 2 dp from a token, or negative: reported, not rewritten
    { code: `const s = { padding: 28 };`, output: null, errors: [{ messageId: "raw" }] },
    { code: `const s = { paddingBottom: 140 };`, output: null, errors: [{ messageId: "raw" }] },
    { code: `const s = { marginLeft: -10 };`, output: null, errors: [{ messageId: "raw" }] },
  ],
}));

test("no-raw-font-style: type tokens pass; fontFamily, fontWeight, numeric lineHeight fail", () => tester.run("no-raw-font-style", plugin.rules["no-raw-font-style"], {
  valid: [
    `const s = { ...face("700"), ...textFont("600") };`,
    `const s = { lineHeight: undefined };`,
    `const s = { lineHeight: type.body.lineHeight, fontFamily: familyFor(script, "400") };`,
    `const s = { fontWeight: weight };`,
  ],
  invalid: [
    { code: `const s = { fontFamily: "Inter_400Regular" };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { fontWeight: "700" };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { fontWeight: bold ? "700" : "400" };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { lineHeight: 22 };`, errors: [{ messageId: "raw" }] },
    { code: `<Text fontWeight="bold" />`, errors: [{ messageId: "raw" }] },
  ],
}));

test("no-shrink-text: the font rule: shrink props and allowFontScaling={false} fail, wrapping and the dense cap pass", () => tester.run("no-shrink-text", plugin.rules["no-shrink-text"], {
  valid: [
    `<Text style={type.body}>Hello</Text>`,
    `<Text maxFontSizeMultiplier={DENSE_FONT_SCALE} numberOfLines={1}>Tab</Text>`,
    `<Text allowFontScaling>Hi</Text>`,
  ],
  invalid: [
    { code: `<Text adjustsFontSizeToFit>Hi</Text>`, errors: [{ messageId: "shrink" }] },
    { code: `<Text numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.7}>Hi</Text>`, errors: [{ messageId: "shrink" }, { messageId: "shrink" }] },
    { code: `const p = { adjustsFontSizeToFit: true };`, errors: [{ messageId: "shrink" }] },
    { code: `<Text allowFontScaling={false}>Hi</Text>`, errors: [{ messageId: "noScale" }] },
  ],
}));

// R75: the font-size and width/height rules have a failing example each, on RN style objects and JSX props.
test("no-raw-font-size: tokens pass; numeric font sizes fail", () => tester.run("no-raw-font-size", plugin.rules["no-raw-font-size"], {
  valid: [`const s = { fontSize: type.h3.fontSize };`, `const s = [type.small, { color }];`],
  invalid: [
    { code: `const s = { fontSize: 15 };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { fontSize: big ? 52 : 20 };`, errors: 1 },
    { code: `const x = <SvgText fontSize={18} />;`, errors: [{ messageId: "raw" }] },
  ],
}));

test("no-raw-size: size tokens, percentages and 0/1 pass; numeric widths and heights fail", () => tester.run("no-raw-size", plugin.rules["no-raw-size"], {
  valid: [`const s = { width: size.icon, minHeight: touch.min, width: "100%", height: 1, width: 0 };`],
  invalid: [
    { code: `const s = { width: 48 };`, errors: [{ messageId: "raw" }] },
    { code: `const s = { minHeight: 56, maxWidth: 640 };`, errors: 2 },
    { code: `const x = <Icon size={20} />;`, errors: [{ messageId: "raw" }] },
  ],
}));
