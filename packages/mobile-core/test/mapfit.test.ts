// node --test: R67, fitting a route to the map and the map's report of what it drew (src/mapfit.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { allInside, boundsAround, FIT_ROOM, fitPadding, fitPoints, mapShowsId, uncovered } from "../src/mapfit.ts";

test("padding that fits is kept", () => {
  assert.deepEqual(fitPadding({ top: 128, right: 48, bottom: 100, left: 48 }, 800, 400), { top: 128, right: 48, bottom: 100, left: 48 });
  assert.deepEqual(fitPadding({ top: 10, right: 10, bottom: 10, left: 10 }, 0), { top: 10, right: 10, bottom: 10, left: 10 });
});

test("a padding taller than the map (a short map above a tall sheet) shrinks and leaves room for the route", () => {
  const p = fitPadding({ top: 128, right: 48, bottom: 520, left: 48 }, 640);
  assert.ok(p.top + p.bottom <= 640 - FIT_ROOM, JSON.stringify(p));
  assert.ok(p.bottom > p.top); // in proportion
});

test("the partner joins the fit only near the stops", () => {
  const kitchen: [number, number] = [17.41, 78.44], home: [number, number] = [17.43, 78.46];
  assert.equal(fitPoints([kitchen, home], [17.42, 78.45]).length, 3);
  assert.equal(fitPoints([kitchen, home], [37.42, -122.08]).length, 2); // an emulator's default fix half a world away
  assert.equal(fitPoints([null, home], null).length, 1);
  assert.equal(fitPoints([], [17.42, 78.45]).length, 1);
});

test("bounds around the points, and whether they are all in view", () => {
  const b = boundsAround([[17.41, 78.44], [17.43, 78.46]])!;
  assert.ok(allInside(b, [[17.41, 78.44], [17.43, 78.46]]));
  assert.ok(!allInside(b, [[17.5, 78.44]]));
  assert.ok(!allInside(null, [[17.41, 78.44]]));
  assert.equal(boundsAround([]), null);
});

test("the map's report", () => {
  assert.equal(mapShowsId(["pickup", "dropoff"], true, true), "map-shows-dropoff-pickup-route-fit");
  assert.equal(mapShowsId([], false, false), "map-shows");
});

test("uncovered: a pin under the sheet is not seen, one above it is", () => {
  const view: [number, number, number, number] = [78.0, 17.0, 78.4, 17.8]; // 400 x 800 px map
  const seen = uncovered(view, 800, 400, { top: 100, right: 0, bottom: 400, left: 0 })!;
  assert.deepEqual(seen.map((v) => +v.toFixed(3)), [78, 17.4, 78.4, 17.7]);
  assert.ok(allInside(seen, [[17.5, 78.2]]));
  assert.ok(!allInside(seen, [[17.2, 78.2]])); // under the sheet
  assert.ok(!allInside(seen, [[17.75, 78.2]])); // under the pills
  assert.deepEqual(uncovered(view, 0, 0, { top: 1, right: 1, bottom: 1, left: 1 }), view);
  assert.equal(uncovered(null, 800, 400, { top: 0, right: 0, bottom: 0, left: 0 }), null);
});
