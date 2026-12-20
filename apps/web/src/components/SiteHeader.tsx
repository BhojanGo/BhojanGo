// The header (server part), minimal (R6): no country selector; the language is a
// small globe + code pill. Where the visitor is shows on the home page itself
// (the location line), not here. Two shapes:
// - no address yet (WebLanding): links, language pill, sign in;
// - an address (WebHome and inside the app): search, language pill, account, bag. The
//   address itself is on the page (the home's "N kitchens deliver to <address>" opens it).
// On a phone (MWeb*): the same pill + account, search on its own row.
import { cuisineName } from "@bhojango/i18n";
import Link from "next/link";

import { getContext } from "@/lib/prefs";
import { countryCookie, type CountryCode } from "@/lib/countryRoute";
import { discover } from "@/lib/server";
import { currentSite } from "@/lib/site";
import { AccountButton, BagButton, LanguageMenu, SearchBox } from "./HeaderParts";
import { CountrySwitch } from "./CountrySwitch";
import { LogoMark } from "./Icons";

export async function SiteHeader() {
  const { t, place } = await getContext();
  const site = await currentSite();
  const all = [{ code: site.code, label: site.label, web: site.web }, ...site.others.map((o) => ({ code: o.code, label: o.label, web: o.web }))]
    .sort((a, b) => (a.code === "US" ? -1 : b.code === "US" ? 1 : 0)) as { code: CountryCode; label: string; web: string }[];
  // Not on a 360 px phone (Tamil, Marathi and Spanish "Sign in" need the room): the footer has the same choice there.
  const countrySwitch = all.length > 1 ? (
    <div className="hidden min-[420px]:block">
      <CountrySwitch current={site.code as CountryCode} sites={all} cookie={countryCookie(site)} />
    </div>
  ) : null;
  const brand = (
    <Link href="/" aria-label={t("common.home")} className="flex shrink-0 items-center gap-[10px] text-[#111418] hover:text-[#111418]">
      <LogoMark />
      {/* R27: under 420 px the mark alone (as in the phone header with an address), so a longer
          "Sign in" ("Iniciar sesión") and the language pill fit a 360 px phone. */}
      <span className="text-h2 tracking-[-0.4px] max-[419px]:hidden">{t("common.brand")}</span>
    </Link>
  );

  if (!place) {
    return (
      <header className="relative z-30 border-b border-[#E2E7E8] bg-white print:hidden">
        <div className="flex h-[64px] container-page items-center gap-3 md:h-[76px] md:gap-5">
          {brand}
          <span className="flex-grow" />
          <nav aria-label={t("header.where_we_deliver")} className="hidden items-center gap-5 lg:flex">
            <Link href="/cities" className="text-label text-[#111418]">{t("header.where_we_deliver")}</Link>
            <Link href="/partner" className="text-label text-[#111418]">{t("header.add_your_kitchen")}</Link>
            <Link href="/deliver" className="text-label text-[#111418]">{t("header.ride_with_us")}</Link>
          </nav>
          {countrySwitch}
          <LanguageMenu />
          <AccountButton />
        </div>
      </header>
    );
  }

  // "Search biryani, dosa, kitchens…" from what's actually near the address (data, not copy).
  const near = place.served === false ? null : await discover({ lat: place.lat, lng: place.lng });
  const top = ((near?.cuisines ?? []) as { name: string }[]).slice(0, 2).map((c) => cuisineName(t, c.name).toLocaleLowerCase());
  const placeholder = top.length === 2 ? t("common.search_placeholder_near", { a: top[0]!, b: top[1]! }) : t("common.search_placeholder");
  return (
    <header className="sticky top-0 z-30 border-b border-[#E2E7E8] bg-white print:hidden">
      {/* desktop */}
      <div className="hidden h-[76px] container-page items-center gap-4 md:flex">
        {brand}
        <SearchBox cityPath={place.city_path ?? null} placeholder={placeholder} />
        {countrySwitch}
          <LanguageMenu />
        <AccountButton />
        <BagButton />
      </div>
      {/* phone */}
      <div className="md:hidden">
        <div className="flex items-center gap-[10px] px-4 pb-3 pt-[10px]">
          <Link href="/" aria-label={t("common.home")} className="shrink-0">
            <LogoMark />
          </Link>
          <span className="flex-grow" />
          {countrySwitch}
          <LanguageMenu />
          <AccountButton />
        </div>
        <div className="px-4 pb-3">
          <SearchBox cityPath={place.city_path ?? null} placeholder={placeholder} compact />
        </div>
      </div>
    </header>
  );
}
