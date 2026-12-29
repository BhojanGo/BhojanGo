// "Add your kitchen" (R8 F7): the landing page for kitchen partners, not a sign-in
// wall. Everything it promises is data: commission from the live rules, payouts from
// the payout_schedule rule, cities and documents from Markets (GET /kitchens/terms),
// and a real bill from the pricing engine (GET /pricing/example). The country comes
// from the visitor's location (address, chosen city, IP hint), never from the code.
// The application itself (account, then the steps) is the client part, ApplyPanel.
import type { Metadata } from "next";

import { FairBill } from "@/components/FairBill";
import { flatCities } from "@/components/discover/places";
import { money } from "@/lib/format";
import { getContext } from "@/lib/prefs";
import { cityPage, exampleBill, kitchenTerms } from "@/lib/server";
import { pricingOf } from "@/lib/contract";
import { pageAlternates } from "@/lib/site";
import { ApplyPanel, HeroAction } from "./ApplyPanel";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getContext();
  return { title: t("kitchen_join.meta_title"), description: t("kitchen_join.meta_description"), alternates: await pageAlternates("/partner") };
}

const PAGE = "container-page";
const HERO = "kitchen-cook";

export default async function Partner() {
  const { t, country, city: here, language, formatLocale, directory: dir } = await getContext();
  const billCity = here?.status === "live" ? here : flatCities(dir).find((c) => c.country === country?.code && c.status === "live") ?? null;
  const [terms, bill, page] = await Promise.all([
    country ? kitchenTerms(country.code, language) : Promise.resolve(null),
    billCity ? exampleBill(billCity.code) : Promise.resolve(null),
    billCity ? cityPage(billCity.country.toLowerCase(), billCity.path.split("/").filter(Boolean).pop() ?? "") : Promise.resolve(null),
  ]);
  // The platform fee minimum comes from the country's own pricing rule (fee:min_platform_fee), in its own currency.
  const feeMin = pricingOf(page)?.platform_fee?.min;
  const minimum = feeMin != null && Number(feeMin) > 0 ? money(feeMin, pricingOf(page)?.currency ?? bill?.currency ?? "USD", formatLocale) : "";
  const weekly = (terms?.payout.frequency ?? "weekly") === "weekly";
  const openCities = terms?.cities.length ?? 0;

  const why = [
    { key: "commission", title: t("kitchen_join.why_commission_title"), body: t("kitchen_join.why_commission_body", { min: minimum }) },
    {
      key: "payout",
      title: t(weekly ? "kitchen_join.why_payout_title_weekly" : "kitchen_join.why_payout_title_biweekly"),
      body: weekly
        ? t("kitchen_join.why_payout_body", { count: terms?.payout.hold_days ?? 2 })
        : t("kitchen_join.why_payout_body_biweekly"),
    },
    { key: "prices", title: t("kitchen_join.why_prices_title"), body: t("kitchen_join.why_prices_body") },
    { key: "bill", title: t("kitchen_join.why_bill_title"), body: t("kitchen_join.why_bill_body") },
  ];
  const steps = [1, 2, 3, 4] as const;
  const faq = ["fees", "payouts", "delivery", "tablet", "approval", "prices", "account", "later"] as const;
  const countries = dir.countries.map((c) => c.name);

  return (
    <>
      {/* ── hero ─────────────────────────────────────────────────────────── */}
      <section data-hero className="bg-[linear-gradient(180deg,#EFF6F6_0%,#FFFFFF_100%)]">
        {/* R75: one screen under the header; the photo sits beside the text from 1024 px */}
        <div className={`${PAGE} grid grid-cols-1 items-center gap-6 pb-8 pt-6 md:pb-10 md:pt-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,31rem)] lg:gap-12`}>
          <div>
            <p className="m-0 text-caption text-peacock">{t("kitchen_join.eyebrow")}</p>
            <h1 className="m-0 mt-2 text-display [overflow-wrap:anywhere]">{t("kitchen_join.title")}</h1>
            <p className="m-0 mt-4 max-w-form text-body-lg text-muted">{t("kitchen_join.lead")}</p>
            <div className="mt-5">
              <HeroAction />
            </div>
            <dl aria-label={t("kitchen_join.facts_label")} className="m-0 mt-6 grid max-w-form grid-cols-3 gap-3 sm:gap-6">
              <Fact value="0%" label={t("kitchen_join.fact_commission_note")} testId="fact-commission" />
              <Fact value={t(weekly ? "kitchen_join.fact_weekly" : "kitchen_join.fact_biweekly")} label={t("kitchen_join.fact_payout_note")} />
              {openCities > 0 && (
                <Fact
                  value={t("kitchen_join.fact_cities", { count: new Intl.NumberFormat(formatLocale).format(openCities) })}
                  label={t("kitchen_join.fact_cities_note", { count: openCities })}
                />
              )}
            </dl>
          </div>
          <div className="relative hidden overflow-hidden rounded-hero bg-peacock-mist lg:block lg:h-[calc(100svh-13rem)] lg:max-h-hero lg:min-h-photo-lg">
            {/* eslint-disable-next-line @next/next/no-img-element -- local WebP sizes from the photo library */}
            <img
              src={`/food/${HERO}-800.webp`}
              srcSet={`/food/${HERO}-800.webp 800w, /food/${HERO}-1600.webp 1600w`}
              sizes="(min-width: 1024px) 500px, 100vw"
              alt={t("kitchen_join.hero_alt")}
              data-testid="partner-hero"
              className="block h-full w-full object-cover object-[62%_40%]"
            />
          </div>
        </div>
      </section>

      {/* ── why ──────────────────────────────────────────────────────────── */}
      <section aria-labelledby="why" className={`${PAGE} pt-12 md:pt-16`}>
        <h2 id="why" className="m-0 text-h1">{t("kitchen_join.why_title")}</h2>
        <div className="mt-6 grid grid-cols-1 items-start gap-6 lg:grid-cols-[1fr_400px] lg:gap-10">
          <ul className="m-0 grid grid-cols-1 list-none gap-4 p-0 sm:grid-cols-2">
            {why.map((w) => (
              <li key={w.key} data-testid={`why-${w.key}`} className="rounded-card bg-porcelain p-5 md:p-6">
                <h3 className="m-0 text-h3">{w.title}</h3>
                <p className="m-0 mt-2 text-body text-muted">{w.body}</p>
              </li>
            ))}
          </ul>
          {bill && (
            <figure data-testid="partner-bill" className="m-0 rounded-sheet bg-kohl p-5 md:p-6">
              <figcaption className="text-caption text-kesar-bright">
                {bill.source === "order" ? t("city.bill_real", { city: bill.city_name }) : t("city.bill_typical", { city: bill.city_name })}
              </figcaption>
              <div className="mt-4 rounded-panel bg-white p-5">
                <FairBill
                  lines={bill.lines}
                  total={bill.total}
                  currency={bill.currency}
                  formatLocale={formatLocale}
                  t={t}
                  distance={bill.assumptions.distance ? t(bill.assumptions.distance_unit === "mi" ? "common.mi" : "common.km", { n: bill.assumptions.distance }) : null}
                  totalLabel={t("city.you_pay")}
                  compact
                />
                {bill.shares && (
                  <p className="m-0 mt-3 rounded-chip bg-peacock-mist px-3 py-2 text-small font-semibold tabular-nums text-peacock-deep">
                    {t("kitchen_join.bill_kitchen_gets", { amount: money(bill.shares.kitchen, bill.currency, formatLocale, { exact: true }) })}
                  </p>
                )}
              </div>
              <p className="m-0 mt-3 text-small text-[#A9B8BA]">{t("city.bill_note", { city: bill.city_name })}</p>
            </figure>
          )}
        </div>
      </section>

      {/* ── how it works ─────────────────────────────────────────────────── */}
      <section aria-labelledby="how" className={`${PAGE} pt-12 md:pt-16`}>
        <h2 id="how" className="m-0 text-h1">{t("kitchen_join.how_title")}</h2>
        <ol className="m-0 mt-6 grid grid-cols-1 list-none gap-4 p-0 sm:grid-cols-2 lg:grid-cols-4">
          {steps.map((n) => (
            <li key={n} className="rounded-card border border-line p-5 md:p-6">
              <span aria-hidden="true" className="flex h-9 w-9 items-center justify-center rounded-pill bg-peacock text-label text-white">{n}</span>
              <h3 className="m-0 mt-3 text-h3">{t(`kitchen_join.how_${n}_title`)}</h3>
              <p className="m-0 mt-2 text-body text-muted">{t(`kitchen_join.how_${n}_body`)}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* ── documents ───────────────────────────────────────────────────── */}
      <section aria-labelledby="docs" className={`${PAGE} pt-12 md:pt-16`}>
        <div className="rounded-sheet bg-peacock-mist p-5 md:p-8">
          <h2 id="docs" className="m-0 text-h2">{t("kitchen_join.docs_title")}</h2>
          {terms && terms.documents.length > 0 ? (
            <>
              <p className="m-0 mt-2 text-body text-muted">{t("kitchen_join.docs_lead")}</p>
              <ul data-testid="partner-docs" className="m-0 mt-5 grid grid-cols-1 list-none gap-3 p-0 md:grid-cols-2">
                {terms.documents.map((d) => (
                  <li key={d.key} data-doc={d.key} className="flex gap-3 rounded-card bg-white p-4">
                    <span aria-hidden="true" className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-pill bg-peacock text-white">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12l5 5L20 7" /></svg>
                    </span>
                    <span>
                      <b className="block text-label">{d.title}</b>
                      <span className="mt-1 block text-small text-muted">{d.why}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p data-testid="partner-docs-none" className="m-0 mt-2 text-body text-muted">{t("kitchen_join.docs_none")}</p>
          )}
        </div>
      </section>

      {/* ── apply ───────────────────────────────────────────────────────── */}
      <section id="apply" aria-labelledby="apply-title" className={`${PAGE} scroll-mt-20 pt-12 md:pt-16`}>
        <ApplyPanel
          terms={terms}
          visitorCity={here?.code ?? null}
          countryKnown={!!country}
          countries={countries}
          taxRegimes={Object.fromEntries(dir.countries.map((c) => [c.code, c.tax_regime]))}
          phoneCodes={Object.fromEntries(dir.countries.map((c) => [c.code, c.phone_code]))}
        />
      </section>

      {/* ── FAQ ─────────────────────────────────────────────────────────── */}
      <section aria-labelledby="faq" className={`${PAGE} pb-16 pt-12 md:pb-24 md:pt-16`}>
        <h2 id="faq" className="m-0 text-h1">{t("kitchen_join.faq_title")}</h2>
        <div className="mt-4 divide-y divide-line border-y border-line">
          {faq.map((q) => (
            <details key={q} className="group py-1">
              <summary className="flex min-h-tap-xl cursor-pointer list-none items-center justify-between gap-4 py-3 text-h3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-peacock [&::-webkit-details-marker]:hidden">
                {t(`kitchen_join.faq_${q}_q`)}
                <span aria-hidden="true" className="text-h2 leading-none text-peacock transition-transform group-open:rotate-45">+</span>
              </summary>
              <p className="m-0 max-w-measure pb-5 text-body text-muted">{t(`kitchen_join.faq_${q}_a`)}</p>
            </details>
          ))}
        </div>
      </section>
    </>
  );
}

function Fact({ value, label, testId }: { value: string; label: string; testId?: string }) {
  return (
    <div data-testid={testId} className="flex min-w-0 flex-col-reverse justify-end">
      <dt className="mt-1 text-small text-muted [overflow-wrap:anywhere]">{label}</dt>
      {/* R27: a phone's third of the row is ~100 px: "Semanales" (es) ran past it at h2 */}
      <dd className="m-0 text-h3 [overflow-wrap:anywhere] tabular-nums text-peacock-deep sm:text-h2">{value}</dd>
    </div>
  );
}
