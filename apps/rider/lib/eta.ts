// R67: the minutes an offer takes, shown as TIME on the offer card. Never a dash when the offer has places: realtime's ETA when it
// sent one; else the routing server's driving time for both legs; else an estimate from the distances, the way realtime's own
// fallback works (backend/shared/providers/routing.py: straight line x ROAD_FACTOR at AVG_SPEED_KMH, below; the trip is already a road distance).
// Before pickup the partner can't leave the kitchen before the food is ready, so that leg is the longer of the ride and the wait.
// Pure: test/eta.test.ts.

export type Pt = [number, number]; // [lat, lng]

export const ROAD_FACTOR = 1.3;
export const AVG_SPEED_KMH = 25;

export interface OfferTimes {
  eta?: { to_customer_minutes?: number | null } | null;
  batch?: unknown[] | null;
  batch_minutes?: number | null;
  distance_km?: number | null; // the partner to the kitchen, straight line
  trip_km?: number | null; // the kitchen to the drop-off, by road
  ready_in_minutes?: number | null;
  pickup?: Pt | null;
  dropoff?: Pt | null;
}

export function straightKm(a: Pt, b: Pt): number {
  const rad = (d: number) => (d * Math.PI) / 180;
  const h = Math.sin(rad(b[0] - a[0]) / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(rad(b[1] - a[1]) / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
const minutesFor = (roadKm: number) => (roadKm / AVG_SPEED_KMH) * 60;

/**
 * The offer's minutes, or null only when nothing is known (no ETA, no route, no distances, no places).
 * `road`: the routing server's driving minutes for the leg to the kitchen and the leg on (each null when it couldn't answer).
 */
export function offerMinutes(o: OfferTimes, road: { toKitchen: number | null; onward: number | null } = { toKitchen: null, onward: null }): number | null {
  const batched = Array.isArray(o.batch) && o.batch.length > 1;
  if (batched && num(o.batch_minutes) != null) return Math.max(1, Math.round(num(o.batch_minutes)!));
  const eta = num(o.eta?.to_customer_minutes);
  if (eta != null && eta > 0) return Math.max(1, Math.round(eta));
  const ready = num(o.ready_in_minutes) ?? 0;
  const near = num(o.distance_km);
  const toKitchen = road.toKitchen ?? (near != null ? minutesFor(near * ROAD_FACTOR) : null);
  const tripKm = num(o.trip_km) ?? (o.pickup && o.dropoff ? straightKm(o.pickup, o.dropoff) * ROAD_FACTOR : null);
  const onward = road.onward ?? (tripKm != null ? minutesFor(tripKm) : null);
  if (toKitchen == null && onward == null) return null;
  return Math.max(1, Math.round(Math.max(toKitchen ?? 0, ready) + (onward ?? 0)));
}
