// node --test: what the drop point does when the signed-in account changes (R61/R62, lib/whereAccount.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { accountStep, type Tracker } from "../lib/whereAccount.ts";

const fresh: Tracker = { whose: null, owed: false };

test("a first sign-in keeps the phone's point and looks nothing up (home locates as before)", () => {
  const s = accountStep(fresh, "signed-in", "a", false);
  assert.deepEqual([s.reset, s.locate, s.next.whose], [false, false, "a"]);
});

test("another account: the old saved address is dropped and the new one's looked up", () => {
  const s = accountStep({ whose: "a", owed: false }, "signed-in", "b", true);
  assert.deepEqual([s.reset, s.locate, s.next], [true, true, { whose: "b", owed: false }]);
});

test("R62: signed-in before its user loads: the look-up waits for the id, then runs", () => {
  // the QA link's new session: signed-in with no user yet, then the user
  const early = accountStep({ whose: "a", owed: false }, "signed-in", null, true);
  assert.deepEqual([early.reset, early.locate, early.next], [true, false, { whose: null, owed: true }]);
  const late = accountStep(early.next, "signed-in", "b", false); // the point is empty by now
  assert.deepEqual([late.reset, late.locate, late.next], [false, true, { whose: "b", owed: false }]);
});

test("sign out, then another account signs in: its address is looked up", () => {
  const out = accountStep({ whose: "a", owed: false }, "signed-out", null, true);
  assert.equal(out.reset, true);
  const back = accountStep(out.next, "signed-in", "b", false);
  assert.equal(back.locate, true);
});

test("loading changes nothing", () => {
  const t = { whose: "a", owed: false };
  assert.deepEqual(accountStep(t, "loading", null, true), { next: t, reset: false, locate: false });
});
