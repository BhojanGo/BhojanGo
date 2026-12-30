// R80 (a Restaurant tablet showed "149:45 TO ACCEPT"): the accept countdown runs from the server's deadline on the
// server's clock, whatever the phone's time zone, the order's market or the phone's clock error. Each case runs in a
// child process with that time zone (TZ), so the phone's zone really is US Mountain or India time.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import test from "node:test";
import { pathToFileURL } from "node:url";

import { ACCEPT_GRACE_MS, acceptExpired, acceptLeft, clockSkew, mmss, waitingOrders } from "../lib/liveness.ts";

const LIVENESS = pathToFileURL(new URL("../lib/liveness.ts", import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1")).href;

/** The countdown's text at 0 s, 60 s, at the deadline, and whether the order still waits after the grace, in zone `tz`. */
function inZone(tz: string, dueAt: string, placed: number, phoneOff: number): { zone: string; at0: string; at60: string; atDue: number; waitsAfter: number } {
  const code = `
    const m = await import(${JSON.stringify(LIVENESS)});
    const placed = ${placed}, off = ${phoneOff}, due = ${JSON.stringify(dueAt)};
    // the phone's clock is off by \`off\`; the board's skew comes from the server's Date header
    const skew = m.clockSkew(new Date(placed).toUTCString(), placed + off, placed + off);
    const at = (s) => placed + off + s * 1000;
    const o = [{ status: "placed", created_at: new Date(placed).toISOString(), accept_due_at: due }];
    console.log(JSON.stringify({
      zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      at0: m.mmss(m.acceptLeft(due, at(0), skew)), at60: m.mmss(m.acceptLeft(due, at(60), skew)),
      atDue: m.acceptLeft(due, at(180), skew), waitsAfter: m.waitingOrders(o, at(180) + m.ACCEPT_GRACE_MS + 1000, skew).length,
    }));`;
  const out = execFileSync(process.execPath, [...process.execArgv.filter((a) => !a.startsWith("--test")), "--input-type=module", "-e", code],
    { env: { ...process.env, TZ: tz }, encoding: "utf8" });
  return JSON.parse(out.trim().split("\n").pop()!);
}

// 2026-12-30 17:31:00 UTC; the server sends the deadline as UTC ("Z") or with an offset: the same instant
const PLACED = Date.UTC(2026, 11, 30, 17, 31, 0);
const DUE_UTC = "2026-12-30T17:34:00Z";
const DUE_INDIA = "2026-12-30T23:04:00+05:30"; // an India restaurant's local time, same instant
const DUE_US = "2026-12-30T10:34:00-07:00"; // a US (Mountain) restaurant's local time, same instant

for (const [name, tz, due, off] of [
  ["a phone in US Mountain time, an India order", "America/Denver", DUE_INDIA, 0],
  ["a phone in India time, a US order", "Asia/Kolkata", DUE_US, 0],
  ["a phone clock 10 minutes slow", "America/Denver", DUE_UTC, -600_000],
  ["a phone clock 10 minutes fast, in India time", "Asia/Kolkata", DUE_INDIA, 600_000],
] as const) {
  test(`${name}: about 3:00, counts down to 0, then the order leaves the screen`, () => {
    const r = inZone(tz, due, PLACED, off);
    assert.ok([tz, tz === "Asia/Kolkata" ? "Asia/Calcutta" : tz].includes(r.zone), `the child process runs in ${tz} (got ${r.zone})`);
    assert.equal(r.at0, "3:00");
    assert.equal(r.at60, "2:00");
    assert.equal(r.atDue, 0, "0 at the deadline (the card says Accept now)");
    assert.equal(r.waitsAfter, 0, "gone from New once the deadline and the grace have passed");
  });
}

test("the same deadline in UTC or with an offset gives the same seconds", () => {
  for (const due of [DUE_UTC, DUE_INDIA, DUE_US]) assert.equal(acceptLeft(due, PLACED, 0), 180);
});

test("skew from the server's Date header corrects a phone clock hours off", () => {
  const phone = PLACED - 2.5 * 3600_000; // 2.5 h slow: uncorrected it would read 152:59
  const skew = clockSkew(new Date(PLACED).toUTCString(), phone, phone);
  assert.equal(mmss(acceptLeft(DUE_UTC, phone, skew)!), "3:00");
});

test("an order stays in New through the grace after its deadline, then drops", () => {
  const o = [{ status: "placed", created_at: "2026-12-30T17:31:00Z", accept_due_at: DUE_UTC }];
  const due = Date.parse(DUE_UTC);
  assert.equal(waitingOrders(o, due + ACCEPT_GRACE_MS, 0).length, 1);
  assert.equal(acceptExpired(DUE_UTC, due + ACCEPT_GRACE_MS + 1, 0), true);
  assert.equal(waitingOrders(o, due + ACCEPT_GRACE_MS + 1, 0).length, 0);
  assert.equal(waitingOrders([{ ...o[0], accept_due_at: null }], due + 3600_000, 0).length, 1, "no deadline: it waits");
});
