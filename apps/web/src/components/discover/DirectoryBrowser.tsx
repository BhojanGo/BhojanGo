"use client";
// "Where we deliver": countries -> states -> cities from Markets, with country
// tabs and a city search (filtered in the browser). Two looks from the design:
// the landing block (WebLanding: underline tabs, one card per country, city
// chips) and the full directory (WebCities: pill tabs, a card per city).

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type MouseEvent, useId, useMemo, useState } from "react";

import { Search } from "@/components/Icons";
import { libraryPhoto, photo } from "@/lib/format";
import { waitingOf } from "@/lib/contract";
import { useFormat, useLanguage, usePrefs, useT } from "@/lib/i18n";
import type { DirCity, DirCountry, Directory } from "@/lib/server";
import { ownDirectory, totalsLine } from "./places";

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

type Filter = "all" | "live" | string; // a country code

function useFiltered(dir: Directory, filter: Filter, q: string) {
  return useMemo(() => {
    const needle = norm(q.trim());
    return dir.countries
      .filter((k) => filter === "all" || filter === "live" || k.code === filter)
      .map((k) => ({
        ...k,
        regions: k.regions
          .map((r) => ({
            ...r,
            cities: r.cities.filter(
              (c) => (filter !== "live" || c.status === "live") && (!needle || norm(c.name).includes(needle) || norm(r.name).includes(needle) || norm(k.name).includes(needle)),
            ),
          }))
          .filter((r) => r.cities.length),
      }))
      .filter((k) => k.regions.length);
  }, [dir, filter, q]);
}

function SearchField({ value, onChange, placeholder, className, anchor }: { value: string; onChange: (v: string) => void; placeholder: string; className: string; anchor?: string }) {
  const id = useId();
  return (
    <label id={anchor} htmlFor={id} className={`flex scroll-mt-28 items-center gap-2.5 rounded-full border border-[#E2E7E8] bg-[#F4F6F6] px-4.5 text-body focus-within:border-[#0B5D66] ${className}`}>
      <Search size={18} color="#3D4A4E" />
      <span className="sr-only">{placeholder}</span>
      <input id={id} type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className="min-w-0 flex-grow bg-transparent text-[#111418] outline-none placeholder:text-muted" />
    </label>
  );
}

/** "12 people waiting" for a coming-soon city (nothing when 0 or unknown). */
function Waiting({ c, className }: { c: DirCity; className?: string }) {
  const t = useT();
  const f = useFormat();
  const n = waitingOf(c);
  return n > 0 ? <span className={className}>{t("common.people_waiting", { count: n, n: f.number(n) })}</span> : null;
}

function CityChip({ c }: { c: DirCity }) {
  const t = useT();
  return c.status === "live" ? (
    <Link href={c.path} className="flex min-h-11 items-center gap-2 rounded-full border border-[#DDEBEC] bg-[#EFF6F6] px-4 font-bold text-[#083F46] hover:text-[#083F46] py-1.5">
      <span aria-hidden="true" className="h-2 w-2 rounded-full bg-[#0B5D66]" />
      {c.name}
    </Link>
  ) : (
    <Link href={c.path} className="flex min-h-11 items-center gap-2 rounded-full border border-dashed border-[#C9D3D4] px-4 font-semibold text-muted hover:text-[#111418] py-1.5">
      {c.name} · {t("common.soon")}
      <Waiting c={c} className="text-small text-[#7A4F0E]" />
    </Link>
  );
}

/** The landing page's block (WebLanding "Where we deliver"): this site's country only, live cities first. */
export function LandingDirectory({ dir, country }: { dir: Directory; country: string | null }) {
  const t = useT();
  const [q, setQ] = useState("");
  const own = useMemo(() => ownDirectory(dir, country), [dir, country]);
  const shown = useFiltered(own, "all", q);
  return (
    <section aria-labelledby="where-we-deliver" className="container-page pt-8 md:pt-20">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <h2 id="where-we-deliver" className="m-0 text-h1">{t("cities.title")}</h2>
          <p className="mt-1.5 text-body text-muted">{totalsLine(t, own.totals)}</p>
        </div>
        <SearchField value={q} onChange={setQ} placeholder={t("home.find_your_city")} className="h-12 w-full md:w-90" />
      </div>
      <div className="mt-6 grid grid-cols-1 gap-6">
        {shown.map((k) => (
          <div key={k.code} className="rounded-sheet border border-[#E2E7E8] p-6">
            {k.regions.map((r, i) => (
              <div key={r.code}>
                <div className={`${i ? "mt-4 " : ""}text-label text-muted`}>{r.name}</div>
                <div className="mt-2 flex flex-wrap gap-2">
                  {r.cities.map((c) => (
                    <CityChip key={c.code} c={c} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        ))}
        {!shown.length && <NoMatch />}
      </div>
    </section>
  );
}

function NoMatch() {
  const t = useT();
  return (
    <p role="status" className="text-body text-muted md:col-span-2">
      {t("cities.no_match")}{" "}
      <a href="#suggest" className="font-bold">
        {t("cities.suggest_link")}
      </a>
    </p>
  );
}

/** "Change city" (/cities?choose=1): picking a city remembers it and goes home. */
export interface Choosing {
  addressCity: string | null;
}

/**
 * A city card (WebCities). The photo: the city's first kitchen's cover when it is
 * live, else its country's hero dish (Markets data), never an empty box. Coming soon:
 * "Coming soon · N people waiting" from the Notify-me list (the directory's count).
 */
function CityCard({ c, region, cover, country, choosing }: { c: DirCity; region: string; cover: string | null; country: DirCountry; choosing?: Choosing | null }) {
  const t = useT();
  const f = useFormat();
  const router = useRouter();
  const { language } = useLanguage();
  const { setCity } = usePrefs();
  const live = c.status === "live";
  const img = photo(cover, 400) ?? libraryPhoto(country.hero_photo, 400);
  const waiting = waitingOf(c);
  const status = live
    ? t("cities.kitchens", { count: c.restaurants })
    : [t("common.coming_soon"), waiting > 0 ? t("common.people_waiting", { count: waiting, n: f.number(waiting) }) : null].filter(Boolean).join(" · ");
  const pick = choosing
    ? (e: MouseEvent) => {
        e.preventDefault();
        setCity({ code: c.code, locales: country.locales ?? [] }, { language, addressCity: choosing.addressCity });
        router.push("/");
        router.refresh();
      }
    : undefined;
  const notify = !live && !choosing;
  return (
    <Link
      href={choosing ? "/" : c.path}
      onClick={pick}
      data-city={c.code}
      data-status={c.status}
      className="flex min-w-0 items-center gap-3.5 rounded-panel border border-[#E2E7E8] p-3.5 text-[#111418] hover:border-[#C9D3D4] hover:text-[#111418]"
    >
      {img ? (
        <span className="block h-18 w-18 shrink-0 overflow-hidden rounded-field bg-[#EFF6F6]">
          {/* eslint-disable-next-line @next/next/no-img-element -- local WebP sizes from the photo library */}
          <img src={img} alt="" loading="lazy" className="block h-full w-full object-cover" />
        </span>
      ) : null}
      <span className="min-w-0 flex-1">
        <b className="block break-words text-h3">{c.name}</b>
        <span className="block break-words text-small text-muted">{region}</span>
        <span data-testid="city-status" className={`mt-1 block text-label ${live ? "text-[#0B5D66]" : "text-[#7A4F0E]"}`}>{status}</span>
        {notify && (
          // under the text at every size, so a long city name keeps the card's width (4 columns at 1280); R80: may wrap
          // (text 200% on a 360 px phone: the photo beside it leaves ~100 px)
          <span className="mt-2 inline-flex min-h-10 max-w-full items-center rounded-full border-[1.5px] border-[#C9D3D4] bg-white px-3 text-label [overflow-wrap:anywhere] text-[#111418] py-1.5">
            {t("notify.button")}
          </span>
        )}
      </span>
    </Link>
  );
}

function CityGrid({ k, covers, choosing }: { k: DirCountry; covers: Record<string, string | null>; choosing?: Choosing | null }) {
  return (
    <>
      {k.regions.map((r, i) => (
        <div key={r.code}>
          <h3 className={`m-0 text-label ${i ? "mt-5.5" : "mt-3.5"}`}>{r.name}</h3>
          <div className="mt-2.5 grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {r.cities.map((c) => (
              <CityCard key={c.code} c={c} region={r.name} cover={covers[c.code] ?? null} country={k} choosing={choosing} />
            ))}
          </div>
        </div>
      ))}
    </>
  );
}

/**
 * "Change city" (R8): the visitor's country's cities only (live first), with a search that
 * filters as you type (city or state). No other-country list: the header's US/IN switch is the way to the other site.
 */
export function ChooseCity({ dir, covers, country, choosing }: { dir: Directory; covers: Record<string, string | null>; country: string | null; choosing: Choosing }) {
  const t = useT();
  const [q, setQ] = useState("");
  const own = useMemo(() => ownDirectory(dir, country), [dir, country]);
  const shown = useFiltered(own, "all", q);
  const homeName = own.countries[0]?.name ?? null;
  return (
    <>
      <div className="mt-6">
        <SearchField anchor="search" value={q} onChange={setQ} placeholder={t("cities.search")} className="h-tap-lg w-full md:w-120" />
      </div>
      {shown.map((k) => (
        <section key={k.code} aria-label={k.name} data-testid="choose-home" data-country={k.code} className="pt-8">
          <h2 className="m-0 text-caption text-muted">{k.name}</h2>
          <CityGrid k={k} covers={covers} choosing={choosing} />
        </section>
      ))}
      {!shown.length && (
        <div className="pt-6">
          {homeName && q.trim() ? <p role="status" className="text-body text-muted">{t("cities.no_match_in", { country: homeName })}</p> : <NoMatch />}
        </div>
      )}
    </>
  );
}

/** The full directory (WebCities): this site's country only, live cities first; "Live now" narrows it. */
export function CitiesDirectory({ dir, covers, country, choosing }: { dir: Directory; covers: Record<string, string | null>; country: string | null; choosing?: Choosing | null }) {
  const t = useT();
  const [liveOnly, setLiveOnly] = useState(false);
  const [q, setQ] = useState("");
  const own = useMemo(() => ownDirectory(dir, country), [dir, country]);
  const shown = useFiltered(own, liveOnly ? "live" : "all", q);
  return (
    <>
      <div className="mt-6 flex flex-col gap-4 md:flex-row md:items-center">
        <SearchField anchor="search" value={q} onChange={setQ} placeholder={t("cities.search")} className="h-tap-lg w-full md:w-120" />
        <button
          type="button"
          aria-pressed={liveOnly}
          onClick={() => setLiveOnly((v) => !v)}
          className={`inline-flex py-1 min-h-10 shrink-0 items-center self-start rounded-full px-4 text-label ${liveOnly ? "bg-[#111418] text-white" : "border border-[#C9D3D4] text-[#111418]"}`}
        >
          {t("cities.live_now")}
        </button>
      </div>
      {shown.map((k) => (
        <section key={k.code} aria-label={k.name} className="pt-10">
          <h2 className="m-0 text-caption text-muted">{k.name}</h2>
          <CityGrid k={k} covers={covers} choosing={choosing} />
        </section>
      ))}
      {!shown.length && (
        <div className="pt-10">
          <NoMatch />
        </div>
      )}
    </>
  );
}
