// Who is looking, from where, in which language (server side). Order of
// evidence for the country (R6, `detectCountry` in @bhojango/i18n): the delivery
// address (cookie, set when the visitor picks one or signs in), then the city they
// chose ("Change city"), then the page's own country, then the IP hint (set in the
// browser from /markets/hint), then the browser's locale. Currency and the language
// list follow the country. Language is the visitor's remembered choice (cookie) if
// the country offers it, else English (`chooseLanguage`).
// The location line and the home's content (R8, `resolveLocation`): the address's
// city, else the chosen city, else the IP's own town as itself ("Meridian, ID"),
// else nothing ("Set your delivery location"); kitchens only for a live city, never
// the country's first live city.

import {
  chooseLanguage, createTranslator, dateLocale, detectCountry, formatLocale, languagesFor, marketVariants, resolveLocation,
  type CountrySource, type LocationEvidence, type Messages, type ResolvedLocation,
} from "@bhojango/i18n";
import { cookies, headers } from "next/headers";
import { cache } from "react";

import { flatCities, type FlatCity } from "@/components/discover/places";
import { directory, type DirCountry, type Directory } from "./server";
import { requestHost, siteOfHost } from "./siteHost";

/** Cookies (a year, path /; the server reads them, so the first render is right). */
export const COOKIE = {
  address: "bg_addr", // the delivery address (Place JSON)
  language: "bg_lang", // "te": the language the visitor picked in the pill
  city: "bg_city", // "US-ID-BOI": the city picked with "Change city"
  hintCountry: "bg_hint", // "IN": the IP hint's country
  hintPlace: "bg_hint_place", // the IP hint's town: {"place","region_code","city_code","served"} (JSON)
} as const;

/** The delivery address the visitor picked (an area point or a saved address). */
export interface Place {
  label: string; // "<area>, <city>" or the first line of a saved address
  lat: number;
  lng: number;
  country: string;
  city_code?: string | null;
  city_path?: string | null;
  zone?: string | null;
  address_id?: string | null;
  served?: boolean;
  // R49: a street picked in the address box (its house number when typed) and its postcode
  street?: string | null;
  postal_code?: string | null;
}

export function parsePlace(raw: string | undefined): Place | null {
  if (!raw) return null;
  try {
    const p = JSON.parse(decodeURIComponent(raw)) as Place;
    // R86: a place outside every country ("Use my location" far from any city) has no country but is still the visitor's
    // place: kept, so the home says "not in your area yet" instead of starting over with the first-visit page
    return typeof p.lat === "number" && typeof p.lng === "number" && (p.country || p.served === false) ? { ...p, country: p.country ?? "" } : null;
  } catch {
    return null;
  }
}

async function loadMessages(language: string): Promise<Messages> {
  // Static imports per language so the bundler includes them all.
  switch (language) {
    case "hi": return (await import("@bhojango/i18n/messages/hi.json")).default as Messages;
    case "te": return (await import("@bhojango/i18n/messages/te.json")).default as Messages;
    case "ta": return (await import("@bhojango/i18n/messages/ta.json")).default as Messages;
    case "kn": return (await import("@bhojango/i18n/messages/kn.json")).default as Messages;
    case "mr": return (await import("@bhojango/i18n/messages/mr.json")).default as Messages;
    case "bn": return (await import("@bhojango/i18n/messages/bn.json")).default as Messages;
    case "es": return (await import("@bhojango/i18n/messages/es.json")).default as Messages;
    default: return (await import("@bhojango/i18n/messages/en.json")).default as Messages;
  }
}

/** The IP hint's town (cookie bg_hint_place, written by HintRow from GET /markets/hint). */
export interface HintPlace {
  place: string | null;
  region_code: string | null;
  city_code: string | null;
  served: boolean;
}

export function parseHintPlace(raw: string | undefined): HintPlace | null {
  if (!raw) return null;
  try {
    const h = JSON.parse(decodeURIComponent(raw)) as Partial<HintPlace>;
    if (typeof h?.place !== "string" || !h.place.trim()) return null;
    return {
      place: h.place.trim().slice(0, 80),
      region_code: typeof h.region_code === "string" ? h.region_code.slice(0, 3) : null,
      city_code: typeof h.city_code === "string" ? h.city_code : null,
      served: h.served === true,
    };
  } catch {
    return null;
  }
}

const countryOfCity = (code: string | null | undefined) => (code ? code.split("-")[0]!.toUpperCase() : null);

export interface Context {
  directory: Directory;
  country: DirCountry | null; // decides currency, kitchens and the language list
  countrySource: CountrySource;
  /** Where the visitor is, for the location line (resolveLocation): never a guessed city. */
  location: ResolvedLocation<FlatCity>;
  /** The live city whose kitchens and example bill the home shows (null: none, show "Set your delivery location"). */
  city: FlatCity | null;
  place: Place | null;
  language: string;
  languages: string[];
  formatLocale: string;
  /** Dates and times (R27): the language with the country's region and digits ("es-US-u-nu-latn"). */
  dateLocale: string;
  messages: Messages;
  fallback: Messages;
  /** R65: the country's own words inside a language ("Phone number" in the US; market-variants.json), as the apps. */
  variants: Record<string, string> | null;
  t: ReturnType<typeof createTranslator>;
}

/** Once per request. */
export const getContext = cache(async (): Promise<Context> => {
  const [jar, hdrs, dir] = await Promise.all([cookies(), headers(), directory()]);
  const place = parsePlace(jar.get(COOKIE.address)?.value);
  const chosenCity = jar.get(COOKIE.city)?.value ?? null;
  const hintCountry = jar.get(COOKIE.hintCountry)?.value ?? null;
  const hint = parseHintPlace(jar.get(COOKIE.hintPlace)?.value);
  const pathCountry = (hdrs.get("x-bg-path") ?? "").split("/")[1] ?? "";
  const { code, source } = detectCountry(
    {
      address: place?.country,
      chosen: countryOfCity(chosenCity),
      // a city or kitchen page (/{country}/...): its country, before IP or browser hints
      page: /^[a-z]{2}$/.test(pathCountry) ? pathCountry : null,
      ip: hintCountry,
      browser: hdrs.get("accept-language"),
    },
    dir.countries,
  );
  const country = dir.countries.find((c) => c.code === code) ?? null;
  const knownPlace = place && dir.countries.some((c) => c.code === place.country.toUpperCase()) ? place : null;
  // Only evidence from the country we settled on (an address or a chosen city elsewhere already won).
  const sameCountry = (cc: string | null | undefined) => !!country && (cc ?? "").toUpperCase() === country.code;
  const evidence: LocationEvidence = {
    address: knownPlace && sameCountry(knownPlace.country) ? knownPlace : null,
    chosen: sameCountry(countryOfCity(chosenCity)) ? chosenCity : null,
    ip: hint && sameCountry(hintCountry) ? { country: hintCountry, ...hint } : null,
  };
  const location = resolveLocation(evidence, flatCities(dir));
  const city = location.served ? location.city : null;
  const locales = country?.locales ?? ["en-US"];
  const language = chooseLanguage(jar.get(COOKIE.language)?.value, locales);
  const [messages, fallback] = await Promise.all([loadMessages(language), loadMessages("en")]);
  // BhojanGo unreachable (no directory, so no country): the host's own country still picks the words ("Phone number" in the US)
  const variants = marketVariants(country?.code ?? siteOfHost(requestHost(hdrs))?.code, language) ?? null;
  return {
    directory: dir,
    country,
    countrySource: source,
    location,
    city,
    // R86: a place in no country (far from every city, not served) is kept too: the home says "not in your area yet"
    place: knownPlace ?? (place && !place.country && place.served === false ? place : null),
    language,
    languages: languagesFor(locales),
    formatLocale: formatLocale(locales),
    dateLocale: dateLocale(language, formatLocale(locales)),
    messages,
    fallback,
    variants,
    t: createTranslator(language, messages, fallback, variants ?? undefined),
  };
});
