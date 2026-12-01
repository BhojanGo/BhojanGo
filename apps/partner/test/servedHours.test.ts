// R49 (the R48 rehearsal's S18): dishes served while the restaurant is closed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { servedCheck } from "../lib/servedHours.ts";

const every = (opens: string, closes: string) => [0, 1, 2, 3, 4, 5, 6].map((weekday) => ({ weekday, opens, closes }));

test("the Hyderabad rehearsal: dosa 07:00-11:00, opening 11:00: never orderable", () => {
  assert.equal(servedCheck("07:00", "11:00", every("11:00:00", "22:00:00")), "never");
});

test("partly outside, inside, and the days the restaurant is closed", () => {
  assert.equal(servedCheck("07:00", "11:00", every("10:00", "22:00")), "partly", "only 10:00-11:00");
  assert.equal(servedCheck("07:00", "11:00", every("07:00", "23:00")), "ok");
  const weekdaysOnly = every("07:00", "23:00").filter((w) => w.weekday < 5);
  assert.equal(servedCheck("07:00", "11:00", weekdaysOnly), "ok", "closed days don't count");
});

test("past midnight, no window, no hours", () => {
  assert.equal(servedCheck("22:00", "02:00", every("18:00", "01:00")), "partly", "01:00-02:00 is after closing");
  assert.equal(servedCheck("22:00", "01:00", every("18:00", "01:00")), "ok");
  assert.equal(servedCheck(null, null, every("11:00", "22:00")), "ok");
  assert.equal(servedCheck("07:00", "11:00", []), "ok", "no opening hours set: nothing to compare");
});
