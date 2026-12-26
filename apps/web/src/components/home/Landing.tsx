// First visit, no address (WebLanding): address first, no city named in the
// template. The location line ("<city>, <CC> · Change city") sits above the hero.
// The hero photo is the visitor's country's choice in Markets; the example bill
// ("Who gets your money", real percentages from the engine's example quote), the
// other photos and the cuisines come from the visitor's city only when it is live
// (getContext's location, R8); a place we don't serve gets no other city's kitchens,
// just the address box and "Set your delivery location". The directory from Markets.
import { cuisineName } from "@bhojango/i18n";
import Link from "next/link";

import { AddressBox } from "@/components/AddressBox";
import { LandingDirectory } from "@/components/discover/DirectoryBrowser";
import { MoneyBar } from "@/components/FairBill";
import { HintRow } from "@/components/HintRow";
import { KitchenPhoto } from "@/components/KitchenPhoto";
import { NotifyMe } from "@/components/NotifyMe";
import { cuisineTiles } from "@/lib/contract";
import { libraryPhoto, money, photo } from "@/lib/format";
import { getContext } from "@/lib/prefs";
import { discover, exampleBill } from "@/lib/server";
import { currentSite } from "@/lib/site";
import { LocationLine } from "./LocationLine";
import { RecruitCards } from "./Recruit";

export async function Landing() {
  const { t, country, countrySource, location, city, formatLocale, directory: dir } = await getContext();
  const [d, bill] = city ? await Promise.all([discover({ city: city.code }), exampleBill(city.code)]) : [null, null];
  // The hero is the country's chosen library photo (Markets -> country -> Hero dish; a default when unset).
  const hero = libraryPhoto(country?.hero_photo ?? dir.hero_photo);
  // One tile per cuisine with 2+ kitchens and a photo of its own; no photo twice on the page (the hero's included).
  const tiles = cuisineTiles(d, new Set(hero ? [hero] : []));
  const steps = [1, 2, 3] as const;

  return (
    <>
      <section className="bg-[linear-gradient(180deg,#EFF6F6_0%,#FFFFFF_100%)]">
        <div className="container-page grid grid-cols-1 items-center gap-10 pb-14 pt-10 md:pb-20 md:pt-[72px] lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)] lg:gap-14 xl:grid-cols-[minmax(0,1fr)_520px]">
          <div>
            <LocationLine className="mb-6 md:mb-8" />
            <h1 className="m-0 whitespace-pre-line text-display">
              {t("home.hero_title")}
            </h1>
            <p className="mt-[22px] max-w-[560px] text-body-lg text-muted">{t("home.hero_body")}</p>
            <div className="mt-9">
              <AddressBox size="hero" country={country?.code ?? null} />
            </div>
            <HintRow currentCountry={country?.code ?? null} countrySource={countrySource} hintSource={location.source} />
          </div>
          {(hero || bill) && (
            <div className="relative min-w-0 md:h-[520px]">{/* R65: a phone stacks the photo and the card (at 200% text the card outgrew a fixed box) */}
              <div className="relative h-[340px] w-full overflow-hidden rounded-[36px] bg-[#F6E7CC] md:absolute md:right-0 md:top-0 md:h-[480px] md:max-w-[480px] md:rounded-[48px]">
                {/* eslint-disable-next-line @next/next/no-img-element -- local WebP sizes from the photo library */}
                {hero && <img src={hero} alt="" data-testid="landing-hero" className="block h-full w-full object-cover" />}
              </div>
              {bill && (
                <div
                  data-testid="who-gets"
                  data-city={bill.city}
                  data-total={bill.total}
                  className="relative -mt-16 ml-4 w-[320px] max-w-[calc(100%-32px)] rounded-[24px] bg-white p-5 shadow-[0_2px_4px_rgba(17,20,24,0.06),0_24px_48px_rgba(17,20,24,0.14)] md:absolute md:bottom-0 md:left-0 md:ml-0 md:mt-0"
                >
                  <h2 className="m-0 text-caption text-[#0B5D66]">{t("bill.who_gets")}</h2>
                  <p className="mb-[14px] mt-1 text-small tabular-nums text-muted">
                    {t("bill.example_in", { total: money(bill.total, bill.currency, formatLocale, { exact: true }), city: bill.city_name })}
                  </p>
                  <MoneyBar shares={bill.shares} t={t} formatLocale={formatLocale} />
                  <p className="mt-3 text-small text-muted">{t("bill.exact_note")}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <section aria-label={t("home.how_it_works")} className="container-page">
        <ol className="m-0 grid grid-cols-1 list-none gap-4 p-0 md:grid-cols-3 md:gap-6">
          {steps.map((n) => (
            <li key={n} className="rounded-[24px] bg-[#F4F6F6] p-5 md:p-7">
              <div aria-hidden="true" className="text-h1 text-[#0B5D66]">{n}</div>
              <b className="mt-2 block text-h3">{t(`home.step${n}_title`)}</b>
              <p className="mt-[6px] text-body text-muted">{t(`home.step${n}_body`)}</p>
            </li>
          ))}
        </ol>
      </section>

      {city && tiles.length > 0 && (
        <section aria-labelledby="cooking" className="container-page pt-14 md:pt-[72px]">
          <div className="flex flex-col gap-1 md:flex-row md:items-baseline md:justify-between">
            <h2 id="cooking" className="m-0 text-h1">{t("home.cooking_title")}</h2>
            <span className="text-body text-muted">{t("home.cooking_note")}</span>
          </div>
          <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4 md:gap-4 lg:grid-cols-8">
            {tiles.map(({ name, photo: src }) => (
              <Link key={name} href={`${city.path}?cuisine=${encodeURIComponent(name)}`} className="relative block aspect-square overflow-hidden rounded-[20px] bg-[#EFF6F6] text-white hover:text-white">
                {/* the cuisine's photo (the API maps every known cuisine to a library dish), else the branded tile */}
                <KitchenPhoto src={photo(src, 400)} className="h-full w-full" />
                <span className="absolute inset-x-0 bottom-0 bg-[linear-gradient(180deg,rgba(17,20,24,0)_0%,rgba(17,20,24,0.72)_100%)] px-[14px] pb-3 pt-10 text-label">{cuisineName(t, name)}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <LandingDirectory dir={dir} country={(await currentSite()).code} />
      <div className="container-page pt-6">
        <NotifyMe source="suggest_city" />
      </div>

      <RecruitCards />
      <div className="h-14 md:h-20" />
    </>
  );
}
