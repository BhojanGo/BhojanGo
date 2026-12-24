// R60: the QA test link: parsed, and what it does. Pure (no React Native; tests inject fakes): `<scheme>://qa/open?screen=...&token=...&refresh=...`.
// Anything that is not exactly this shape is null (the caller then does nothing). Tokens are never logged here.
// Only qa-link.ts decides whether a build honours links at all.

export const QA_SCHEMES = ["bhojango", "bhojango-rider", "bhojango-partner"] as const;

export interface QaLink {
  /** A screen id of tools/mobile/screens.json (the app maps it to a route). */
  screen: string;
  /** The session to store (both or neither). */
  token: string | null;
  refresh: string | null;
  net: "online" | "offline";
  country: "US" | "IN" | null; // data-ok: the link's country parameter (QA test links only)
  /** The order id (tracking, delivery, partner order) or restaurant id (restaurant-closed). */
  id: string | null;
  /** Cart and checkout: fill the bag from this restaurant's menu ... */
  restaurant: string | null;
  /** ... with these menu items, one each. */
  items: string[];
  /** R62: the bag's tip (checkout shows the full bill: food, delivery, fees, tax and tip). */
  tip: number | null;
}

const ID = /^[0-9a-f][0-9a-f-]{7,63}$/i;
const SCREEN = /^[a-z0-9][a-z0-9-]{0,63}$/;
const TOKEN = /^[A-Za-z0-9._~+/=-]{8,4096}$/;

function decode(s: string): string | null {
  try {
    return decodeURIComponent(s.replace(/\+/g, " "));
  } catch {
    return null;
  }
}

/** The link's fields, or null when it is not a well-formed qa/open link of one of the three apps. */
export function parseQaLink(url: unknown): QaLink | null {
  if (typeof url !== "string" || url.length > 12_000) return null;
  const m = /^([a-z][a-z0-9-]*):\/\/qa\/open\?([^#]*)(?:#.*)?$/.exec(url);
  if (!m || !(QA_SCHEMES as readonly string[]).includes(m[1]!)) return null;
  const q = new Map<string, string>();
  for (const part of m[2]!.split("&")) {
    if (!part) continue;
    const eq = part.indexOf("=");
    const k = decode(eq < 0 ? part : part.slice(0, eq));
    const v = decode(eq < 0 ? "" : part.slice(eq + 1));
    if (k == null || v == null) return null;
    if (q.has(k)) return null; // a repeated key is ambiguous
    q.set(k, v);
  }
  const screen = q.get("screen") ?? "";
  if (!SCREEN.test(screen)) return null;
  const token = q.get("token") ?? null;
  const refresh = q.get("refresh") ?? null;
  if ((token == null) !== (refresh == null)) return null;
  if (token != null && (!TOKEN.test(token) || !TOKEN.test(refresh!))) return null;
  const net = q.get("net") ?? "online";
  if (net !== "online" && net !== "offline") return null;
  const country = q.get("country")?.toUpperCase() ?? null;
  if (country != null && country !== "US" && country !== "IN") return null; // data-ok: the two deployments a QA link may name
  const id = q.get("id") ?? null;
  if (id != null && !ID.test(id)) return null;
  const restaurant = q.get("restaurant") ?? null;
  if (restaurant != null && !ID.test(restaurant)) return null;
  const items = (q.get("items") ?? "").split(",").filter(Boolean);
  if (items.length > 50 || items.some((i) => !ID.test(i))) return null;
  if (items.length > 0 && !restaurant) return null;
  const tipText = q.get("tip");
  if (tipText != null && !/^\d{1,4}(\.\d{1,2})?$/.test(tipText)) return null;
  const tip = tipText == null ? null : Number(tipText);
  return { screen, token, refresh, net, country: country as QaLink["country"], id, restaurant, items, tip };
}

export interface QaLinkDeps {
  /** Map of screen id -> route, with "{id}" where the link's id goes. */
  routes: Record<string, string>;
  /** A link without a session: the sign-in screen's country (never moves a session). */
  setCountry: (code: string) => void;
  /** R61: the session is stored with the link's country as its market (the server the fixture's tokens came from). */
  adopt: (tokens: { access_token: string; refresh_token: string }, country: string | null) => Promise<void>;
  fillBag: (restaurantId: string, itemIds: string[]) => Promise<void>;
  /** R62: set the bag's tip (after the bag is filled). */
  setTip?: (tip: number) => void;
  /** R61: the partner app runs this kitchen (a link with a restaurant and no items); set before the session, so its first load picks it. */
  chooseKitchen?: (restaurantId: string) => Promise<void>;
  setOffline: (offline: boolean) => void;
  navigate: (route: string) => void;
}

export function qaLinksEnabled(appEnv: string | undefined): boolean {
  return appEnv === "qa" || appEnv === "local";
}

/** The route a link opens: the screen's route with the id filled in; null if the screen is unknown or needs an id it lacks. */
export function qaRoute(link: QaLink, routes: Record<string, string>): string | null {
  const route = Object.prototype.hasOwnProperty.call(routes, link.screen) ? routes[link.screen]! : null;
  if (!route) return null;
  if (!route.includes("{id}")) return route;
  return link.id ? route.replace("{id}", link.id) : null;
}

/** Runs the link; true if it was one this build honours (and was carried out), false if ignored. Never logs the tokens. */
export async function runQaLink(url: unknown, appEnv: string | undefined, deps: QaLinkDeps): Promise<boolean> {
  if (!qaLinksEnabled(appEnv)) return false;
  const link = parseQaLink(url);
  if (!link) return false;
  const route = qaRoute(link, deps.routes);
  if (!route) return false;
  deps.setOffline(false); // the session and the menu need the network; offline is applied last
  if (link.restaurant && !link.items.length && deps.chooseKitchen) await deps.chooseKitchen(link.restaurant);
  if (link.token && link.refresh) await deps.adopt({ access_token: link.token, refresh_token: link.refresh }, link.country);
  else if (link.country) deps.setCountry(link.country);
  if (link.restaurant && link.items.length) await deps.fillBag(link.restaurant, link.items);
  if (link.tip != null && deps.setTip) deps.setTip(link.tip);
  if (link.net === "offline") deps.setOffline(true);
  deps.navigate(route);
  return true;
}

/**
 * For each app's +native-intent: the qa/open link is never a screen; send it home (the handler then navigates in qa
 * and local builds, and in production the link simply opens the app).
 */
export function qaLinkPath(path: string): string | null {
  return /^(?:[a-z][a-z0-9-]*:\/\/)?\/?qa\/open(?:[?#]|$)/.test(path) ? "/" : null;
}
