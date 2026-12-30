"use client";
// Report a problem: which items, what went wrong, a photo if you like. Up to
// the city's limit it's refunded at once; above it, support looks at it and
// gets back to you. (Same calls as before: POST /orders/{id}/problems, the
// photo via /uploads.)

import { errorMessage, unwrap, type CoreSchemas } from "@bhojango/api-client";
import Link from "next/link";
import { useEffect, useState } from "react";

import { api, coreFetch, useSession } from "@/lib/client";
import { useFormat, useLanguage, useT } from "@/lib/i18n";

type Order = CoreSchemas["OrderResponse"];
type Outcome = CoreSchemas["ProblemOut"];
const REASONS = ["missing_item", "wrong_item", "quality", "damaged_in_transit", "late"] as const;
type Reason = (typeof REASONS)[number];

class PhotoError extends Error {}

async function uploadPhoto(file: File): Promise<string> {
  const form = new FormData();
  form.append("purpose", "problem_photo");
  form.append("file", file);
  let res = await coreFetch("/api/v1/uploads", { method: "POST", body: form });
  if (res.status === 401 && (await useSession.getState().refresh())) res = await coreFetch("/api/v1/uploads", { method: "POST", body: form });
  const body = (await res.json().catch(() => null)) as { key?: string } | null;
  if (!res.ok || !body?.key) throw new PhotoError();
  return body.key;
}


/** R66: a focused field wholly inside the window, a little clear of its foot (see the note field below). */
function keepInWindow(el: HTMLElement) {
  requestAnimationFrame(() => {
    const over = el.getBoundingClientRect().bottom - window.innerHeight;
    if (over > 0) window.scrollBy({ top: over + 24, behavior: "instant" });
  });
}

export function ReportView({ id }: { id: string }) {
  const t = useT();
  const f = useFormat();
  const [order, setOrder] = useState<{ id: string; order: Order | null } | null>(null);
  const [pick, setPick] = useState<Record<string, number>>({});
  const [reason, setReason] = useState<Reason | null>(null);
  const [note, setNote] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Outcome | null>(null);

  useEffect(() => {
    let live = true;
    api.core
      .GET("/api/v1/orders/{order_id}", { params: { path: { order_id: id } } })
      .then((r) => live && setOrder({ id, order: unwrap(r) }))
      .catch(() => live && setOrder({ id, order: null }));
    return () => {
      live = false;
    };
  }, [id]);

  const back = `/account/orders?order=${encodeURIComponent(id)}`;

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!reason) return;
    setBusy(true);
    setError(null);
    try {
      const photo_key = photo ? await uploadPhoto(photo) : null;
      const items = Object.entries(pick).filter(([, n]) => n > 0).map(([menu_item_id, quantity]) => ({ menu_item_id, quantity }));
      setDone(unwrap(await api.core.POST("/api/v1/orders/{order_id}/problems", {
        params: { path: { order_id: id } }, body: { items, reason, note: note.trim() || null, photo_key } })));
    } catch (err) {
      setError(err instanceof PhotoError ? t("account.report.photo_failed") : errorMessage((err as { body?: unknown }).body, t("account.report.send_failed")));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <section aria-labelledby="report-done" className="max-w-measure rounded-3xl border border-[#E2E7E8] p-6 md:p-7">
        <h1 id="report-done" className="text-h1">
          {done.outcome === "refunded" ? t("account.report.refunded") : t("account.report.ticket")}
        </h1>
        <p className="mt-3 text-body-lg">{done.message}</p>
        {done.outcome === "ticket" && <p className="mt-2 tabular-nums text-muted">{t("account.report.ticket_note", { amount: f.money(done.limit, done.currency) })}</p>}
        <Link href={back} className="mt-6 inline-flex min-h-12 items-center rounded-full bg-[#0B5D66] px-6 font-bold text-white hover:bg-[#083F46] hover:text-white py-1.5">
          {t("account.report.back_to_order")}
        </Link>
      </section>
    );
  }

  const loaded = order?.id === id ? order : null;
  const items = (loaded?.order?.items ?? []) as { menu_item_id: string; name: string; quantity: number }[];
  const chosen = Object.values(pick).some((n) => n > 0);
  if (loaded?.order?.payment_in_dispute) {
    // R51: the customer's bank is deciding about this payment: no refund (and no second one) from us meanwhile
    return (
      <section aria-labelledby="report-title" className="max-w-measure space-y-4">
        <Link href={back} className="text-label">← {t("account.report.back")}</Link>
        <h1 id="report-title" className="mt-2 text-h1">{t("account.report.title")}</h1>
        {/* R55 (the r54 review): say what a dispute means, and offer support instead of a dead end */}
        <div role="status" data-testid="report-in-dispute" className="space-y-2 rounded-panel bg-[#EFF6F6] p-5">
          <h2 className="m-0 text-h3">{t("account.report.dispute_title")}</h2>
          <p className="m-0 text-body text-[#083F46]">{t("account.report.dispute_body")}</p>
        </div>
        <SupportChat orderId={id} />
      </section>
    );
  }
  return (
    <form onSubmit={send} aria-labelledby="report-title" className="max-w-measure space-y-5">
      <div>
        <Link href={back} className="text-label">← {t("account.report.back")}</Link>
        <h1 id="report-title" className="mt-2 text-h1">{t("account.report.title")}</h1>
        {loaded?.order && <p className="text-muted">{loaded.order.restaurant_name}</p>}
        {!loaded && <p role="status" className="text-muted">{t("account.loading")}</p>}
        {loaded && !loaded.order && <p role="alert" className="text-muted">{t("account.report.not_found")}</p>}
      </div>
      <fieldset className="space-y-3 rounded-3xl border border-[#E2E7E8] p-5 md:p-6">
        <legend className="px-1 text-h3">{t("account.report.which_items")}</legend>
        {items.map((i) => (
          <label key={i.menu_item_id} className="flex items-center gap-3">
            <span className="min-w-0 flex-1 font-semibold [overflow-wrap:anywhere]">
              {i.name} <span className="font-normal text-muted">· {t("account.report.ordered", { count: i.quantity })}</span>
            </span>
            <input
              type="number"
              min={0}
              max={i.quantity}
              value={pick[i.menu_item_id] ?? 0}
              aria-label={t("account.report.how_many", { item: i.name })}
              onChange={(e) => setPick((p) => ({ ...p, [i.menu_item_id]: Math.max(0, Math.min(i.quantity, Number(e.target.value))) }))}
              className="h-11 w-20 shrink-0 rounded-xl border-[1.5px] border-[#C9D3D4] px-3 text-center tabular-nums focus:border-[#0B5D66] focus:outline-none"
            />
          </label>
        ))}
      </fieldset>
      <fieldset className="space-y-4 rounded-3xl border border-[#E2E7E8] p-5 md:p-6">
        <legend className="px-1 text-h3">{t("account.report.what_wrong")}</legend>
        <div className="flex flex-wrap gap-2">
          {REASONS.map((r) => (
            <label
              key={r}
              className={`flex py-1 min-h-11 cursor-pointer items-center rounded-full px-4 text-label focus-within:ring-2 focus-within:ring-[#0B5D66] ${
                reason === r ? "bg-[#111418] text-white" : "border border-[#C9D3D4] text-[#111418]"
              }`}
            >
              <input type="radio" name="reason" value={r} checked={reason === r} onChange={() => setReason(r)} className="sr-only" />
              {t(`account.report.reason_${r}`)}
            </label>
          ))}
        </div>
        <label className="block text-label">
          {t("account.report.more")}
          {/* R66: the browser scrolls a focused field only as far as its own idea of the viewport, 2px past the window's foot here
              (Tamil at 1440 x 900): measured against the window and scrolled the rest of the way */}
          <textarea value={note} maxLength={300} rows={3} onChange={(e) => setNote(e.target.value)}
            onFocus={(e) => keepInWindow(e.currentTarget)}
            className="mt-1 block w-full scroll-my-6 resize-y rounded-xl border-[1.5px] border-[#C9D3D4] bg-white px-3 py-3 font-normal text-[#111418] focus:border-[#0B5D66] focus:outline-none" />
        </label>
        {/* The browser's own file control says "Choose File / No file chosen" in its language,
            not the page's: a labelled button instead, with the chosen photo's name. */}
        <div>
          <p className="m-0 text-label">{t("account.report.photo")}</p>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <label className="inline-flex min-h-11 cursor-pointer items-center rounded-full border-[1.5px] border-[#C9D3D4] bg-white px-5 text-label text-[#111418] focus-within:ring-2 focus-within:ring-[#0B5D66] hover:border-[#0B5D66] py-1.5">
              <input key={photo ? "set" : "empty"} type="file" accept="image/jpeg,image/png,image/webp" data-testid="report-photo"
                onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} className="sr-only" />
              {t("account.report.photo_add")}
            </label>
            {photo && (
              <span className="flex min-w-0 items-center gap-2 text-small">
                <span className="max-w-55 [overflow-wrap:anywhere]">{photo.name}</span>
                <button type="button" onClick={() => setPhoto(null)} className="min-h-tap font-bold text-[#0B5D66]">{t("account.report.photo_remove")}</button>
              </span>
            )}
          </div>
        </div>
      </fieldset>
      {error && <p role="alert" className="font-semibold text-[#8C1D18]">{error}</p>}
      <div>
        <button
          type="submit"
          disabled={busy || !chosen || !reason}
          aria-describedby={!chosen || !reason ? "report-need" : undefined}
          className="flex min-h-tap-lg w-full items-center justify-center rounded-full bg-[#0B5D66] px-7 font-bold text-white hover:bg-[#083F46] disabled:opacity-50 md:w-auto py-1.5"
        >
          {busy ? t("account.report.sending") : t("account.report.send")}
        </button>
        {(!chosen || !reason) && loaded?.order && <p id="report-need" className="mt-2 text-small text-muted">{t("account.report.need")}</p>}
      </div>
    </form>
  );
}

/** R55: "Chat with support" about this order (a support ticket, as Help's message form: POST /help/messages). */
function SupportChat({ orderId }: { orderId: string }) {
  const t = useT();
  const { language } = useLanguage();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (sent) {
    return (
      <div role="status" data-testid="support-sent" className="rounded-panel border border-[#E2E7E8] p-5">
        <b className="block text-label">{t("helpcentre.sent_title")}</b>
        <p className="m-0 mt-1 text-body text-muted">{t("helpcentre.sent_body_signed_in")}</p>
      </div>
    );
  }
  if (!open) {
    return (
      <button type="button" data-testid="chat-support" onClick={() => setOpen(true)}
        className="inline-flex min-h-12 items-center rounded-pill bg-peacock px-6 text-label font-bold text-white hover:bg-peacock-deep py-1.5">
        {t("account.report.chat_support")}
      </button>
    );
  }
  async function send(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      unwrap(await api.core.POST("/api/v1/help/messages", {
        body: { topic: "payments-refunds", message: message.trim(), order_id: orderId, language },
      }));
      setSent(true);
    } catch {
      setError(t("helpcentre.send_error"));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(e) => void send(e)} className="space-y-3" data-testid="support-form">
      <label className="block text-label">
        {t("account.report.chat_label")}
        <textarea value={message} onChange={(e) => setMessage(e.target.value)} required minLength={10} maxLength={2000} rows={4} autoFocus
          className="mt-2 block w-full rounded-field border-[1.5px] border-[#C9D3D4] p-3 text-body outline-none focus:border-[#0B5D66]" />
      </label>
      {error && <p role="alert" className="m-0 text-small text-[#B3261E]">{error}</p>}
      <button type="submit" disabled={busy || message.trim().length < 10} data-testid="support-send"
        className="inline-flex min-h-12 items-center rounded-pill bg-peacock px-6 text-label font-bold text-white disabled:opacity-50 py-1.5">
        {busy ? t("helpcentre.form_sending") : t("helpcentre.form_send")}
      </button>
    </form>
  );
}
