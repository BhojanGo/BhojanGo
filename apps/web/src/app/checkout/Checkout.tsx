"use client";
// WebCheckout / MWebCheckout: where it goes, when, the tip, how to pay, and the
// fair bill from a live quote (the price is held while you pay). Placing the
// order uses the quote's token and an idempotency key; paying opens the
// checkout the gateway asks for (pay.ts); then the live tracking page.
import { errorMessage, unwrap, type CoreSchemas } from "@bhojango/api-client";
import { apiErrorText } from "@bhojango/i18n";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import { km } from "@/components/discover/places";
import { FairBill } from "@/components/FairBill";
import { AddressPill } from "@/components/HeaderParts";
import { Check, Clock, Close, Pin } from "@/components/Icons";
import { foodSubtotal, useQuote, type DeliverTo } from "@/components/order/useQuote";
import { BELOW_LG, useFitBelowHeader } from "@/lib/bottomSpace";
import { api, authed, cartItems, coreFetch, priceChanges, useBag, useHydrated, useSession, type PriceChange } from "@/lib/client";
import { tipPresetsOf, type TipPresets } from "@/lib/contract";
import { photo } from "@/lib/format";
import { useFormat, useLanguage, useT } from "@/lib/i18n";
import { fakeCheckoutAllowed } from "@/lib/payments";
import type { Place } from "@/lib/prefs";
import { slugify } from "../[country]/[city]/[kitchen]/data";
import { completeFake, customerReason, isStripeTestKey, mountStripe, payOutcome, payWithRazorpay, stripeReturnUrl, waitForPayment, type PayType } from "./pay";

type Restaurant = CoreSchemas["PublicRestaurant"];
interface Address {
  id: string;
  label?: string | null;
  street: string;
  city: string;
  state?: string | null;
  postal_code?: string | null;
  country: string;
  lat?: number | null;
  lng?: number | null;
  is_default?: boolean;
  delivery_notes?: string | null;
}
interface SavedMethod {
  id: string;
  provider?: string;
  provider_token?: string | null;
  brand?: string | null;
  last4?: string | null;
  exp_month?: number | null;
  exp_year?: number | null;
  is_default?: boolean;
  type?: string | null;
}
type Method = { key: string; type: PayType; token: string | null; title: string; sub: string };

const NEAR_KM = 1.5; // a saved address this close to the area picked in the header is "there"

// How people pay in each country (the gateway's own list decides inside its sheet).
// Markets' payment methods -> the web's payment flows: wallets in a card sheet (Apple
// Pay, Google Pay) go through the card flow; methods the web can't take yet are left out.
const FLOW: Record<string, PayType> = { card: "card", apple_pay: "card", google_pay: "card", upi: "upi", net_banking: "net_banking" };
function flowsFor(methods: string[] | undefined): PayType[] {
  const out: PayType[] = [];
  for (const m of methods ?? ["card"]) {
    const f = FLOW[m];
    if (f && !out.includes(f)) out.push(f);
  }
  return out.length ? out : ["card"];
}

const card = "rounded-[24px] border border-[#E2E7E8] bg-white p-5 md:p-6";

function StepHead({ n, done, title, action }: { n: number; done: boolean; title: string; action?: React.ReactNode }) {
  return (
    <div className="flex items-center gap-[14px]">
      <span aria-hidden="true" className={`hidden h-8 w-8 shrink-0 items-center justify-center rounded-full text-label text-white md:flex ${done ? "bg-[#0B5D66]" : "bg-[#111418]"}`}>
        {done ? <Check color="#FFFFFF" /> : n}
      </span>
      <h2 className="m-0 flex-grow text-h2">{title}</h2>
      {action}
    </div>
  );
}

function Radio({ on }: { on: boolean }) {
  return (
    <span aria-hidden="true" className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 ${on ? "border-[#0B5D66]" : "border-[#C9D3D4]"}`}>
      {on && <span className="h-3 w-3 rounded-full bg-[#0B5D66]" />}
    </span>
  );
}

export function Checkout({ place, countryMethods }: { place: Place | null; countryMethods: Record<string, string[]> }) {
  const t = useT();
  const f = useFormat();
  const router = useRouter();
  const hydrated = useHydrated();
  const user = useSession((s) => s.user);
  const bag = useBag();
  // R39: on a phone the checkout fills the screen below the header: its content scrolls inside, the Pay bar
  // sits under it (never over it), so nothing is ever hidden behind the button.
  const shell = useRef<HTMLDivElement>(null);
  const fitHeight = useFitBelowHeader(shell, BELOW_LG); // R66: the Pay bar (and its total) stays in view until the two columns
  const [rest, setRest] = useState<Restaurant | null>(null);
  const [addresses, setAddresses] = useState<Address[] | null>(null);
  // R42: the saved addresses couldn't load (BhojanGo unreachable): say so, never "set your address"
  const [loadFailed, setLoadFailed] = useState(false);
  const [saved, setSaved] = useState<SavedMethod[]>([]);
  const [choice, setChoice] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  // R49: a street picked in the address box fills the street (and its ZIP)
  const [street, setStreet] = useState(place?.street ?? "");
  // R48 (launch rehearsal): a US order to an area (not a saved address) had no ZIP, so tax couldn't be
  // calculated and Pay never enabled: a new US customer couldn't order. The ZIP is asked next to the street.
  const [zip, setZip] = useState(place?.postal_code ?? "");
  // a new street picked while here (checkout's own address picker) fills them again (state adjusted while rendering)
  const pickedStreet = `${place?.street ?? ""}|${place?.postal_code ?? ""}`;
  const [seenStreet, setSeenStreet] = useState(pickedStreet);
  if (pickedStreet !== seenStreet) {
    setSeenStreet(pickedStreet);
    if (place?.street) setStreet(place.street);
    if (place?.postal_code) setZip(place.postal_code);
  }
  const [note, setNote] = useState<string | null>(null);
  const [promoInput, setPromoInput] = useState("");
  const [promo, setPromo] = useState<string | null>(null);
  const [other, setOther] = useState(false);
  const [method, setMethod] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [order, setOrder] = useState<{ id: string; quoteId: string } | null>(null);
  const [fake, setFake] = useState<{ orderId: string; checkout: Record<string, unknown> } | null>(null);
  const paying = useRef(false);
  // R54: an empty cart is only said to be empty once BhojanGo answers (a quick look at /health)
  const [reach, setReach] = useState<"checking" | "ok" | "down">("checking");
  const [stripe, setStripe] = useState<{ orderId: string; checkout: Record<string, unknown> } | null>(null);

  // Signed in only.
  useEffect(() => {
    if (hydrated && !user) router.replace("/signin?next=/checkout");
  }, [hydrated, user, router]);

  const empty = hydrated && (!bag.lines.length || !bag.restaurant);
  useEffect(() => {
    if (!empty) return;
    let live = true;
    coreFetch("/health").then((r) => live && setReach(r.ok ? "ok" : "down")).catch(() => live && setReach("down"));
    return () => {
      live = false;
    };
  }, [empty]);
  const slug = bag.restaurant?.slug;
  useEffect(() => {
    if (!slug) return;
    api.core.GET("/api/v1/restaurants/by-slug/{slug}", { params: { path: { slug } } }).then((r) => setRest(unwrap(r))).catch(() => undefined);
  }, [slug]);

  useEffect(() => {
    if (!hydrated || !user) return;
    authed<Address[]>("GET", "/api/v1/me/addresses").then((a) => { setAddresses(a); setLoadFailed(false); })
      .catch(() => { setAddresses([]); setLoadFailed(true); });
    authed<SavedMethod[] | { methods: SavedMethod[] }>("GET", "/api/v1/me/payment-methods")
      .then((r) => setSaved(Array.isArray(r) ? r : r.methods ?? []))
      .catch(() => undefined); // not every backend has saved methods yet
  }, [hydrated, user]);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  // Where: the chosen one, else the address in the header, else the default saved one.
  // An area picked in the header with a saved address in it (within NEAR_KM) means
  // that saved address: it has the flat and street the rider needs.
  const list = addresses ?? [];
  const placeIsSaved = !!place?.address_id && list.some((a) => a.id === place.address_id);
  const savedNear = place && !place.address_id
    ? [...list].sort((a, b) => Number(!!b.is_default) - Number(!!a.is_default)).find((a) => a.lat != null && a.lng != null && km(place, { lat: a.lat, lng: a.lng }) <= NEAR_KM)
    : undefined;
  const fallback = place?.address_id && placeIsSaved ? place.address_id : savedNear ? savedNear.id : place ? "place" : (list.find((a) => a.is_default) ?? list[0])?.id ?? null;
  const picked = choice ?? fallback;
  const address = picked && picked !== "place" ? list.find((a) => a.id === picked) ?? null : null;
  const usingPlace = picked === "place" && !!place;
  const needsZip = usingPlace && !!place && !place.address_id && place.country === "US";
  const zipOk = /^\d{5}(-\d{4})?$/.test(zip.trim());
  const deliverTo: DeliverTo | null = address ? { address_id: address.id } : usingPlace && place
    ? (place.address_id ? { address_id: place.address_id } : { lat: place.lat, lng: place.lng, ...(needsZip && zipOk ? { postal_code: zip.trim() } : {}) }) : null;
  const riderNote = note ?? address?.delivery_notes ?? "";

  const lines = bag.lines;
  const subtotal = foodSubtotal(lines);
  // R32: Delivery or Pickup, when the restaurant takes pickup orders (no delivery fee, no tip, no address).
  // R36: delivery or pickup is the cart's (the menu's switch sets it too)
  const how = useBag((s) => s.fulfillment);
  const setHow = useBag((s) => s.setFulfillment);
  const pickup = how === "pickup" && !!rest?.pickup_enabled;
  const quote = useQuote({ enabled: hydrated && !!user, restaurantId: bag.restaurant?.id, lines, deliverTo, fulfillment: pickup ? "pickup" : "delivery",
    tip: bag.tip, promo, nonce, fallbackError: t("common.error") });
  const q = quote.quote;
  const promoApplied = !!promo && !!q?.lines.some((l) => l.code === "promotion" && (l.detail as Record<string, unknown> | null | undefined)?.promo_code === promo);
  const money = (n: number | string) => f.money(n, bag.restaurant?.currency ?? q?.currency);
  const held = q ? Math.max(0, Math.floor((Date.parse(q.expires_at) - now) / 1000)) : 0;
  // R43: the restaurant changed a price since the dish went in the cart (or since the last, expired, quote):
  // the cart takes the quote's price and says so above Pay ("Price changed: Paneer Tikka $10.00 → $12.00").
  const [changes, setChanges] = useState<PriceChange[]>([]);
  const [seenQuote, setSeenQuote] = useState<string | null>(null);
  const found = q ? priceChanges(lines, q.items) : [];
  if (q && q.quote_id !== seenQuote) { // each new quote once: what it priced differently joins the note
    setSeenQuote(q.quote_id);
    if (found.length) setChanges((was) => [...was.filter((c) => !found.some((x) => x.key === c.key)),
      ...found.map((c) => ({ ...c, was: was.find((x) => x.key === c.key)?.was ?? c.was }))]);
  }
  const reprice = useBag((s) => s.reprice);
  const repriced = JSON.stringify(found.map((c) => [c.key, c.now]));
  useEffect(() => { // the cart keeps the quote's price from now on
    const pairs = JSON.parse(repriced) as [string, number][];
    if (pairs.length) reprice(Object.fromEntries(pairs));
  }, [repriced, reprice]);
  // Tip choices are the city's, from the quote, or from a refusal that knows them (a bag
  // under the minimum); kept while the next quote loads. None set: "Other" only.
  const [tipCfg, setTipCfg] = useState<TipPresets | null>(null);
  const [tipTouched, setTipTouched] = useState(false);
  const refused = quote.refusal;
  const fromQuote = q ? tipPresetsOf(q) : refused && "tip_presets" in refused ? tipPresetsOf(refused) : undefined;
  if (fromQuote !== undefined && JSON.stringify(fromQuote) !== JSON.stringify(tipCfg)) setTipCfg(fromQuote);
  // R55 (the r54 review): before an address is set there is no quote yet; the restaurant's city tips all the same, so
  // the choices (and the preselected one) are the same before and after.
  const restId = bag.restaurant?.id;
  useEffect(() => {
    if (!restId || tipCfg) return;
    let alive = true;
    api.core.GET("/api/v1/pricing/tips", { params: { query: { restaurant_id: restId } } })
      .then((r) => { const p = tipPresetsOf({ tip_presets: r.data ?? null }); if (alive && p) setTipCfg((was) => was ?? p); })
      .catch(() => undefined);
    return () => { alive = false; };
  }, [restId, tipCfg]);
  const presets = useMemo(() => [...new Set((tipCfg?.amounts ?? []).map(Number).filter((n) => Number.isFinite(n) && n > 0))], [tipCfg]);
  const setTip = bag.setTip;
  const tipNow = bag.tip;
  useEffect(() => {
    // The city's suggested tip, until the customer picks one themselves.
    if (tipTouched || !tipCfg || tipNow !== 0 || tipCfg.default_index == null) return;
    const n = Number(tipCfg.amounts[tipCfg.default_index]);
    if (Number.isFinite(n) && n > 0) setTip(n);
  }, [tipCfg, tipTouched, tipNow, setTip]);

  const methods: Method[] = useMemo(() => {
    const out: Method[] = saved.map((m) => {
      const upi = (m.type ?? m.brand ?? "").toLowerCase() === "upi";
      return {
        key: `saved:${m.id}`,
        type: upi ? "upi" : "card",
        token: m.provider_token ?? m.id,
        title: upi ? t("checkout.saved_upi", { id: m.last4 ?? "" }) : t("checkout.card_ending", { brand: m.brand ?? "", last4: m.last4 ?? "" }),
        sub: m.exp_month && m.exp_year ? t("checkout.expires", { date: `${String(m.exp_month).padStart(2, "0")}/${String(m.exp_year).slice(-2)}` }) : upi ? t("checkout.method_upi_sub") : "",
      };
    });
    for (const type of flowsFor(countryMethods[rest?.country ?? ""])) {
      out.push({ key: `new:${type}`, type, token: null, title: t(`checkout.method_${type}`), sub: t(`checkout.method_${type}_sub`) });
    }
    return out;
  }, [saved, rest?.country, t, countryMethods]);
  const defaultMethod = saved.find((m) => m.is_default) ? `saved:${saved.find((m) => m.is_default)!.id}` : methods[0]?.key;
  const chosen = methods.find((m) => m.key === (method ?? defaultMethod)) ?? methods[0];

  if (!hydrated || !user) return <div className="container-page py-14 text-muted">{t("common.loading")}</div>;
  // R54 (the r53 review): with BhojanGo unreachable, never "Your cart is empty": say the cart couldn't load, and Retry
  if (reach === "down" || (lines.length > 0 && loadFailed && !q)) {
    return (
      <div role="alert" data-testid="checkout-cart-failed" className="mx-auto max-w-md px-5 py-20 text-center">
        <h1 className="text-h1">{t("checkout.cart_failed_title")}</h1>
        <p className="mt-2 text-muted">{t("checkout.cart_failed_body")}</p>
        <button type="button" onClick={() => window.location.reload()} className="mt-6 inline-flex min-h-12 items-center rounded-full bg-[#0B5D66] px-6 font-bold text-white py-1.5">{t("common.retry")}</button>
      </div>
    );
  }
  if ((!lines.length || !bag.restaurant) && reach !== "ok") return <div className="container-page py-14 text-muted" role="status">{t("common.loading")}</div>;
  if (!lines.length || !bag.restaurant) {
    return (
      <div className="mx-auto max-w-md px-5 py-20 text-center">
        <h1 className="text-h1">{t("checkout.empty_title")}</h1>
        <p className="mt-2 text-muted">{t("checkout.empty_body")}</p>
        <Link href="/" className="mt-6 inline-flex min-h-12 items-center rounded-full bg-[#0B5D66] px-6 font-bold text-white hover:text-white py-1.5">{t("checkout.find_food")}</Link>
      </div>
    );
  }
  const kitchen = bag.restaurant;
  const kitchenPath = rest ? `/${rest.country.toLowerCase()}/${slugify(rest.city)}/${rest.slug}` : "/";
  const area = (rest?.address as { landmark?: string } | undefined)?.landmark;
  const count = lines.reduce((n, l) => n + l.quantity, 0);
  const arrive = rest
    // on the kitchen's city clock (where the order is cooked and delivered), not the device's
    ? t("checkout.arrives", { from: f.zone(rest.time_zone).time(new Date(now + rest.delivery_time_min * 60000)), to: f.zone(rest.time_zone).time(new Date(now + rest.delivery_time_max * 60000)) })
    : null;
  const distance = q ? t(q.distance_unit === "mi" ? "common.mi" : "common.km",
    { n: Number(q.distance).toLocaleString(f.formatLocale, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }) : null; // R31: 2 decimals
  const placeLine = (a: Address) => [a.label, a.street].filter(Boolean).join(" · ");
  const readyAt = rest ? t("checkout.pickup_ready", { time: f.zone(rest.time_zone).time(new Date(now + (rest.delivery_time_min ?? 20) * 60000)) }) : null;

  async function settle(orderId: string) {
    const s = await waitForPayment(orderId);
    const outcome = payOutcome(s);
    if (outcome === "paid" || outcome === "cancelled") { // cancelled and refunded: the order's page says why (the bag stays)
      if (outcome === "paid") bag.clear();
      router.push(`/orders/${orderId}/track`);
      return;
    }
    // R54: the provider's own words ("Your card was declined."), never a code ("payment.failed")
    const reason = customerReason(s.failure_reason);
    if (s.payment_status === "failed") setError(reason ? t("checkout.payment_failed_reason", { reason }) : t("checkout.payment_failed"));
    else setError(t("checkout.payment_slow"));
  }

  async function pay() {
    if (!q || (!deliverTo && !pickup) || !chosen) return;
    // R54: a double click on Pay starts one payment (busy is state: the second click came before the re-render)
    if (paying.current) return;
    paying.current = true;
    setBusy(true);
    setError(null);
    try {
      let orderId = order?.quoteId === q.quote_id ? order.id : null;
      if (!orderId) {
        // R48 (launch rehearsal): a pickup order has no delivery address; building one read place!.label, and a
        // customer with no place set (pickup only) got "Cannot read properties of null" and couldn't pay.
        const where = pickup ? null : address
          ? { street: address.street, city: address.city, state: address.state ?? "", zip: address.postal_code ?? "", country: address.country, ...(address.lat != null && address.lng != null ? { lat: address.lat, lng: address.lng } : {}) }
          : { street: street.trim() || place!.label, city: kitchen.city, state: "", zip: needsZip ? zip.trim() : "", country: place!.country, lat: place!.lat, lng: place!.lng, landmark: place!.zone ?? null };
        const created = unwrap(
          await api.core.POST("/api/v1/orders", {
            params: { header: { "X-Idempotency-Key": q.quote_id } },
            body: {
              restaurant_id: kitchen.id,
              items: cartItems(lines),
              payment_method: chosen.type,
              quote_token: q.token,
              ...(pickup || !where ? {} : { delivery_address: where }),
              ...(promo ? { promo_code: promo } : {}),
              ...(riderNote.trim() && !pickup ? { special_instructions: riderNote.trim() } : {}),
            },
          }),
        ) as { id: string };
        orderId = created.id;
        setOrder({ id: orderId, quoteId: q.quote_id });
      }
      const init = unwrap(
        await api.core.POST("/api/v1/payments/initiate", {
          // interactive (R54): a test payment waits for the window's Approve or Decline (it used to "pay" itself after 2 s)
          body: { order_id: orderId, payment_method_type: chosen.type, interactive: true, ...(chosen.token ? { payment_method_id: chosen.token } : {}) },
        }),
      );
      const c = (init.checkout ?? {}) as Record<string, unknown>;
      if (init.provider === "fake" || c.sdk === "fake") {
        // Production never opens the fake gateway (R19: fail closed).
        if (!fakeCheckoutAllowed()) {
          setError(t("checkout.payments_unavailable"));
          return;
        }
        setFake({ orderId, checkout: c });
        return;
      }
      if (c.sdk === "stripe_payment_sheet") {
        setStripe({ orderId, checkout: c });
        return;
      }
      if (c.sdk === "razorpay_checkout") await payWithRazorpay(c, t("checkout.payment_cancelled"));
      await settle(orderId);
    } catch (e) {
      setError(apiErrorText((e as { body?: unknown }).body, t) ?? errorMessage((e as { body?: unknown }).body, (e as Error).message || t("common.error")));
    } finally {
      paying.current = false;
      setBusy(false);
    }
  }

  async function finishFake(outcome: "succeeded" | "failed") {
    if (!fake || paying.current) return;
    paying.current = true;
    const { orderId, checkout } = fake;
    setFake(null);
    setBusy(true);
    try {
      await completeFake(checkout, outcome);
      await settle(orderId);
    } catch (e) {
      setError((e as Error).message || t("common.error"));
    } finally {
      paying.current = false;
      setBusy(false);
    }
  }

  const payLabel = q ? t("checkout.pay_with", { amount: f.bill(q.total, q.currency), method: chosen ? t(`checkout.short_${chosen.type}`) : "" }) : t("checkout.pay");
  // R36: under the restaurant's own minimum the whole bill still shows; Pay waits until it's met
  const short = q ? Number((q as { short_by?: string | number }).short_by ?? 0) : 0;
  const minimum = q && (q as { restaurant_minimum?: string | number | null }).restaurant_minimum != null
    ? Number((q as { restaurant_minimum?: string | number | null }).restaurant_minimum) : 0;
  const minProgress = minimum > 0 ? Math.max(0, Math.min(1, (minimum - short) / minimum)) : 1;
  const canPay = !!q && held > 0 && !busy && !!chosen && short <= 0;

  const bill = (
    <>
      {q && short > 0 && minimum > 0 && (
        <div role="status" data-testid="restaurant-minimum" className="mb-4 rounded-2xl border border-[#E2E7E8] bg-white p-4">
          <b className="block text-label" data-testid="minimum-note">
            {t("checkout.add_more", { amount: f.money(short, q.currency), restaurant: bag.restaurant?.name ?? "" })}
          </b>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-[#F4F6F6]" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(minProgress * 100)}>
            <span data-testid="minimum-progress" className="block h-full rounded-full bg-[#0B5D66]" style={{ width: `${Math.round(minProgress * 100)}%` }} />
          </div>
          <span className="mt-2 block text-small text-muted">{t("checkout.minimum_is", { amount: f.money(minimum, q.currency) })}</span>
        </div>
      )}
      <div className="mb-2 text-caption text-muted">{t("checkout.fair_bill")}</div>
      {q ? (
        <FairBill lines={q.lines} total={q.total} currency={q.currency} formatLocale={f.formatLocale} t={t} distance={distance} totalLabel={t("checkout.you_pay")} compact />
      ) : (
        <div>
          <div className="flex justify-between text-body"><span>{t("bill.line_food")}</span><b className="tabular-nums">{f.bill(subtotal, bag.restaurant?.currency)}</b></div>
          <p className="mt-2 text-small text-muted" aria-live="polite">{quote.loading ? t("checkout.working_out") : quote.error ?? (deliverTo || pickup ? t("checkout.working_out") : t("checkout.choose_address"))}</p>
        </div>
      )}
    </>
  );

  const changedNote = changes.length ? (
    <div role="status" data-testid="price-changed" className="mb-3 rounded-xl bg-[#FBF1DC] px-4 py-3 text-label text-[#6B4A0C]">
      {changes.map((c) => (
        <p key={c.key} className="m-0 tabular-nums">{t("checkout.price_changed", { name: c.name, was: money(c.was), now: money(c.now) })}</p>
      ))}
    </div>
  ) : null;

  const payButton = q && held === 0 ? (
    <button type="button" onClick={() => setNonce((n) => n + 1)} className="min-h-15 w-full rounded-full bg-[#0B5D66] text-h3 text-white py-1.5">{t("checkout.fresh_price")}</button>
  ) : (
    <button type="button" disabled={!canPay} onClick={() => void pay()} aria-busy={busy} className="min-h-15 w-full rounded-full bg-[#0B5D66] text-h3 tabular-nums text-white hover:bg-[#083F46] disabled:bg-[#8FB3B7] py-1.5">
      {busy ? t("checkout.paying") : payLabel}
    </button>
  );

  return (
    <div ref={shell} data-testid="checkout-shell" className="max-lg:flex max-lg:flex-col" style={fitHeight ? { height: fitHeight } : undefined}>
    <div data-testid="checkout-scroll" className="container-page relative pb-6 pt-4 md:pt-6 lg:pb-20 max-lg:min-h-0 max-lg:flex-1 max-lg:overflow-y-auto">
      <div className="mb-4 flex items-center justify-between text-body">
        <Link href={kitchenPath} className="inline-flex items-center gap-2 font-bold text-[#0B5D66]">
          <span aria-hidden="true">←</span> {t("checkout.back_to_menu")}
        </Link>
        <span className="hidden items-center gap-2 text-muted md:flex">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>
          {t("checkout.secure")}
        </span>
      </div>
      <div className="grid grid-cols-1 gap-6 md:gap-10 lg:grid-cols-[minmax(0,1fr)_420px]">
        <div className="flex flex-col gap-4">
          <h1 className="m-0 text-h1">{t("checkout.title")}</h1>
          {loadFailed ? (
            <p role="alert" data-testid="checkout-load-failed" className="m-0 flex flex-wrap items-center gap-3 rounded-xl bg-[#F1E3E1] px-4 py-3 text-label text-[#8C1D18]">
              <span className="flex-1">{t("checkout.load_failed")}</span>
              <button type="button" onClick={() => window.location.reload()} className="font-bold underline">{t("common.retry")}</button>
            </p>
          ) : null}

          {/* R32: delivery or pickup */}
          {rest?.pickup_enabled ? (
            <section className={card} aria-labelledby="how-h">
              <h2 id="how-h" className="m-0 text-h3">{t("checkout.how")}</h2>
              <div role="radiogroup" aria-labelledby="how-h" className="mt-3 grid grid-cols-2 gap-2 md:max-w-pane">
                {(["delivery", "pickup"] as const).map((k) => (
                  <button key={k} type="button" role="radio" aria-checked={how === k} data-testid={`how-${k}`} onClick={() => setHow(k)}
                    className={`h-12 rounded-full text-label font-bold ${how === k ? "bg-[#111418] text-white" : "border-[1.5px] border-[#C9D3D4] bg-white"}`}>
                    {t(`checkout.${k}`)}
                  </button>
                ))}
              </div>
            </section>
          ) : null}

          {pickup && rest ? (
            <section className={card} aria-labelledby="pickup-h" data-testid="pickup-at">
              <StepHead n={1} done title={t("checkout.pickup_at")} />
              <span id="pickup-h" className="sr-only">{t("checkout.pickup_at")}</span>
              <div className="mt-3 flex items-start gap-3 md:pl-[46px]">
                <span className="mt-[2px]"><Pin size={20} color="#0B5D66" /></span>
                <span className="min-w-0">
                  <b className="block text-label">{rest.name}</b>
                  <span className="block text-small text-muted">{[(rest.address as { street?: string }).street, rest.city].filter(Boolean).join(", ")}</span>
                  {readyAt && <span className="block text-small text-muted">{readyAt}</span>}
                  {rest.lat != null && rest.lng != null && (
                    <a href={`https://www.google.com/maps/search/?api=1&query=${rest.lat},${rest.lng}`} target="_blank" rel="noopener noreferrer"
                      data-testid="open-in-maps" className="mt-2 inline-block font-bold text-[#0B5D66]">{t("checkout.open_in_maps")}</a>
                  )}
                  <span className="mt-2 block text-small text-muted">{t("checkout.pickup_note")}</span>
                </span>
              </div>
            </section>
          ) : null}

          {/* where */}
          <section className={`${card}${pickup ? " hidden" : ""}`} aria-labelledby="where-h">
            <StepHead
              n={1}
              done={!!deliverTo}
              title={t("checkout.deliver_to")}
              action={deliverTo && (list.length > 0 || place) ? <button type="button" aria-expanded={editing} onClick={() => setEditing((e) => !e)} className="font-bold text-[#0B5D66]">{editing ? t("checkout.done") : t("checkout.change")}</button> : null}
            />
            <span id="where-h" className="sr-only">{t("checkout.deliver_to")}</span>
            <div className="mt-3 md:pl-[46px]">
              {!editing && deliverTo ? (
                <div className="flex items-start gap-3">
                  <span className="mt-[2px] md:hidden"><Pin size={20} color="#0B5D66" /></span>
                  <span>
                    <b className="block text-label">{address ? placeLine(address) : place?.label}</b>
                    <span className="text-small text-muted">{[address?.delivery_notes, distance ? t("checkout.from_kitchen", { distance }) : null, arrive].filter(Boolean).join(" · ")}</span>
                  </span>
                </div>
              ) : (
                <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
                  <legend className="sr-only">{t("checkout.deliver_to")}</legend>
                  {place && !placeIsSaved && (
                    <label className={`flex cursor-pointer items-center gap-3 rounded-2xl border-[1.5px] p-4 ${picked === "place" ? "border-[#0B5D66] bg-[#EFF6F6]" : "border-[#E2E7E8]"}`}>
                      <input type="radio" name="where" className="peer sr-only" checked={picked === "place"} onChange={() => { setChoice("place"); setNote(null); }} />
                      <Radio on={picked === "place"} />
                      <span><b className="block">{place.label}</b><span className="text-small text-muted">{t("checkout.the_area_you_chose")}</span></span>
                    </label>
                  )}
                  {list.map((a) => (
                    <label key={a.id} className={`flex cursor-pointer items-center gap-3 rounded-2xl border-[1.5px] p-4 ${picked === a.id ? "border-[#0B5D66] bg-[#EFF6F6]" : "border-[#E2E7E8]"}`}>
                      <input type="radio" name="where" className="peer sr-only" checked={picked === a.id} onChange={() => { setChoice(a.id); setNote(null); }} />
                      <Radio on={picked === a.id} />
                      <span><b className="block">{placeLine(a)}</b><span className="text-small text-muted">{[a.city, a.delivery_notes].filter(Boolean).join(" · ")}</span></span>
                    </label>
                  ))}
                  {/* R48 (launch rehearsal): the picker right here; on a phone nothing at "the top of the page" set an address */}
                  {!place && list.length === 0 && addresses !== null && !loadFailed && (
                    <p className="m-0 text-body text-muted" data-testid="checkout-no-address">
                      {t("checkout.no_address")}{" "}
                      <AddressPill inline stay label={t("checkout.set_address")} country={rest?.country ?? null} />
                    </p>
                  )}
                </fieldset>
              )}
              {usingPlace && (
                <label className="mt-3 block">
                  <span className="sr-only">{t("checkout.street")}</span>
                  <input value={street} onChange={(e) => setStreet(e.target.value)} placeholder={t("checkout.street")} autoComplete="address-line1" className="min-h-12 w-full rounded-[14px] border border-[#C9D3D4] px-[14px] text-body outline-none focus:border-[#0B5D66] py-1.5" />
                </label>
              )}
              {needsZip && (
                <label className="mt-3 block">
                  <span className="sr-only">{t("checkout.zip")}</span>
                  <input value={zip} onChange={(e) => setZip(e.target.value.replace(/[^\d-]/g, "").slice(0, 10))} placeholder={t("checkout.zip")} inputMode="numeric"
                    autoComplete="postal-code" data-testid="checkout-zip" aria-invalid={zip.length > 0 && !zipOk}
                    className="min-h-12 w-full rounded-[14px] border border-[#C9D3D4] px-[14px] text-body outline-none focus:border-[#0B5D66] aria-[invalid=true]:border-chili py-1.5" />
                  {zip.length > 0 && !zipOk ? <span className="mt-1 block text-small text-chili">{t("checkout.zip_invalid")}</span> : null}
                </label>
              )}
              {deliverTo && (
                <label className="mt-3 hidden md:block">
                  <span className="sr-only">{t("checkout.rider_note")}</span>
                  <input value={riderNote} onChange={(e) => setNote(e.target.value)} maxLength={200} placeholder={t("checkout.rider_note")} className="min-h-12 w-full rounded-[14px] border border-[#C9D3D4] px-[14px] text-body outline-none focus:border-[#0B5D66] py-1.5" />
                </label>
              )}
            </div>
          </section>

          {/* when */}
          <section className={`${card} hidden md:block`} aria-label={t("checkout.when")}>
            <StepHead n={2} done title={t("checkout.when")} />
            <div className="mt-4 pl-[46px]">
              <div className="flex max-w-pane items-center gap-3 rounded-2xl border-2 border-[#0B5D66] bg-[#EFF6F6] px-4 py-3">
                <Radio on />
                <span><b className="block">{t("checkout.asap")}</b>{(pickup ? readyAt : arrive) && <span className="text-small text-muted">{pickup ? readyAt : arrive}</span>}</span>
              </div>
            </div>
          </section>

          {/* tip (delivery only: it goes to the delivery partner) */}
          <section className={`${card}${pickup ? " hidden" : ""}`} aria-labelledby="tip-h">
            <StepHead n={3} done={false} title={t("checkout.tip_title")} />
            <span id="tip-h" className="sr-only">{t("checkout.tip_title")}</span>
            <div className="mt-4 flex flex-wrap gap-2 md:gap-[10px] md:pl-[46px]" role="radiogroup" aria-label={t("checkout.tip_title")}>
              {[0, ...presets].map((n) => {
                const on = !other && bag.tip === n;
                return (
                  <button key={n} type="button" role="radio" aria-checked={on} onClick={() => { setTipTouched(true); setOther(false); bag.setTip(n); }} className={`py-1 min-h-11 rounded-full px-4 text-label tabular-nums md:h-tap-lg md:px-5 ${on ? "bg-[#111418] text-white" : "border-[1.5px] border-[#C9D3D4] bg-white"}`}>
                    {n === 0 ? t("checkout.tip_none") : money(n)}
                  </button>
                );
              })}
              <button type="button" role="radio" aria-checked={other} onClick={() => { setTipTouched(true); setOther(true); }} className={`py-1 min-h-11 rounded-full px-4 text-label md:h-tap-lg md:px-5 ${other ? "bg-[#111418] text-white" : "border-[1.5px] border-[#C9D3D4] bg-white"}`}>
                {t("checkout.tip_other")}
              </button>
              {other && (
                <label className="flex min-h-11 items-center gap-2 rounded-full border-[1.5px] border-[#0B5D66] px-4 md:h-tap-lg py-1.5">
                  <span className="sr-only">{t("checkout.tip_amount")}</span>
                  <input type="number" min={0} step="any" inputMode="decimal" autoFocus value={bag.tip || ""} onChange={(e) => bag.setTip(Math.max(0, Number(e.target.value) || 0))} placeholder={t("checkout.tip_amount")} className="w-24 bg-transparent text-label outline-none" />
                </label>
              )}
            </div>
            <p className="m-0 mt-3 text-body text-muted md:pl-[46px]">{t("checkout.tip_note")}</p>
          </section>

          {/* the bill (phone) */}
          <section className={`${card} md:hidden`} aria-label={t("checkout.fair_bill")}>{bill}</section>

          {/* pay with */}
          <section className={card} aria-labelledby="pay-h">
            <StepHead n={pickup ? 3 : 4} done={false} title={t("checkout.pay_with_title")} />
            <span id="pay-h" className="sr-only">{t("checkout.pay_with_title")}</span>
            <fieldset className="m-0 mt-4 flex flex-col gap-[10px] border-0 p-0 md:pl-[46px]">
              <legend className="sr-only">{t("checkout.pay_with_title")}</legend>
              {methods.map((m) => {
                const on = chosen?.key === m.key;
                return (
                  <label key={m.key} className={`flex cursor-pointer items-center gap-[14px] rounded-[18px] px-4 py-[14px] ${on ? "border-2 border-[#0B5D66] bg-[#EFF6F6]" : "border border-[#E2E7E8]"}`}>
                    <input type="radio" name="method" className="sr-only" checked={on} onChange={() => setMethod(m.key)} />
                    <Radio on={on} />
                    <span><b className="block text-h3">{m.title}</b>{m.sub && <span className="text-small text-[#24383B]">{m.sub}</span>}</span>
                  </label>
                );
              })}
            </fieldset>
          </section>
          {/* rider note (phone) */}
          {deliverTo && !pickup && (
            <label className="md:hidden">
              <span className="sr-only">{t("checkout.rider_note")}</span>
              <input value={riderNote} onChange={(e) => setNote(e.target.value)} maxLength={200} placeholder={t("checkout.rider_note")} className="min-h-12 w-full rounded-[14px] border border-[#C9D3D4] px-[14px] text-body outline-none focus:border-[#0B5D66] py-1.5" />
            </label>
          )}
        </div>

        {/* summary */}
        <aside className="lg:sticky lg:top-[100px] lg:self-start" aria-label={t("checkout.summary")}>
          <div className="overflow-hidden rounded-[24px] border border-[#E2E7E8]">
            <div className="hidden items-center gap-[14px] bg-[#F4F6F6] px-5 py-[18px] md:flex">
              <span className="h-14 w-14 shrink-0 overflow-hidden rounded-[14px] bg-[#DDEBEC]">
                {/* eslint-disable-next-line @next/next/no-img-element -- local WebP sizes from the photo library */}
                {rest && photo(rest.logo_url ?? rest.cover_url, 400) && <img src={photo(rest.logo_url ?? rest.cover_url, 400)!} alt="" className="h-full w-full object-cover" />}
              </span>
              <span>
                <b className="block text-h3">{kitchen.name}</b>
                <span className="text-small text-muted">{[t("kitchen.items", { count }), area].filter(Boolean).join(" · ")}</span>
              </span>
            </div>
            <div className="p-5">
              <ul className="m-0 hidden list-none flex-col gap-2 p-0 text-body md:flex">
                {lines.map((l) => (
                  <li key={l.key} className="flex gap-3">
                    <span className="flex-grow">{t("kitchen.line", { count: l.quantity, name: l.name })}{l.summary && <span className="text-muted"> · {l.summary}</span>}</span>
                    <b className="tabular-nums">{money(l.unitPrice * l.quantity)}</b>
                  </li>
                ))}
              </ul>
              <div className="mb-4 mt-4 rounded-[14px] border border-dashed border-[#C9D3D4] px-4 py-3 text-body">
                {promo ? (
                  <div className="flex items-center gap-2" data-testid="promo-state" data-applied={promoApplied ? "true" : "false"}>
                    {promoApplied ? <Check color="#0B5D66" /> : null}
                    {/* R42: "applied" only when the quote took something off with this code; else say it doesn't apply */}
                    <span className="flex-grow"><b>{promo}</b> {quote.error || !q ? "" : promoApplied ? t("checkout.promo_applied") : t("checkout.promo_not_applied")}</span>
                    <button type="button" onClick={() => setPromo(null)} className="font-bold text-[#0B5D66]">{t("checkout.remove")}</button>
                  </div>
                ) : (
                  <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (promoInput.trim()) setPromo(promoInput.trim().toUpperCase()); }}>
                    <label className="flex-grow">
                      <span className="sr-only">{t("checkout.promo")}</span>
                      <input value={promoInput} onChange={(e) => setPromoInput(e.target.value)} placeholder={t("checkout.promo")} className="w-full bg-transparent uppercase outline-none placeholder:normal-case" />
                    </label>
                    <button type="submit" className="font-bold text-[#0B5D66]">{t("checkout.apply")}</button>
                  </form>
                )}
              </div>
              <div className="hidden md:block">{bill}</div>
              {q && (
                <p className="m-0 mt-4 flex items-center gap-2 rounded-xl bg-[#EFF6F6] px-4 py-[10px] text-small text-[#24383B]" aria-live="off">
                  <Clock size={14} />
                  {held > 0 ? t("checkout.held", { time: `${Math.floor(held / 60)}:${String(held % 60).padStart(2, "0")}` }) : t("checkout.expired")}
                </p>
              )}
              {error && <p role="alert" className="m-0 mt-3 rounded-xl bg-[#F1E3E1] px-4 py-3 text-label text-[#8C1D18]">{error}</p>}
              <div className="mt-4 hidden lg:block">{changedNote}{payButton}</div>
            </div>
          </div>
        </aside>
      </div>

      {fake && <FakePay amount={q ? f.bill(q.total, q.currency) : ""} onClose={() => setFake(null)} onOutcome={(o) => void finishFake(o)} />}
      {stripe && (
        <StripePay
          checkout={stripe.checkout}
          returnUrl={stripeReturnUrl(typeof window !== "undefined" ? window.location.origin : "", stripe.orderId)}
          amount={q ? f.bill(q.total, q.currency) : ""}
          onClose={() => setStripe(null)}
          onPaid={() => {
            const id = stripe.orderId;
            setStripe(null);
            setBusy(true);
            void settle(id).finally(() => setBusy(false));
          }}
        />
      )}
    </div>
    {/* R39: the phone's Pay bar: under the content, never over it */}
    <div data-testid="pay-bar" className="shrink-0 border-t border-[#E2E7E8] bg-white px-4 pb-[max(12px,env(safe-area-inset-bottom))] pt-3 lg:hidden">{changedNote}{payButton}</div>
    </div>
  );
}

/**
 * A checkout dialog (R13): never taller than the screen (down to 1280x720 and 360x640). The
 * header with the close button and the footer (the Pay button) stay put; only the middle scrolls.
 */
function Modal({ title, onClose, children, footer }: { title: string; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode }) {
  const t = useT();
  const id = useId();
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-[rgba(17,20,24,0.5)] md:items-center" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby={id} onClick={(e) => e.stopPropagation()}
        className="flex max-h-[calc(100dvh-12px)] w-full flex-col rounded-t-[28px] bg-white md:max-h-[calc(100dvh-48px)] md:w-120 md:rounded-[28px]">
        <div className="flex shrink-0 items-center gap-3 px-6 pb-3 pt-5">
          <h2 id={id} className="m-0 flex-grow text-h2">{title}</h2>
          <button type="button" aria-label={t("common.close")} onClick={onClose} className="-mr-2 grid grid-cols-1 h-11 w-11 shrink-0 place-items-center rounded-full"><Close color="#3D4A4E" /></button>
        </div>
        <div data-testid="dialog-body" className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 pb-4">{children}</div>
        {footer ? <div className="shrink-0 border-t border-[#E2E7E8] px-6 pb-[max(16px,env(safe-area-inset-bottom))] pt-3">{footer}</div> : null}
      </div>
    </div>
  );
}

/** The local fake gateway's checkout (no keys, nothing charged). */
function FakePay({ amount, onClose, onOutcome }: { amount: string; onClose: () => void; onOutcome: (o: "succeeded" | "failed") => void }) {
  const t = useT();
  return (
    <Modal title={t("checkout.test_title")} onClose={onClose}>
      <p className="m-0 text-body text-muted">{t("checkout.test_body")}</p>
      <div className="mt-6 flex gap-3">
        <button type="button" onClick={() => onOutcome("failed")} className="min-h-12 flex-1 rounded-full border-[1.5px] border-[#C9D3D4] font-bold py-1.5">{t("checkout.test_decline")}</button>
        <button type="button" autoFocus onClick={() => onOutcome("succeeded")} className="min-h-12 flex-[2] rounded-full bg-[#0B5D66] text-label tabular-nums text-white py-1.5">{t("checkout.test_approve", { amount })}</button>
      </div>
    </Modal>
  );
}

/** Stripe's Payment Element (cards, Apple Pay, Google Pay; 3-D Secure in Stripe's pop-up) in a dialog. */
function StripePay({ checkout, returnUrl, amount, onClose, onPaid }: { checkout: Record<string, unknown>; returnUrl: string; amount: string; onClose: () => void; onPaid: () => void }) {
  const t = useT();
  const { language } = useLanguage();
  const box = useRef<HTMLDivElement>(null);
  const handle = useRef<Awaited<ReturnType<typeof mountStripe>> | null>(null);
  const [ready, setReady] = useState(false);
  const [complete, setComplete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    if (!box.current) return;
    setFailed(false);
    mountStripe(checkout, box.current, language, (c) => live && setComplete(c))
      .then((h) => {
        if (!live) return h.destroy();
        handle.current = h;
        setReady(true);
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
      handle.current?.destroy();
      handle.current = null;
    };
  }, [checkout, language, attempt]);
  async function confirm() {
    if (!handle.current) return;
    setBusy(true);
    setError(null);
    try {
      await handle.current.confirm(returnUrl);
      onPaid();
    } catch (e) {
      // 3-D Secure failed or was abandoned: our words (R12). Anything else: Stripe's own,
      // in the form's language ("Your card was declined.").
      const code = (e as { code?: string }).code;
      setError(code === "payment_intent_authentication_failure" ? t("checkout.bank_not_confirmed") : (e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={t("checkout.stripe_title")} onClose={busy ? () => undefined : onClose} footer={
      <>
        {error && <p role="alert" className="m-0 mb-3 text-label text-[#8C1D18]">{error}</p>}
        <button type="button" disabled={!ready || busy || !complete} onClick={() => void confirm()} className="min-h-14 w-full rounded-full bg-[#0B5D66] text-label tabular-nums text-white disabled:bg-[#8FB3B7] py-1.5">
          {busy ? t("checkout.paying") : t("checkout.pay_amount", { amount })}
        </button>
        <p className="mb-0 mt-2 flex items-start justify-center gap-1.5 text-center text-small text-muted">
          <Lock /> {t("checkout.stripe_note")}
        </p>
      </>
    }>
      {isStripeTestKey(checkout) && (
        <p data-testid="stripe-test-hint" className="mb-4 rounded-xl bg-[#FFF4D6] px-3 py-2 text-small text-[#5C4400]">{t("checkout.stripe_test_hint")}</p>
      )}
      {!ready && !failed && (
        <p role="status" className="m-0 py-8 text-center text-body text-muted">{t("checkout.stripe_loading")}</p>
      )}
      {failed ? (
        <div role="alert" className="py-4 text-center">
          <p className="m-0 text-body">{t("checkout.stripe_unavailable")}</p>
          <button type="button" onClick={() => setAttempt((n) => n + 1)} className="mt-4 min-h-12 rounded-full border-[1.5px] border-[#C9D3D4] px-6 font-bold py-1.5">{t("common.retry")}</button>
        </div>
      ) : (
        <div ref={box} data-testid="stripe-payment-element" className={ready ? "min-h-30" : "h-0 overflow-hidden"} />
      )}
    </Modal>
  );
}

function Lock() {
  return (
    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="4" y="11" width="16" height="10" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}
