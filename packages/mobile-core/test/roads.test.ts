// node --test: R59, the maps' road route (src/roads.ts; R67: shared by the rider and customer maps).
import assert from "node:assert/strict";
import test from "node:test";

import { parseRoute, roadRoute, routeUrl, routingBase } from "../src/roads.ts";

test("no server unless an https address is set", async () => {
  assert.equal(routingBase(undefined), null);
  assert.equal(routingBase("http://router.local/"), null);
  assert.equal(routingBase("https://router.example.com/"), "https://router.example.com");
  assert.equal(await roadRoute([17.45, 78.39], [17.46, 78.4], null), null);
});

test("the request is lng,lat and asks for GeoJSON; the answer comes back as lat,lng", () => {
  assert.equal(routeUrl("https://r.example", [17.45, 78.39], [17.46, 78.4]),
    "https://r.example/route/v1/driving/78.39000,17.45000;78.40000,17.46000?overview=full&geometries=geojson");
  const good = { routes: [{ geometry: { coordinates: [[78.39, 17.45], [78.395, 17.452], [78.4, 17.46]] } }] };
  assert.deepEqual(parseRoute(good), [[17.45, 78.39], [17.452, 78.395], [17.46, 78.4]]);
  assert.equal(parseRoute({ routes: [] }), null);
  assert.equal(parseRoute({ routes: [{ geometry: { coordinates: [[78.39, "x"], [1, 2]] } }] }), null);
  assert.equal(parseRoute(null), null);
});
