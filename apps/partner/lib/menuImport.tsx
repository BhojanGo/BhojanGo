// R86: the menu from a file. Get the template (the browser saves it), choose a CSV or Excel file, see what it
// would change and which rows are wrong, then Import. Nothing is saved before Import; the same file again changes
// nothing (dishes are matched by name).
import { Text, ApiError, errorMessage, postForm, space, type, urls, useI18n, useSession, type Translate } from "@bhojango/mobile-core";
import * as DocumentPicker from "expo-document-picker";
import { useState } from "react";
import { Linking, View } from "react-native";

import { Sheet } from "./menuEdit";
import { Btn, color, t, tone } from "./ui";

type Issue = { column: string; code: string; params: Record<string, string>; message: string };
type Preview = {
  ok: boolean;
  summary: { total_rows: number; rows_with_errors: number; categories_to_create: string[]; dishes_to_create: number; dishes_to_update: number; dishes_unchanged: number };
  rows: { row: number; dish: string; errors: Issue[]; warnings: Issue[] }[];
};
type Done = { categories_created: number; dishes_created: number; dishes_updated: number; dishes_unchanged: number };
type Picked = { uri: string; name: string; type: string };

const TYPES = ["text/csv", "text/comma-separated-values", "application/csv", "text/plain", "application/vnd.ms-excel",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/octet-stream"];

/** The API's message in the app's language when it has one for the code, else the API's English. */
function worded(tr: Translate, code: string, params: Record<string, string>, fallback: string): string {
  const key = `partner.import.err.${code}`;
  const out = tr(key, params);
  return out === key ? fallback : out;
}

/** One multipart POST (React Native's XMLHttpRequest: see mobile-core upload.ts). */
async function send<T>(path: string, file: Picked): Promise<T> {
  const post = (token: string | null) => {
    const form = new FormData();
    form.append("file", file as unknown as Blob);
    return postForm(`${urls.core}${path}`, form, token);
  };
  let res = await post(useSession.getState().accessToken);
  if (res.status === 401) res = await post(await useSession.getState().refresh());
  let body: unknown = null;
  try {
    body = JSON.parse(res.text);
  } catch {
    body = null;
  }
  if (res.status < 200 || res.status >= 300) {
    throw new ApiError(res.status, errorMessage(body, ""), (body as { detail?: { code?: string } } | null)?.detail?.code, body);
  }
  return body as T;
}

export function MenuImport({ rid, onClose, onImported }: { rid: string; onClose: () => void; onImported: () => Promise<void> }) {
  const { t: tr } = useI18n();
  const [file, setFile] = useState<Picked | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [busy, setBusy] = useState<"check" | "import" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const base = `/api/v1/restaurants/${rid}/menu/import`;

  const failed = (e: unknown) => setMsg(e instanceof ApiError ? worded(tr, e.code ?? "", {}, e.message || tr("partner.import.failed")) : tr("partner.import.failed"));

  async function choose() {
    const picked = await DocumentPicker.getDocumentAsync({ type: TYPES, copyToCacheDirectory: true });
    const a = picked.canceled ? null : picked.assets[0];
    if (!a) return;
    const chosen = { uri: a.uri, name: a.name || "menu.csv", type: a.mimeType ?? "application/octet-stream" };
    setFile(chosen);
    setPreview(null);
    setDone(null);
    setMsg(null);
    setBusy("check");
    try {
      setPreview(await send<Preview>(`${base}/preview`, chosen));
    } catch (e) {
      failed(e);
    } finally {
      setBusy(null);
    }
  }

  async function run() {
    if (!file) return;
    setBusy("import");
    setMsg(null);
    try {
      const res = await send<Done>(base, file);
      setDone(res);
      setPreview(null);
      await onImported();
    } catch (e) {
      // the menu changed since the preview: show the rows that are wrong now
      const d = e instanceof ApiError ? (e.body as { detail?: Preview & { code?: string } } | undefined)?.detail : undefined;
      if (d?.code === "IMPORT_ERRORS") setPreview(d);
      else failed(e);
    } finally {
      setBusy(null);
    }
  }

  const s = preview?.summary;
  const bad = preview?.rows.filter((r) => r.errors.length) ?? [];
  const warn = preview?.rows.filter((r) => r.warnings.length) ?? [];
  const changes = s ? s.dishes_to_create + s.dishes_to_update : 0;

  return (
    <Sheet testID="menu-import" title={tr("partner.import.open")} onClose={onClose} msg={msg}
      footer={<>
        <Btn testID="import-choose" title={tr(file ? "partner.import.again" : "partner.import.choose")} kind={preview ? "outline" : "primary"}
          busy={busy === "check"} disabled={busy !== null} onPress={() => void choose().catch(failed)} />
        {preview ? <Btn testID="import-run" title={tr("partner.import.run")} kind="primary" busy={busy === "import"}
          disabled={!preview.ok || !changes || busy !== null} onPress={() => void run()} /> : null}
      </>}>
      <Text style={t.muted}>{tr("partner.import.intro")}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[3] }}>
        {(["xlsx", "csv"] as const).map((f) => (
          <Btn key={f} testID={`import-template-${f}`} title={tr(`partner.import.template_${f}`)}
            onPress={() => void Linking.openURL(`${urls.core}${base}/template?format=${f}`).catch(failed)} />
        ))}
      </View>
      {file ? <Text testID="import-file" style={type.label}>{file.name}</Text> : null}
      {done ? (
        <Text testID="import-done" accessibilityRole="alert" accessibilityLiveRegion="polite" style={[type.h3, { color: color.peacockDeep }]}>
          {tr("partner.import.done", { created: done.dishes_created, updated: done.dishes_updated })}
        </Text>
      ) : null}
      {s ? (
        <View testID="import-summary" style={{ gap: space[1] }}>
          <Text style={type.label}>{tr("partner.import.new", { count: s.dishes_to_create })}</Text>
          <Text style={type.label}>{tr("partner.import.updated", { count: s.dishes_to_update })}</Text>
          <Text style={t.muted}>{tr("partner.import.same", { count: s.dishes_unchanged })}</Text>
          {s.categories_to_create.length ? <Text style={t.muted}>{tr("partner.import.categories", { names: s.categories_to_create.join(", ") })}</Text> : null}
          {preview.ok && !changes ? <Text style={[type.label, { color: tone.kesarInk }]}>{tr("partner.import.nothing")}</Text> : null}
        </View>
      ) : null}
      {bad.length ? (
        <View testID="import-errors" style={{ gap: space[3] }}>
          <Text accessibilityRole="alert" style={[type.label, { color: color.chili }]}>{tr("partner.import.errors", { count: bad.length })}</Text>
          {bad.slice(0, 100).map((r) => (
            <View key={r.row} testID={`import-row-${r.row}`} style={{ gap: space[1] }}>
              {r.errors.map((e, i) => (
                <View key={i}>
                  <Text style={type.label}>{tr("partner.import.row", { row: r.row, column: e.column })}{r.dish ? ` · ${r.dish}` : ""}</Text>
                  <Text style={[t.body, { color: color.chili }]}>{worded(tr, e.code, e.params, e.message)}</Text>
                </View>
              ))}
            </View>
          ))}
        </View>
      ) : null}
      {warn.length ? (
        <View testID="import-warnings" style={{ gap: space[1] }}>
          <Text style={[type.label, { color: tone.kesarInk }]}>{tr("partner.import.warnings")}</Text>
          {warn.slice(0, 50).map((r) => (
            <Text key={r.row} style={t.body}>
              {r.dish}: {r.warnings.map((w) => worded(tr, w.code, w.params, w.message)).join(", ")}
            </Text>
          ))}
        </View>
      ) : null}
    </Sheet>
  );
}
