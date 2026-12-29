// node --test: R75 bhojango/no-raw-spacing: padding, margins, gaps and radii from the spacing steps and radius names only.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { RuleTester } = require("eslint");

const { plugin, typeScaleLint, scanSpacing } = require("../eslint-rules");

const tester = new RuleTester({
  languageOptions: { ecmaVersion: "latest", sourceType: "module", parserOptions: { ecmaFeatures: { jsx: true } } },
});

test("rule: steps and radius names pass; arbitrary lengths fail", () => tester.run("no-raw-spacing", plugin.rules["no-raw-spacing"], {
  valid: [
    `<div className="p-4 gap-6 mt-3.5 -mx-2 rounded-card rounded-t-sheet rounded-pill top-[calc(100%+8px)] pt-[env(safe-area-inset-top)] w-[300px]" />`,
    `const s = { padding: 0, margin: "auto", gap: 1, borderRadius: "50%" };`,
  ],
  invalid: [
    { code: `<div className="p-[37px]" />`, errors: [{ messageId: "cls" }] },
    { code: `<div className="md:mt-[14px] rounded-[24px]" />`, errors: [{ messageId: "cls" }, { messageId: "cls" }] },
    { code: "const c = `gap-[0.6rem] ${x}`;", errors: [{ messageId: "cls" }] },
    { code: `const s = { padding: 12 };`, errors: [{ messageId: "style" }] },
    { code: `const s = { borderRadius: "18px" };`, errors: [{ messageId: "style" }] },
  ],
}));

test("css lines: padding, margin, gap and radius in px or rem fail", () => {
  assert.deepEqual(scanSpacing(".a { padding: 12px 16px; }"), ["spacing in css"]);
  assert.deepEqual(scanSpacing(".a { border-radius: 1rem }"), ["spacing in css"]);
  assert.deepEqual(scanSpacing(".a { margin: 0 auto; gap: 0 }"), []);
});

test("the app config turns it on for code and css", () => {
  assert.equal(typeScaleLint[0].rules["bhojango/no-raw-spacing"], "error");
  assert.equal(typeScaleLint[2].rules["bhojango/no-raw-spacing"], "error");
});
