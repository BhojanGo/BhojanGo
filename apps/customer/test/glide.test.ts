// node --test: R59, the partner marker glides between fixes (lib/glide.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { approxMetres, glidePoint, shouldSnap } from "../lib/glide.ts";

test("starts at the old place, ends at the new one, moves forward in between", () => {
  const a: [number, number] = [17.45, 78.39], b: [number, number] = [17.451, 78.392];
  assert.deepEqual(glidePoint(a, b, 0), a);
  assert.deepEqual(glidePoint(a, b, 1), b);
  assert.deepEqual(glidePoint(a, b, 5), b, "clamped");
  const mid = glidePoint(a, b, 0.5);
  assert.ok(mid[0] > a[0] && mid[0] < b[0] && mid[1] > a[1] && mid[1] < b[1]);
  let last = a[0];
  for (let k = 0.1; k <= 1; k += 0.1) { const p = glidePoint(a, b, k); assert.ok(p[0] >= last); last = p[0]; }
});

test("the first fix and a far jump snap; a normal drive step glides", () => {
  assert.equal(shouldSnap(null, [17.45, 78.39]), true);
  assert.equal(shouldSnap([17.45, 78.39], [17.4505, 78.3905]), false);
  assert.equal(shouldSnap([17.45, 78.39], [17.55, 78.39]), true);
  assert.ok(Math.abs(approxMetres([17.45, 78.39], [17.451, 78.39]) - 111) < 3);
});
