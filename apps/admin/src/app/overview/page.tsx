"use client";
// AdminHome.html (All countries) and AdminCountry.html (a country, state or
// city): live orders, today's orders and money, delivery times, the states and
// cities, and what needs someone's attention. Each country in its own money.
import Link from "next/link";
import { Suspense } from "react";

import { ConsoleShell, parseScope } from "@/components/console/ConsoleShell";
import { StatusPill } from "@/components/console/StatusPill";
import type { MarketStatus } from "@/lib/markets";
import { money, useOverview, useRouting, useScope, type Action, type OCountry, type Totals } from "@/lib/ops";
import { count } from "@/lib/count";

function pct(v: number | null) {
  return v == null ? "—" : `${v}%`;
}

function Stat({ label, value, note, testId }: { label: string; value: string | number; note?: string; testId?: string }) {
  return (
    <div className="min-w-0 rounded-2xl bg-white p-4 [overflow-wrap:anywhere]" data-testid={testId}>
      <div className="text-label text-muted">{label}</div>
      <div className="mt-1 text-h2 tabular-nums">{value}</div>
      {note ? <div className="mt-1 text-small text-muted tabular-nums">{note}</div> : null}
    </div>
  );
}

/** R87: what "orders today" is made of, in words an operator reads at a glance. */
function todaySplit(t: Totals): string {
  if (!t.today) return "none yet";
  return [`${t.completed_today} completed`, t.refunded_today ? `${t.refunded_today} refunded` : null, `${t.cancelled_today} cancelled`,
    t.in_progress_today ? `${t.in_progress_today} in progress` : null].filter(Boolean).join(" · ");
}

/** R87: on time is worked out on delivered orders only, and says how many. */
function onTimeBasis(t: Totals): string {
  return t.on_time_of ? `of ${count(t.on_time_of, "delivered order")}` : "no delivered orders yet";
}

const ACTION_LINK: Record<string, (scope: string) => string> = {
  rule_approval: (s) => `/pricing?scope=${s}&tab=approvals`,
  kitchen_application: (s) => `/partners?scope=${s}&tab=applications`,
  rider_documents: (s) => `/partners?scope=${s}&tab=riders`,
  waiting_for_rider: (s) => `/operations?scope=${s}&tab=dispatch`,
  late_orders: (s) => `/operations?scope=${s}&tab=attention`,
};

function Actions({ actions, showCountry }: { actions: (Action & { country?: string })[]; showCountry?: boolean }) {
  if (!actions.length) return <p className="text-small text-muted">Nothing needs action right now.</p>;
  return (
    <ul className="divide-y divide-line">
      {actions.map((a, i) => (
        <li key={i} className="flex flex-wrap items-center gap-3 py-3">
          {showCountry ? <span className="rounded-md bg-line-soft px-1.5 py-0.5 text-caption">{a.country}</span> : null}
          <span className={`h-2 w-2 shrink-0 rounded-full ${a.urgent ? "bg-chili" : "bg-kesar"}`} aria-hidden />
          <span className="min-w-0 flex-1 basis-48 [overflow-wrap:anywhere]"><b>{a.label}</b> <span className="text-small text-muted">· {a.detail}</span></span>
          <Link href={ACTION_LINK[a.kind]?.(a.scope) ?? "#"} className="inline-flex min-h-11 shrink-0 items-center rounded-full border border-line-strong px-4 py-1 text-label hover:border-peacock md:min-h-9">
            {a.kind === "rule_approval" ? "Review" : a.kind.includes("rider") || a.kind === "late_orders" ? "Dispatch" : "Open"}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function AllCountries({ countries }: { countries: OCountry[] }) {
  const cities = countries.reduce((n, c) => n + c.states.reduce((m, s) => m + s.cities.length, 0), 0);
  const live = countries.reduce((n, c) => n + c.states.reduce((m, s) => m + s.cities.filter((x) => x.status === "live" || x.status === "beta").length, 0), 0);
  const states = countries.reduce((n, c) => n + c.states.length, 0);
  return (
    <>
      <div>
        <h1 className="m-0 text-h1">All countries</h1>
        <p className="mt-1 text-small text-muted">
          {new Date().toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })} · {count(countries.length, "country", "countries")} · {count(states, "state")} · {count(cities, "city", "cities")} ({live} live or in beta) · money stays in each country&apos;s currency
        </p>
      </div>
      <div className="grid grid-cols-1 gap-4 2xl:grid-cols-2">
        {countries.map((c) => (
          <section key={c.code} className="flex flex-col gap-4 rounded-2xl bg-white p-6" aria-label={c.name}>
            <div className="flex flex-wrap items-center gap-3">
              <span className="rounded-md bg-peacock-tint px-2 py-1 text-caption text-peacock-dark">{c.code}</span>
              <div className="min-w-0 flex-1 basis-48 [overflow-wrap:anywhere]"><div className="text-h3">{c.name}</div><div className="text-small text-muted">{c.currency} · {c.tax} · {c.payments} · main zone {c.timezone}</div></div>
              <Link href={`/overview?scope=${c.code}`} className="inline-flex min-h-10 items-center rounded-full bg-peacock px-4 py-1.5 text-label text-white">Open {c.code === "US" ? "US" : c.name}</Link>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <MiniStat label="Live orders" value={c.totals.live} />
              <MiniStat label="Orders today" value={c.totals.today.toLocaleString()} note={todaySplit(c.totals)} />
              <MiniStat label="Median delivery" value={c.totals.median_delivery_min != null ? `${Math.round(c.totals.median_delivery_min)} min` : "—"} />
              <MiniStat label="GMV today" value={money(c.totals.gmv_today, c.currency)} note="completed orders" />
            </div>
            <ul className="divide-y divide-line text-small">
              {c.states.map((s) => (
                <li key={s.code} className="flex flex-wrap items-center gap-x-2 gap-y-1 py-2.5 [overflow-wrap:anywhere]">
                  <b>{s.name}</b>
                  <span className="min-w-0 text-muted">· {s.cities.map((x) => `${x.name} ${x.status}`).join(", ")}</span>
                  <span className="ml-auto font-semibold tabular-nums">{s.totals.today ? count(s.totals.today, "order") : "not live"}</span>
                </li>
              ))}
            </ul>
            {c.needs_action.length ? (
              <Link href={`/overview?scope=${c.code}`} className={`rounded-xl px-4 py-3 text-small ${c.needs_action.some((a) => a.urgent) ? "bg-danger-tint text-danger-ink" : "bg-kesar-tint text-kesar-ink"}`}>
                <b>{c.needs_action.reduce((n, a) => n + a.count, 0)} need action</b> · {c.needs_action.map((a) => a.label).join(" · ")}
              </Link>
            ) : null}
          </section>
        ))}
      </div>
      <section className="rounded-2xl bg-white p-4 md:p-6" aria-label="Side by side">
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-3"><h2 className="m-0 text-h3">Side by side</h2><span className="text-small text-muted">Today · local time in each city</span></div>
        <ul data-testid="countries-cards" className="m-0 flex list-none flex-col gap-3 p-0 md:hidden">
          {countries.map((c) => (
            <li key={c.code} className="rounded-xl bg-porcelain p-3">
              <div className="font-bold">{c.name}</div>
              <Nums items={[["Completed", pct(c.totals.completed_pct)], ["On time", pct(c.totals.on_time_pct)],
                ["Median delivery", c.totals.median_delivery_min != null ? `${Math.round(c.totals.median_delivery_min)} min` : "—"], ["Live", c.totals.live],
                ["Restaurants", c.states.reduce((n, s) => n + s.cities.reduce((m, x) => m + x.totals.kitchens, 0), 0)], ["Refunds", pct(c.totals.refund_pct)]]} />
            </li>
          ))}
        </ul>
        <div tabIndex={0} role="region" aria-label="Table" className="table-scroll hidden md:block">
          <table className="w-full text-left text-small tabular-nums">
            <thead className="text-caption text-muted">
              <tr><th className="py-2">Country</th><th>Completed</th><th>On time</th><th>Median delivery</th><th>Live</th><th>Restaurants</th><th>Refunds</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {countries.map((c) => (
                <tr key={c.code}>
                  <td className="py-3 font-bold">{c.name}</td><td>{pct(c.totals.completed_pct)}</td><td>{pct(c.totals.on_time_pct)}</td>
                  <td>{c.totals.median_delivery_min != null ? `${Math.round(c.totals.median_delivery_min)} min` : "—"}</td><td>{c.totals.live}</td>
                  <td>{c.states.reduce((n, s) => n + s.cities.reduce((m, x) => m + x.totals.kitchens, 0), 0)}</td><td>{pct(c.totals.refund_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="rounded-2xl bg-white p-6" aria-label="Needs action">
        <h2 className="m-0 mb-2 text-h3">Needs action · all countries</h2>
        <Actions showCountry actions={countries.flatMap((c) => c.needs_action.map((a) => ({ ...a, country: c.code })))} />
      </section>
    </>
  );
}

function MiniStat({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div className="min-w-0 rounded-xl bg-porcelain px-3 py-2.5 [overflow-wrap:anywhere]">
      <div className="text-small text-muted">{label}</div>
      <div className="text-h3 tabular-nums">{value}</div>
      {note ? <div className="text-caption text-muted tabular-nums">{note}</div> : null}
    </div>
  );
}

function Market({ country, scope }: { country: OCountry; scope: string }) {
  const { region, city } = parseScope(scope);
  const states = country.states.filter((s) => !region || s.code === region);
  const one = city ? states.flatMap((s) => s.cities).find((x) => x.code === city) : null;
  const t: Totals = one?.totals ?? (region ? states[0]?.totals : null) ?? country.totals;
  const title = one?.name ?? (region ? states[0]?.name : null) ?? country.name;
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="m-0 text-h1">{title}</h1>
        {one ? <StatusPill status={one.status as MarketStatus} /> : null}
        <p className="w-full text-small text-muted">
          {new Date().toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })} · {one ? `times in ${one.timezone}` : "times in each city's own zone"} · amounts in {country.currency}
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Live orders" value={t.live} />
        <Stat label="Orders today" value={t.today.toLocaleString()} note={todaySplit(t)} testId="stat-orders-today" />
        <Stat label="GMV today" value={money(t.gmv_today, country.currency)} note="completed orders, before refunds" testId="stat-gmv" />
        <Stat label="On time" value={pct(t.on_time_pct)} note={onTimeBasis(t)} testId="stat-on-time" />
      </div>
      <section className="rounded-2xl bg-white p-4 md:p-6" aria-label="States and cities">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="m-0 text-h3">States and cities</h2>
          <Link href={`/markets/${country.code}`} className="text-label text-peacock">Markets →</Link>
        </div>
        {/* R76: on a phone the table's right columns were cut off: one card per state, its cities inside */}
        <ul data-testid="states-cards" className="m-0 flex list-none flex-col gap-3 p-0 md:hidden">
          {states.map((s) => (
            <li key={s.code} className="rounded-xl bg-porcelain p-3">
              <div className="[overflow-wrap:anywhere]"><Link href={`/overview?scope=${s.code}`} className="font-bold">{s.name}</Link>{" "}
                <span className="text-small text-muted">· {s.cities.length} {s.cities.length === 1 ? "city" : "cities"} · {s.cities.filter((x) => x.status === "live").length} live · {s.cities.filter((x) => x.status === "draft").length} draft</span></div>
              <Nums items={[["Restaurants", s.cities.reduce((n, x) => n + x.totals.kitchens, 0)], ["Orders today", s.totals.today], ["On time", pct(s.totals.on_time_pct)], ["Live now", s.totals.live]]} />
              <ul className="m-0 mt-2 flex list-none flex-col gap-2 p-0">
                {s.cities.filter((x) => !city || x.code === city).map((x) => (
                  <li key={x.code} className="rounded-lg bg-white p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2"><Link href={`/overview?scope=${x.code}`} className="font-bold hover:text-peacock">{x.name}</Link><StatusPill status={x.status as MarketStatus} /></div>
                    <Nums items={[["Restaurants", x.totals.kitchens], ["Orders today", x.totals.today], ["On time", pct(x.totals.on_time_pct)], ["Live now", x.totals.live]]} />
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
        <div tabIndex={0} role="region" aria-label="Table" className="table-scroll hidden md:block"><table className="w-full text-left text-small tabular-nums">
          <thead className="text-caption text-muted"><tr><th className="py-2">Name</th><th>Status</th><th>Restaurants</th><th>Orders today</th><th>On time</th><th>Live now</th></tr></thead>
          <tbody className="divide-y divide-line">
            {states.map((s) => [
              <tr key={s.code} className="bg-porcelain/60"><td className="py-3 font-bold"><Link href={`/overview?scope=${s.code}`}>{s.name}</Link> <span className="font-normal text-muted">· {s.cities.length} {s.cities.length === 1 ? "city" : "cities"}</span></td>
                <td className="text-muted">{s.cities.filter((x) => x.status === "live").length} live · {s.cities.filter((x) => x.status === "draft").length} draft</td>
                <td>{s.cities.reduce((n, x) => n + x.totals.kitchens, 0)}</td><td>{s.totals.today}</td><td>{pct(s.totals.on_time_pct)}</td><td>{s.totals.live}</td></tr>,
              ...s.cities.filter((x) => !city || x.code === city).map((x) => (
                <tr key={x.code}><td className="py-3 pl-6"><Link href={`/overview?scope=${x.code}`} className="font-bold hover:text-peacock">{x.name}</Link></td>
                  <td><StatusPill status={x.status as MarketStatus} /></td><td>{x.totals.kitchens}</td><td>{x.totals.today}</td><td>{pct(x.totals.on_time_pct)}</td><td>{x.totals.live}</td></tr>
              )),
            ])}
          </tbody>
        </table></div>
      </section>
      <section className="rounded-2xl bg-white p-6" aria-label="Needs action">
        <h2 className="m-0 mb-2 text-h3">Needs action · {title}</h2>
        <Actions actions={country.needs_action} />
      </section>
      <section className="rounded-2xl bg-white p-6" aria-label={`${country.name} settings`}>
        <h2 className="m-0 text-h3">{country.name} settings</h2>
        <p className="mb-3 text-small text-muted">States inherit these, cities inherit from their state — either can override (Markets).</p>
        <dl className="grid grid-cols-1 gap-3 text-small sm:grid-cols-2">
          <div><dt className="font-bold">Money and tax</dt><dd className="text-muted">{country.currency} · {country.tax}</dd></div>
          <div><dt className="font-bold">Payments</dt><dd className="text-muted">{country.payments}</dd></div>
          <div><dt className="font-bold">Main time zone</dt><dd className="text-muted">{country.timezone} · each city keeps its own ({[...new Set(country.states.flatMap((s) => s.cities.map((x) => x.timezone)))].join(", ")})</dd></div>
          <div><dt className="font-bold">Compliance</dt><dd className="text-muted">{country.compliance}</dd></div>
        </dl>
      </section>
    </>
  );
}

/** R32: how the last 24 hours' delivery orders were priced: road distance (OSRM) or the fallback estimate
 *  (straight-line x 1.3, when OSRM didn't answer). Over 5% fallback in an hour raises an Operations alert. */
function RoutingTile() {
  const { data } = useRouting();
  if (!data) return null;
  const measured = data.road + data.fallback;
  const bad = data.fallback_pct != null && data.fallback_pct > data.alert_pct;
  return (
    <section className="rounded-2xl bg-white p-6" aria-label="Routing" data-testid="routing-tile">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="m-0 text-h3">Routing · last {data.hours} hours</h2>
        <span className="text-small text-muted">delivery orders priced by road distance vs the fallback estimate</span>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MiniStat label="By road" value={data.road_pct != null ? `${data.road_pct}%` : "—"} />
        <MiniStat label="Fallback" value={data.fallback_pct != null ? `${data.fallback_pct}%` : "—"} />
        <MiniStat label="Orders measured" value={measured.toLocaleString()} />
        <MiniStat label="Pickup (no distance)" value={data.pickup.toLocaleString()} />
      </div>
      {measured ? (
        <div className="mt-4 flex h-3 overflow-hidden rounded-full bg-line-soft" role="img" aria-label={`${data.road_pct}% by road, ${data.fallback_pct}% fallback`}>
          <div className="bg-peacock" style={{ width: `${data.road_pct}%` }} />
          <div className="bg-chili" style={{ width: `${data.fallback_pct}%` }} />
        </div>
      ) : null}
      <p className={`m-0 mt-3 text-small ${bad ? "text-danger" : "text-muted"}`}>
        {measured ? (bad ? `Fallback is above ${data.alert_pct}%: check the osrm service (logs: routing_fallback).`
          : `Fallback = straight-line distance x 1.3, used when OSRM doesn't answer. An alert fires above ${data.alert_pct}% in an hour.`)
          : data.straight_line ? `${data.straight_line.toLocaleString()} orders priced by straight-line distance (road routing isn't switched on here).`
          : "No delivery orders in the last 24 hours."}
      </p>
    </section>
  );
}

function OverviewPage() {
  const scope = useScope();
  const { country, region, city } = parseScope(scope);
  const { data, error, isLoading } = useOverview(scope);
  const chosen = data?.countries.find((c) => c.code === country);
  return (
    <ConsoleShell section="Overview" country={country} region={region} city={city} scopeHref={(s) => `/overview?scope=${s}`}>
      {isLoading ? <p className="text-muted">Loading…</p> : null}
      {error ? <p className="text-chili">{(error as { response?: { status?: number } }).response?.status === 403
        ? <>You can&apos;t see this part of BhojanGo.</>
        : <>The overview didn&apos;t load. Try again in a moment.</>}</p> : null}
      {data && country === "ALL" ? (data.countries.length === 1 ? <Market country={data.countries[0]!} scope={data.countries[0]!.code} /> : <AllCountries countries={data.countries} />) : null}
      {data && chosen ? <Market country={chosen} scope={scope} /> : null}
      {data ? <RoutingTile /> : null}
    </ConsoleShell>
  );
}

export default function Page() {
  return <Suspense><OverviewPage /></Suspense>;
}

/** R76: a card's numbers on a phone, label over value, two to a row. */
function Nums({ items }: { items: [string, string | number][] }) {
  return (
    <dl className="m-0 mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-small tabular-nums">
      {items.map(([k, v]) => <div key={k}><dt className="text-muted">{k}</dt><dd className="m-0 font-bold">{v}</dd></div>)}
    </dl>
  );
}
