// /{country}/{city}/{kitchen} (WebKitchen, MWebMenu): the kitchen and its menu,
// server-rendered with Restaurant + Menu structured data. The fee, the offer
// and the distance are for the visitor's address (discover) when one is set;
// adding to the bag happens in the browser.
import { cuisineName, opensLabel } from "@bhojango/i18n";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { offerBadge, offerTitle } from "@/components/Cards";
import { lowestFee, pricingOf, ratingOf } from "@/lib/contract";
import { BrandTile, kitchenPhoto } from "@/components/KitchenPhoto";
import { money, number, photo } from "@/lib/format";
import { getContext } from "@/lib/prefs";
import { jsonLdHtml } from "@/lib/jsonLd";
import { shownPauses } from "@/lib/pauses";
import { cityPage, discover, menu, orderingPauses, restaurant, siteUrl, type KitchenCard, type Restaurant } from "@/lib/server";
import { pageAlternates } from "@/lib/site";
import { availability } from "./availability";
import { clock, km, slugify } from "./data";
import { KitchenActions } from "./KitchenActions";
import { HowSwitch, KitchenMenu, type Category } from "./KitchenMenu";

type Params = Promise<{ country: string; city: string; kitchen: string }>;

async function load(params: Params): Promise<{ r: Restaurant; path: string } | null> {
  const { country, city, kitchen } = await params;
  const r = await restaurant(kitchen);
  if (!r || slugify(r.city) !== city.toLowerCase() || r.country.toLowerCase() !== country.toLowerCase()) return null;
  return { r, path: `/${r.country.toLowerCase()}/${slugify(r.city)}/${r.slug}` };
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const hit = await load(params);
  if (!hit) return {};
  const { t } = await getContext();
  const { r, path } = hit;
  const title = t("kitchen.meta_title", { name: r.name, city: r.city });
  const description = t("kitchen.meta_description", { name: r.name, cuisines: r.cuisine_types.map((x) => cuisineName(t, x)).join(", "), city: r.city, min: r.delivery_time_min, max: r.delivery_time_max });
  const image = photo(r.cover_url, 1600);
  return { title, description, alternates: await pageAlternates(path), openGraph: { title, description, url: path, ...(image ? { images: [image] } : {}) } };
}

function Img({ src, className }: { src: string | null; className?: string }) {
  if (!src) return <span aria-hidden="true" className={`block h-full w-full bg-[#DDEBEC] ${className ?? ""}`} />;
  // eslint-disable-next-line @next/next/no-img-element -- local WebP sizes from the photo library, already optimised
  return <img src={src} alt="" className={`block h-full w-full object-cover ${className ?? ""}`} />;
}

export default async function KitchenPage({ params }: { params: Params }) {
  const SITE = await siteUrl();
  const hit = await load(params);
  if (!hit) notFound();
  const { r, path } = hit;
  const { t, place, formatLocale, country, language } = await getContext();
  const { country: cc, city: citySlug } = await params;
  // R42: no address yet: the city's lowest delivery band ("from $3.50"), as on the city page; never the
  // restaurant's old delivery_fee column, which isn't what the bill charges.
  const [m, avail, near, pauses, cityInfo] = await Promise.all([menu(r.id), availability(r.id), place ? discover({ lat: place.lat, lng: place.lng }) : Promise.resolve(null), orderingPauses(),
    place ? Promise.resolve(null) : cityPage(cc, citySlug)]);
  // R43: the menu isn't cached by the website (a change shows at once), so with core_api unreachable it can't be read:
  // the error page ("Try again"), never "The menu isn't available right now" (that's a kitchen with no dishes)
  if (m === null) throw new Error("core_api unavailable: the menu couldn't be loaded");
  // R18: ordering paused where this kitchen is (the city, its country or everywhere): the bag says so
  const orderingPaused = shownPauses(pauses, path).length > 0;
  const card: KitchenCard | null = near?.restaurants?.find((k) => k.id === r.id) ?? null;
  const currency = r.currency;
  const unit = near?.distance_unit ?? country?.distance_unit ?? "km";
  const fmt = (v: number | string | null | undefined) => money(v, currency, formatLocale);

  // Distance: discover's (already in the country's unit), else from the address to the kitchen.
  let distance: string | null = null;
  if (card?.distance != null) distance = t(unit === "mi" ? "common.mi" : "common.km", { n: number(card.distance, formatLocale) });
  else if (place && r.lat != null && r.lng != null) {
    const d = km(place, { lat: r.lat, lng: r.lng });
    distance = t(unit === "mi" ? "common.mi" : "common.km", { n: number(unit === "mi" ? d * 0.621371 : d, formatLocale) });
  }
  const address = (r.address ?? {}) as { street?: string; city?: string; state?: string; zip?: string; country?: string; landmark?: string };
  const area = card?.area ?? address.landmark ?? null;

  const etaMin = card?.eta_min ?? r.delivery_time_min;
  const etaMax = card?.eta_max ?? r.delivery_time_max;
  const eta = t("common.minutes", { min: etaMin, max: etaMax });
  const fee = card ? (card.delivery_fee != null ? Number(card.delivery_fee) : null) : null;
  const feeFrom = card ? null : lowestFee(pricingOf(cityInfo));
  const free = card?.free_delivery || fee === 0;
  // R31: past the max delivery distance from this address (delivery bands, road distance): no delivery
  const tooFar = card?.deliverable === false;
  // R36: the kitchen takes pickup; too far to deliver but it does: pickup only (the switch is locked)
  const pickupOn = Boolean(card?.pickup_enabled ?? (r as { pickup_enabled?: boolean }).pickup_enabled);
  const pickupOnly = tooFar && pickupOn;
  const deliveryLabel = free ? t("common.free_delivery") : fee != null ? t("common.delivery_fee", { fee: fmt(fee) })
    : feeFrom != null ? t("common.delivery_from", { fee: fmt(feeFrom) }) : t("checkout.delivery");
  const pickupPct = card?.pickup_fee_percent ? number(Number(card.pickup_fee_percent), formatLocale) : null;
  const pickupLabel = !pickupPct ? t("checkout.pickup")
    : card?.pickup_fee_min ? t("kitchen.pickup_fee_min", { pct: pickupPct, min: fmt(card.pickup_fee_min) })
    : t("kitchen.pickup_fee", { pct: pickupPct });
  const feeText = tooFar ? t("common.too_far") : free ? t("common.free_delivery") : fee == null ? (feeFrom != null ? t("common.delivery_from", { fee: fmt(feeFrom) }) : null)
    : t("kitchen.fee_to_address", { fee: fmt(fee) });
  const feeChip = tooFar ? t("common.too_far") : free ? t("common.free_delivery") : fee == null ? (feeFrom != null ? t("common.delivery_from", { fee: fmt(feeFrom) }) : null)
    : t("common.delivery_fee", { fee: fmt(fee) });

  const opens = clock(r.opens_at, formatLocale);
  const closes = clock(r.closes_at, formatLocale);
  const closedNow = avail ? !avail.open_now : !r.is_open;
  // R17: paused by BhojanGo (an incident): "Closed for now", and when it's back if the admin said
  const forNow = Boolean(avail?.closed_for_now ?? (r as { closed_for_now?: boolean }).closed_for_now);
  const backAt = avail?.back_at ? new Intl.DateTimeFormat(formatLocale, { hour: "numeric", minute: "2-digit", timeZone: avail.timezone ?? country?.timezone }).format(new Date(avail.back_at)) : null;
  // R27: when orders can next come in (the kitchen's hours and the city's delivery hours both), on the kitchen's
  // clock: "Opens 8:00 am", another day "Opens Sat 8:00 am" with the weekday in the visitor's language.
  const zoneOpts = { timeZone: avail?.timezone ?? country?.timezone, formatLocale, language };
  const outside = avail?.reason_code === "outside_delivery_hours";
  const nextOpen = opensLabel(t, avail?.next_open_at, zoneOpts, outside
    ? { today: "kitchen.deliveries_start", day: "kitchen.deliveries_start_day" } : { today: "kitchen.opens_at", day: "kitchen.opens_at_day" });
  // R27: open by its hours, but the kitchen's tablet isn't connected: not taking orders right now
  // (the API only says so for a kitchen open by its hours: closed by its hours comes first).
  const notTaking = Boolean(avail?.not_taking_orders) && !forNow;
  // R49: its tablet answers but can't fetch orders: "Restaurant temporarily unavailable"
  const stuck = notTaking && Boolean(avail?.temporarily_unavailable);
  // The same words on the bag and its button as in the app: "Closed · opens 6:30 am".
  const closedLabel = !closedNow || forNow || notTaking ? null : (outside ? nextOpen : opensLabel(t, avail?.next_open_at, zoneOpts)) ?? t("kitchen.bag_closed");
  const hours = forNow
    ? { label: t("kitchen.closed_for_now"), value: backAt ? t("kitchen.back_at", { time: backAt }) : t("kitchen.back_soon") }
    : notTaking
    ? { label: t(stuck ? "kitchen.temporarily_unavailable" : "kitchen.not_taking_orders"), value: t("kitchen.back_soon") }
    : closedNow
    ? { label: t("kitchen.closed_now"), value: nextOpen ?? (opens ? t("kitchen.opens_at", { time: opens }) : t("kitchen.closed_now")) }
    : opens && closes
      ? { label: t("kitchen.open_today"), value: opens === closes ? t("common.open_24_hours") : t("kitchen.hours", { from: opens, to: closes }) } // R63: 00:00-00:00 is the whole day
      : { label: t("kitchen.open_today"), value: t("common.open_now") };

  const offer = card?.offer ?? null;
  const fssai = (r as { fssai_number?: string | null }).fssai_number;
  const boxes = [
    { label: t("kitchen.delivery_time"), value: eta },
    ...(feeText ? [{ label: t("kitchen.delivery_fee"), value: feeText }] : []),
    hours,
    ...(offer ? [{ label: t("kitchen.offer_who_pays", { who: offer.funded_by === "restaurant" ? t("common.kitchen_pays_caps") : t("common.bhojango_pays") }), value: offerTitle(offer, t, currency, formatLocale) }] : []),
    ...(fssai ? [{ label: t("kitchen.fssai"), value: fssai.replace(/(\d{4})(?=\d)/g, "$1 ") }] : []),
  ];

  const categories: Category[] = [
    ...(m?.categories ?? []).filter((c) => c.items.length).map((c, i) => ({ key: c.id ?? `c${i}`, name: c.name, description: c.description ?? null, items: c.items })),
    ...(m?.uncategorized_items.length ? [{ key: "more", name: t("kitchen.more"), description: null, items: m.uncategorized_items }] : []),
  ] as Category[];

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Restaurant",
    name: r.name,
    url: `${SITE}${path}`,
    servesCuisine: r.cuisine_types,
    ...(r.cover_url ? { image: `${SITE}${photo(r.cover_url, 1600)}` } : {}),
    address: { "@type": "PostalAddress", streetAddress: address.street, addressLocality: address.city ?? r.city, addressRegion: address.state, postalCode: address.zip, addressCountry: address.country ?? r.country },
    ...(r.lat != null && r.lng != null ? { geo: { "@type": "GeoCoordinates", latitude: r.lat, longitude: r.lng } } : {}),
    ...(Number(r.review_count) > 0 ? { aggregateRating: { "@type": "AggregateRating", ratingValue: r.rating, reviewCount: r.review_count } } : {}),
    hasMenu: {
      "@type": "Menu",
      hasMenuSection: categories.map((c) => ({
        "@type": "MenuSection",
        name: c.name,
        hasMenuItem: c.items.map((i) => ({ "@type": "MenuItem", name: i.name, description: i.description || undefined, offers: { "@type": "Offer", price: String(i.price), priceCurrency: currency } })),
      })),
    },
  };

  // photo_url: its cover, else a dish of its own, else its cuisine's photo (R8); else the branded tile
  const cover = photo(kitchenPhoto(r), 1600);
  const logo = photo(r.logo_url ?? kitchenPhoto(r), 400);
  const metaDesktop = [...r.cuisine_types.map((x) => cuisineName(t, x)), area].filter(Boolean).join(" · ");
  // R36: under the name: "★4.4 (9) · 0.9 mi · 25–40 min"
  const rated = ratingOf(r);
  const headMeta = [rated.new ? t("common.new") : t("common.rating_short", { stars: number(rated.stars, formatLocale), count: rated.count }), distance, eta]
    .filter(Boolean).join(" · ");
  const cityPath = `/${r.country.toLowerCase()}/${slugify(r.city)}`;

  return (
    <div>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdHtml(jsonLd) }} />
      <section className="relative h-[clamp(160px,28svh,200px)] overflow-hidden md:h-[clamp(180px,32svh,300px)]">
        <Img src={cover} />
        <span aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(180deg,rgba(17,20,24,0)_40%,rgba(17,20,24,0.55)_100%)]" />
        <Link href={cityPath} aria-label={t("kitchen.back_to_city", { city: r.city })} className="absolute left-4 top-3 flex h-10 w-10 items-center justify-center rounded-full bg-white text-[#111418] shadow-[0_2px_8px_rgba(17,20,24,0.18)] md:hidden">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6" /></svg>
        </Link>
      </section>

      {/* R54 (the r53 review): the logo and the name sit below the cover photo at every width; at 1280 and 1440 px the row
          used to be pulled 44 px up into it, and the name's first line ran over the photo */}
      <section data-testid="kitchen-head" className="relative container-page">
        <div className="flex items-center gap-6 pt-5 md:pt-6">
          <span className="hidden h-[120px] w-[120px] shrink-0 rounded-[28px] bg-white p-[6px] shadow-[0_10px_30px_rgba(17,20,24,0.18)] md:block">
            <span className="block h-full w-full overflow-hidden rounded-[22px]">
              {logo ? (
                <Img src={logo} />
              ) : (
                <BrandTile className="h-full w-full" />
              )}
            </span>
          </span>
          <span className="min-w-0 flex-grow">
            <h1 className="m-0 break-words text-h1 leading-tight">{r.name}</h1>
            <span className="mt-1 block text-label tabular-nums" data-testid="kitchen-meta">{headMeta}</span>
            <span className="hidden text-small text-muted md:block">{metaDesktop}</span>
          </span>
          <span className="hidden md:block">
            <KitchenActions id={r.id} name={r.name} />
          </span>
        </div>

        <div className="mt-4">
          {pickupOn ? (
            <HowSwitch restaurantId={r.id} deliveryLabel={tooFar ? t("common.too_far") : deliveryLabel} pickupLabel={pickupLabel} lockPickup={pickupOnly} />
          ) : (
            <span className="text-small text-muted" data-testid="kitchen-delivery-fee">{tooFar ? t("common.too_far") : deliveryLabel}</span>
          )}
        </div>

        {/* desktop: the info boxes */}
        <div className="mt-[22px] hidden overflow-hidden rounded-[18px] border border-[#E2E7E8] md:grid" style={{ gridTemplateColumns: `repeat(${boxes.length}, minmax(0, 1fr))` }}>
          {boxes.map((b, i) => (
            <div key={b.label} className={`px-[18px] py-[14px] ${i ? "border-l border-[#E2E7E8]" : ""}`}>
              <span className="text-small text-muted">{b.label}</span>
              <b className="mt-[2px] block text-label [overflow-wrap:anywhere]">{b.value}</b>
            </div>
          ))}
        </div>

        {/* phone: chips */}
        <div className="mt-3 flex flex-wrap gap-2 md:hidden">
          <span className="flex min-h-9 items-center rounded-[10px] bg-[#F4F6F6] px-3 text-label py-1.5">{eta}</span>
          {feeChip && <span className="flex min-h-9 items-center rounded-[10px] bg-[#F4F6F6] px-3 text-small tabular-nums py-1.5">{feeChip}</span>}
          {offer && <span className="flex min-h-9 items-center rounded-[10px] bg-[#F6E7CC] px-3 text-small py-1.5">{offerBadge(offer, t, currency, formatLocale)}</span>}
          {closedNow && <span className="flex min-h-9 items-center rounded-[10px] bg-[#F1E3E1] px-3 text-label py-1.5">{hours.value}</span>}
          <KitchenActions id={r.id} name={r.name} compact />
        </div>
      </section>

      <KitchenMenu
        restaurant={{ id: r.id, name: r.name, slug: r.slug, city: r.city, currency }}
        categories={categories}
        deliverTo={place ? (place.address_id ? { address_id: place.address_id } : { lat: place.lat, lng: place.lng }) : null}
        closed={closedNow || (tooFar && !pickupOnly)}
        closedLabel={closedNow ? closedLabel : tooFar && !pickupOnly ? t("common.too_far") : closedLabel}
        tooFar={tooFar}
        pickupOnly={pickupOnly && !closedNow}
        closedNote={avail?.closed_note ?? null}
        forNow={forNow}
        notTaking={notTaking}
        stuck={stuck}
        orderingPaused={orderingPaused}
      />
    </div>
  );
}
