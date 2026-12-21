// R59: the delivery partner's marker glides from one position to the next instead of jumping (a fix arrives every few
// seconds). Pure part for node --test (test/glide.test.ts); the hook that drives it is in components/LiveMap.tsx.
import type { Pt } from "./contract";

/** How long a glide takes: about the gap between two fixes, so the marker is always just arriving. */
export const GLIDE_MS = 2000;
/** A jump this long (metres, roughly) is a new place (first fix, reopened screen), not a drive: no glide. */
export const SNAP_AFTER_M = 800;

export function approxMetres(a: Pt, b: Pt): number {
  const dLat = (b[0] - a[0]) * 111_320;
  const dLng = (b[1] - a[1]) * 111_320 * Math.cos((a[0] * Math.PI) / 180);
  return Math.hypot(dLat, dLng);
}

/** The point `k` (0..1) of the way from `from` to `to`, eased out a little. */
export function glidePoint(from: Pt, to: Pt, k: number): Pt {
  const t = Math.min(1, Math.max(0, k));
  const e = 1 - (1 - t) * (1 - t);
  return [from[0] + (to[0] - from[0]) * e, from[1] + (to[1] - from[1]) * e];
}

export const shouldSnap = (from: Pt | null, to: Pt): boolean => !from || approxMetres(from, to) > SNAP_AFTER_M;
