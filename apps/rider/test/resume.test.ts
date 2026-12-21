// node --test: R58 part C, reopening a delivery in progress when realtime has forgotten it (lib/resume.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { resumeTarget } from "../lib/resume.ts";

test("realtime says offline but the order is picked up: reopen it", () => {
  assert.equal(resumeTarget("offline", { id: "o1", status: "picked_up" }, [], null), "o1");
  assert.equal(resumeTarget("available", { id: "o1", status: "ready" }, [], null), "o1");
});

test("nothing to reopen", () => {
  assert.equal(resumeTarget("busy", { id: "o1", status: "picked_up" }, [], null), null, "busy: the normal path opens it");
  assert.equal(resumeTarget("offline", null, [], null), null);
  assert.equal(resumeTarget("offline", { id: "o1", status: "delivered" }, [], null), null);
  assert.equal(resumeTarget("offline", { id: "o1", status: "picked_up" }, ["o1"], null), null, "finished on this phone");
  assert.equal(resumeTarget("offline", { id: "o1", status: "picked_up" }, [], "o1"), null, "opened once already");
});
