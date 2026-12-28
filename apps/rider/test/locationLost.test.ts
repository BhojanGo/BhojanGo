// node --test: R28, an online partner's position (lib/locationLogic.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { locationLost, LOST_AFTER_MS, SEND_EVERY_MS } from "../lib/locationLogic.ts";

test("every 5 s; lost after a minute without a position BhojanGo took", () => {
  assert.equal(SEND_EVERY_MS, 5000);
  assert.equal(LOST_AFTER_MS, 60000);
  const t = 1_000_000;
  assert.equal(locationLost(true, t - 5000, t - 600000, t), false);
  assert.equal(locationLost(true, t - 61000, t - 600000, t), true);
  // nothing sent yet: counted from going online
  assert.equal(locationLost(true, null, t - 30000, t), false);
  assert.equal(locationLost(true, null, t - 61000, t), true);
  assert.equal(locationLost(false, null, t - 600000, t), false, "offline: never");
});

import { mustGoOffline, shouldAlertOffer } from "../lib/locationLogic.ts";

test("R59: online on this phone without location permission means going offline", () => {
  assert.equal(mustGoOffline("available", true, true, false), true, "restarted without permission");
  assert.equal(mustGoOffline("offered", true, true, false), true, "an open offer goes to the next partner");
  assert.equal(mustGoOffline("available", true, true, true), false, "permission there: stay online");
  assert.equal(mustGoOffline("offline", true, true, false), false, "already offline");
  assert.equal(mustGoOffline("busy", true, true, false), false, "mid-delivery: the server refuses; they finish first");
  assert.equal(mustGoOffline("available", false, true, false), false, "server state not known yet");
  assert.equal(mustGoOffline("available", true, false, false), false, "online on another phone: this phone's permission is irrelevant");
});

test("R59: an offer raises one notification, and none while the app is on screen", () => {
  assert.equal(shouldAlertOffer("o1", null, "background"), true);
  assert.equal(shouldAlertOffer("o1", "o1", "background"), false, "same offer again on the next fix");
  assert.equal(shouldAlertOffer("o2", "o1", "background"), true, "a new offer");
  assert.equal(shouldAlertOffer("o1", null, "active"), false, "the sheet is on screen");
});

import { offerAlertPlan } from "../lib/locationLogic.ts";

test("R70: one alert per offer, push or the phone's own, gone with the offer", () => {
  const push = { id: "0:17984%dd13", orderId: "o1" };
  assert.deepEqual(offerAlertPlan("o1", [], false), { raise: true, dismiss: [] }, "nothing on screen: raise ours");
  assert.deepEqual(offerAlertPlan("o1", [push], false), { raise: false, dismiss: [] }, "the push came first");
  assert.deepEqual(offerAlertPlan("o1", [{ id: "offer-o1", orderId: "o1" }, push], false),
    { raise: false, dismiss: ["offer-o1"] }, "the push came after ours: ours goes");
  assert.deepEqual(offerAlertPlan("o1", [{ id: "offer-o1", orderId: "o1" }], false), { raise: false, dismiss: [] }, "ours already there");
  assert.deepEqual(offerAlertPlan("o2", [push, { id: "offer-o1", orderId: "o1" }], false),
    { raise: true, dismiss: [push.id, "offer-o1"] }, "a new offer: the lapsed one's alerts go");
  assert.deepEqual(offerAlertPlan(null, [push], false), { raise: false, dismiss: [push.id] }, "the offer lapsed or was taken");
  assert.deepEqual(offerAlertPlan("o1", [push], true), { raise: false, dismiss: [push.id] }, "the app is open: the sheet shows it");
});
