// R75: backend/shared/design_tokens.py (what the emails and PDFs read) is generated from tokens.js and never drifts.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const { render } = require("../scripts/emit-python");

test("backend/shared/design_tokens.py matches tokens.js (run: node packages/ui/scripts/emit-python.js)", () => {
  const file = fs.readFileSync(path.join(__dirname, "../../../backend/shared/design_tokens.py"), "utf8");
  assert.equal(file.replace(/\r\n/g, "\n"), render());
});
