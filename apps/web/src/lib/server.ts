// Server-side reads (web v2). Everything about places, kitchens, prices and
// offers comes from core_api: no city, state, country, currency or price is
// typed into a page (docs/design/web/WebDataRules.html; checked by tools/web/check_templates.py in make ci).

import type { CoreSchemas } from "@bhojango/api-client";
import { unstable_noStore as noStore } from "next/cache";
import { coreFetch } from "./coreFetch";
import { coreBase } from "./site";

export type Directory = CoreSchemas["Directory"];
export type DirCountry = CoreSchemas["DirCountry"];
export type DirRegion = CoreSchemas["DirRegion"];
export type DirCity = CoreSchemas["DirCity"];
export type CityPage = CoreSchemas["CityPage"];
export type Discover = CoreSchemas["Discover"];
export type KitchenCard = CoreSchemas["Card"];
export type Offer = CoreSchemas["Offer"];
export type Restaurant = CoreSchemas["PublicRestaurant"];
export type MenuItem = CoreSchemas["MenuItemResponse"];
export interface Menu {
  restaurant: Restaurant;
  categories: { id?: string; name: string; description?: string | null; items: MenuItem[] }[];
  uncategorized_items: MenuItem[];
}
export interface BillLine {
  code: string;
  label: string;
  amount: string;
  funded_by?: string | null;
  detail?: Record<string, string> | null;
}
export interface ExampleBill {
  city: string;
  city_name: string;
  currency: string;
  total: string;
  source: "order" | "typical";
  lines: BillLine[];
  /** Who gets the money, from the engine's split (rider = pay + tip); absent on an older API. */
  shares?: Record<"kitchen" | "rider" | "tax" | "us", string>;
  assumptions: Record<string, string>;
}

async function get<T>(path: string, revalidate = 60): Promise<T | null> {
  const base = await coreBase(); // this request's country (outside the try: not finding it is not "no backend")
  try {
    const r = await coreFetch(`${base}/api/v1${path}`, { next: { revalidate } });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return (await r.json()) as T;
  } catch (e) {
    // No backend (e.g. building the image in CI): render per request instead of caching an empty page.
    console.warn("core_api unavailable", (e as Error).message);
    noStore();
    return null;
  }
}

/**
 * R42: for a page that turns "nothing" into a 404 (a city, a restaurant): only core_api's own 404 means "no such
 * place". When core_api doesn't answer this throws, so the visitor gets the error page ("Try again"), never
 * "We can't find that page" for a real city while BhojanGo is unreachable (and search engines don't drop it).
 */
async function getOr404<T>(path: string, revalidate = 60): Promise<T | null> {
  let r: Response;
  const base = await coreBase();
  try {
    r = await coreFetch(`${base}/api/v1${path}`, { next: { revalidate } });
  } catch (e) {
    noStore();
    throw new Error(`core_api unavailable: ${(e as Error).message}`);
  }
  if (r.status === 404) return null;
  if (!r.ok) {
    noStore();
    throw new Error(`${path}: ${r.status}`);
  }
  return (await r.json()) as T;
}

const EMPTY_DIRECTORY: Directory = { countries: [], totals: { countries: 0, live: 0, soon: 0, restaurants: 0 } };

/** R17: where an admin has paused ordering now (public: scope, area, the customers' note). */
export async function orderingPauses(): Promise<import("@/lib/pauses").OrderingPause[]> {
  return (await get<import("@/lib/pauses").OrderingPause[]>("/incidents/ordering-pauses/active", 0)) ?? [];  // R86: a pause shows at once
}

/** Countries -> states -> cities (live and coming soon), from Markets. */
export async function directory(): Promise<Directory> {
  return (await get<Directory>("/markets/directory", 60)) ?? EMPTY_DIRECTORY;
}

export async function cityPage(country: string, slug: string): Promise<CityPage | null> {
  return getOr404<CityPage>(`/markets/cities/${encodeURIComponent(country)}/${encodeURIComponent(slug)}`, 60);
}

/** Kitchens, fees and offers for an address (lat/lng), or a whole city (code). */
export async function discover(where: { lat: number; lng: number } | { city: string }): Promise<Discover | null> {
  const q = "city" in where ? `city=${encodeURIComponent(where.city)}` : `lat=${where.lat}&lng=${where.lng}`;
  // R86: never from the website's cache: it serves a stale list first and refreshes after, so after a quiet spell
  // the first visitor saw a paused or closed restaurant as open (the QA walk's card states)
  return get<Discover>(`/discover?${q}`, 0);
}

/** R36: restaurants by name, cuisine or tag, and dishes by name, for an address or a whole city. */
export type SearchHits = CoreSchemas["SearchOut"];
export type DishHit = CoreSchemas["DishHit"];
export async function search(q: string, where: { lat: number; lng: number } | { city: string }): Promise<SearchHits | null> {
  const at = "city" in where ? `city=${encodeURIComponent(where.city)}` : `lat=${where.lat}&lng=${where.lng}`;
  // R47: never from the website's cache: a dish hidden now (hours, deleted) never shows; sold out shows at once
  return get<SearchHits>(`/discover/search?q=${encodeURIComponent(q)}&${at}`, 0);
}

export async function restaurant(slug: string): Promise<Restaurant | null> {
  return getOr404<Restaurant>(`/restaurants/by-slug/${encodeURIComponent(slug)}`);
}

export async function menu(id: string): Promise<Menu | null> {
  // R43: never from the website's cache: a menu change (price, name, sold out, a dish added or hidden) shows on the
  // next page view. core_api keeps the menu cached itself until the menu changes (versioned, shared/cache_versions.py).
  return get<Menu>(`/restaurants/${id}/menu`, 0);
}

/** A real recent bill for the zone or city (or a typical cart priced by the engine). */
export async function exampleBill(city: string, zone?: string | null): Promise<ExampleBill | null> {
  return get<ExampleBill>(`/pricing/example?city=${encodeURIComponent(city)}${zone ? `&zone=${zone}` : ""}`, 3600);
}

/** "Add your kitchen": commission, payouts, documents and cities for a country, from live data (null: not offered there, or no API). */
export async function kitchenTerms(country: string, language: string): Promise<KitchenTerms | null> {
  return get<KitchenTerms>(`/kitchens/terms?country=${encodeURIComponent(country)}&language=${encodeURIComponent(language)}`, 300);
}
export type KitchenTerms = CoreSchemas["KitchenTerms"];
export type DeliveryTerms = CoreSchemas["DeliveryTerms"];

/**
 * A live city's delivery partner pay (example trip priced by the engine, hourly
 * minimum, batch bonus, tips, payout cadence) and its country's requirements and
 * app links (Markets). null: not a live city. "error": the API didn't answer.
 */
export async function deliveryTerms(city: string): Promise<DeliveryTerms | null | "error"> {
  const base = await coreBase();
  try {
    const r = await coreFetch(`${base}/api/v1/delivery/terms?city=${encodeURIComponent(city)}`, { next: { revalidate: 300 } });
    if (r.status === 404 || r.status === 422) return null;
    if (!r.ok) throw new Error(`terms: ${r.status}`);
    return (await r.json()) as DeliveryTerms;
  } catch (e) {
    console.warn("core_api unavailable", (e as Error).message);
    noStore();
    return "error";
  }
}

export type SignUpRules = CoreSchemas["SignUpRules"];

/**
 * Who can sign up to deliver in a country: the minimum age, the vehicles allowed
 * (Markets) and the country's date. The form checks them for friendliness;
 * POST /riders/apply enforces them. null: not a country we operate in, or no API.
 */
export async function deliverySignUp(country: string): Promise<SignUpRules | null> {
  return get<SignUpRules>(`/delivery/sign-up?country=${encodeURIComponent(country)}`, 60);
}

/** Which social sign-ins are configured ({google: {client_id} | null, apple: null}); null on an older API. */
export async function authProviders(): Promise<{ google?: { client_id: string } | null; apple?: { client_id: string } | null } | null> {
  return get("/auth/providers", 300);
}

export { siteUrl } from "./site";
/** Search engines index production only (APP_ENV=production); QA, staging and local are noindex. */
export const INDEXABLE = process.env.APP_ENV === "production";

// ── Terms and Privacy (R8 F10): admin-managed, per country, versioned ─────────
export type LegalKind = "terms" | "privacy";
export interface LegalPage {
  kind: string;
  country: string;
  status: "published" | "superseded" | "draft" | "unavailable";
  language: string;
  requested_language: string;
  version?: number | null;
  current_version?: number | null;
  title: string;
  key_points: string[];
  body: string;
  effective_date?: string | null;
  published_at?: string | null;
  superseded_at?: string | null;
  summary_of_changes?: string | null;
  available_countries: string[];
  notice?: string | null;
}
export interface LegalHistory {
  kind: string;
  country: string;
  language: string;
  versions: { version: number; status: string; title: string; effective_date?: string | null; published_at?: string | null;
    superseded_at?: string | null; summary_of_changes?: string | null }[];
  available_countries: string[];
}

const legalQuery = (country: string, language: string) =>
  `country=${encodeURIComponent(country)}&language=${encodeURIComponent(language)}`;

/** The published document for a country (English when the language has none; status "unavailable" when the country has none). */
export async function legalDocument(kind: LegalKind, country: string, language: string): Promise<LegalPage | null> {
  return get<LegalPage>(`/legal/${kind}?${legalQuery(country, language)}`, 60);
}

export async function legalHistory(kind: LegalKind, country: string, language: string): Promise<LegalHistory | null> {
  return get<LegalHistory>(`/legal/${kind}/versions?${legalQuery(country, language)}`, 60);
}

export async function legalVersion(kind: LegalKind, country: string, version: number, language: string): Promise<LegalPage | null> {
  return get<LegalPage>(`/legal/${kind}/versions/${version}?${legalQuery(country, language)}`, 300);
}
