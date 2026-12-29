// R75: the browser audit's copy of the type scale (tools/web/font_sizes.py) is the one in tokens.js.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const { fontSizeRanges, minReadable, adminTypeScale } = require("../tokens");

test("tools/web/font_sizes.py SCALE and MIN_READABLE match tokens.js", () => {
  const py = fs.readFileSync(path.join(__dirname, "../../../tools/web/font_sizes.py"), "utf8");
  const block = /SCALE = \{([\s\S]*?)\}\r?\n/.exec(py)[1];
  const got = Object.fromEntries([...block.matchAll(/"([\w-]+)": \((\d+), (\d+)\)/g)].map((m) => [m[1], [+m[2], +m[3]]]));
  assert.deepEqual(got, fontSizeRanges);
  assert.equal(+/MIN_READABLE = (\d+)/.exec(py)[1], minReadable);
  const admin = /ADMIN_SCALE = \{([\s\S]*?)\}\r?\n/.exec(py)[1];
  const gotAdmin = Object.fromEntries([...admin.matchAll(/"([\w-]+)": \((\d+), (\d+)\)/g)].map((m) => [m[1], [+m[2], +m[3]]]));
  assert.deepEqual(gotAdmin, Object.fromEntries(Object.entries(adminTypeScale).map(([r, t]) => [r, [t.min, t.max]])));
});
