// node --test: R59 WCAG AA contrast of the design tokens' text and control pairs (node packages/ui/contrast.js prints the table).
const test = require("node:test");
const assert = require("node:assert/strict");
const { check, ratio } = require("../contrast.js");

test("every text / background pair the apps draw meets its WCAG AA minimum", () => {
  const failing = check().filter((r) => !r.ok).map((r) => `${r.what}: ${r.ratio.toFixed(2)} < ${r.min}`);
  assert.deepEqual(failing, []);
});

test("the ratio is the WCAG one (black on white is 21, a colour on itself 1)", () => {
  assert.equal(Math.round(ratio("#000000", "#FFFFFF")), 21);
  assert.equal(ratio("#7A878A", "#7A878A"), 1);
});
