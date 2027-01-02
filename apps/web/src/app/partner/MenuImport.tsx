"use client";
// R87: the menu from a file, on the website (the BhojanGo Restaurant app has the same screen, R86). Get the template,
// choose a CSV or Excel file, see what it would change and which rows are wrong, then Import. Nothing is saved
// before Import; the same file again changes nothing (dishes are matched by name).
import { Button } from "@bhojango/ui";
import { useId, useRef, useState } from "react";

import { coreFetch, urls, useSession } from "@/lib/client";
import { useT } from "@/lib/i18n";

type T = ReturnType<typeof useT>;
type Issue = { column: string; code: string; params: Record<string, string>; message: string };
type Preview = {
  ok: boolean;
  summary: { total_rows: number; rows_with_errors: number; categories_to_create: string[]; dishes_to_create: number; dishes_to_update: number; dishes_unchanged: number };
  rows: { row: number; dish: string; errors: Issue[]; warnings: Issue[] }[];
};
type Done = { categories_created: number; dishes_created: number; dishes_updated: number; dishes_unchanged: number };

const ACCEPT = ".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

/** The API's message in the visitor's language when there is one for its code, else the API's English. */
function worded(t: T, code: string, params: Record<string, string>, fallback: string): string {
  const key = `partner.import.err.${code}`;
  const out = t(key, params);
  return out === key ? fallback : out;
}

class Refused extends Error {
  constructor(readonly code: string, message: string, readonly detail: (Preview & { code?: string }) | null) {
    super(message);
  }
}

/** One multipart POST with the session's cookies; signs in again once if the session ran out. */
async function send<R>(path: string, file: File): Promise<R> {
  const post = () => {
    const form = new FormData();
    form.append("file", file);
    return coreFetch(path, { method: "POST", body: form });
  };
  let r = await post();
  if (r.status === 401 && (await useSession.getState().refresh())) r = await post();
  const body = (await r.json().catch(() => null)) as ({ detail?: { code?: string; message?: string } & Partial<Preview> } & R) | null;
  if (!r.ok) {
    const d = body?.detail;
    throw new Refused(d?.code ?? "", d?.message ?? "", d && "rows" in d ? (d as Preview & { code?: string }) : null);
  }
  return body as R;
}

export function MenuImport({ rid, onImported }: { rid: string; onImported?: () => Promise<void> | void }) {
  const t = useT();
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [busy, setBusy] = useState<"check" | "import" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const base = `/api/v1/restaurants/${rid}/menu/import`;

  const failed = (e: unknown) =>
    setMsg(e instanceof Refused && e.code ? worded(t, e.code, {}, e.message || t("partner.import.failed")) : t("partner.import.failed"));

  async function choose(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = e.target.files?.[0];
    e.target.value = ""; // the same file chosen again (after fixing it) is read again
    if (!picked) return;
    setFile(picked);
    setPreview(null);
    setDone(null);
    setMsg(null);
    setBusy("check");
    try {
      setPreview(await send<Preview>(`${base}/preview`, picked));
    } catch (err) {
      failed(err);
    } finally {
      setBusy(null);
    }
  }

  async function run() {
    if (!file) return;
    setBusy("import");
    setMsg(null);
    try {
      setDone(await send<Done>(base, file));
      setPreview(null);
      await onImported?.();
    } catch (err) {
      // the menu changed since the preview: show the rows that are wrong now
      if (err instanceof Refused && err.detail?.code === "IMPORT_ERRORS") setPreview(err.detail);
      else failed(err);
    } finally {
      setBusy(null);
    }
  }

  const s = preview?.summary;
  const bad = preview?.rows.filter((r) => r.errors.length) ?? [];
  const warn = preview?.rows.filter((r) => r.warnings.length) ?? [];
  const changes = s ? s.dishes_to_create + s.dishes_to_update : 0;
  const link = "inline-flex min-h-11 items-center rounded-pill border-[1.5px] border-line-strong bg-white px-4 py-1.5 text-label text-kohl hover:border-peacock hover:text-peacock";

  return (
    <section className="mt-5 min-w-0 rounded-card bg-white p-4 md:p-5" aria-labelledby={`${id}-title`} data-testid="web-menu-import">
      <h3 id={`${id}-title`} className="m-0 text-h3">{t("partner.import.open")}</h3>
      <p className="m-0 mt-2 max-w-measure text-body text-muted">{t("partner.import.intro")}</p>
      <div className="mt-3 flex flex-wrap gap-3">
        {(["xlsx", "csv"] as const).map((f) => (
          <a key={f} href={`${urls.core}${base}/template?format=${f}`} download={`menu-template.${f}`} className={link} data-testid={`import-template-${f}`}>
            {t(`partner.import.template_${f}`)}
          </a>
        ))}
      </div>
      <input ref={input} id={`${id}-file`} type="file" accept={ACCEPT} onChange={(e) => void choose(e)} className="sr-only" data-testid="import-file-input" />
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button type="button" size="lg" variant={preview ? "secondary" : "primary"} loading={busy === "check"} disabled={busy !== null}
          onClick={() => input.current?.click()} data-testid="import-choose">
          {t(file ? "partner.import.again" : "partner.import.choose")}
        </Button>
        {preview ? (
          <Button type="button" size="lg" loading={busy === "import"} disabled={!preview.ok || !changes || busy !== null}
            onClick={() => void run()} data-testid="import-run">{t("partner.import.run")}</Button>
        ) : null}
      </div>
      {file ? <p className="m-0 mt-2 break-all text-label" data-testid="import-file">{file.name}</p> : null}
      {msg ? <p role="alert" className="m-0 mt-3 text-label text-chili">{msg}</p> : null}
      {done ? (
        <p role="status" className="m-0 mt-3 text-h3 text-peacock-deep" data-testid="import-done">
          {t("partner.import.done", { created: done.dishes_created, updated: done.dishes_updated })}
        </p>
      ) : null}
      {s ? (
        <div className="mt-3 space-y-1" data-testid="import-summary">
          <p className="m-0 text-label">{t("partner.import.new", { count: s.dishes_to_create })}</p>
          <p className="m-0 text-label">{t("partner.import.updated", { count: s.dishes_to_update })}</p>
          <p className="m-0 text-small text-muted">{t("partner.import.same", { count: s.dishes_unchanged })}</p>
          {s.categories_to_create.length ? <p className="m-0 text-small text-muted [overflow-wrap:anywhere]">{t("partner.import.categories", { names: s.categories_to_create.join(", ") })}</p> : null}
          {preview?.ok && !changes ? <p className="m-0 text-label text-[#8A5A12]" data-testid="import-nothing">{t("partner.import.nothing")}</p> : null}
        </div>
      ) : null}
      {bad.length ? (
        <div className="mt-4" data-testid="import-errors">
          <p role="alert" className="m-0 text-label text-chili">{t("partner.import.errors", { count: bad.length })}</p>
          <ul className="m-0 mt-2 list-none space-y-2 p-0">
            {bad.slice(0, 100).map((r) => (
              <li key={r.row} data-testid={`import-row-${r.row}`} className="rounded-card bg-porcelain p-3">
                {r.errors.map((e, i) => (
                  <div key={i} className="[overflow-wrap:anywhere]">
                    <b className="block text-label">{t("partner.import.row", { row: r.row, column: e.column })}{r.dish ? ` · ${r.dish}` : ""}</b>
                    <span className="block text-body text-chili">{worded(t, e.code, e.params, e.message)}</span>
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {warn.length ? (
        <div className="mt-4" data-testid="import-warnings">
          <p className="m-0 text-label text-[#8A5A12]">{t("partner.import.warnings")}</p>
          <ul className="m-0 mt-1 list-none space-y-1 p-0">
            {warn.slice(0, 50).map((r) => (
              <li key={r.row} className="text-body [overflow-wrap:anywhere]">{r.dish}: {r.warnings.map((w) => worded(t, w.code, w.params, w.message)).join(", ")}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
