// Round 8, D5: the apps' sign-in has two equal ways in, Phone and Email.
//   SignInWays   the two tabs (BhojanGo: Phone first; Kitchen: Email first; Delivery: Phone first)
//   EmailSignIn  email + password; "Email me a code instead"; "Forgot password?" (a link by
//                email that opens the website); a new account: a password (10+ characters),
//                then the 6-digit code from the email
// The API never says whether an email has an account, so neither do these screens.
import { ApiError } from "@bhojango/api-client";
import { phoneExample } from "@bhojango/i18n";
import { useEffect, useRef, useState } from "react";
import { Pressable, StyleSheet, TextInput, View } from "react-native";

import { useI18n, type Translate } from "../i18n";
import { AdminAccountError, emailAuth, type CountryChoice } from "../session";
import { Button, Input } from "./components";
import { color, dark, radius, space, touch } from "./theme";
import { CONTROL_FONT_SCALE, field, type } from "./type";
import { Text } from "./text";

export type Way = "phone" | "email";
export type Tone = "light" | "dark";

export function SignInWays({ value, onChange, order = ["phone", "email"], tone = "light" }: {
  value: Way;
  onChange: (w: Way) => void;
  /** Which tab comes first (the app's usual way in); both look the same. */
  order?: Way[];
  tone?: Tone;
}) {
  const { t } = useI18n();
  const d = tone === "dark";
  return (
    <View accessibilityRole="tablist" accessibilityLabel={t("auth.ways_label")} style={[s.ways, d && { backgroundColor: dark.raised }]}>
      {order.map((w) => {
        const on = w === value;
        return (
          <Pressable
            key={w}
            testID={`way-${w}`}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
            onPress={() => onChange(w)}
            style={[s.way, on && (d ? { backgroundColor: dark.surface } : s.wayOn)]}
          >
            <Text style={[type.label, { color: on ? (d ? dark.link : color.peacock) : d ? dark.muted : color.muted }]}>
              {t(w === "phone" ? "auth.tab_phone" : "auth.tab_email")}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** "28 s", "12 min", "3 h" in the app's language. */
export function waitText(seconds: number, t: Translate): string {
  if (seconds < 120) return t("auth.wait_seconds", { n: Math.max(1, Math.round(seconds)) });
  if (seconds < 7200) return t("auth.wait_minutes", { n: Math.ceil(seconds / 60) });
  return t("auth.wait_hours", { n: Math.ceil(seconds / 3600) });
}

/** A failed "send a code": too many codes for this number or email (and how long to wait),
 * the SMS/email provider down, else ``fallback``. */
export function codeSendErrorText(err: unknown, t: Translate, fallback: string, country?: string | null): string {
  const code = err instanceof ApiError ? err.code : undefined;
  if (code === "wrong_country") return t("auth.err_wrong_country");
  if (code === "PHONE_INVALID") return t("common.phone_invalid", { example: phoneExample(country) });  // R38
  if (code === "TOO_MANY_CODES" || code === "SEND_FAILED" || (err instanceof ApiError && err.status === 429)) return authErrorText(err, t);
  return fallback;
}

/** The API's answer in the person's words (never a raw message or a stack trace). */
export function authErrorText(err: unknown, t: Translate): string {
  if (err instanceof AdminAccountError) return t("auth.err_admin");
  const code = err instanceof ApiError ? err.code : undefined;
  const detail = err instanceof ApiError ? (err.body as { detail?: { retry_after?: number; message?: string } } | undefined)?.detail : undefined;
  const retry = detail?.retry_after;
  switch (code) {
    case "wrong_country": return t("auth.err_wrong_country");
    case "INVALID_CREDENTIALS": return t("auth.err_invalid");
    case "ACCOUNT_LOCKED": return t("auth.err_locked", { minutes: Math.max(1, Math.ceil((retry ?? 900) / 60)) });
    case "PASSWORD_TOO_SHORT": return t("auth.err_too_short");
    case "PASSWORD_TOO_LONG": return t("auth.err_too_long");
    case "PASSWORD_LIKE_EMAIL": return t("auth.err_like_email");
    case "PASSWORD_BREACHED": return t("auth.err_breached");
    case "CODE_INVALID": return t("auth.err_code");
    case "TOO_MANY_CODES":
      return t(detail?.message?.includes("email") ? "auth.err_too_many_codes_email" : "auth.err_too_many_codes", { time: waitText(retry ?? 30, t) });
    case "SEND_FAILED": return t("auth.err_send_failed");
    case "ACCOUNT_INACTIVE": return t("auth.err_inactive");
    default:
      if (err instanceof ApiError && err.status === 429) return t("auth.err_too_many");
      return t("auth.err_generic");
  }
}

const looksLikeEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim());
type Mode = "signin" | "create" | "code" | "link-sent" | "country";
const WAIT = 30;
const clock = () => Date.now();

export function EmailSignIn({ country, onSignedIn, tone = "light", buttonVariant = "primary" }: {
  /** The Markets country a new account belongs to (the detected one). */
  country: string | null;
  onSignedIn: () => void;
  tone?: Tone;
  buttonVariant?: "primary" | "rider";
}) {
  const { t } = useI18n();
  const d = tone === "dark";
  const [mode, setMode] = useState<Mode>("signin");
  const [from, setFrom] = useState<"signin" | "create">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [shown, setShown] = useState(false);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sentAt, setSentAt] = useState(0);
  // R74: the email has an account in more than one country (each country's accounts are on its own server)
  const [choice, setChoice] = useState<CountryChoice | null>(null);
  const [pendingIn, setPendingIn] = useState<string | null>(null); // the country whose server has the new account pending
  const [maybe, setMaybe] = useState(false); // a country's server didn't answer: the code or link may not come
  // The country question left any way but a pick (Android back, the screen closed): the sessions it opened are ended.
  const open = useRef<CountryChoice | null>(null);
  useEffect(() => () => void open.current?.cancel(), []);
  const [now, setNow] = useState(clock);
  const wait = Math.max(0, WAIT - Math.floor(Math.max(0, now - sentAt) / 1000));
  const muted = d ? dark.muted : color.muted;
  const ink = d ? dark.text : color.kohl;
  const linkColor = d ? dark.link : color.peacock;
  const errorColor = d ? dark.danger : color.chili;

  useEffect(() => {
    if (mode !== "code") return;
    const id = setInterval(() => setNow(clock()), 1000);
    return () => clearInterval(id);
  }, [mode]);

  async function run(work: () => Promise<void>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (e) {
      setError(authErrorText(e, t));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const go = (m: Mode) => {
    setError(null);
    setMode(m);
  };

  async function signIn() {
    if (!looksLikeEmail(email)) return setError(t("auth.err_email"));
    if (!password) return setError(t("auth.err_password_missing"));
    await signedInOrAsk(() => emailAuth.signIn(email.trim(), password));
  }

  /** A sign-in answered on every country's server: signed in, or (accounts in more than one) the country question. */
  async function signedInOrAsk(attempt: () => Promise<CountryChoice | null>): Promise<boolean> {
    let asked: CountryChoice | null = null;
    const ok = await run(async () => { asked = await attempt(); });
    if (!ok) return false;
    if (asked) {
      open.current = asked;
      setChoice(asked);
      go("country");
    } else onSignedIn();
    return true;
  }

  async function pick(code: string) {
    const c = choice;
    if (!c) return;
    open.current = null; // from here a closed screen must not end the session being picked
    if (await run(() => c.pick(code))) onSignedIn();
    else open.current = c;
  }

  function notNow() {
    void choice?.cancel();
    open.current = null;
    setChoice(null);
    go("signin");
  }

  async function create() {
    if (!looksLikeEmail(email)) return setError(t("auth.err_email"));
    if (password.length < 10) return setError(t("auth.err_too_short"));
    if (!country) return setError(t("auth.err_generic"));
    if (await run(async () => setPendingIn(await emailAuth.signUp(email.trim(), password, country)))) {
      setMaybe(false);
      setFrom("create");
      setSentAt(clock());
      setCode("");
      go("code");
    }
  }

  async function askForCode() {
    if (!looksLikeEmail(email)) return setError(t("auth.err_email"));
    if (await run(async () => setMaybe((await emailAuth.sendCode(email.trim())).maybe))) {
      setFrom("signin");
      setSentAt(clock());
      setCode("");
      go("code");
    }
  }

  async function resend() {
    const again = from === "create"
      ? async () => setPendingIn(await emailAuth.signUp(email.trim(), password, country ?? ""))
      : async () => setMaybe((await emailAuth.sendCode(email.trim())).maybe);
    if (await run(again)) {
      setSentAt(clock());
      setCode("");
    }
  }

  async function verify() {
    if (code.length !== 6) return;
    if (!(await signedInOrAsk(() => emailAuth.verify(email.trim(), code, from === "create" ? pendingIn ?? country ?? undefined : undefined)))) setCode("");
  }

  async function forgot() {
    if (!looksLikeEmail(email)) return setError(t("auth.err_email"));
    if (await run(async () => setMaybe((await emailAuth.forgot(email.trim())).maybe))) go("link-sent");
  }

  const link = (label: string, onPress: () => void, testID?: string) => (
    <Pressable testID={testID} accessibilityRole="button" onPress={onPress} disabled={busy} hitSlop={8} style={s.link}>
      <Text style={[type.label, { color: linkColor }]}>{label}</Text>
    </Pressable>
  );
  const errorLine = error ? <Text accessibilityLiveRegion="polite" accessibilityRole="alert" style={[type.small, { color: errorColor }]}>{error}</Text> : null;
  const emailInput = (
    <Input testID="email" dark={d} label={t("auth.email")} value={email} onChangeText={setEmail} keyboardType="email-address"
      autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="emailAddress" returnKeyType="next" />
  );

  if (mode === "country" && choice) {
    return (
      <View style={s.stack}>
        <Text accessibilityRole="header" style={[type.h3, { color: ink }]}>{t("auth.which_country_heading")}</Text>
        <Text style={[type.body, { color: muted }]}>{t("auth.which_country", { email: email.trim() })}</Text>
        {choice.countries.map((c) => (
          <Button key={c.code} testID={`country-${c.code}`} title={c.name} variant={buttonVariant} size="lg" block
            disabled={busy} onPress={() => void pick(c.code)} />
        ))}
        {errorLine}
        {link(t("auth.back_to_sign_in"), notNow, "back-to-sign-in")}
      </View>
    );
  }

  if (mode === "link-sent") {
    return (
      <View style={s.stack}>
        <Text accessibilityRole="header" style={[type.h3, { color: ink }]}>{t("auth.link_sent_heading")}</Text>
        <Text style={[type.body, { color: muted }]}>{t("auth.link_sent", { email: email.trim() })}</Text>
        <Text style={[type.small, { color: muted }]}>{t("auth.check_spam")}</Text>
        {maybe ? <Text style={[type.small, { color: errorColor }]}>{t("auth.maybe_not_sent")}</Text> : null}
        {link(t("auth.back_to_sign_in"), () => go("signin"), "back-to-sign-in")}
      </View>
    );
  }

  if (mode === "code") {
    return (
      <View style={s.stack}>
        {link(`← ${t("auth.use_other_email")}`, () => go(from))}
        <Text accessibilityRole="header" style={[type.h3, { color: ink }]}>{t("auth.code_heading")}</Text>
        <Text style={[type.body, { color: muted }]}>{t("auth.code_sent", { email: email.trim() })}</Text>
        {maybe ? <Text style={[type.small, { color: errorColor }]}>{t("auth.maybe_not_sent")}</Text> : null}
        <Text style={[type.label, { color: ink }]}>{t("auth.code_label")}</Text>
        <TextInput
          testID="email-code"
          accessibilityLabel={t("auth.code_label")}
          value={code}
          onChangeText={(v) => setCode(v.replace(/\D/g, "").slice(0, 6))}
          keyboardType="number-pad"
          textContentType="oneTimeCode"
          autoComplete="one-time-code"
          maxLength={6}
          autoFocus
          style={[field.bodyLg, s.code, d && { backgroundColor: dark.raised, borderColor: dark.fieldBorder, color: dark.text }]}
        />
        <Text style={[type.small, { color: muted }]}>
          {t("auth.check_spam")} {wait > 0 ? t("signin.resend_in", { time: `0:${String(wait).padStart(2, "0")}` }) : ""}
        </Text>
        {wait === 0 ? link(t("auth.resend"), () => void resend()) : null}
        {errorLine}
        <Button testID="email-verify" title={busy ? t("auth.verifying") : t("auth.verify")} variant={buttonVariant} size="lg" block
          loading={busy} disabled={code.length !== 6} onPress={() => void verify()} />
      </View>
    );
  }

  const creating = mode === "create";
  return (
    <View style={s.stack}>
      {creating ? <Text accessibilityRole="header" style={[type.h3, { color: ink }]}>{t("auth.create_heading")}</Text> : null}
      {emailInput}
      <Input testID="password" dark={d} label={creating ? t("auth.create_password") : t("auth.password")} value={password}
        onChangeText={setPassword} secureTextEntry={!shown} autoCapitalize="none" autoCorrect={false}
        autoComplete={creating ? "new-password" : "current-password"} textContentType={creating ? "newPassword" : "password"}
        hint={creating ? t("auth.password_hint") : undefined} maxLength={128}
        trailing={
          <Pressable accessibilityRole="button" accessibilityLabel={shown ? t("auth.hide") : t("auth.show")} onPress={() => setShown((v) => !v)}
            hitSlop={8} style={s.show}>
            <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: linkColor }]}>{shown ? t("auth.hide") : t("auth.show")}</Text>
          </Pressable>
        } />
      {!creating ? (
        <View style={s.row}>
          {link(t("auth.email_code_instead"), () => void askForCode(), "email-code-instead")}
          {link(t("auth.forgot"), () => void forgot(), "forgot-password")}
        </View>
      ) : null}
      {errorLine}
      <Button testID={creating ? "create-account" : "email-sign-in"} title={creating ? (busy ? t("auth.creating") : t("auth.create")) : busy ? t("auth.signing_in") : t("auth.sign_in")}
        variant={buttonVariant} size="lg" block loading={busy} onPress={() => void (creating ? create() : signIn())} />
      <View style={s.row}>
        <Text style={[type.small, { color: muted }]}>{creating ? t("auth.have_account") : t("auth.new_here")}</Text>
        {link(creating ? t("auth.sign_in") : t("auth.create_account"), () => go(creating ? "signin" : "create"), creating ? "to-sign-in" : "to-create")}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  ways: { flexDirection: "row", gap: space[1], padding: space[1], borderRadius: radius.pill, backgroundColor: color.line },
  // One segmented control, like the website: the chosen way is a white pill with peacock text and a
  // soft shadow; no border of its own (R77: a border read as a box inside the box).
  way: { flex: 1, minHeight: touch.min, alignItems: "center", justifyContent: "center", borderRadius: radius.pill },
  wayOn: { backgroundColor: color.white, shadowColor: color.kohl, shadowOpacity: 0.12, shadowRadius: 3, shadowOffset: { width: 0, height: 1 }, elevation: 1 },
  stack: { gap: space[3] },
  row: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: space[3] },
  link: { minHeight: touch.min, justifyContent: "center" },
  show: { minHeight: touch.min, minWidth: touch.min, justifyContent: "center", alignItems: "center", paddingHorizontal: space[2] },
  code: {
    minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.fieldBorder, paddingHorizontal: space[4],
    letterSpacing: 8, color: color.kohl, backgroundColor: color.white,
  },
});
