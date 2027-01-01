// node --test: R44 an order's shown status never goes backwards (a late "preparing" after "ready").
import assert from "node:assert/strict";
import test from "node:test";

import { readFileSync } from "node:fs";

import { cancelNote, cancelReasonKey, customerStatusKey, laterOrder, nextLiveStatus, shownStatus, trackingSteps } from "../order-status.js";

test("a late socket status for an earlier step doesn't win over the order's", () => {
  assert.equal(shownStatus("ready", "preparing"), "ready");
  assert.equal(shownStatus("preparing", "ready"), "ready");
  assert.equal(shownStatus("picked_up", "almost_ready"), "picked_up");
  assert.equal(shownStatus("delivered", "picked_up"), "delivered");
});

test("no live status: the order's; unknown live values don't replace it", () => {
  assert.equal(shownStatus("accepted", null), "accepted");
  assert.equal(shownStatus(undefined, null), "placed");
  assert.equal(shownStatus("ready", "something_new"), "ready");
});

test("cancelled always shows", () => {
  assert.equal(shownStatus("preparing", "cancelled"), "cancelled");
  assert.equal(shownStatus("cancelled", "ready"), "cancelled");
});

test("the live status only moves forward", () => {
  assert.equal(nextLiveStatus("ready", "preparing"), "ready");
  assert.equal(nextLiveStatus("preparing", "ready"), "ready");
  assert.equal(nextLiveStatus(null, "preparing"), "preparing");
  assert.equal(nextLiveStatus("ready", undefined), "ready");
  assert.equal(nextLiveStatus("ready", "cancelled"), "cancelled");
  assert.equal(nextLiveStatus("cancelled", "ready"), "cancelled");
});

test("R54: a delivery order never shows a restaurant-side status; pickups say ready to collect / collected", () => {
  assert.equal(customerStatusKey("ready", "delivery"), "account.status.ready_delivery");
  assert.equal(customerStatusKey("ready", null), "account.status.ready_delivery");
  assert.equal(customerStatusKey("ready", "pickup"), "account.status.ready_pickup");
  assert.equal(customerStatusKey("delivered", "pickup"), "account.status.collected");
  assert.equal(customerStatusKey("delivered", "delivery"), "account.status.delivered");
  assert.equal(customerStatusKey("preparing", "delivery"), "account.status.preparing");
  // every key exists in every language
  const langs = ["en", "es", "hi", "te", "ta", "kn", "mr", "bn"];
  for (const l of langs) {
    const m = JSON.parse(readFileSync(new URL(`../../i18n/messages/${l}.json`, import.meta.url), "utf8"));
    for (const s of ["pending_payment", "placed", "accepted", "preparing", "almost_ready", "ready", "picked_up", "delivered", "cancelled"]) {
      for (const f of ["delivery", "pickup"]) {
        const key = customerStatusKey(s, f).split(".").pop();
        assert.ok(m.account.status[key], `${l}: account.status.${key}`);
      }
    }
  }
});

// R55: the tracking steps follow the real status, US and India alike (no market logic in them).
const states = (s, f) => trackingSteps(s, f, []).map((x) => `${x.key}:${x.state[0]}`).join(" ");

test("delivery steps: the current step is the real status; picked up only once the partner confirms", () => {
  const keys = trackingSteps("placed", "delivery", []).map((s) => s.key);
  assert.deepEqual(keys, ["placed", "accepted", "preparing", "waiting_partner", "picked_up", "on_the_way", "delivered"]);
  assert.equal(states("pending_payment"), "placed:c accepted:t preparing:t waiting_partner:t picked_up:t on_the_way:t delivered:t");
  assert.equal(states("placed"), "placed:c accepted:t preparing:t waiting_partner:t picked_up:t on_the_way:t delivered:t");
  assert.equal(states("accepted"), "placed:d accepted:c preparing:t waiting_partner:t picked_up:t on_the_way:t delivered:t");
  assert.equal(states("preparing"), "placed:d accepted:d preparing:c waiting_partner:t picked_up:t on_the_way:t delivered:t");
  assert.equal(states("almost_ready"), states("preparing"));
  // ready: waiting for the partner; "Picked up" is still to come
  assert.equal(states("ready"), "placed:d accepted:d preparing:d waiting_partner:c picked_up:t on_the_way:t delivered:t");
  assert.equal(states("picked_up"), "placed:d accepted:d preparing:d waiting_partner:d picked_up:d on_the_way:c delivered:t");
  assert.equal(states("delivered"), "placed:d accepted:d preparing:d waiting_partner:d picked_up:d on_the_way:d delivered:d");
});

test("pickup steps: Placed, Accepted, Preparing, Ready for pickup, Picked up", () => {
  assert.equal(states("placed", "pickup"), "placed:c accepted:t preparing:t ready_pickup:t collected:t");
  assert.equal(states("accepted", "pickup"), "placed:d accepted:c preparing:t ready_pickup:t collected:t");
  assert.equal(states("preparing", "pickup"), "placed:d accepted:d preparing:c ready_pickup:t collected:t");
  assert.equal(states("ready", "pickup"), "placed:d accepted:d preparing:d ready_pickup:c collected:t");
  assert.equal(states("delivered", "pickup"), "placed:d accepted:d preparing:d ready_pickup:d collected:d");
  assert.equal(trackingSteps("ready", "pickup", [])[3].label, "track.steps.ready_pickup");
});

test("a cancelled order has no steps; times come from the status history, never for a step still to come", () => {
  assert.deepEqual(trackingSteps("cancelled", "delivery", []), []);
  const h = [{ status: "placed", at: "t1" }, { status: "accepted", at: "t2" }, { status: "ready", at: "t3" }];
  const s = trackingSteps("ready", "delivery", h);
  assert.deepEqual(s.map((x) => x.at), ["t1", "t2", null, "t3", null, null, null]);
});

test("cancel note and reason: one wording for the website and the app", () => {
  assert.deepEqual(cancelNote({ until: "2026-12-03T10:00:00Z" }), ["track.cancel_until_cooking", { until: "2026-12-03T10:00:00Z" }]);
  assert.deepEqual(cancelNote({ until: null }), ["track.cancel_before_accept"]);
  assert.equal(cancelNote(null), null);
  assert.equal(cancelReasonKey("restaurant_offline"), "track.cancel_reason.restaurant_offline");
  assert.equal(cancelReasonKey("restaurant_busy"), "track.cancel_reason.restaurant_busy");
  assert.equal(cancelReasonKey("restaurant_no_response"), "track.cancel_reason.restaurant_no_response");
  assert.equal(cancelReasonKey("something_else"), "track.cancel_reason.other");
  assert.equal(cancelReasonKey(null), "track.cancel_reason.other");
});

test("a late GET answer never replaces the order with an older copy (cancel race, 19 Dec)", () => {
  const placed = { id: "o", status: "placed" };
  const cancelled = { id: "o", status: "cancelled" };
  const accepted = { id: "o", status: "accepted" };
  assert.equal(laterOrder(cancelled, placed), cancelled);
  assert.equal(laterOrder(placed, cancelled), cancelled);
  assert.equal(laterOrder(accepted, placed), accepted);
  const fresher = { id: "o", status: "accepted", eta: 5 };
  assert.equal(laterOrder(accepted, fresher), fresher); // same step: the newer answer (its other fields) wins
  assert.equal(laterOrder(null, placed), placed);
});

test("R59: once a partner is assigned the waiting step reads 'Partner on the way to restaurant'; before, 'Waiting'", () => {
  const label = (s, assigned) => trackingSteps(s, "delivery", [], assigned).find((x) => x.key === "waiting_partner").label;
  assert.equal(label("ready", false), "track.steps.waiting_partner");
  assert.equal(label("ready", undefined), "track.steps.waiting_partner");
  assert.equal(label("ready", true), "track.steps.partner_heading");
  assert.equal(label("preparing", true), "track.steps.partner_heading");
  // pickups never have a partner: their step is untouched
  assert.equal(trackingSteps("ready", "pickup", [], true)[3].label, "track.steps.ready_pickup");
});
