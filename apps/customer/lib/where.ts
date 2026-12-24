// Where the food goes: the customer's saved address, or where the phone is.
// Located against the markets API to know the city, zone and whether we deliver.
import { api, hourIn, loadFailure, unwrap, useSession, type CoreSchemas } from "@bhojango/mobile-core";
import * as Location from "expo-location";
import { create } from "zustand";

import { partOfDayAt, type PartOfDay } from "./contract";
import { accountStep, type Tracker } from "./whereAccount";

export type { PartOfDay };

export type Locate = CoreSchemas["LocateResult"];

export interface DropPoint {
  label: string; // "Home · <area>" for a saved address; the area (or "") for where the phone is
  name?: string; // R63: a saved address's own label (Home, Work): with the street it makes the one line screens show (addressLine)
  addressId: string | null;
  lat: number;
  lng: number;
  street: string;
  city: string;
  state: string;
  zip: string;
  country: string;
  /** Picked as a city on "Change city" (a point inside one of its areas): fine for browsing, not a door to deliver to. */
  browse?: boolean;
}

interface WhereState {
  point: DropPoint | null;
  market: Locate | null;
  status: "idle" | "locating" | "ready" | "failed";
  /** R9: locating failed because the API couldn't be reached (not the phone's location): what it threw. */
  apiFailure: unknown;
  locate: () => Promise<void>;
  setPoint: (p: DropPoint) => Promise<void>;
  goHere: () => Promise<void>;
  /** "Change city": browse a live city (a point inside one of its open areas, GET /markets/areas). */
  pickCity: (city: { code: string; name: string }, country: string) => Promise<void>;
  saved: () => Promise<DropPoint[]>;
}

function fromAddress(a: CoreSchemas["AddressResponse"]): DropPoint {
  return {
    label: `${a.label} · ${a.street.split(",").slice(-1)[0]?.trim() || a.city}`, name: a.label, addressId: a.id,
    lat: a.lat as number, lng: a.lng as number, street: a.street, city: a.city, state: a.state, zip: a.postal_code, country: a.country,
  };
}

/** The promise's answer, or a "timeout" error after ms (a location call that never settles). */
function within<T>(p: Promise<T>, ms: number): Promise<T> {
  return Promise.race([p, new Promise<never>((_, reject) => setTimeout(() => reject(new Error("location timeout")), ms))]);
}

async function here(): Promise<DropPoint> {
  const perm = await Location.requestForegroundPermissionsAsync();
  if (perm.status !== "granted") throw new Error("location");
  // R46: a recent fix at once; else ask for one, but never wait more than 15 s (without a fix the request never
  // settled, so "Use my current location" spun with no message). Giving up shows "couldn't find you" (Retry).
  // R47: the address lookup (Android's geocoder) can hang too: at most 5 s, then the point without an area name.
  const last = await within(Location.getLastKnownPositionAsync({ maxAge: 2 * 60_000 }), 3_000).catch(() => null);
  const pos = last ?? await within(Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }), 15_000);
  const geo = (await within(Location.reverseGeocodeAsync(pos.coords), 5_000).catch(() => []))[0];
  return {
    label: geo?.city || geo?.district || "", addressId: null,
    lat: pos.coords.latitude, lng: pos.coords.longitude, street: geo?.street || geo?.name || "Current location", // sent with the order when the phone has no street
    city: geo?.city || "", state: geo?.region || "", zip: geo?.postalCode || "", country: geo?.isoCountryCode || "",
  };
}

async function market(lat: number, lng: number): Promise<Locate> {
  return unwrap(await api.core.GET("/api/v1/markets/locate", { params: { query: { lat, lng } } }));
}

export const useWhere = create<WhereState>()((set, get) => ({
  point: null,
  market: null,
  status: "idle",
  apiFailure: null,

  locate: async () => {
    if (get().status === "locating") return;
    const asked = whose;
    set({ status: "locating", apiFailure: null });
    try {
      // A saved address first (the one with a map pin), else the phone's location.
      const saved = unwrap(await api.core.GET("/api/v1/me/addresses")) as CoreSchemas["AddressResponse"][];
      const withPin = saved.find((a) => a.lat != null && a.lng != null);
      const point = withPin ? fromAddress(withPin) : await here();
      const found = await market(point.lat, point.lng);
      if (asked !== whose) return; // the account changed meanwhile: its own locate runs
      set({ point, market: found, status: "ready" });
    } catch (e) {
      if (asked !== whose) return;
      // fetch fails with a TypeError when nothing answers; the API's own errors and timeouts have a kind.
      set({ status: "failed", apiFailure: e instanceof TypeError || loadFailure(e) !== "offline" ? e : null });
    }
  },

  setPoint: async (p) => {
    set({ point: p, market: await market(p.lat, p.lng), status: "ready" });
  },

  goHere: async () => {
    await get().setPoint(await here());
  },

  pickCity: async (city, country) => {
    const hits = unwrap(await api.core.GET("/api/v1/markets/areas", { params: { query: { q: city.name, country, limit: 20 } } }));
    const hit = hits.find((a) => a.served && a.city_code === city.code);
    if (!hit) throw new Error("city");
    await get().setPoint({
      label: hit.city_name, addressId: null, lat: hit.lat, lng: hit.lng, street: "", city: hit.city_name, state: "", zip: "",
      country: hit.country, browse: true,
    });
  },

  saved: async () => {
    const all = unwrap(await api.core.GET("/api/v1/me/addresses")) as CoreSchemas["AddressResponse"][];
    return all.filter((a) => a.lat != null && a.lng != null).map(fromAddress);
  },
}));

// R61: a saved address belongs to the account that saved it. When the signed-in account changes (another sign-in, a QA test
// link's session, signing out) a point that is a saved address is dropped and the new account's own is found: before, the app
// kept the previous session's address and the quote refused it ("We couldn't find that address on the map").
// R62: see accountStep (lib/whereAccount.ts) for the rule, and why the look-up can be owed.
let whose: string | null = null;
let tracker: Tracker = { whose: null, owed: false };
useSession.subscribe((s) => {
  const step = accountStep(tracker, s.status, s.user?.id, !!useWhere.getState().point?.addressId);
  tracker = step.next;
  whose = tracker.whose;
  if (step.reset) useWhere.setState({ point: null, market: null, status: "idle", apiFailure: null });
  if (step.locate) void useWhere.getState().locate();
});

/**
 * The part of the day at the delivery address, for the greeting: in its city's time
 * zone (GET /markets/locate), else its country's (Markets), never the phone's while
 * either is known (see greetingZone).
 */
export function partOfDay(timeZone?: string | null, now = new Date()): PartOfDay {
  return partOfDayAt(hourIn(timeZone, now));
}
