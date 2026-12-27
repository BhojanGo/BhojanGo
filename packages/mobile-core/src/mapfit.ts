// R67: what the rider's and the customer's maps share about fitting the route to the screen, and how a map says what it drew.
// The offer map showed no pins and no route at all in R66 (the camera never moved off the city): the fit is now stable between
// renders, its padding always leaves room inside the map, and the map reports what it actually drew (the pins that were laid out,
// whether a route line exists, whether every place is inside the visible area) in a test id the screen pipeline reads
// (tools/mobile/map_check.py). Pure: test/mapfit.test.ts.

export type LatLng = [number, number]; // [lat, lng]
/** MapLibre's bounds: [west, south, east, north]. */
export type LngLatBounds = [number, number, number, number];

export interface Padding { top: number; right: number; bottom: number; left: number }

/** The least of the map left between the paddings, so a fit always has room (a padding taller than the map was ignored). */
export const FIT_ROOM = 80;

/**
 * The padding asked for, shrunk in proportion where the two sides of an axis would leave less than FIT_ROOM of the map
 * (a short map above a tall sheet). `height`/`width` 0 (not measured yet): as asked.
 */
export function fitPadding(want: Padding, height: number, width = 0): Padding {
  const squeeze = (a: number, b: number, total: number): [number, number] => {
    if (!(total > 0) || a + b <= total - FIT_ROOM) return [a, b];
    const room = Math.max(0, total - FIT_ROOM);
    const k = a + b > 0 ? room / (a + b) : 0;
    return [Math.floor(a * k), Math.floor(b * k)];
  };
  const [top, bottom] = squeeze(want.top, want.bottom, height);
  const [left, right] = squeeze(want.left, want.right, width);
  return { top, right, bottom, left };
}

export function kmBetween(a: LatLng, b: LatLng): number {
  const rad = (d: number) => (d * Math.PI) / 180;
  const h = Math.sin(rad(b[0] - a[0]) / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(rad(b[1] - a[1]) / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
}

export const okPoint = (p: LatLng | null | undefined): p is LatLng =>
  !!p && Number.isFinite(p[0]) && Number.isFinite(p[1]) && Math.abs(p[0]) <= 90 && Math.abs(p[1]) <= 180;

/** A partner this far from the first stop is not part of the fit (a stale or emulator fix zoomed the map out to the world). */
export const NEAR_KM = 25;

/** The points the camera fits: the stops, and the partner when near them. */
export function fitPoints(stops: readonly (LatLng | null | undefined)[], partner?: LatLng | null): LatLng[] {
  const s = stops.filter(okPoint);
  return okPoint(partner) && (!s.length || kmBetween(partner, s[0]!) <= NEAR_KM) ? [...s, partner] : s;
}

/** The camera's bounds around the points, a little margin added; null with none. */
export function boundsAround(pts: readonly LatLng[], pad = 0.002): LngLatBounds | null {
  if (!pts.length) return null;
  const lats = pts.map((p) => p[0]), lngs = pts.map((p) => p[1]);
  return [Math.min(...lngs) - pad, Math.min(...lats) - pad, Math.max(...lngs) + pad, Math.max(...lats) + pad];
}

const TILE = 512; // MapLibre's world at zoom 0, in points
const mercX = (lng: number) => (lng + 180) / 360;
const mercY = (lat: number) => { const r = (Math.min(85, Math.max(-85, lat)) * Math.PI) / 180; return (1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2; };
const lngOf = (x: number) => x * 360 - 180;
const latOf = (y: number) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;

/**
 * The camera (centre [lng, lat] and zoom) that shows the points inside the map's part left free by `padding`, in points of a
 * `width` x `height` map. Worked out here and handed to the map as a plain centre and zoom: MapLibre's own bounds-with-padding
 * fit put the camera thousands of points north of the route on most devices in R67's runs. Null with no points or no size.
 */
export function fitCamera(pts: readonly LatLng[], width: number, height: number, padding: Padding, maxZoom = 16, pad = 0.002): { center: [number, number]; zoom: number } | null {
  const b = boundsAround(pts, pad);
  if (!b || !(width > 0) || !(height > 0)) return null;
  const [w, s, e, n] = b;
  const x0 = mercX(w), x1 = mercX(e), y0 = mercY(n), y1 = mercY(s); // y grows southward
  const freeW = Math.max(1, width - padding.left - padding.right), freeH = Math.max(1, height - padding.top - padding.bottom);
  const zoom = Math.min(maxZoom, Math.log2(Math.min(freeW / ((x1 - x0) * TILE), freeH / ((y1 - y0) * TILE))));
  const world = TILE * 2 ** zoom;
  // the points' middle goes to the middle of the free part; the map's centre is that far from it
  const dx = padding.left + freeW / 2 - width / 2, dy = padding.top + freeH / 2 - height / 2;
  const cx = ((x0 + x1) / 2) * world - dx, cy = ((y0 + y1) / 2) * world - dy;
  return { center: [lngOf(cx / world), latOf(cy / world)], zoom };
}

/** Is every point inside the visible bounds? */
export function allInside(b: LngLatBounds | null | undefined, pts: readonly LatLng[]): boolean {
  if (!b || b.length !== 4 || !b.every(Number.isFinite)) return false;
  const [w, s, e, n] = b;
  return pts.every(([lat, lng]) => lat >= s && lat <= n && lng >= w && lng <= e);
}

/**
 * The part of the visible bounds that is not under the pills, a sheet or a pane (`cover`, in px of a `width` x `height` map):
 * a pin under the offer sheet is inside the map's bounds but not seen. Linear in latitude (a city's scale). Unmeasured: as given.
 */
export function uncovered(b: LngLatBounds | null | undefined, height: number, width: number, cover: Padding): LngLatBounds | null {
  if (!b || b.length !== 4) return null;
  if (!(height > 0) || !(width > 0)) return b;
  const [w, s, e, n] = b;
  const dy = (n - s) / height, dx = (e - w) / width;
  return [w + cover.left * dx, s + cover.bottom * dy, e - cover.right * dx, n - cover.top * dy];
}

/** The test id that says what the map drew: "map-shows" + each pin laid out + "route" + "fit", e.g. map-shows-pickup-dropoff-route-fit. */
export function mapShowsId(pins: readonly string[], route: boolean, fit: boolean): string {
  return ["map-shows", ...[...pins].sort(), ...(route ? ["route"] : []), ...(fit ? ["fit"] : [])].join("-");
}

/**
 * R68: where a place sits in a `width` x `height` map that shows the bounds `b` (Web Mercator, no rotation or tilt, which the
 * maps turn off): px from the map's top left, or null before the map has reported its bounds or its size. The pipeline reads it
 * (MapPins below the map, testID map-pin-<name>) and checks the spot against the cards' real bounds on screen.
 */
export function pinPoint(b: LngLatBounds | null | undefined, width: number, height: number, p: LatLng): { x: number; y: number } | null {
  if (!b || b.length !== 4 || !b.every(Number.isFinite) || !(width > 0) || !(height > 0)) return null;
  const [w, s, e, n] = b;
  if (!(e > w) || !(n > s)) return null;
  const merc = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  const x = ((p[1] - w) / (e - w)) * width;
  const y = ((merc(n) - merc(p[0])) / (merc(n) - merc(s))) * height;
  return { x: Math.round(x), y: Math.round(y) };
}
