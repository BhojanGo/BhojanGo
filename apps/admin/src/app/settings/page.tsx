"use client";
// Settings: who can do what, where. Your own access, the admins in your
// scopes, and granting or removing a role (super admins any; country managers
// city ops, support, finance and viewer inside their country).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, useState } from "react";

import { ConsoleShell, parseScope } from "@/components/console/ConsoleShell";
import { TestAlert } from "@/components/settings/TestAlert";
import { adminApi } from "@/lib/api";
import { can, ROLE_LABELS, useAdminMe } from "@/lib/markets";
import { apiMessage, useScope } from "@/lib/ops";

interface Assignment { id: string; user_id: string; role: string; scope: string; email: string | null; full_name: string | null; created_at: string }

function SettingsPage() {
  const scope = useScope();
  const { country, region, city } = parseScope(scope);
  const { data: me } = useAdminMe();
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["assignments", scope],
    queryFn: async () => (await adminApi.get<Assignment[]>("/user/admin/role-assignments", { params: scope === "*" ? {} : { scope } })).data,
  });
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("support_agent");
  const [where, setWhere] = useState(scope === "*" ? "" : scope);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function act(fn: () => Promise<unknown>, ok: string) {
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: ok });
      await qc.invalidateQueries({ queryKey: ["assignments"] });
    } catch (e) {
      setMsg({ ok: false, text: apiMessage(e) });
    }
  }
  const mayGrant = (me?.permissions["admins.grant"] ?? []).length > 0;
  return (
    <ConsoleShell section="Settings" country={country} region={region} city={city} scopeHref={(s) => `/settings?scope=${s}`}>
      <h1 className="m-0 text-h1">Settings</h1>
      <section className="rounded-2xl bg-white p-6" aria-label="Your access">
        <h2 className="m-0 mb-2 text-h3">Your access</h2>
        <ul className="space-y-1 text-small">
          {(me?.assignments ?? []).map((a) => <li key={a.id}><b>{ROLE_LABELS[a.role] ?? a.role}</b> · {a.scope === "*" ? "everywhere" : a.scope}</li>)}
        </ul>
        <p className="mt-2 text-small text-muted">Country, state and city settings (money, tax, service hours, languages) are in Markets; states inherit from the country and cities from their state.</p>
      </section>
      {can(me, "admins.grant", "*") ? <TestAlert /> : null}
      <section className="space-y-3 rounded-2xl bg-white p-6" aria-label="Admins">
        <h2 className="m-0 text-h3">Admins {scope !== "*" ? `in ${scope}` : ""}</h2>
        {list.isLoading ? (
          <ul aria-busy="true" className="space-y-2">{[0, 1, 2].map((i) => <li key={i} className="h-10 animate-pulse rounded-lg bg-porcelain" />)}</ul>
        ) : list.isError ? (
          <div role="alert" className="space-y-2">
            <p className="m-0 font-bold">The admins didn&apos;t load.</p>
            <button type="button" onClick={() => void list.refetch()} className="min-h-10 rounded-full border border-line px-4 font-bold text-peacock py-1.5">Try again</button>
          </div>
        ) : !list.data?.length ? (
          <p className="m-0 text-small text-muted">No admins in this scope yet.{mayGrant ? " Grant a role below." : ""}</p>
        ) : (
          <div><table className="table-stack w-full text-left text-small">
            <thead className="text-caption text-muted"><tr><th className="py-2">Admin</th><th>Role</th><th>Where</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody className="divide-y divide-line">
              {list.data.map((a) => (
                <tr key={a.id}><td className="stack-title py-2.5"><b>{a.full_name ?? "—"}</b> <span className="break-all text-muted">{a.email}</span></td>
                  <td data-label="Role">{ROLE_LABELS[a.role] ?? a.role}</td>
                  <td data-label="Where">{a.scope === "*" ? "Everywhere" : a.scope}</td>
                  <td className="stack-actions text-right">{mayGrant && a.user_id !== me?.user_id && can(me, "admins.grant", a.scope === "*" ? "*" : a.scope) ? (
                    <button type="button" aria-label={`Remove ${a.full_name ?? a.email ?? "admin"} (${ROLE_LABELS[a.role] ?? a.role}, ${a.scope === "*" ? "everywhere" : a.scope})`}
                      onClick={() => void act(() => adminApi.delete(`/user/admin/role-assignments/${a.id}`), "Removed.")} className="min-h-9 rounded-full border border-line-strong px-3 text-label text-chili py-1.5">Remove</button>
                  ) : null}</td></tr>
              ))}
            </tbody>
          </table></div>
        )}
        {mayGrant ? (
          <form className="flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(e) => {
            e.preventDefault();
            void act(() => adminApi.post("/user/admin/role-assignments", { email, role, scope: where || "*" }), `Granted ${ROLE_LABELS[role]} to ${email}.`);
          }}>
            <label className="text-label">Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 block min-h-10 w-64 max-w-full rounded-lg border border-line px-2 font-normal" /></label>
            <label className="text-label">Role<select value={role} onChange={(e) => setRole(e.target.value)} className="mt-1 block min-h-10 rounded-lg border border-line px-2 font-normal py-1.5">
              {Object.entries(ROLE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label className="text-label">Where<input placeholder="IN, IN-TG or IN-TG-HYD" value={where} onChange={(e) => setWhere(e.target.value.toUpperCase())} className="mt-1 block h-10 w-44 rounded-lg border border-line px-2 font-normal" /></label>
            <button type="submit" className="min-h-10 rounded-full bg-peacock px-4 font-bold text-white py-1.5">Grant</button>
          </form>
        ) : <p className="text-small text-muted">Granting roles needs a country manager or super admin.</p>}
        {msg ? <p role="status" className={`text-label ${msg.ok ? "text-peacock" : "text-chili"}`}>{msg.text}</p> : null}
      </section>
    </ConsoleShell>
  );
}

export default function Page() {
  return <Suspense><SettingsPage /></Suspense>;
}
