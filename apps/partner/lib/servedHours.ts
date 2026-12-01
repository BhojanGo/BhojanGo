// R49 (the R48 rehearsal's S18): a dish or category served at hours when the restaurant is closed. The second
// rehearsal city served Masala Dosa 07:00-11:00 with the restaurant opening at 11:00: customers could never order it,
// and nothing said so. Pure (no React Native): test/servedHours.test.ts.

export type Weekly = { weekday: number; opens: string; closes: string }[];
export type ServedCheck = "ok" | "partly" | "never";

const minutes = (hm: string): number => {
  const [h, m] = hm.slice(0, 5).split(":").map(Number);
  return (h ?? 0) * 60 + (m ?? 0);
};

/** [start, end) in minutes of the day; a range past midnight is split in two. */
function spans(from: string, until: string): [number, number][] {
  const a = minutes(from), b = minutes(until);
  if (b > a) return [[a, b]];
  return [[a, 24 * 60], [0, b]]; // past midnight (or all day when equal)
}

function overlap(x: [number, number][], y: [number, number][]): number {
  let total = 0;
  for (const [a, b] of x) for (const [c, d] of y) total += Math.max(0, Math.min(b, d) - Math.max(a, c));
  return total;
}

/** Can customers order the dish when it's served? "never": on no open day does its window meet the opening
 *  hours; "partly": on some open day part of the window is outside them; "ok": always inside (or no window,
 *  or no opening hours set). Days the restaurant is closed are ignored. */
export function servedCheck(from: string | null | undefined, until: string | null | undefined, weekly: Weekly): ServedCheck {
  if (!from || !until || !weekly.length) return "ok";
  const served = spans(from, until);
  const want = served.reduce((n, [a, b]) => n + (b - a), 0);
  let anyOverlap = false, anyShort = false;
  for (let d = 0; d < 7; d++) {
    const open = weekly.filter((w) => w.weekday === d).flatMap((w) => spans(w.opens, w.closes));
    if (!open.length) continue;
    const got = overlap(served, open);
    if (got > 0) anyOverlap = true;
    if (got < want) anyShort = true;
  }
  return !anyOverlap ? "never" : anyShort ? "partly" : "ok";
}
