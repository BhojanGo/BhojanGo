"use client";
// R86: what customers gave each restaurant and delivery partner in your scope, lowest first.
import { useQuery } from "@tanstack/react-query";

import { adminApi } from "@/lib/api";
import { ago, apiMessage } from "@/lib/ops";

interface Rated { id: string; name: string; where: string; average: number; count: number; recent: { stars: number; comment: string; created_at: string }[] }

function List({ title, empty, rows }: { title: string; empty: string; rows: Rated[] }) {
  return (
    <section aria-label={title} className="space-y-2 rounded-2xl bg-white p-5">
      <h2 className="m-0 text-h3">{title}</h2>
      {!rows.length ? <p className="text-small text-muted">{empty}</p> : null}
      <ul className="m-0 list-none divide-y divide-line p-0">
        {rows.map((r) => (
          <li key={r.id} className="py-3 text-small">
            <div className="flex flex-wrap items-baseline gap-x-3"><b>{r.name}</b><span className="text-muted">{r.where}</span>
              <span className="ml-auto tabular-nums font-bold">★ {r.average.toFixed(1)} <span className="font-normal text-muted">({r.count})</span></span></div>
            {r.recent.map((c) => <p key={c.created_at} className="m-0 mt-1 text-muted">{"★".repeat(c.stars)} “{c.comment}” · {ago(c.created_at)}</p>)}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Ratings({ scope }: { scope: string }) {
  const q = useQuery({
    queryKey: ["ops", "ratings", scope],
    queryFn: async () => (await adminApi.get<{ restaurants: Rated[]; riders: Rated[] }>("/user/ops/ratings", { params: { scope } })).data,
  });
  if (q.isLoading) return <p aria-busy="true" className="rounded-2xl bg-white p-6 text-muted">Loading ratings…</p>;
  if (q.isError || !q.data) return <p role="alert" className="rounded-2xl bg-white p-6">{apiMessage(q.error)}</p>;
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2" data-testid="ratings">
      <List title="Restaurants" empty="No restaurant has been rated here yet." rows={q.data.restaurants} />
      <List title="Delivery partners" empty="No delivery partner has been rated here yet." rows={q.data.riders} />
    </div>
  );
}
