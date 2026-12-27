// R59: the route on the rider's map (R67: and the customer's tracking map; moved here from apps/rider/lib) follows the roads (a straight line between two points cut across blocks).
// Nothing in BhojanGo computes routes, and no paid service is added: when EXPO_PUBLIC_ROUTING_URL names an
// OSRM-compatible server (QA uses OSRM's free public demo; production must name its own, because the demo's terms
// forbid heavy use and the stops include a customer's address), the route is fetched from it; with none set, or on any
// failure, the map keeps the straight line. Pure parts first (test/roads.test.ts).

export type Pt = [number, number]; // [lat, lng]

/** The server base URL from the build's variables (Expo inlines EXPO_PUBLIC_* only when written out in full). */
export function routingBase(value: string | undefined = process.env.EXPO_PUBLIC_ROUTING_URL): string | null {
  const v = (value ?? "").trim().replace(/\/+$/, "");
  return /^https:\/\//.test(v) ? v : null;
}

/** OSRM's route request for a driving route (lng,lat order), the geometry as GeoJSON. */
export function routeUrl(base: string, a: Pt, b: Pt): string {
  const c = (p: Pt) => `${p[1].toFixed(5)},${p[0].toFixed(5)}`;
  return `${base}/route/v1/driving/${c(a)};${c(b)}?overview=full&geometries=geojson`;
}

/** The road points ([lat, lng]) from an OSRM answer, or null when it has no usable route. */
export function parseRoute(json: unknown): Pt[] | null {
  const coords = (json as { routes?: { geometry?: { coordinates?: unknown } }[] } | null)?.routes?.[0]?.geometry?.coordinates;
  if (!Array.isArray(coords) || coords.length < 2) return null;
  const out: Pt[] = [];
  for (const c of coords) {
    if (!Array.isArray(c) || !Number.isFinite(c[0]) || !Number.isFinite(c[1])) return null;
    out.push([c[1] as number, c[0] as number]);
  }
  return out;
}

/** R67: the route's driving time in minutes from an OSRM answer (routes[0].duration, seconds), or null. */
export function parseMinutes(json: unknown): number | null {
  const sec = (json as { routes?: { duration?: unknown }[] } | null)?.routes?.[0]?.duration;
  return typeof sec === "number" && Number.isFinite(sec) && sec >= 0 ? sec / 60 : null;
}

const cache = new Map<string, Pt[] | null>();
const minutes = new Map<string, number>();
const TIMEOUT_MS = 4000;

const key = (a: Pt, b: Pt) => [a[0].toFixed(3), a[1].toFixed(3), b[0].toFixed(4), b[1].toFixed(4)].join(",");

/** The road route from a to b, null with no server or on failure. The start is rounded (~100 m) so a moving partner doesn't refetch every fix. */
export async function roadRoute(a: Pt, b: Pt, base: string | null = routingBase()): Promise<Pt[] | null> {
  if (!base) return null;
  const k = key(a, b);
  if (cache.has(k)) return cache.get(k) ?? null;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(routeUrl(base, a, b), { signal: ctl.signal });
    const json: unknown = res.ok ? await res.json() : null;
    const route = parseRoute(json);
    const min = parseMinutes(json);
    if (route) cache.set(k, route);
    if (route && min != null) minutes.set(k, min);
    return route;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** R67: the driving minutes from a to b by the routing server (the same request as roadRoute, cached), null with none or on failure. */
export async function roadMinutes(a: Pt, b: Pt, base: string | null = routingBase()): Promise<number | null> {
  const route = await roadRoute(a, b, base);
  return route ? minutes.get(key(a, b)) ?? null : null;
}
