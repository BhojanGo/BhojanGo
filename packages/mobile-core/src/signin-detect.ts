// R59 (item 4): which country the sign-in screens start on when nothing is stored. Pure (no React Native), so
// `node --test` covers it (test/signin-detect.test.ts).
// Order (R59G, signed out): where the phone is (GPS, only when location was already allowed, never asked here), the SIM's
// country, the phone's language region (device locale), then the IP hint (GET /markets/hint). The time zone is NOT used: an
// emulator or a phone still on its home time zone abroad would start in the wrong country. Before R59 the IP hint came first, so a phone in the
// second country that reached the server over a US address (QA, a VPN, roaming) started on +1.

/** A position the phone already has (last known fix). */
export interface PositionHint { lat: number; lng: number }

// Country boxes for the countries we run in (config/markets.json); a point outside every box says nothing.
// Rough on purpose: it only picks the phone-code box's starting value and the person can change it.
const BOXES: Record<string, [number, number, number, number][]> = { // data-ok: country boxes, never shown
  // [south, north, west, east]
  IN: [[6, 37.5, 68, 97.5]], // data-ok: country code key
  US: [[24, 50, -125.5, -66], [51, 72, -170, -129], [18.5, 22.5, -161, -154.5]], // data-ok: country code key
};

/** The country code whose box holds the point, restricted to the codes this build has; null when none does. */
export function countryOfPoint(p: PositionHint | null | undefined, codes: readonly string[]): string | null {
  if (!p || !Number.isFinite(p.lat) || !Number.isFinite(p.lng)) return null;
  for (const code of codes) {
    const boxes = BOXES[code.toUpperCase()] ?? [];
    if (boxes.some(([s, n, w, e]) => p.lat >= s && p.lat <= n && p.lng >= w && p.lng <= e)) return code.toUpperCase();
  }
  return null;
}

/** The country of an IANA time zone, among the codes this build has (one zone for the first country, the Americas for the second). */
export function countryOfTimeZone(tz: string | null | undefined, codes: readonly string[]): string | null {
  const z = String(tz ?? "");
  // data-ok: a time-zone to country table, not a place shown to anyone
  const code = /^(Asia\/(Kolkata|Calcutta))$/.test(z) ? "IN" : /^(America\/|US\/|Pacific\/Honolulu$)/.test(z) ? "US" : null;
  return code && codes.map((c) => c.toUpperCase()).includes(code) ? code : null;
}

/** The detected country code for the sign-in screen, or null (then the first country in markets.json). */
export function detectSignInCountry(opts: {
  codes: readonly string[]; position?: PositionHint | null; sim?: string | null; region?: string | null; ip?: string | null;
}): string | null {
  const has = (c?: string | null) => (c && opts.codes.map((x) => x.toUpperCase()).includes(c.toUpperCase()) ? c.toUpperCase() : null);
  return countryOfPoint(opts.position, opts.codes) ?? has(opts.sim) ?? has(opts.region) ?? has(opts.ip);
}
