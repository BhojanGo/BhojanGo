"use client";
// R86: Reports: orders, money taken, refunds and payouts per day, for a period and your countries or cities,
// with a CSV download. Read only; payouts show to roles that see finance.
import { useQuery } from "@tanstack/react-query";
import { Suspense, useState } from "react";

import { ConsoleShell, parseScope } from "@/components/console/ConsoleShell";
import { adminApi } from "@/lib/api";
import { apiMessage, money, useScope } from "@/lib/ops";

interface Row {
  date: string; country: string; currency: string; orders: number; delivered: number; cancelled: number;
  gross: string; refunds: string; payouts: string | null;
}

const day = (back: number) => new Date(Date.now() - back * 86_400_000).toISOString().slice(0, 10);

function ReportsPage() {
  const scope = useScope();
  const { country, region, city } = parseScope(scope);
  const [from, setFrom] = useState(() => day(6));
  const [to, setTo] = useState(() => day(0));
  const [msg, setMsg] = useState<string | null>(null);
  const params = { scope, date_from: from, date_to: to };
  const q = useQuery({
    queryKey: ["ops", "reports", scope, from, to],
    queryFn: async () => (await adminApi.get<{ rows: Row[] }>("/user/ops/reports", { params })).data,
  });
  const rows = q.data?.rows ?? [];
  const showPayouts = rows.some((r) => r.payouts !== null);
  const totals = [...new Set(rows.map((r) => r.currency))].map((currency) => {
    const mine = rows.filter((r) => r.currency === currency);
    const sum = (f: (r: Row) => number) => mine.reduce((n, r) => n + f(r), 0);
    return { currency, orders: sum((r) => r.orders), delivered: sum((r) => r.delivered), cancelled: sum((r) => r.cancelled),
      gross: sum((r) => Number(r.gross)), refunds: sum((r) => Number(r.refunds)), payouts: sum((r) => Number(r.payouts ?? 0)) };
  });
  async function csv() {
    setMsg(null);
    try {
      const r = await adminApi.get("/user/ops/reports", { params: { ...params, format: "csv" }, responseType: "blob" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(r.data as Blob);
      a.download = `report-${from}-${to}.csv`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e) {
      setMsg(apiMessage(e));
    }
  }
  const field = "mt-1 block min-h-11 rounded-lg border border-line bg-white px-2 py-1.5 font-normal";
  return (
    <ConsoleShell section="Reports" country={country} region={region} city={city} scopeHref={(s) => `/reports?scope=${s}`}>
      <h1 className="m-0 text-h1">Reports</h1>
      <div className="flex flex-wrap items-end gap-3 rounded-2xl bg-white p-4">
        <label className="text-label">From<input type="date" value={from} max={to} onChange={(e) => e.target.value && setFrom(e.target.value)} className={field} /></label>
        <label className="text-label">To<input type="date" value={to} min={from} onChange={(e) => e.target.value && setTo(e.target.value)} className={field} /></label>
        <button type="button" onClick={() => void csv()} disabled={!rows.length} className="ml-auto min-h-11 rounded-full border border-line-strong px-5 font-bold text-peacock disabled:opacity-40 py-1.5">Download CSV</button>
      </div>
      {msg ? <p role="status" className="text-label text-chili">{msg}</p> : null}
      {q.isLoading ? <p aria-busy="true" className="rounded-2xl bg-white p-6 text-muted">Loading the report…</p> : null}
      {q.isError ? <p role="alert" className="rounded-2xl bg-white p-6">{apiMessage(q.error)}</p> : null}
      {q.data && !rows.length ? <p className="rounded-2xl bg-white p-6 text-muted">No orders, refunds or payouts in this period.</p> : null}
      {rows.length ? (
        <div tabIndex={0} role="region" aria-label="Table" className="table-scroll rounded-2xl">
          <table data-testid="report-table" className="table-stack table-stack-lg w-full text-left text-small tabular-nums [--stack-inset:1rem]">
            <thead className="text-caption text-muted"><tr>
              <th className="px-4 py-3">Day</th><th>Country</th><th>Orders</th><th>Delivered</th><th>Cancelled</th><th>Gross</th><th>Refunds</th>{showPayouts ? <th>Payouts</th> : null}
            </tr></thead>
            <tbody className="divide-y divide-line">
              {rows.map((r) => (
                <tr key={`${r.country}-${r.date}`}>
                  <td className="stack-title px-4 py-2 font-bold">{r.date}</td><td data-label="Country">{r.country}</td><td data-label="Orders">{r.orders}</td>
                  <td data-label="Delivered">{r.delivered}</td><td data-label="Cancelled">{r.cancelled}</td>
                  <td data-label="Gross">{money(r.gross, r.currency, 2)}</td><td data-label="Refunds">{money(r.refunds, r.currency, 2)}</td>
                  {showPayouts ? <td data-label="Payouts">{r.payouts === null ? "—" : money(r.payouts, r.currency, 2)}</td> : null}
                </tr>
              ))}
              {totals.map((t) => (
                <tr key={t.currency} className="font-bold" data-testid="report-total">
                  <td className="stack-title px-4 py-2">Total ({t.currency})</td><td data-label="Country" /><td data-label="Orders">{t.orders}</td>
                  <td data-label="Delivered">{t.delivered}</td><td data-label="Cancelled">{t.cancelled}</td>
                  <td data-label="Gross">{money(t.gross, t.currency, 2)}</td><td data-label="Refunds">{money(t.refunds, t.currency, 2)}</td>
                  {showPayouts ? <td data-label="Payouts">{money(t.payouts, t.currency, 2)}</td> : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <p className="text-small text-muted">Days follow each city&apos;s clock. Gross is the total of orders placed that day and not cancelled.</p>
    </ConsoleShell>
  );
}

export default function Page() {
  return <Suspense><ReportsPage /></Suspense>;
}
