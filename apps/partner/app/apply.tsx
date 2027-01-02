// PartnerOnboarding.html: the partner application. Steps on the left (and
// your terms), the current step on the right: FSSAI licence, GST and bank,
// menu, then we check everything and switch the kitchen on.
import { Text, api, ApiError, field, LoadError, loadErrorText, Screen, space, type Translate, type, unwrap, useCountry, useI18n, useSession, size, touch } from "@bhojango/mobile-core";
import * as DocumentPicker from "expo-document-picker";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Linking, Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";

import { useKitchen, useLoad, type Application } from "../lib/data";
import { useLayout } from "../lib/layout";
import { Btn, color, Icon, radius, t, tone } from "../lib/ui";
import { uploadFile } from "../lib/upload";

type Step = Application["steps"][number];

// data-ok: English month abbreviations the licence date may be typed with ("31 Mar 2028"), besides 2028-03-31 and 31/03/2028.
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** "31 Mar 2028", "31/03/2028" or "2028-03-31" → ISO date (day first, as on the certificate). */
function parseDate(v: string): string | null {
  const s = v.trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  const num = s.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/);
  if (num) {
    const [, day = "", mon = "", year = ""] = num;
    return Number(mon) >= 1 && Number(mon) <= 12 ? `${year}-${mon.padStart(2, "0")}-${day.padStart(2, "0")}` : null;
  }
  const m = s.match(/^(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})$/);
  if (!m) return null;
  const [, day = "", name = "", year = ""] = m;
  const mon = MONTHS.indexOf(name.toLowerCase());
  return mon < 0 ? null : `${year}-${String(mon + 1).padStart(2, "0")}-${day.padStart(2, "0")}`;
}

/** An ISO date as the field shows it: 31/03/2028 (parseDate reads it back). */
function showDate(iso: string | null | undefined) {
  if (!iso) return "";
  const [y = "", m = "", d = ""] = iso.split("-");
  return `${d}/${m}/${y}`;
}

/**
 * A step's name and detail in the partner's language, from its key and status (the
 * API's words for a step the app doesn't know). Where the country's tax regime is GST
 * (Markets tax_regime) the licence and tax steps are the FSSAI licence and GST.
 */
function stepText(t: Translate, x: { key: string; title: string; detail: string; done: boolean }, gst: boolean) {
  const v = gst ? "gst" : "other";
  switch (x.key) {
    case "business":
      return { title: t("partner.apply.steps.business"), detail: t("partner.apply.steps.business_detail") };
    case "fssai":
      return { title: t(`partner.apply.steps.fssai_${v}`), detail: t(`partner.apply.steps.fssai_${v}_detail`) };
    case "gst_bank":
      return { title: t(`partner.apply.steps.tax_${v}`), detail: t(`partner.apply.steps.tax_${v}_detail`) };
    case "menu": {
      const n = /^(\d+)/.exec(x.detail)?.[1];
      return { title: t("partner.apply.steps.menu"), detail: n != null ? t("partner.apply.steps.menu_detail", { count: Number(n) }) : x.detail };
    }
    case "go_live":
      return { title: t("partner.apply.steps.go_live"), detail: x.done ? t("partner.apply.steps.go_live_done") : t("partner.apply.steps.go_live_detail") };
    default:
      return { title: x.title, detail: x.detail };
  }
}

/** R86: GST (FSSAI, GSTIN, PAN) or not follows the restaurant's own country, as the server's steps do; the account's market only until the kitchen is known. */
function useKitchenGst(app?: Application | null): boolean {
  const { country, countries } = useCountry();
  const code = useKitchen((s) => s.kitchen?.country);
  // the application says it (the server's Markets row for the restaurant's country): this server's Markets may not list that country
  if (app?.tax_regime) return app.tax_regime === "gst";
  return ((code && countries.find((c) => c.code === code)) || country)?.tax_regime === "gst";
}

export default function Apply() {
  const kitchen = useKitchen((s) => s.kitchen);
  const signOut = useSession((s) => s.signOut);
  const { t: tr } = useI18n();
  const { expanded, roomy } = useLayout();
  // R27: a tablet upright scrolls the whole page like a phone (the steps, then the step's form).
  const phone = !expanded;
  const narrow = !roomy;
  const id = kitchen?.id ?? "";
  const app = useLoad(async () => unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/application", { params: { path: { restaurant_id: id } } })), id);
  const [step, setStep] = useState<string | null>(null);
  const a = app.data;
  const gst = useKitchenGst(a);
  // R48 rehearsal: back from the menu editor, the menu step said "0 of at least 5 dishes" with 8 on the menu: reload on return.
  const seen = useRef(false);
  const reload = app.reload;
  useFocusEffect(useCallback(() => {
    if (seen.current) void reload();
    seen.current = true;
  }, [reload]));
  useEffect(() => {
    if (a?.status === "active") router.replace("/orders");
  }, [a?.status]);
  if (!kitchen) return null;
  const current = step ?? a?.current ?? "fssai";
  const idx = a ? a.steps.findIndex((x) => x.key === current) : 1;

  // R62: on a tablet the terms open the step panel (at the foot of the steps column they were cut by the screen's edge)
  const termsCard = (a?.commission_percent != null ? (
            <View style={[s.panel, { backgroundColor: color.peacockDeep, borderColor: color.peacockDeep }]} accessibilityLabel={tr("partner.apply.terms")}>
              <Text style={[type.label, { color: color.onPeacock }]}>{tr("partner.apply.terms")}</Text>
              <Text style={[type.display, { color: color.white }]}>{Number(a.commission_percent)}%</Text>
              <Text style={[type.small, { color: color.onPeacock }]}>
                {tr(Number(a.commission_percent) === 0 ? "partner.apply.terms_payout" : "partner.apply.terms_body")}
              </Text>
            </View>
          ) : null);
  return (
    <Screen style={{ flex: 1, backgroundColor: color.porcelain }}>
      <View style={[s.header, phone && { paddingHorizontal: space[4], paddingVertical: space[3] }]}>
        {/* R61: the title takes what the buttons leave, never less than 240: when they need the whole row (large text) they drop to the next line instead of squeezing the title to a letter a line */}
        <View style={{ flexGrow: 1, flexShrink: 1, flexBasis: size.rail, minWidth: size.rail }}>
          <Text accessibilityRole="header" style={t.h1}>{tr("partner.apply.title")}</Text>
          <Text style={t.muted}>{/* R63: each place once (an area named like its city is not said twice) */}
            {[a?.name ?? kitchen.name, a?.area, kitchen.city].filter((x, i, all) => x && all.findIndex((y) => y?.trim().toLowerCase() === x.trim().toLowerCase()) === i).join(" · ")}</Text>
        </View>
        <View style={{ flexDirection: "row", gap: space[2], flexWrap: "wrap", justifyContent: "flex-end" }}>
          <Btn testID="open-account" title={tr("partner.help.account")} onPress={() => router.push("/account")} />
          <Btn title={tr("partner.apply.save_exit")} onPress={async () => { await signOut(); router.replace("/sign-in"); }} />
        </View>
      </View>
      {/* R63: the whole page scrolls on a tablet too: two inner scrolls cut "Tablet and go live" and "Not done yet" at the
          cards' bottoms at 2.0. The cards grow with their text; nothing has a fixed height. */}
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space[3] }} keyboardShouldPersistTaps="handled">
      {/* R86: what the admin asked to fix (or why it was turned down), above the steps */}
      {a ? <Review app={a} onSent={async () => { await app.reload(); setStep(null); }} /> : null}
      <View style={phone ? { gap: space[3] } : { flexDirection: "row", alignItems: "flex-start", padding: narrow ? space[1] : space[3], gap: narrow ? space[4] : space[6] }}>
        <View style={phone ? { gap: space[4] } : { width: narrow ? size.rail : size.pane, gap: space[4] }}>
          <View style={s.panel} accessibilityLabel={tr("partner.apply.steps_label")}>
            <View style={s.between}>
              <Text style={t.label}>{tr("partner.apply.progress")}</Text>
              <Text style={t.muted}>{a ? tr("partner.apply.done_of", { done: a.done, total: a.total }) : ""}</Text>
            </View>
            {(a?.steps ?? []).map((x, i) => {
              const on = x.key === current;
              return (
                <Pressable key={x.key} accessibilityRole="button" accessibilityState={{ selected: on }} onPress={() => setStep(x.key)}
                  style={[s.step, on && { backgroundColor: color.peacockMist }]}>
                  {x.done ? (
                    <View style={[s.num, { backgroundColor: color.peacock, borderColor: color.peacock }]}><Icon name="check" size={size.iconXs} stroke={color.white} weight={3} /></View>
                  ) : (
                    <View style={[s.num, on && { borderColor: color.peacock }]}><Text maxFontSizeMultiplier={1.3} style={[type.label, { color: on ? color.peacock : color.muted }]}>{i + 1}</Text></View>
                  )}
                  <Text style={[type.label, { color: x.done || on ? color.kohl : color.muted, flexShrink: 1 }]}>{stepText(tr, x, gst).title}</Text>
                </Pressable>
              );
            })}
          </View>
          {phone ? termsCard : null}
        </View>
        <View style={[s.panel, { flex: phone ? undefined : 1, padding: phone ? space[4] : narrow ? space[5] : space[8], gap: space[4] }]}>
          {phone ? null : termsCard}
          {a ? (
            <>
              <Text style={[type.label, { color: color.peacock }]}>{tr("partner.apply.step_of", { n: idx + 1, total: a.total })}</Text>
              <StepBody app={a} stepKey={current} onSaved={async () => { const n = await app.reload(); setStep(n?.current ?? null); }} />
            </>
          ) : app.failure ? <LoadError error={app.failure} onRetry={app.reload} style={{ padding: 0 }} />
            : <ActivityIndicator accessibilityLabel={tr("common.loading")} color={color.peacock} />}
        </View>
      </View>
      </ScrollView>
    </Screen>
  );
}

/** R86: the admin's answer the owner must read: "fix this and send it again", or why the application was turned down. */
function Review({ app: a, onSent }: { app: Application; onSent: () => Promise<void> }) {
  const { t: tr } = useI18n();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const fix = a.status === "changes_requested";
  if (!fix && !(a.status === "suspended" && a.review_note)) return null;
  async function send() {
    setBusy(true);
    setMsg(null);
    try {
      unwrap(await api.core.POST("/api/v1/restaurants/{restaurant_id}/resubmit", { params: { path: { restaurant_id: a.restaurant_id } } }));
      await onSent();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    } finally {
      setBusy(false);
    }
  }
  return (
    <View testID="application-review" style={[s.panel, { marginBottom: space[3], gap: space[3], borderColor: fix ? tone.kesarInk : color.chili }]}>
      <Text accessibilityRole="header" style={t.big}>{tr(fix ? "partner.apply.fix_title" : "partner.apply.no_title")}</Text>
      {a.review_note ? <Text testID="review-note" style={t.body}>“{a.review_note}”</Text> : null}
      <Text style={t.muted}>{tr(fix ? "partner.apply.fix_hint" : "partner.apply.no_body")}</Text>
      {msg ? <Text accessibilityRole="alert" style={[type.small, { color: color.chili }]}>{msg}</Text> : null}
      {fix ? <Btn testID="send-again" title={tr("partner.apply.fix_send")} kind="primary" height={touch.primary} busy={busy} onPress={send} /> : null}
    </View>
  );
}

/** A phone scrolls the whole page (the steps, then the step's form); a tablet scrolls each column. */
function StepBody({ app: a, stepKey, onSaved }: { app: Application; stepKey: string; onSaved: () => Promise<void> }) {
  const { t: tr } = useI18n();
  const gst = useKitchenGst(a);
  const step = a.steps.find((x) => x.key === stepKey) as Step | undefined;
  if (!step) return null;
  const text = stepText(tr, step, gst);
  if (stepKey === "fssai" && a.food_permit) return <Permit app={a} permit={a.food_permit as unknown as FoodPermit} onSaved={onSaved} />;
  if (stepKey === "fssai") return <Fssai app={a} onSaved={onSaved} />;
  if (stepKey === "gst_bank") return <GstBank app={a} gst={gst} onSaved={onSaved} />;
  return (
    <>
      <Text style={t.big}>{text.title}</Text>
      <Text style={t.body}>{text.detail}</Text>
      {stepKey === "menu" ? <Text style={t.muted}>{tr("partner.apply.menu_note")}</Text> : null}
      {stepKey === "menu" ? <Btn testID="apply-open-menu" title={tr("partner.apply.open_menu")} kind="primary" onPress={() => router.push("/menu")} /> : null}
      {stepKey === "go_live" ? <Text style={t.muted}>{tr("partner.apply.go_live_note")}</Text> : null}
      <Text style={[type.label, { color: step.done ? color.peacock : tone.kesarInk }]}>{step.done ? tr("partner.apply.done") : tr("partner.apply.not_done")}</Text>
    </>
  );
}

function Fssai({ app: a, onSaved }: { app: Application; onSaved: () => Promise<void> }) {
  const kitchen = useKitchen((s) => s.kitchen)!;
  const { t: tr } = useI18n();
  const [num, setNum] = useState(a.fssai_number ? a.fssai_number.replace(/(\d{4})(\d{4})(\d{4})(\d{2})/, "$1 $2 $3 $4") : "");
  const [until, setUntil] = useState(showDate(a.fssai_expires_on));
  const [doc, setDoc] = useState<{ name: string; size: number; key: string | null } | null>(a.fssai_document ? { name: tr("partner.apply.licence_on_file"), size: 0, key: null } : null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const digits = num.replace(/\D/g, "");
  const date = parseDate(until);

  async function pick() {
    setMsg(null);
    const r = await DocumentPicker.getDocumentAsync({ type: ["application/pdf", "image/jpeg", "image/png"], copyToCacheDirectory: true });
    if (r.canceled || !r.assets[0]) return;
    const f = r.assets[0];
    setDoc({ name: f.name, size: f.size ?? 0, key: null });
    try {
      const { key } = await uploadFile(f.uri, f.mimeType ?? "application/pdf", "partner_document");
      setDoc({ name: f.name, size: f.size ?? 0, key });
    } catch (e) {
      setDoc(null);
      setMsg((!(e instanceof TypeError) && (e as Error).message) || tr("partner.upload.failed")); // never fetch's raw "Network request failed"
    }
  }

  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/licence", {
        params: { path: { restaurant_id: kitchen.id } },
        body: { fssai_number: digits, fssai_expires_on: date!, ...(doc?.key ? { document_key: doc.key } : {}) },
      }));
      await onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Text style={t.big}>{tr("partner.apply.fssai_title")}</Text>
      <Text style={t.body}>{tr("partner.apply.fssai_sub")}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[4] }}>
        <View style={{ flex: 1, minWidth: size.rail, gap: space[2] }}>
          <Text style={t.label}>{tr("partner.apply.licence_number")}</Text>
          <TextInput disableFullscreenUI testID="fssai-number" accessibilityLabel={tr("partner.apply.licence_number")} value={num} keyboardType="number-pad" maxLength={17}
            onChangeText={(v) => setNum(v.replace(/\D/g, "").slice(0, 14).replace(/(\d{4})(?=\d)/g, "$1 "))} style={[field.bodyLg, s.input]} />
          <Text style={t.muted}>{tr("partner.apply.licence_number_hint")}</Text>
        </View>
        <View style={{ flex: 1, minWidth: size.rail, gap: space[2] }}>
          <Text style={t.label}>{tr("partner.apply.valid_until")}</Text>
          <TextInput disableFullscreenUI testID="fssai-until" accessibilityLabel={tr("partner.apply.valid_until")} value={until} onChangeText={setUntil} placeholder={tr("partner.apply.date_hint")}
            placeholderTextColor={color.muted} style={[field.bodyLg, s.input]} />
          <Text style={t.muted}>{tr("partner.apply.remind")}</Text>
        </View>
      </View>
      <Text style={t.label}>{tr("partner.apply.licence_document")}</Text>
      {doc ? (
        <View style={s.file}>
          <View style={s.pdf}><Text style={[type.caption, { color: tone.reject }]}>{doc.name.toLowerCase().endsWith(".pdf") ? tr("partner.apply.pdf") : tr("partner.apply.img")}</Text></View>
          <View style={{ flex: 1 }}>
            <Text style={type.label}>{doc.name}</Text>
            <Text style={t.muted}>
              {[doc.size ? tr("partner.apply.megabytes", { size: (doc.size / 1048576).toFixed(1) }) : null,
                doc.key ? tr("partner.apply.uploaded_now") : doc.size ? tr("partner.apply.uploading") : tr("partner.apply.on_file")].filter(Boolean).join(" · ")}
            </Text>
          </View>
          <Btn title={tr("partner.apply.replace")} onPress={pick} />
        </View>
      ) : (
        <Pressable accessibilityRole="button" onPress={pick} style={[s.file, { borderStyle: "dashed", justifyContent: "center" }]}>
          <Icon name="doc" stroke={color.peacock} />
          <Text style={[type.label, { color: color.peacock }]}>{tr("partner.apply.upload_licence")}</Text>
        </Pressable>
      )}
      <View style={s.info}>
        <Icon name="info" size={size.icon} stroke={color.peacockDeep} />
        <Text style={[t.muted, { flex: 1, color: color.kohl }]}>{tr("partner.apply.fssai_check")}</Text>
      </View>
      {msg ? <Text style={[type.small, { color: color.chili }]}>{msg}</Text> : null}
      <View style={{ flexDirection: "row", gap: space[3], justifyContent: "flex-end" }}>
        <Btn testID="fssai-save" title={tr("partner.apply.save_continue")} kind="primary" height={touch.primary} busy={busy} disabled={digits.length !== 14 || !date} onPress={save} />
      </View>
    </>
  );
}

interface FoodPermit { number: string | null; expires_on: string | null; document: boolean; status: string | null; note: string | null }

/** R39: the US food permit from the health district: number, expiry date and the permit itself; an admin reviews it. */
function Permit({ permit, onSaved }: { app: Application; permit: FoodPermit; onSaved: () => Promise<void> }) {
  const kitchen = useKitchen((s) => s.kitchen)!;
  const { t: tr } = useI18n();
  const [num, setNum] = useState(permit.number ?? "");
  const [until, setUntil] = useState(showDate(permit.expires_on));
  const [doc, setDoc] = useState<{ name: string; size: number; key: string | null } | null>(permit.document ? { name: tr("partner.apply.permit_title"), size: 0, key: null } : null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const date = parseDate(until);

  async function pick() {
    setMsg(null);
    const r = await DocumentPicker.getDocumentAsync({ type: ["application/pdf", "image/jpeg", "image/png"], copyToCacheDirectory: true });
    if (r.canceled || !r.assets[0]) return;
    const f = r.assets[0];
    setDoc({ name: f.name, size: f.size ?? 0, key: null });
    try {
      const { key } = await uploadFile(f.uri, f.mimeType ?? "application/pdf", "partner_document");
      setDoc({ name: f.name, size: f.size ?? 0, key });
    } catch (e) {
      setDoc(null);
      setMsg((!(e instanceof TypeError) && (e as Error).message) || tr("partner.upload.failed"));
    }
  }

  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/food-permit", {
        params: { path: { restaurant_id: kitchen.id } },
        body: { number: num.trim(), expires_on: date!, ...(doc?.key ? { document_key: doc.key } : {}) },
      }));
      await onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    } finally {
      setBusy(false);
    }
  }

  const status = permit.status === "approved" && permit.expires_on ? tr("partner.apply.permit_approved", { date: showDate(permit.expires_on) })
    : permit.status === "rejected" ? tr("partner.apply.permit_rejected", { note: permit.note ?? "" })
      : permit.status === "pending" ? tr("partner.apply.permit_pending") : null;
  return (
    <>
      <Text style={t.big}>{tr("partner.apply.permit_title")}</Text>
      <Text style={t.body}>{tr("partner.apply.permit_sub")}</Text>
      {status ? <Text testID="permit-status" style={[type.label, { color: permit.status === "rejected" ? color.chili : color.peacock }]}>{status}</Text> : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[4] }}>
        <View style={{ flex: 1, minWidth: size.rail, gap: space[2] }}>
          <Text style={t.label}>{tr("partner.apply.permit_number")}</Text>
          <TextInput disableFullscreenUI testID="permit-number" accessibilityLabel={tr("partner.apply.permit_number")} value={num} maxLength={40}
            autoCapitalize="characters" onChangeText={setNum} style={[field.bodyLg, s.input]} />
          <Text style={t.muted}>{tr("partner.apply.permit_number_hint")}</Text>
        </View>
        <View style={{ flex: 1, minWidth: size.rail, gap: space[2] }}>
          <Text style={t.label}>{tr("partner.apply.permit_expires")}</Text>
          <TextInput disableFullscreenUI testID="permit-expires" accessibilityLabel={tr("partner.apply.permit_expires")} value={until} onChangeText={setUntil}
            placeholder={tr("partner.apply.date_hint")} placeholderTextColor={color.muted} style={[field.bodyLg, s.input]} />
        </View>
      </View>
      <Text style={t.label}>{tr("partner.apply.permit_document")}</Text>
      {doc ? (
        <View style={s.file}>
          <View style={s.pdf}><Text style={[type.caption, { color: tone.reject }]}>{doc.name.toLowerCase().endsWith(".pdf") ? tr("partner.apply.pdf") : tr("partner.apply.img")}</Text></View>
          <View style={{ flex: 1 }}>
            <Text style={type.label}>{doc.name}</Text>
            <Text style={t.muted}>{doc.key ? tr("partner.apply.uploaded_now") : doc.size ? tr("partner.apply.uploading") : tr("partner.apply.on_file")}</Text>
          </View>
          <Btn title={tr("partner.apply.replace")} onPress={pick} />
        </View>
      ) : (
        <Pressable accessibilityRole="button" testID="permit-upload" onPress={pick} style={[s.file, { borderStyle: "dashed", justifyContent: "center" }]}>
          <Icon name="doc" stroke={color.peacock} />
          <Text style={[type.label, { color: color.peacock }]}>{tr("partner.apply.permit_document")}</Text>
        </Pressable>
      )}
      <View style={s.info}>
        <Icon name="info" size={size.icon} stroke={color.peacockDeep} />
        <Text style={[t.muted, { flex: 1, color: color.kohl }]}>{tr("partner.apply.permit_check")}</Text>
      </View>
      {msg ? <Text style={[type.small, { color: color.chili }]}>{msg}</Text> : null}
      <View style={{ flexDirection: "row", gap: space[3], justifyContent: "flex-end" }}>
        <Btn testID="permit-save" title={tr("partner.apply.save_continue")} kind="primary" height={touch.primary} busy={busy}
          disabled={num.trim().length < 3 || !date || !doc} onPress={save} />
      </View>
    </>
  );
}

function GstBank({ app: a, gst, onSaved }: { app: Application; gst: boolean; onSaved: () => Promise<void> }) {
  const kitchen = useKitchen((s) => s.kitchen)!;
  const { t: tr } = useI18n();
  const [gstin, setGstin] = useState(a.gstin ?? "");
  // R49 (the R48 rehearsal's S20): a hint until the field is left; the error only for a GSTIN that's wrong then
  const [gstLeft, setGstLeft] = useState(false);
  const gstOk = /^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(gstin);
  // R49: the PAN (TDS under section 194-O, off until the accountant confirms)
  const [pan, setPan] = useState(a.pan ?? "");
  const panOk = /^[A-Z]{5}\d{4}[A-Z]$/.test(pan);
  async function savePan() {
    setBusy(true);
    setMsg(null);
    try {
      unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/pan", { params: { path: { restaurant_id: kitchen.id } }, body: { pan } }));
      await onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    } finally {
      setBusy(false);
    }
  }
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  async function saveGst() {
    setBusy(true);
    setMsg(null);
    try {
      unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/gst", { params: { path: { restaurant_id: kitchen.id } }, body: { gstin: gstin.toUpperCase() } }));
      await onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : tr("partner.apply.gstin_check"));
    } finally {
      setBusy(false);
    }
  }
  async function bank() {
    setMsg(null);
    try {
      const r = unwrap(await api.core.POST("/api/v1/finance/payout-accounts", { body: { payee_type: "restaurant", restaurant_id: kitchen.id } })) as { onboarding_url?: string | null };
      if (r.onboarding_url) await Linking.openURL(r.onboarding_url);
      await onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    }
  }
  return (
    <>
      {/* R86: GSTIN and PAN only where the restaurant's country uses GST (as the website): a US restaurant was asked for them */}
      <Text style={t.big}>{gst ? tr("partner.apply.gst_title") : tr("partner.apply.steps.tax_other")}</Text>
      <Text style={t.body}>{gst ? tr("partner.apply.gst_sub") : tr("partner.apply.steps.tax_other_detail")}</Text>
      {gst ? <>
      <Text style={t.label}>{tr("partner.apply.gstin")}</Text>
      <View style={{ flexDirection: "row", gap: space[3] }}>
        <TextInput disableFullscreenUI testID="gstin" accessibilityLabel={tr("partner.apply.gstin")} value={gstin} onChangeText={(v) => { setGstin(v.toUpperCase()); setGstLeft(false); }} onBlur={() => setGstLeft(true)} autoCapitalize="characters" maxLength={15}
          placeholder="36AABCU9603R1ZM" placeholderTextColor={color.muted} style={[field.bodyLg, s.input, { flex: 1 }]} />
        <Btn title={a.gstin ? tr("partner.apply.update") : tr("partner.apply.save_gstin")} height={touch.primary} busy={busy} disabled={gstin.length !== 15} onPress={saveGst} />
      </View>
      {gstLeft && gstin.length > 0 && !gstOk
        ? <Text testID="gstin-error" accessibilityRole="alert" style={[type.label, { color: color.chili }]}>{tr("partner.apply.gstin_check")}</Text>
        : <Text testID="gstin-hint" style={t.muted}>{tr("partner.apply.gstin_hint")}</Text>}
      <Text style={t.label}>{tr("partner.apply.pan")}</Text>
      <View style={{ flexDirection: "row", gap: space[3] }}>
        <TextInput disableFullscreenUI testID="pan" accessibilityLabel={tr("partner.apply.pan")} value={pan} onChangeText={(v) => setPan(v.toUpperCase())} autoCapitalize="characters" maxLength={10}
          placeholder="AABCU9603R" placeholderTextColor={color.muted} style={[field.bodyLg, s.input, { flex: 1 }]} />
        <Btn testID="pan-save" title={a.pan ? tr("partner.apply.update") : tr("partner.apply.save_pan")} height={touch.primary} busy={busy} disabled={!panOk} onPress={savePan} />
      </View>
      <Text style={t.muted}>{tr("partner.apply.pan_hint")}</Text>
      </> : null}
      <Text style={t.label}>{tr("partner.apply.bank")}</Text>
      <View style={s.file}>
        <View style={{ flex: 1 }}>
          <Text style={type.label}>
            {a.payout_account === "active" ? tr("partner.apply.bank_confirmed") : a.payout_account ? tr("partner.apply.bank_waiting") : tr("partner.apply.bank_none")}
          </Text>
          <Text style={t.muted}>{tr("partner.apply.bank_partner")}</Text>
        </View>
        {a.payout_account !== "active" ? <Btn title={a.payout_account ? tr("partner.apply.continue") : tr("partner.apply.add_bank")} kind="primary" onPress={bank} /> : null}
      </View>
      {msg ? <Text style={[type.small, { color: color.chili }]}>{msg}</Text> : null}
    </>
  );
}

const s = StyleSheet.create({
  header: { minHeight: size.thumb, paddingHorizontal: space[6], backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line, flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[4] },
  panel: { backgroundColor: color.white, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: space[5], gap: space[2] },
  between: { flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", columnGap: space[3], marginBottom: space[1] },
  step: { flexDirection: "row", alignItems: "center", gap: space[3], minHeight: touch.min, paddingHorizontal: space[3], borderRadius: space[3] },
  num: { minWidth: size.iconLg, minHeight: size.iconLg, paddingHorizontal: space[1], borderRadius: radius.pill, borderWidth: 2, borderColor: color.lineStrong, alignItems: "center", justifyContent: "center" },
  input: { minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong, paddingHorizontal: space[4] },
  file: { flexDirection: "row", alignItems: "center", gap: space[3], padding: space[4], borderRadius: radius.card, borderWidth: 1.5, borderColor: color.line },
  pdf: { width: size.avatar, height: touch.min, borderRadius: radius.chip, backgroundColor: color.chiliTint, alignItems: "center", justifyContent: "center" },
  info: { flexDirection: "row", gap: space[3], padding: space[4], borderRadius: radius.card, backgroundColor: color.peacockMist },
});
