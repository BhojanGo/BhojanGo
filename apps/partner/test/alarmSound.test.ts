// node --test: R71 which path the new-order ring takes (lib/alarmSound.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { afterStart, firstPath, playOnAlarmStream } from "../lib/alarmSound.ts";

const mod = (r: "playing" | "silenced" | "error") => ({ start: () => r, stop: () => undefined });

test("the alarm stream when the native module is there, else the media player", () => {
  assert.equal(firstPath(mod("playing")), "alarm-stream");
  assert.equal(firstPath(null), "media");
  assert.equal(firstPath(undefined), "media");
});

test("total silence stays silent; only an error falls back to media", () => {
  assert.equal(afterStart("playing"), "none");
  assert.equal(afterStart("silenced"), "none");
  assert.equal(afterStart("error"), "media");
});

test("playOnAlarmStream: true when handled, false means play on media", () => {
  assert.equal(playOnAlarmStream(mod("playing"), "ring", true), true);
  assert.equal(playOnAlarmStream(mod("silenced"), "ring", true), true);
  assert.equal(playOnAlarmStream(mod("error"), "ring", true), false);
  assert.equal(playOnAlarmStream(null, "offline", false), false);
  assert.equal(playOnAlarmStream({ start: () => { throw new Error("x"); }, stop: () => undefined }, "ring", true), false);
});
