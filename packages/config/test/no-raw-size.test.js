// node --test: R66 bhojango/no-raw-size: widths and heights from the spacing steps, named sizes and percentages only.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { RuleTester } = require("eslint");

const { plugin, typeScaleLint, scanSizes } = require("../eslint-rules");

const tester = new RuleTester({
  languageOptions: { ecmaVersion: "latest", sourceType: "module", parserOptions: { ecmaFeatures: { jsx: true } } },
});

test("rule: tokens, steps and relative values pass; fixed lengths fail", () => tester.run("no-raw-size", plugin.rules["no-raw-size"], {
  valid: [
    `<div className="w-10 h-12 min-h-tap max-w-form w-icon basis-card size-avatar w-full h-screen max-w-[calc(100%-2rem)] h-[60dvh] w-[45%] min-w-0" />`,
    `<div className="p-[13px] text-[#111] grid-cols-[minmax(0,1fr)_auto]" />`,
    `const s = { width: "100%", maxWidth: "min(100%, 40vw)", height: 0, minWidth: 1 };`,
  ],
  invalid: [
    { code: `<div className="w-[300px]" />`, errors: [{ messageId: "cls" }] },
    { code: `<div className="md:min-h-[44px] max-w-[40rem]" />`, errors: [{ messageId: "cls" }, { messageId: "cls" }] },
    { code: "const c = `basis-[280px] ${x}`;", errors: [{ messageId: "cls" }] },
    { code: `const s = { width: 300 };`, errors: [{ messageId: "style" }] },
    { code: `const s = { maxHeight: "52px" };`, errors: [{ messageId: "style" }] },
  ],
}));

test("css lines: width/height in px or rem fail", () => {
  assert.deepEqual(scanSizes(".a { width: 300px; }"), ["width/height in css"]);
  assert.deepEqual(scanSizes(".a { max-height: 12rem }"), ["width/height in css"]);
  assert.deepEqual(scanSizes(".a { width: 100%; height: auto }"), []);
});

test("the app config turns it on for code and css", () => {
  assert.equal(typeScaleLint[0].rules["bhojango/no-raw-size"], "error");
  assert.equal(typeScaleLint[2].rules["bhojango/no-raw-size"], "error");
});
