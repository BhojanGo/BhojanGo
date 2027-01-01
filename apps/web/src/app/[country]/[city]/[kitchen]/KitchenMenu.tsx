"use client";
// The menu and the bag on the kitchen page (WebKitchen, MWebMenu, WebCustomise):
// category chips with counts and a menu search, dishes with veg marks, Add or a
// stepper, the dish-options dialog, and "Your bag" with the fair bill from a
// live quote when we know who and where. The bag holds one kitchen.
import { dishFacts } from "@bhojango/i18n";
import Link from "next/link";
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";

import { FairBill } from "@/components/FairBill";
import { Check, Close, Minus, Plus, Search } from "@/components/Icons";
import { foodSubtotal, useQuote, type DeliverTo } from "@/components/order/useQuote";
import { useReserveBottom } from "@/lib/bottomSpace";
import { photo } from "@/lib/format";
import { useBag, useHydrated, useSession, type BagLine, type Pick } from "@/lib/client";
import { useFormat, useT } from "@/lib/i18n";

type Option = { id: string; name: string; price: string | number; is_default: boolean; is_available: boolean };
type Group = { id: string; name: string; min_picks: number; max_picks: number; options: Option[] };
export type Item = {
  id: string;
  name: string;
  description?: string | null;
  price: number | string;
  is_veg?: boolean;
  is_available: boolean;
  sold_out_today?: boolean;
  image_url?: string | null;
  option_groups?: Group[];
  tags?: string[];
  /** R43: 0 none .. 3 hot; when it's served ({from, until}, local "HH:MM") and whether that's now */
  spice_level?: number | null;
  /** R86: shown only when the kitchen filled them in */
  is_vegan?: boolean;
  calories?: number | null;
  allergens?: string[];
  schedule?: { from: string; until: string } | null;
  available_now?: boolean;
};
export type Category = { key: string; name: string; description: string | null; items: Item[] };
type Kitchen = { id: string; name: string; slug: string; city: string; currency: string };
type T = ReturnType<typeof useT>;
type NewLine = Omit<BagLine, "key">;

const groupsOf = (i: Item): Group[] => (i.option_groups ?? []).map((g) => ({ ...g, options: (g.options ?? []).filter((o) => o.is_available) })).filter((g) => g.options.length);

// Badges only from the dish's own tags (data); unknown tags are not shown.
const BADGES: Record<string, string> = { bestseller: "kitchen.badge_most_ordered", most_ordered: "kitchen.badge_most_ordered", "most-ordered": "kitchen.badge_most_ordered", popular: "kitchen.badge_most_ordered", spicy: "kitchen.badge_spicy", new: "common.new" };

function VegMark({ veg, t }: { veg?: boolean; t: T }) {
  if (veg === undefined) return null;
  const c = veg ? "#2E7D32" : "#8C1D18";
  return (
    <span role="img" aria-label={veg ? t("common.veg") : t("common.non_veg")} title={veg ? t("common.veg") : t("common.non_veg")} style={{ borderColor: c }} className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-chip border-[1.5px]">
      {veg ? <span className="h-1.5 w-1.5 rounded-full bg-[#2E7D32]" /> : <span className="h-0 w-0 border-x-[4px] border-b-[7px] border-x-transparent border-b-[#8C1D18]" />}
    </span>
  );
}

function Marks({ item, t }: { item: Item; t: T }) {
  const badges = [...new Set((item.tags ?? []).map((x) => BADGES[x.toLowerCase()]).filter(Boolean) as string[])];
  return (
    <span className="flex flex-wrap items-center gap-2">
      <VegMark veg={item.is_veg} t={t} />
      {item.is_vegan ? <span data-testid="dish-vegan" className="rounded-md bg-[#E8F3E9] px-2 py-0.75 text-caption text-[#2E7D32]">{t("kitchen.vegan")}</span> : null}
      {item.spice_level ? (
        <span data-testid="dish-spice" className="rounded-md bg-[#F9E3DC] px-2 py-0.75 text-caption text-[#8C1D18]">
          {"🌶".repeat(item.spice_level)} {t(`kitchen.spice_${item.spice_level}`)}
        </span>
      ) : null}
      {badges.map((b) => (
        <span key={b} className="rounded-md bg-[#F6E7CC] px-2 py-0.75 text-caption text-[#7A4F0E]">{t(b)}</span>
      ))}
    </span>
  );
}

/** R86: calories and allergens, when the kitchen filled them in. */
function Facts({ item, t }: { item: Item; t: T }) {
  const { kcal, contains } = dishFacts(t, item);
  if (!kcal && !contains) return null;
  return (
    <span data-testid="dish-facts" className="mt-2 block text-small text-muted [overflow-wrap:anywhere]">
      {[kcal, contains].filter(Boolean).join(" · ")}
    </span>
  );
}

function Img({ src, className }: { src: string | null; className?: string }) {
  if (!src) return <span aria-hidden="true" className={`block h-full w-full bg-[#EFF6F6] ${className ?? ""}`} />;
  // eslint-disable-next-line @next/next/no-img-element -- local WebP sizes from the photo library, already optimised
  return <img src={src} alt="" loading="lazy" className={`block h-full w-full object-cover ${className ?? ""}`} />;
}

/** R36: Delivery / Pickup under the kitchen's name ("$3.50 delivery" / "Pickup · 5% fee"); locked to Pickup when the
 *  address is too far to deliver. The choice is the cart's (checkout starts with it). */
export function HowSwitch({ restaurantId, deliveryLabel, pickupLabel, lockPickup }: {
  restaurantId: string; deliveryLabel: string; pickupLabel: string; lockPickup: boolean;
}) {
  const t = useT();
  const hydrated = useHydrated();
  const how = useBag((s) => s.fulfillment);
  const setHow = useBag((s) => s.setFulfillment);
  const mine = useBag((s) => !s.restaurant || s.restaurant.id === restaurantId);
  useEffect(() => {
    if (lockPickup && how !== "pickup") setHow("pickup");
  }, [lockPickup, how, setHow]);
  const value = lockPickup ? "pickup" : hydrated && mine ? how : "delivery";
  const opt = (v: "delivery" | "pickup", label: string) => {
    const on = value === v;
    const off = v === "delivery" && lockPickup;
    return (
      <button key={v} type="button" role="radio" aria-checked={on} disabled={off} data-testid={`how-${v}`} onClick={() => setHow(v)}
        className={`flex min-h-10 min-w-0 flex-1 items-center justify-center rounded-full px-2 py-1 text-center [overflow-wrap:anywhere] text-label sm:px-4 ${on ? "bg-white text-[#111418] shadow-[0_2px_8px_rgba(17,20,24,0.12)]" : "text-muted"} disabled:cursor-not-allowed disabled:opacity-45`}>
        {label}
      </button>
    );
  };
  return (
    <div role="radiogroup" aria-label={t("checkout.how")} data-testid="kitchen-how" className="flex w-full max-w-pane gap-1 rounded-full bg-[#F4F6F6] p-1">
      {opt("delivery", deliveryLabel)}
      {opt("pickup", pickupLabel)}
    </div>
  );
}

export function KitchenMenu({ restaurant, categories, deliverTo, closed, closedLabel = null, closedNote = null, forNow = false, notTaking = false, stuck = false, orderingPaused = false, tooFar = false, pickupOnly = false }: {
  restaurant: Kitchen; categories: Category[]; deliverTo: DeliverTo | null; closed: boolean;
  /** R27: "Closed · opens 6:30 am" (the kitchen's hours or the city's delivery hours), worded on the server. */
  closedLabel?: string | null;
  /** The kitchen's note on a day it's closed ("Staff holiday"). */
  closedNote?: string | null;
  forNow?: boolean;
  /** R27: open by its hours, but the kitchen's tablet isn't connected: "Not taking orders right now". */
  notTaking?: boolean;
  /** R49: not taking orders because its tablet can't fetch them: "Restaurant temporarily unavailable". */
  stuck?: boolean;
  tooFar?: boolean; // R31: past the max delivery distance from this address
  orderingPaused?: boolean;
  /** R36: too far to deliver, but the kitchen takes pickup: "Too far to deliver · Pickup available", adds stay on. */
  pickupOnly?: boolean;
}) {
  const t = useT();
  // R18: why this bag can't be ordered from now (an incident pause), shown in the bag and on its button;
  // R27: and a kitchen closed by its hours, with when it opens; then one whose tablet isn't connected.
  const blocked = orderingPaused ? t("kitchen.bag_paused") : forNow ? t("kitchen.bag_closed_for_now")
    : notTaking ? t(stuck ? "kitchen.temporarily_unavailable" : "kitchen.not_taking_orders") : closed ? (closedLabel ?? t("kitchen.bag_closed")) : null;
  const f = useFormat();
  const hydrated = useHydrated();
  const bag = useBag();
  const user = useSession((s) => s.user);
  const [q, setQ] = useState("");
  const [active, setActive] = useState(categories[0]?.key ?? "");
  const [open, setOpen] = useState<Item | null>(null);
  const [pending, setPending] = useState<{ line: NewLine } | null>(null);
  const fmt = (n: number | string) => f.money(n, restaurant.currency);
  // R43: a schedule's local "07:00" in the country's clock ("7:00 am"), whatever the visitor's own time zone
  const wall = (hm: string) => f.zone("UTC").time(`2000-01-01T${hm}:00Z`);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return categories;
    return categories
      .map((c) => ({ ...c, items: c.items.filter((i) => `${i.name} ${i.description ?? ""}`.toLowerCase().includes(needle)) }))
      .filter((c) => c.items.length);
  }, [categories, q]);

  // Which section is on screen: the chip follows it.
  useEffect(() => {
    const els = categories.map((c) => document.getElementById(`cat-${c.key}`)).filter(Boolean) as HTMLElement[];
    if (!els.length || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        const top = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top) setActive(top.target.id.slice(4));
      },
      { rootMargin: "-200px 0px -60% 0px" },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [categories, shown]);

  const mine = hydrated && bag.restaurant?.id === restaurant.id ? bag.lines : [];
  const qtyOf = (id: string) => mine.filter((l) => l.menuItemId === id).reduce((n, l) => n + l.quantity, 0);

  function put(line: NewLine) {
    if (bag.restaurant && bag.restaurant.id !== restaurant.id && bag.lines.length) setPending({ line });
    else bag.add(restaurant, line);
  }
  function plus(item: Item) {
    if (groupsOf(item).length) return setOpen(item);
    put({ menuItemId: item.id, name: item.name, unitPrice: Number(item.price), quantity: 1, picks: [], summary: "" });
  }
  function minus(item: Item) {
    const last = [...mine].reverse().find((l) => l.menuItemId === item.id);
    if (last) bag.setQuantity(last.key, last.quantity - 1);
  }

  const quote = useQuote({
    enabled: hydrated && !!user && bag.restaurant?.id === restaurant.id,
    restaurantId: restaurant.id,
    lines: mine,
    deliverTo,
    fallbackError: t("common.error"),
  });

  return (
    <section className="container-page grid grid-cols-1 gap-12 pb-28 pt-2 lg:grid-cols-[minmax(0,1fr)_380px] lg:pb-18">
      <div className="min-w-0">
        {/* chips + search */}
        <div className={`sticky ${deliverTo ? "top-31 md:top-19" : "top-0"} z-20 bleed-page flex items-center gap-2 border-b border-[#E2E7E8] bg-white py-3 md:mx-0 md:px-0 md:py-4`}>
          <nav aria-label={t("kitchen.categories")} className="flex min-w-0 flex-grow gap-2 overflow-x-auto [scrollbar-width:none]">
            {categories.map((c) => {
              const on = c.key === active;
              return (
                <a
                  key={c.key}
                  href={`#cat-${c.key}`}
                  aria-current={on ? "true" : undefined}
                  onClick={() => setActive(c.key)}
                  className={`flex py-1 min-h-10 shrink-0 items-center rounded-full px-4 text-label ${on ? "bg-[#111418] text-white hover:text-white" : "border border-[#C9D3D4] text-[#111418] hover:text-[#111418]"}`}
                >
                  <span className="md:hidden">{c.name}</span>
                  <span className="hidden md:inline">{t("kitchen.category_count", { name: c.name, count: c.items.length })}</span>
                </a>
              );
            })}
          </nav>
          <label className="hidden min-h-10 w-45 shrink-0 items-center gap-2 rounded-full bg-[#F4F6F6] px-4 text-small text-muted focus-within:ring-2 focus-within:ring-[#0B5D66] md:flex lg:w-50">
            <Search size={16} color="#3D4A4E" />
            <span className="sr-only">{t("kitchen.search_menu")}</span>
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("kitchen.search_menu")} className="min-w-0 flex-grow self-stretch bg-transparent text-[#111418] outline-none placeholder:text-muted" />
          </label>
        </div>

        {pickupOnly && !closed && (
          <p role="status" className="mt-5 rounded-2xl bg-[#F1E3E1] px-4 py-3 text-label text-[#8C1D18]" data-testid="kitchen-banner-pickup">
            {t("kitchen.too_far_pickup")}
          </p>
        )}
        {closed && (
          <p className="mt-5 rounded-2xl bg-[#F1E3E1] px-4 py-3 text-label text-[#8C1D18]" data-testid={tooFar && !pickupOnly ? "kitchen-banner-too-far" : "kitchen-closed"}>
            {!forNow && closedLabel ? <b className="block" data-testid="kitchen-status">{closedLabel}</b> : null}
            {closedNote ? <span className="block">{closedNote}</span> : null}
            {t(tooFar ? "kitchen.too_far_note" : forNow ? "kitchen.closed_for_now_note" : notTaking ? (stuck ? "kitchen.temporarily_unavailable_note" : "kitchen.not_taking_orders_note") : "kitchen.closed_note")}
          </p>
        )}
        {categories.length === 0 && <p className="mt-8 text-muted">{t("kitchen.menu_unavailable")}</p>}
        {q.trim() && shown.length === 0 && <p className="mt-8 text-muted">{t("kitchen.no_match", { q: q.trim() })}</p>}

        {shown.map((c, ci) => (
          <section key={c.key} id={`cat-${c.key}`} aria-labelledby={`h-${c.key}`} className="scroll-mt-36 md:scroll-mt-40">
            <div className={ci ? "mt-8" : "mt-6"}>
              <h2 id={`h-${c.key}`} className="m-0 text-h2">{c.name}</h2>
              {c.description && <div className="text-small text-muted">{c.description}</div>}
            </div>
            {c.items.map((i) => {
              // R43: outside its schedule (breakfast 7-11): listed with its hours, not orderable
              const later = i.available_now === false && !!i.schedule;
              const off = !i.is_available || !!i.sold_out_today || later;
              const n = qtyOf(i.id);
              // A dish photo only when the kitchen has one; otherwise a clean text row.
              const pic = photo(i.image_url, 400);
              const control = off ? (
                  <span className="flex min-h-10 items-center rounded-full border-[1.5px] border-[#C9D3D4] bg-white px-4 text-label text-muted py-1.5">{later ? t("kitchen.later") : t("kitchen.sold_out")}</span>
                ) : n > 0 ? (
                  <span data-testid="dish-stepper" className="flex min-h-10 items-center gap-1 rounded-full bg-[#0B5D66] px-1 font-bold text-white shadow-[0_6px_16px_rgba(11,93,102,0.3)] py-1.5">
                    <button type="button" aria-label={t("kitchen.one_less", { name: i.name })} onClick={() => minus(i)} className="flex h-11 w-11 items-center justify-center rounded-full hover:bg-[#083F46] md:h-9 md:w-9"><Minus color="#FFFFFF" /></button>
                    <span aria-live="polite" className="min-w-3.5 text-center tabular-nums">{n}</span>
                    <button type="button" aria-label={t("kitchen.one_more", { name: i.name })} disabled={closed} title={closed ? blocked ?? undefined : undefined} onClick={() => plus(i)} className="flex h-11 w-11 items-center justify-center rounded-full hover:bg-[#083F46] md:h-9 md:w-9 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent"><Plus color="#FFFFFF" /></button>
                  </span>
                ) : (
                  <button
                    type="button"
                    disabled={closed}
                    aria-label={t("kitchen.add_dish", { name: i.name })}
                    title={closed ? blocked ?? undefined : undefined}
                    data-testid="dish-add"
                    data-choices={groupsOf(i).length ? "" : undefined}
                    onClick={() => plus(i)}
                    // R36: a round "+" (on the photo's corner when there is one); R27: plainly off while closed
                    className="flex h-11 w-11 items-center justify-center rounded-full border-[1.5px] border-[#0B5D66] bg-white md:h-10 md:w-10 text-[#0B5D66] shadow-[0_6px_16px_rgba(17,20,24,0.12)] hover:bg-[#EFF6F6] disabled:cursor-not-allowed disabled:border-dashed disabled:border-[#C9D3D4] disabled:bg-[#F4F6F6] disabled:text-[#8A9599] disabled:shadow-none disabled:hover:bg-[#F4F6F6]"
                  >
                    <Plus color={closed ? "#8A9599" : "#0B5D66"} />
                  </button>
                );
              return (
                <div key={i.id} className={`flex gap-4 border-b border-[#E2E7E8] md:gap-5 ${pic ? "pb-7.5 pt-5.5" : "items-center py-5.5"} ${off ? "opacity-60" : ""}`}>
                  <span className="min-w-0 flex-grow">
                    <Marks item={i} t={t} />
                    <b className="mt-2 block text-h3">{i.name}</b>
                    <b className="mt-1 block text-label tabular-nums">{fmt(i.price)}</b>
                    {i.description && <span className="mt-2 block text-small leading-[1.5] text-muted">{i.description}</span>}
                    <Facts item={i} t={t} />
                    {i.schedule && <span data-testid="dish-hours" className={`mt-2 block text-label ${later ? "text-[#8C1D18]" : "text-muted"}`}>{t("kitchen.served_between", { from: wall(i.schedule.from), until: wall(i.schedule.until) })}</span>}
                    {off && !later && <span className="mt-2 block text-label text-[#8C1D18]">{t("kitchen.sold_out_today")}</span>}
                  </span>
                  {pic ? (
                    <span className="relative h-26 w-28 shrink-0 rounded-2xl md:h-35 md:w-39 md:rounded-panel">
                      <span className="block h-full w-full overflow-hidden rounded-2xl md:rounded-panel">
                        <Img src={pic} />
                      </span>
                      <span className="absolute bottom-0.5 right-0.5">{control}</span>
                    </span>
                  ) : (
                    <span className="shrink-0">{control}</span>
                  )}
                </div>
              );
            })}
          </section>
        ))}
      </div>

      {/* from 1024 px the bag sits beside the menu; under it, a bottom bar that opens the bag */}
      <aside className="hidden lg:block" aria-label={t("kitchen.your_bag")}>
        <div className="sticky top-25">
          <BagPanel quote={quote} signedIn={!!user} hasAddress={!!deliverTo} kitchenId={restaurant.id} blocked={blocked} />
        </div>
      </aside>

      <BagBar quote={quote.quote?.total ?? null}>
        <BagPanel quote={quote} signedIn={!!user} hasAddress={!!deliverTo} kitchenId={restaurant.id} blocked={blocked} />
      </BagBar>

      {open && <Customise key={open.id} item={open} currency={restaurant.currency} onClose={() => setOpen(null)} onAdd={(line) => { setOpen(null); put(line); }} />}
      {pending && (
        <NewBag
          from={bag.restaurant?.name ?? ""}
          dish={pending.line.name}
          onKeep={() => setPending(null)}
          onStart={() => {
            bag.clear();
            bag.add(restaurant, pending.line);
            setPending(null);
          }}
        />
      )}
    </section>
  );
}

// ── the dish-options dialog (WebCustomise) ───────────────────────────────────

function defaults(groups: Group[]): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const g of groups) {
    const d = g.options.filter((o) => o.is_default).map((o) => o.name);
    const first = g.options[0];
    out[g.name] = d.length ? d.slice(0, Math.max(1, g.max_picks)) : g.min_picks > 0 && first ? [first.name] : [];
  }
  return out;
}

function useEscape(onClose: () => void) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", k);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", k);
      document.body.style.overflow = overflow;
    };
  }, [onClose]);
}

function Customise({ item, currency, onClose, onAdd }: { item: Item; currency: string; onClose: () => void; onAdd: (line: NewLine) => void }) {
  const t = useT();
  const f = useFormat();
  const titleId = useId();
  const groups = useMemo(() => groupsOf(item), [item]);
  const [picks, setPicks] = useState<Record<string, string[]>>(() => defaults(groups));
  const [qty, setQty] = useState(1);
  useEscape(onClose);
  const fmt = (n: number) => f.money(n, currency);
  const base = Number(item.price);
  const extra = groups.reduce((sum, g) => sum + g.options.filter((o) => picks[g.name]?.includes(o.name)).reduce((a, o) => a + Number(o.price), 0), 0);
  const unit = base + extra;
  const valid = groups.every((g) => (picks[g.name]?.length ?? 0) >= g.min_picks);

  function toggle(g: Group, name: string) {
    setPicks((p) => {
      const cur = p[g.name] ?? [];
      if (g.max_picks === 1) return { ...p, [g.name]: g.min_picks === 0 && cur.includes(name) ? [] : [name] };
      return { ...p, [g.name]: cur.includes(name) ? cur.filter((x) => x !== name) : cur.length < g.max_picks ? [...cur, name] : cur };
    });
  }
  function add() {
    const list: Pick[] = groups.flatMap((g) => (picks[g.name] ?? []).map((o) => ({ group: g.name, option: o })));
    onAdd({ menuItemId: item.id, name: item.name, unitPrice: unit, quantity: qty, picks: list, summary: list.map((p) => p.option).join(", ") });
  }

  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-[rgba(17,20,24,0.5)] md:items-center md:p-6" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby={titleId} onClick={(e) => e.stopPropagation()} className="flex max-h-[92vh] w-full flex-col overflow-hidden rounded-t-hero bg-white md:max-h-[90vh] md:w-160 md:rounded-hero">
        <div className="min-h-0 flex-grow overflow-y-auto">
          {/* the dish photo only when there is one (no stand-in picture) */}
          <div className={item.image_url ? "relative h-50 md:h-65" : "flex justify-end px-4 pt-4"}>
            {item.image_url && <Img src={photo(item.image_url, 800)} />}
            <button type="button" autoFocus aria-label={t("common.close")} onClick={onClose} className={`flex h-11 w-11 items-center justify-center rounded-full bg-white shadow-[0_2px_8px_rgba(17,20,24,0.18)] ${item.image_url ? "absolute right-4 top-4" : "border border-[#E2E7E8]"}`}>
              <Close color="#111418" />
            </button>
          </div>
          <div className={`px-5 pb-5 md:px-7 ${item.image_url ? "pt-6" : "pt-0"}`}>
            <Marks item={item} t={t} />
            <h2 id={titleId} className="m-0 mt-2 text-h1">{item.name}</h2>
            {item.description && <p className="m-0 mt-2 text-body text-muted">{item.description}</p>}
            <Facts item={item} t={t} />
            {groups.map((g) => {
              const radio = g.max_picks === 1;
              const absolute = g.min_picks >= 1 && radio && g.options.some((o) => Number(o.price) > 0); // a portion: show the dish's price with it
              return (
                <fieldset key={g.id} className="mt-6 border-0 p-0">
                  <legend className="flex w-full items-center justify-between">
                    <b className="text-h3">{g.name}</b>
                    {g.min_picks > 0 ? (
                      <span className="rounded-md bg-[#DDEBEC] px-2 py-0.75 text-caption text-[#083F46]">
                        {g.min_picks === g.max_picks ? t("kitchen.required_pick", { count: g.min_picks }) : t("kitchen.required_range", { min: g.min_picks, max: g.max_picks })}
                      </span>
                    ) : (
                      <span className="text-caption text-muted">{t("kitchen.optional_upto", { count: g.max_picks })}</span>
                    )}
                  </legend>
                  <div className="mt-2">
                    {g.options.map((o) => {
                      const on = picks[g.name]?.includes(o.name) ?? false;
                      const price = Number(o.price);
                      const full = !on && !radio && (picks[g.name]?.length ?? 0) >= g.max_picks;
                      return (
                        <label key={o.id} className={`relative flex min-h-tap-lg cursor-pointer items-center gap-3.5 border-b py-1 border-[#EEF1F1] ${full ? "cursor-not-allowed opacity-50" : ""}`}>
                          <input type={radio ? "radio" : "checkbox"} name={g.id} checked={on} disabled={full} onChange={() => toggle(g, o.name)} className="peer sr-only" />
                          {radio ? (
                            <span aria-hidden="true" className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 peer-focus-visible:ring-2 peer-focus-visible:ring-[#0B5D66] peer-focus-visible:ring-offset-2 ${on ? "border-[#0B5D66]" : "border-[#C9D3D4]"}`}>
                              {on && <span className="h-3 w-3 rounded-full bg-[#0B5D66]" />}
                            </span>
                          ) : (
                            <span aria-hidden="true" className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-chip border-2 peer-focus-visible:ring-2 peer-focus-visible:ring-[#0B5D66] peer-focus-visible:ring-offset-2 ${on ? "border-[#0B5D66] bg-[#0B5D66]" : "border-[#C9D3D4]"}`}>
                              {on && <Check color="#FFFFFF" />}
                            </span>
                          )}
                          <span className={`flex-grow text-body ${on ? "font-bold" : ""}`}>{o.name}</span>
                          <span className="text-body tabular-nums text-muted">{absolute ? fmt(base + price) : price > 0 ? `+${fmt(price)}` : ""}</span>
                        </label>
                      );
                    })}
                  </div>
                </fieldset>
              );
            })}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-4 border-t border-[#E2E7E8] px-5 py-4.5 md:px-7">
          <span className="flex min-h-14 items-center gap-1 rounded-full border-[1.5px] border-[#C9D3D4] px-2 py-1.5">
            <button type="button" aria-label={t("kitchen.less")} onClick={() => setQty((n) => Math.max(1, n - 1))} className="flex h-11 w-11 items-center justify-center rounded-full hover:bg-[#F4F6F6] md:h-10 md:w-10"><Minus /></button>
            <b aria-live="polite" className="w-5 text-center text-h3 tabular-nums">{qty}</b>
            <button type="button" aria-label={t("kitchen.more_qty")} onClick={() => setQty((n) => Math.min(20, n + 1))} className="flex h-11 w-11 items-center justify-center rounded-full hover:bg-[#F4F6F6] md:h-10 md:w-10"><Plus /></button>
          </span>
          <button type="button" data-testid="dialog-add" disabled={!valid} onClick={add} className="min-h-14 min-w-0 flex-grow sm:min-w-40 rounded-full bg-[#0B5D66] px-5 text-label tabular-nums text-white hover:bg-[#083F46] disabled:bg-[#8FB3B7] py-1.5">
            {t("kitchen.add_to_bag", { price: fmt(unit * qty) })}
          </button>
        </div>
      </div>
    </div>
  );
}

function NewBag({ from, dish, onKeep, onStart }: { from: string; dish: string; onKeep: () => void; onStart: () => void }) {
  const t = useT();
  const titleId = useId();
  useEscape(onKeep);
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-[rgba(17,20,24,0.5)] md:items-center" onClick={onKeep}>
      <div role="alertdialog" aria-modal="true" aria-labelledby={titleId} onClick={(e) => e.stopPropagation()} className="w-full rounded-t-hero bg-white p-6 md:w-116 md:rounded-hero">
        <h2 id={titleId} className="m-0 text-h2">{t("kitchen.new_bag_title")}</h2>
        <p className="mt-2 text-body text-muted">{t("kitchen.new_bag_body", { kitchen: from, dish })}</p>
        <div className="mt-6 flex gap-3">
          <button type="button" autoFocus onClick={onKeep} className="min-h-12 flex-1 rounded-full border-[1.5px] border-[#C9D3D4] font-bold py-1.5">{t("kitchen.keep_bag")}</button>
          <button type="button" onClick={onStart} className="min-h-12 flex-1 rounded-full bg-[#0B5D66] font-bold text-white hover:bg-[#083F46] py-1.5">{t("kitchen.start_new_bag")}</button>
        </div>
      </div>
    </div>
  );
}

// ── your bag ─────────────────────────────────────────────────────────────────

function BagPanel({ quote, signedIn, hasAddress, kitchenId, blocked = null }: { quote: ReturnType<typeof useQuote>; signedIn: boolean; hasAddress: boolean; kitchenId: string; blocked?: string | null }) {
  const t = useT();
  const f = useFormat();
  const hydrated = useHydrated();
  const { restaurant, lines, setQuantity } = useBag();
  const count = lines.reduce((n, l) => n + l.quantity, 0);
  const box = "rounded-sheet border border-[#E2E7E8] p-5.5";
  const head = (
    <div className="flex items-baseline justify-between">
      <h2 className="m-0 text-h2">{t("kitchen.your_bag")}</h2>
      {count > 0 && <span className="text-small text-muted">{t("kitchen.items", { count })}</span>}
    </div>
  );
  if (!hydrated || !restaurant || !lines.length) {
    return (
      <div className={box}>
        {head}
        <p className="mt-2 text-body text-muted" data-testid={blocked ? "bag-blocked" : undefined}>{blocked ?? t("kitchen.bag_empty")}</p>
      </div>
    );
  }
  const currency = restaurant.currency;
  const q = quote.quote;
  return (
    <div className={box}>
      {head}
      {restaurant.id !== kitchenId && <p className="mt-1 text-small text-muted">{t("kitchen.from_kitchen", { kitchen: restaurant.name })}</p>}
      <ul className="mt-3.5 flex list-none flex-col gap-3 p-0 text-body">
        {lines.map((l) => (
          <li key={l.key} className="flex items-start gap-2.5">
            <span className="min-w-0 flex-grow">
              {t("kitchen.line", { count: l.quantity, name: l.name })}
              {l.summary && <span className="block text-small text-muted [overflow-wrap:anywhere]">{l.summary}</span>}
            </span>
            <span className="flex shrink-0 items-center gap-1">
              <button type="button" aria-label={t("kitchen.one_less", { name: l.name })} onClick={() => setQuantity(l.key, l.quantity - 1)} className="flex h-11 w-11 items-center justify-center rounded-full border border-[#E2E7E8] hover:bg-[#F4F6F6] md:h-8 md:w-8"><Minus size={12} /></button>
              <button type="button" aria-label={t("kitchen.one_more", { name: l.name })} onClick={() => setQuantity(l.key, l.quantity + 1)} className="flex h-11 w-11 items-center justify-center rounded-full border border-[#E2E7E8] hover:bg-[#F4F6F6] md:h-8 md:w-8"><Plus size={12} /></button>
            </span>
            <b className="min-w-16 shrink-0 text-right tabular-nums">{f.money(l.unitPrice * l.quantity, currency)}</b>
          </li>
        ))}
      </ul>
      <div className="mt-4 border-t border-[#E2E7E8] pt-3.5 text-small">
        {q ? (
          <FairBill
            lines={q.lines}
            total={q.total}
            currency={q.currency}
            formatLocale={f.formatLocale}
            t={t}
            distance={t(q.distance_unit === "mi" ? "common.mi" : "common.km", { n: q.distance })}
            note={t("kitchen.before_tip")}
            compact
          />
        ) : (
          <>
            <div className="flex items-baseline justify-between text-body">
              <span>{t("bill.line_food")}</span>
              <b className="tabular-nums">{f.money(foodSubtotal(lines), currency)}</b>
            </div>
            <p className="mt-1 text-small text-muted" aria-live="polite">
              {blocked ? t("kitchen.bill_when_open") : quote.loading ? t("kitchen.working_out") : quote.error ? quote.error : !signedIn ? t("kitchen.bill_after_sign_in") : !hasAddress ? t("kitchen.bill_after_address") : t("kitchen.bill_at_checkout")}
            </p>
          </>
        )}
      </div>
      {blocked ? (
        <button type="button" disabled data-testid="checkout-blocked" className="mt-4 flex min-h-14 w-full cursor-not-allowed items-center justify-center rounded-full bg-[#E2E7E8] px-5.5 text-label text-[#4A5459] py-1.5">
          {blocked}
        </button>
      ) : (
        <Link href="/checkout" className="mt-4 flex min-h-14 w-full items-center justify-center rounded-full bg-[#0B5D66] px-5.5 text-label text-white hover:bg-[#083F46] hover:text-white py-1.5">
          {t("kitchen.go_to_checkout")}
        </Link>
      )}
    </div>
  );
}

/** Under 1024 px: "View bag · N items · total" pinned to the bottom; it opens the bag (the same panel as the side bag) in a sheet. */
function BagBar({ quote, children }: { quote: string | null; children: ReactNode }) {
  const t = useT();
  const f = useFormat();
  const hydrated = useHydrated();
  const { restaurant, lines } = useBag();
  const [open, setOpen] = useState(false);
  const count = lines.reduce((n, l) => n + l.quantity, 0);
  const bar = useRef<HTMLButtonElement>(null);
  useReserveBottom(bar, hydrated && !!restaurant && count > 0);  // R39: the page ends above the bar, never under it
  if (!hydrated || !restaurant || !count) return null;
  return (
    <>
      <button
        ref={bar}
        data-testid="cart-bar"
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
        className="fixed inset-x-4 bottom-4 z-40 flex min-h-14 items-center justify-between gap-3 rounded-full py-2 bg-[#0B5D66] px-5.5 text-label text-white shadow-[0_10px_30px_rgba(11,93,102,0.35)] hover:bg-[#083F46] md:inset-x-auto md:left-1/2 md:w-140 md:-translate-x-1/2 lg:hidden"
      >
        <span>{t("kitchen.view_bag")}</span>
        <span className="min-w-0 tabular-nums [overflow-wrap:anywhere]">{t("kitchen.bar_summary", { count, total: f.money(quote ?? foodSubtotal(lines), restaurant.currency) })}</span>
      </button>
      {open && <BagSheet onClose={() => setOpen(false)}>{children}</BagSheet>}
    </>
  );
}

function BagSheet({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const t = useT();
  useEscape(onClose);
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-[rgba(17,20,24,0.5)] lg:hidden" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("kitchen.your_bag")}
        onClick={(e) => e.stopPropagation()}
        className="relative max-h-[88svh] w-full overflow-y-auto rounded-t-hero bg-white p-4 pt-16 md:mb-6 md:max-w-form md:rounded-hero"
      >
        <button type="button" autoFocus aria-label={t("common.close")} onClick={onClose} className="absolute right-3 top-3 flex h-11 w-11 items-center justify-center rounded-full bg-[#F4F6F6]">
          <Close />
        </button>
        {children}
      </div>
    </div>
  );
}
