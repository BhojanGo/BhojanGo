// node --test: R67, the offer card's TIME (lib/eta.ts): never a dash when the offer has places or distances.
import assert from "node:assert/strict";
import test from "node:test";

import { offerMinutes } from "../lib/eta.ts";

test("realtime's ETA wins when it sent one", () => {
  assert.equal(offerMinutes({ eta: { to_customer_minutes: 17.4 }, distance_km: 9, trip_km: 9 }), 17);
});

test("a batch shows the batch's minutes", () => {
  assert.equal(offerMinutes({ batch: [1, 2], batch_minutes: 31.6, eta: { to_customer_minutes: 12 } }), 32);
});

test("no ETA: the routing server's driving time for both legs", () => {
  assert.equal(offerMinutes({ eta: null, distance_km: 1.2, trip_km: 2.4 }, { toKitchen: 4.2, onward: 8.9 }), 13);
});

test("no ETA and no routing: an estimate from the distances (1.3 road factor, 25 km/h), never null", () => {
  // the fixture's offer: 1.2 km to the kitchen (x1.3 = 1.56 km, 3.7 min), 2.4 road km on (5.8 min)
  assert.equal(offerMinutes({ eta: null, distance_km: 1.2, trip_km: 2.4, ready_in_minutes: 0 }), 10);
});

test("the food not ready yet: the partner waits at the kitchen", () => {
  assert.equal(offerMinutes({ eta: null, distance_km: 1.2, trip_km: 2.4, ready_in_minutes: 12 }), 18);
});

test("no trip distance: measured between the places", () => {
  const m = offerMinutes({ eta: null, distance_km: 0, pickup: [17.42, 78.45], dropoff: [17.44, 78.45] });
  assert.ok(m != null && m >= 6 && m <= 8, String(m)); // 2.2 km x 1.3 at 25 km/h
});

test("nothing known: null (the card then says so instead of a made-up number)", () => {
  assert.equal(offerMinutes({ eta: null }), null);
  assert.equal(offerMinutes({ eta: { to_customer_minutes: 0 } }), null);
});
