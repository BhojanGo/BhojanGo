// R80: countdowns to server deadlines (accept by, offer expires, price held until) count on the server's clock,
// learnt from the API's Date header, so a phone whose clock is off, in any time zone, shows the real time left.
import assert from "node:assert/strict";
import test from "node:test";

import { createApi, resetServerClock, secondsUntil, serverClockKnown, serverNow, skewFrom } from "../src/index.ts";

const SERVER = Date.UTC(2026, 11, 30, 17, 31, 0);

test("skew from a Date header; none from a missing or slow answer", () => {
  assert.equal(skewFrom(new Date(SERVER).toUTCString(), SERVER - 600_000, SERVER - 600_000), 600_500);
  assert.equal(skewFrom(null, 0, 0), null);
  assert.equal(skewFrom("not a date", 0, 0), null);
  assert.equal(skewFrom(new Date(SERVER).toUTCString(), SERVER, SERVER + 20_000), null);
});

test("the middleware learns the server's clock; a phone 10 minutes slow still counts 3:00 to a deadline in any zone", async () => {
  resetServerClock();
  const phoneOff = -600_000;
  const realNow = Date.now;
  Date.now = () => SERVER + phoneOff;
  try {
    const fetch = async () => new Response("{}", { status: 200, headers: { "content-type": "application/json", date: new Date(SERVER).toUTCString() } });
    const api = createApi({ coreUrl: "https://api.test", realtimeUrl: "https://rt.test", workerUrl: "https://w.test", getAccessToken: () => null, fetch });
    await api.core.GET("/health" as never);
    assert.equal(serverClockKnown(), true);
    assert.ok(Math.abs(serverNow() - SERVER) <= 1000);
    for (const due of ["2026-12-30T17:34:00Z", "2026-12-30T23:04:00+05:30", "2026-12-30T10:34:00-07:00"]) {
      const left = secondsUntil(due)!;
      assert.ok(left >= 179 && left <= 180, `${due}: ${left}`);
      assert.equal(secondsUntil(due, SERVER + phoneOff + 180_000), 0);
    }
  } finally {
    Date.now = realNow;
    resetServerClock();
  }
});
