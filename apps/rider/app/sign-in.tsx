// Delivery partners sign in with their phone and a code by SMS (first), or their email
// (round 8, D5); dark, like the rest of the app.
import { Text,
  codeSendErrorText,
  EmailSignIn,
  errorMessage,
  field,
  LanguagePill,
  LoadError,
  PhoneCountryButton,
  usePhoneRowStyle,
  phoneExample,
  phonePlaceholder,
  reformatPhone,
  Screen,
  SignInLegal,
  SignInWays,
  toE164,
  type,
  type SignInWay,
  typePhone,
  useCountry,
  useI18n,
  useSignInCountry,
  useScrollToAnchorOnKeyboard,
  useSession,
  useUsableHeight,
} from "@bhojango/mobile-core";
import { router } from "expo-router";
import "../lib/signin-position";
import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";

import { RiderMark } from "../lib/icons";
import { night, radius, space, formColumn, ui, touch } from "../lib/theme";

export default function SignIn() {
  // R64: the phone field and Send code (the input block) always sit above the keyboard; the hero scrolls away when short of room
  const { ref: scroll, onScrollLayout, anchorRef, keepRef, relayout } = useScrollToAnchorOnKeyboard();
  // R81: the usable height (no system bars; Android 15's window height counts them): 736 = the 760 dp window less the status bar
  const short = useUsableHeight() < 736;
  const phoneRow = usePhoneRowStyle();
  const sendCode = useSession((s) => s.sendCode);
  const signOut = useSession((s) => s.signOut);
  // Spec 03: the countries are markets.json's; the phone country picks the server.
  const { country, pick } = useSignInCountry();
  // R62: market words ("Phone number" / "Mobile number") follow the number's country, as the country code beside it does
  const { t } = useI18n({ market: country?.code });
  const [way, setWay] = useState<SignInWay>("phone");
  // The phone number's country code (not a site country: there is none to choose): Markets' countries, from the detected one.
  const { countries, error: marketsDown, failure, reload } = useCountry();
  // R9: no countries (the API can't be reached): the error state and Retry, never a form that can't send.
  const unreachable = marketsDown && !countries.length;
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const digits = number.replace(/\D/g, "");
  const ok = !!country && digits.length >= 6 && digits.length <= 15 && !busy;

  async function send() {
    if (!country) return;
    setBusy(true);
    setError(null);
    const phone = toE164(number, country.code);  // R38: a real number, as E.164
    if (!phone) {
      setError(t("common.phone_invalid", { example: phoneExample(country.code) }));
      setBusy(false);
      return;
    }
    try {
      // a wrong_country answer may have moved it to the number's country: the code is checked there
      const sentTo = await sendCode(phone, country.code);
      router.push({ pathname: "/code", params: { phone, country: sentTo } });
    } catch (e) {
      setError(codeSendErrorText(e, t, errorMessage((e as { body?: unknown }).body, t("rider.sign_in.send_failed")), country.code));
    } finally {
      setBusy(false);
    }
  }

  // Signed in by email: a new account signs up to deliver; only delivery accounts get in.
  async function signedIn() {
    const role = useSession.getState().user?.role;
    if (role === "customer") {
      router.replace("/join");
      return;
    }
    if (role !== "driver") {
      await signOut();
      setError(t("rider.code.wrong_account_email"));
      return;
    }
    router.replace("/drive");
  }

  return (
    <Screen testID="sign-in-screen" style={ui.screen}>
      <View style={{ flex: 1 }}>{/* R64: the app root pads itself for the keyboard on iOS too (WithKeyboardInset) */}
      {/* R61: the brand row and language pill stay put; only the form scrolls (the keyboard used to slide them half under the top) */}
      <View style={[styles.brand, styles.brandBar]}>
        <RiderMark />
        <Text style={[ui.bold, { flex: 1 }]}>{t("rider.brand")}</Text>
        <LanguagePill tone="dark" />
      </View>
      <ScrollView ref={scroll} onLayout={onScrollLayout} contentContainerStyle={[formColumn, styles.body]} keyboardShouldPersistTaps="handled">
        {/* R66: on a short window (a small phone, a tablet on its side) the hero sits close under the brand so Send code is in view */}
        {/* R81: the hero and the switch are whole blocks: the keyboard scroll never leaves one half under the brand bar */}
        <View collapsable={false} ref={keepRef("hero")}><Text accessibilityRole="header" style={[ui.display, { marginTop: short ? space[2] : space[12] }]}>{t("rider.sign_in.hero")}</Text></View>
        <View collapsable={false} ref={keepRef("sub")}><Text style={[ui.body, { color: night.muted, marginTop: space[3] }]}>{t("rider.sign_in.sub")}</Text></View>
        <View style={{ flex: 1, minHeight: space[6] }} />
        {unreachable ? <LoadError error={failure} onRetry={reload} tone="dark" /> : null}
        {unreachable ? null : <View collapsable={false} ref={keepRef("ways")}><SignInWays value={way} onChange={(w) => { setWay(w); setError(null); }} tone="dark" /></View>}
        <View collapsable={false} ref={anchorRef} onLayout={relayout} style={{ gap: space[3] }}>
          {unreachable ? null : way === "email" ? (
            <>
              <EmailSignIn country={country?.code ?? null} onSignedIn={() => void signedIn()} tone="dark" buttonVariant="rider" />
              {error ? <Text accessibilityRole="alert" style={[type.small, { color: night.sosText }]}>{error}</Text> : null}
            </>
          ) : (
          <>
          <Text style={ui.bold}>{t("rider.sign_in.mobile")}</Text>
          <View style={[styles.phone, phoneRow.row]}>
            <PhoneCountryButton tone="dark" value={country} onChange={(c) => { pick(c); setNumber((n) => reformatPhone(n, c?.code)); }} style={styles.cc} />
            <TextInput
              testID="phone"
              accessibilityLabel={t("rider.sign_in.mobile")}
              value={number}
              onChangeText={(v) => setNumber((n) => typePhone(n, v, country?.code))}
              keyboardType="phone-pad"
              placeholder={phonePlaceholder(country?.code)}
              placeholderTextColor={night.muted}
              maxLength={20}
              style={[field.bodyLg, styles.number, phoneRow.field]}
            />
          </View>
          {error ? <Text style={[type.small, { color: night.sosText }]}>{error}</Text> : null}
          <Pressable testID="send-code" accessibilityRole="button" accessibilityState={{ disabled: !ok }} disabled={!ok} onPress={send}
            style={[ui.cta, { opacity: ok ? 1 : 0.5 }]}>
            <Text style={ui.ctaText}>{busy ? t("rider.sign_in.sending") : t("rider.sign_in.send")}</Text>
          </Pressable>
          </>
          )}
        </View>
        {/* R80 (small phone, text 2.0): the hint sits outside the input block; in it the block was taller than the room above the
            keyboard, the view scrolled to the field alone and the country code (+1) went under the brand bar */}
        {unreachable || way === "email" ? null : <Text style={[ui.muted, { textAlign: "center", marginTop: space[3] }]}>{t("rider.sign_in.hint")}</Text>}
        {/* R20: the Terms and Privacy policy of the phone number's country, on the website. */}
        {unreachable ? null : <SignInLegal tone="dark" country={country?.code} />}
      </ScrollView>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  body: { flexGrow: 1, padding: space[5], gap: space[3] },
  brandBar: { paddingHorizontal: space[5], paddingTop: space[5] },
  brand: { flexDirection: "row", alignItems: "center", gap: space[2], minHeight: touch.min },
  phone: { flexDirection: "row", gap: space[2] },
  cc: {
    minHeight: touch.primary, paddingHorizontal: space[4], borderRadius: radius.card, borderWidth: 1.5, borderColor: night.lineStrong,
    justifyContent: "center", backgroundColor: night.surface,
  },
  number: {
    flex: 1, minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: night.lineStrong, paddingHorizontal: space[4],
    letterSpacing: 0.5, color: night.text, backgroundColor: night.surface,
  },
});
