// Small helpers over the Markets directory (no names here: everything is data).
import type { DirCity, Directory } from "@/lib/server";

export interface FlatCity extends DirCity {
  country: string; // code
  countryName: string;
  region: string; // name
}

export function flatCities(dir: Directory): FlatCity[] {
  return dir.countries.flatMap((k) =>
    k.regions.flatMap((r) => r.cities.map((c) => ({ ...c, country: k.code, countryName: k.name, region: r.name, region_code: r.short_code }))),
  );
}

/** Great-circle distance in km. */
export function km(a: { lat: number; lng: number }, b: { lat: number; lng: number }): number {
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad;
  const dLng = (b.lng - a.lng) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

/**
 * One site shows only its own country's cities (the header's US/IN switch is the only country control):
 * the directory cut to `country` (everything when it is unknown), cities live first, then coming soon,
 * and totals counted over what is left.
 */
export function ownDirectory(dir: Directory, country: string | null): Directory {
  const mine = dir.countries.filter((k) => !country || k.code === country);
  const countries = (mine.length ? mine : dir.countries).map((k) => ({
    ...k,
    regions: k.regions.map((r) => ({ ...r, cities: [...r.cities].sort((a, b) => Number(b.status === "live") - Number(a.status === "live")) })),
  }));
  const all = countries.flatMap((k) => k.regions.flatMap((r) => r.cities));
  return { ...dir, countries, totals: { ...dir.totals, countries: countries.length, live: all.filter((c) => c.status === "live").length, soon: all.filter((c) => c.status !== "live").length } };
}

/** "2 cities live · 3 coming soon" (plural rules per language). */
export function totalsLine(t: (k: string, v?: Record<string, string | number>) => string, totals: Directory["totals"]): string {
  return [
    t("cities.totals_live", { count: totals.live ?? 0 }),
    t("cities.totals_soon", { count: totals.soon ?? 0 }),
  ].join(" · ");
}
