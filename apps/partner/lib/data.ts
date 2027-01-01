// The partner's restaurant and what the tablet shows: today's state, the
// orders board (lib/board.ts), the menu, offers and the application.
import { api, formatMoney, inZone, unwrap, urls, useI18n, useSession, type CoreSchemas } from "@bhojango/mobile-core";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { create } from "zustand";

import { clockSkew } from "./liveness";
import { menuPrice } from "./menuPrice";

export type Order = CoreSchemas["OrderResponse"];
export type Today = CoreSchemas["StateOut"];
export type Offer = CoreSchemas["OfferOut"];
export type Application = CoreSchemas["ApplicationOut"];
export type RatingSummary = CoreSchemas["RatingSummary"];

export type Kitchen = CoreSchemas["MineOut"];

const CHOSEN = "partner_kitchen";

interface KitchenStore {
  kitchens: Kitchen[] | null;
  kitchen: Kitchen | null;
  /** The API's reason the kitchens didn't load; null when they did. */
  error: string | null;
  /** What the load threw (LoadError words it). */
  failure: unknown;
  /** Signed in, but the account has no kitchen (index shows partner.home.no_kitchen). */
  none: boolean;
  load: () => Promise<Kitchen | null>;
  choose: (k: Kitchen) => Promise<void>;
}

/** The kitchen this tablet runs. A partner with several picks one (remembered). */
export const useKitchen = create<KitchenStore>()((set) => ({
  kitchens: null,
  kitchen: null,
  error: null,
  failure: null,
  none: false,
  load: async () => {
    const asked = kitchensOf;
    try {
      const all = unwrap(await api.core.GET("/api/v1/restaurants/mine"));
      const saved = await SecureStore.getItemAsync(CHOSEN).catch(() => null);
      if (asked !== kitchensOf) return null; // the account changed meanwhile: its own load runs
      const k = all.find((x) => x.id === saved) ?? (all.length === 1 ? all[0] : null);
      set({ kitchens: all, kitchen: k ?? null, error: null, failure: null, none: !all.length });
      return k ?? null;
    } catch (e) {
      if (asked !== kitchensOf) return null;
      set({ error: (e as Error).message, failure: e });
      return null;
    }
  },
  choose: async (k) => {
    await SecureStore.setItemAsync(CHOSEN, k.id).catch(() => undefined);
    set({ kitchen: k });
  },
}));

/** R61 (QA test links only): run the kitchen a link names. Remembered first, so the session's own load picks it; the list
 * already loaded (the same account) switches at once. */
export async function chooseKitchenById(id: string): Promise<void> {
  await SecureStore.setItemAsync(CHOSEN, id).catch(() => undefined);
  const k = useKitchen.getState().kitchens?.find((x) => x.id === id);
  if (k) useKitchen.setState({ kitchen: k });
}

// R61: the kitchens belong to the signed-in account. When it changes (another sign-in, a QA test link's session, signing out)
// the list is dropped and the new account's loaded: before, the tablet kept the previous account's kitchen and the
// application screen asked for a kitchen that isn't this account's ("This didn't load"), or showed nothing.
let kitchensOf: string | null = null;
useSession.subscribe((st) => {
  const id = st.status === "signed-in" ? (st.user?.id ?? null) : null;
  if (id === kitchensOf || (id === null && st.status === "loading")) return;
  const before = kitchensOf;
  kitchensOf = id;
  if (before !== null) useKitchen.setState({ kitchens: null, kitchen: null, error: null, failure: null, none: false });
  if (id && st.user?.role !== "customer" && (before !== null || useKitchen.getState().kitchens === null)) void useKitchen.getState().load();
});

/**
 * Money, times and dates for the kitchen's screens, by the country (Markets data
 * through useI18n). Call it at the top of a component.
 *   const { cash, clock, date } = useFormat();
 */
export function useFormat() {
  const { money, time, date } = useI18n();
  return useMemo(() => ({
    /** cash(250, order.currency): always two decimals, 250.00 (R12). No currency: the country's. */
    cash: (v: string | number | null | undefined, currency?: string | null) => money(Number(v ?? 0), currency),
    /** menuCash(110, "INR"): whole rupees on the menu list unless the price has paise (lib/menuPrice.ts). */ // data-ok: R36 whole-rupee menu rule
    menuCash: (v: string | number | null | undefined, currency?: string | null) =>
      menuPrice(v, currency, (n) => formatMoney(n, "INR", "en-IN", { whole: true }), (n) => money(n, currency)), // data-ok: R36 rupees whole on menus (a currency rule, not a place)
    /** "7:05 pm" in the country's clock, in a time zone: the order's (order.time_zone) or the kitchen's city (today.time_zone), never the tablet's. */
    clock: (iso: string | null | undefined, zone?: string | null) => (iso ? time(iso, inZone(zone)) : ""),
    date,
  }), [money, time, date]);
}

export function code(id: string): string {
  return "#" + id.replace(/-/g, "").slice(0, 6).toUpperCase(); // as in messages and the rider app
}

export function useLoad<T>(load: () => Promise<T>, key = "", every = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** What the last load threw (R9: <LoadError error={failure} onRetry={reload} />); null after a good one. */
  const [failure, setFailure] = useState<unknown>(null);
  const loader = useRef(load);
  useEffect(() => {
    loader.current = load;
  });
  const reload = useCallback(async () => {
    try {
      const v = await loader.current();
      setData(v);
      setError(null);
      setFailure(null);
      return v;
    } catch (e) {
      setError((e as Error).message);
      setFailure(e);
      return null;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => {
    void reload();
    if (!every) return;
    const t = setInterval(() => void reload(), every);
    return () => clearInterval(t);
  }, [reload, every]);
  return { data, error, failure, reload, setData };
}

export async function getToday(id: string): Promise<Today> {
  return unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/today", { params: { path: { restaurant_id: id } } }));
}

/**
 * The board's orders and the server's clock (R27): `skew` is the server's time minus this
 * tablet's, from the answer's Date header (null without one), so accept timers count down to
 * the server's deadline even on a tablet whose clock is off.
 */
export async function getBoardTimed(id: string): Promise<{ items: Order[]; skew: number | null }> {
  const sent = Date.now();
  const res = await api.core.GET("/api/v1/orders/restaurant/{restaurant_id}", {
    params: { path: { restaurant_id: id }, query: { limit: 100 } },
  });
  const received = Date.now();
  const date = res.response.headers.get("date");
  return { items: unwrap(res).items, skew: date ? clockSkew(date, sent, received) : null };
}

export async function move(orderId: string, status: string, prepMinutes?: number): Promise<Order> {
  return unwrap(await api.core.PUT("/api/v1/orders/{order_id}/status", {
    params: { path: { order_id: orderId } },
    body: { status: status as never, ...(prepMinutes ? { prep_minutes: prepMinutes } : {}) },
  }));
}

/** R32: the customer's pickup code, entered at the counter: the pickup order is collected. */
export async function collectPickup(orderId: string, code: string): Promise<Order> {
  return unwrap(await api.core.POST("/api/v1/orders/{order_id}/pickup", { params: { path: { order_id: orderId } }, body: { code } }));
}

/** R32: the restaurant takes pickup orders, or stops. */
export async function setPickup(restaurantId: string, on: boolean): Promise<void> {
  unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}", { params: { path: { restaurant_id: restaurantId } }, body: { pickup_enabled: on } }));
}

/** R86: why the kitchen turned an order down: the customer reads it in plain words, support sees it in admin. */
export const REJECT_REASONS = { item: "item_unavailable", busy: "restaurant_busy", closing: "restaurant_closed", other: "restaurant_cancelled" } as const;
export type RejectReason = keyof typeof REJECT_REASONS;

export async function reject(orderId: string, why: RejectReason = "other"): Promise<Order> {
  return unwrap(await api.core.POST("/api/v1/orders/{order_id}/cancel", {
    params: { path: { order_id: orderId } }, body: { reason: REJECT_REASONS[why], note: "Rejected on the tablet" },
  }));
}

/** The kitchen's ratings for the dashboard: "New" until 5, average, count, stars, latest comments. */
export async function getRatingSummary(id: string): Promise<RatingSummary> {
  return unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/ratings/summary", { params: { path: { restaurant_id: id } } }));
}

/**
 * A dish photo's address the tablet can load. Absolute URLs (uploaded menu photos on
 * core_api, S3) as they are; the website's photo library paths ("/food/...") need the
 * website's address (EXPO_PUBLIC_WEB_URL), else null (the preview shows a stand-in).
 */
export function imageUri(url: string | null | undefined): string | null {
  if (!url) return null;
  if (/^https?:\/\//.test(url)) return url;
  if (url.startsWith("/api/")) return `${urls.core}${url}`;
  const web = process.env.EXPO_PUBLIC_WEB_URL;
  return web && url.startsWith("/") ? `${web.replace(/\/$/, "")}${url}` : null;
}

/** Minutes until the rider reaches the kitchen (realtime ETA), or null. */
export async function riderEta(orderId: string): Promise<number | null> {
  const r = await api.realtime.GET("/api/v1/delivery/{order_id}/eta", { params: { path: { order_id: orderId } } }).catch(() => null);
  if (!r || r.error) return null;
  return (r.data as { estimated_pickup_minutes?: number | null }).estimated_pickup_minutes ?? null;
}
