"use client";
// Finance → All countries (spec 03 section 6): one row per country with its totals for a period, in its own
// currency and with when they were fetched. Totals only: no links into another country, no names, no ids.
// A country that doesn't answer in 5 s shows as unavailable, never as zeros. Only with finance.all_countries.
import { useQuery } from "@tanstack/react-query";
import { Suspense, useState } from "react";

import { ConsoleShell } from "@/components/console/ConsoleShell";
import { adminApi } from "@/lib/api";
import { COLUMNS, defaultPeriod, rowView, type CountryRow } from "@/lib/allCountries";
import { useAdminMe } from "@/lib/markets";
import { apiMessage } from "@/lib/ops";

interface Answer { from_date: string; to_date: string; countries: CountryRow[] }

const FETCHED_DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const FETCHED_TIME = new Intl.DateTimeFormat("en-GB", { hour: "numeric", minute: "2-digit", timeZoneName: "short" });

function AllCountries() {
  const { data: me } = useAdminMe();
  const allowed = (me?.permissions["finance.all_countries"] ?? []).length > 0;
  const initial = defaultPeriod();
  const [from, setFrom] = useState(initial.from);
  const [to, setTo] = useState(initial.to);
  const valid = Boolean(from && to && from <= to);
  const totals = useQuery({
    queryKey: ["all-countries", from, to], enabled: allowed && valid,
    queryFn: async () => (await adminApi.get<Answer>("/user/admin/all-countries/totals", { params: { from, to } })).data,
  });
  const field = "ml-1 min-h-10 rounded-lg border border-line bg-white px-2 py-1.5";
  return (
    <ConsoleShell section="Totals by country" country="ALL" hideScope>
      <div>
        <h1 className="m-0 text-h1">Totals by country</h1>
        <p className="mt-1 text-small text-muted">
          One row per country, totals only, each in its own currency: nothing is added together or converted. Dates are on each country&apos;s own clock.
          Restaurants and delivery partners are the ones active in the period. A country that doesn&apos;t answer shows as unavailable, never as zero.
        </p>
      </div>
      <section className="space-y-3 rounded-2xl bg-white p-6" aria-label="Totals by country">
        <div className="flex flex-wrap items-end gap-3">
          <h2 className="m-0 flex-1 text-h3">Totals</h2>
          <label className="text-label">From<input data-testid="from" type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={field} /></label>
          <label className="text-label">To<input data-testid="to" type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className={field} /></label>
        </div>
        {!valid ? <p role="alert" className="text-small text-chili">Pick a start day that is not after the end day.</p> : null}
        <div tabIndex={0} role="region" aria-label="Table" className="table-scroll"><table data-testid="all-countries" className="table-stack table-stack-lg w-full text-left text-small tabular-nums [&_td]:pr-2 [&_th]:pr-2">
          <thead className="text-caption text-muted">
            <tr><th className="py-2">Country</th>{COLUMNS.map((c) => <th key={c.key} title={c.label}>{c.head ?? c.label}</th>)}<th>Fetched</th></tr>
          </thead>
          <tbody className="divide-y divide-line">
            {(totals.data?.countries ?? []).map((row) => {
              const v = rowView(row);
              return (
                <tr key={row.country} data-testid={`row-${row.country}`} data-status={row.status}>
                  <td className="stack-title py-3 font-bold">{row.name}
                    <span data-testid="currency" className="block text-caption font-normal text-muted">{row.currency}</span></td>
                  {v.unavailable ? (
                    <td colSpan={COLUMNS.length} data-label="Totals" data-testid="unavailable" className="text-kesar-ink">
                      <b>Unavailable.</b> This country didn&apos;t answer, so nothing is shown for it (not zeros).
                    </td>
                  ) : v.cells.map((c, i) => <td key={COLUMNS[i]!.key} data-label={COLUMNS[i]!.label}>{c}</td>)}
                  <td data-label="Fetched" className="text-muted"><span className="block whitespace-nowrap">{FETCHED_DAY.format(new Date(row.fetched_at))}</span> <span className="block whitespace-nowrap">{FETCHED_TIME.format(new Date(row.fetched_at))}</span></td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
        {totals.isLoading && allowed && valid ? <p aria-busy="true" className="text-small text-muted">Loading totals…</p> : null}
        {totals.isError ? <p role="alert" className="text-small text-chili">{apiMessage(totals.error)} <button type="button" onClick={() => void totals.refetch()} className="font-bold text-peacock">Try again</button></p> : null}
        {me && !allowed ? <p role="alert" className="text-small">This view is for finance and super admins.</p> : null}
      </section>
    </ConsoleShell>
  );
}

export default function Page() {
  return <Suspense><AllCountries /></Suspense>;
}
