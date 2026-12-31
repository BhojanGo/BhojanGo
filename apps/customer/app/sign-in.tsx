// CustomerSignIn.html: Phone and Email as two equal ways in (round 8, D5). Phone: a code by
// SMS, no password. Email: a password, an email code, or a new account (EmailSignIn).
import { Text,
  Button,
  codeSendErrorText,
  color,
  EmailSignIn,
  errorMessage,
  field,
  LanguagePill,
  LoadError,
  LogoMark,
  PhoneCountryButton,
  usePhoneRowStyle,
  phoneExample,
  phonePlaceholder,
  radius,
  reformatPhone,
  Screen,
  SignInLegal,
  SignInWays,
  space,
  toE164,
  Txt,
  type,
  type SignInWay,
  typePhone,
  useCountry,
  useI18n,
  useSignInCountry,
  useSession,
  useScrollToAnchorOnKeyboard, size, touch, useWindowClass, useUsableHeight,
} from "@bhojango/mobile-core";
import { router } from "expo-router";
import "../lib/signin-position";
import { useState } from "react";
import { ScrollView, StyleSheet, TextInput, View } from "react-native";

import { SignInCollage } from "../components/SignInCollage";

export default function SignIn() {
  // R66: a tablet on its side puts the tagline and photos beside the form. R67: expanded only: on a medium window the tagline's
  // column beside the form was a few letters wide at text 1.3 ("Rea l fo od."); there the form sits below the tagline
  const wide = useWindowClass() === "expanded";
  // R80: a short phone (a 360 x 800 dp phone with 3-button navigation leaves ~750 dp): the tagline at heading size and less
  // padding, so the whole form and its Terms line fit without scrolling at the default text size
  // R81: the usable height (no system bars): on Android 15 the window height counts them and the rule never held
  const usable = useUsableHeight();
  const phoneRow = usePhoneRowStyle();
  const short = !wide && usable < SHORT_WINDOW;
  const sendCode = useSession((s) => s.sendCode);
  // Spec 03: the countries are markets.json's; the phone country picks the server.
  const { country, pick } = useSignInCountry();
  // R62: market words ("Phone number" / "Mobile number") follow the number's country, as the country code beside it does
  const { t } = useI18n({ market: country?.code });
  // The phone number's country code (not the site's country): Markets' countries, starting from the detected one (tap the box for the next).
  const { country: current, countries, error: marketsDown, failure, reload } = useCountry();
  // R9: no countries (the API can't be reached): the error state and Retry, never a form that can't send.
  const unreachable = marketsDown && !countries.length;
  const [way, setWay] = useState<SignInWay>("phone");
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const digits = number.replace(/\D/g, "");
  // R64: with the keyboard up the phone field and Send code (the input block) always sit above it; the heading scrolls away
  // whole when short of room (useScrollToAnchorOnKeyboard).
  const { ref: scroll, onScrollLayout, anchorRef, keepRef, relayout } = useScrollToAnchorOnKeyboard();

  async function send() {
    if (!country) return;
    setBusy(true);
    setError(null);
    // R38: a real number for the country (or any country's, typed with +), sent as E.164
    const phone = toE164(number, country.code);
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
      setError(codeSendErrorText(e, t, errorMessage((e as { body?: unknown }).body, t("signin.send_failed")), country.code));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen testID="sign-in-screen" style={styles.screen}>
      <View style={{ flex: 1 }}>{/* R64: the app root pads itself for the keyboard on iOS too (WithKeyboardInset) */}
        {/* R61: the brand row and language pill stay put; only the form scrolls (the keyboard used to slide them half under the top) */}
        <View style={styles.brand}>
          <LogoMark size={size.iconLg} />
          <Text style={[type.h2, styles.word, { flex: 1 }]}>{t("common.brand")}</Text>
          <LanguagePill />
        </View>
        <ScrollView ref={scroll} onLayout={onScrollLayout} contentContainerStyle={[{ flexGrow: 1 }, wide && { flexDirection: "row" }]} keyboardShouldPersistTaps="handled">
          <View style={[styles.hero, wide && { flex: 1 }, short && styles.heroShort]}>
            <Txt variant={short ? "h2" : "display"}>{t("common.tagline")}</Txt>
            {/* R81: not on a short window: on the Galaxy S21 (752 dp, the test banner above) the Terms line still sat under the
                navigation bar with it */}
            {short ? null : <Txt style={{ color: color.muted, marginTop: space[3] }}>{t("signin.promise_fees")}</Txt>}
            {/* Food photos filling the room down to the sheet (R8: no empty middle on tall phones). R80: none on a short window:
                with no room for a row their margins still took ~44 dp from the form */}
            {unreachable || short ? <View style={{ flex: 1 }} /> : <SignInCollage />}
          </View>
          <View style={[styles.sheet, short && styles.sheetShort, wide && { width: size.form, borderRadius: radius.sheet, alignSelf: "center", marginRight: space[5] }]} accessibilityLabel={t("signin.title")}>
            <View collapsable={false} ref={keepRef("heading")}><Txt variant="h2" accessibilityRole="header">{t("signin.heading")}</Txt></View>
            {unreachable ? <LoadError error={failure} onRetry={reload} style={{ paddingHorizontal: 0 }} /> : null}
            {/* R81: a whole block too: at text 2.0 the keyboard scroll left the switch's top under the brand row */}
            {unreachable ? null : <View collapsable={false} ref={keepRef("ways")}><SignInWays value={way} onChange={setWay} /></View>}
            {/* R80 (foldable at text 2.0): the intro sits outside the input block; in it the block outgrew the room above the
                keyboard and Send code stayed under it (as in the restaurant and delivery apps) */}
            {unreachable || way === "email" ? null : <View collapsable={false} ref={keepRef("help")}><Txt variant="small" style={{ color: color.muted }}>{t("signin.help")}</Txt></View>}
            <View collapsable={false} ref={anchorRef} onLayout={relayout} style={{ gap: space[3] }}>
              {unreachable ? null : way === "email" ? (
                <EmailSignIn country={country?.code ?? current?.code ?? null} onSignedIn={() => router.replace("/home")} />
              ) : (
                <>
                  <Text style={[type.label, styles.label]}>{t("signin.mobile")}</Text>
                  <View style={phoneRow.row}>
                    <PhoneCountryButton value={country} onChange={(c) => { pick(c); setNumber((n) => reformatPhone(n, c?.code)); }} />
                    <TextInput
                      testID="phone"
                      accessibilityLabel={t("signin.mobile")}
                      value={number}
                      onChangeText={(v) => setNumber((n) => typePhone(n, v, country?.code))}
                      keyboardType="phone-pad"
                      placeholder={phonePlaceholder(country?.code)}
                      placeholderTextColor={color.muted}
                      maxLength={20}
                      style={[field.bodyLg, styles.number, phoneRow.field]}
                    />
                  </View>
                  {country ? <Text testID="phone-example" style={[type.small, { color: color.muted }]}>{t("common.phone_example", { example: phoneExample(country.code) })}</Text> : null}
                  {error ? <Text testID="phone-error" style={[type.small, { color: color.chili }]}>{error}</Text> : null}
                  <Button testID="send-code" title={busy ? t("signin.sending") : t("signin.send_code")} size="lg" block loading={busy}
                    disabled={!country || digits.length < 6 || digits.length > 15} onPress={send} />
                </>
              )}
            </View>
            {/* R13: the website's pages, for the phone's country (the website's sign-in wording). */}
            {unreachable ? null : <SignInLegal country={country?.code} style={{ marginTop: space[2] }} />}
          </View>
        </ScrollView>
      </View>
    </Screen>
  );
}

/** R80: under this usable height (dp, without the status and navigation bars) the sign-in uses its compact hero.
 * R81: 776 of usable height = R80's 800 dp window less the status bar. */
const SHORT_WINDOW = 776;

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.peacockMist },
  brand: { flexDirection: "row", alignItems: "center", gap: space[3], paddingHorizontal: space[5], paddingTop: space[4] },
  word: { color: color.kohl },
  hero: { paddingHorizontal: space[5], paddingTop: space[8], paddingBottom: space[6], flex: 1 },
  heroShort: { paddingTop: space[3], paddingBottom: space[3] },
  sheet: {
    backgroundColor: color.white, borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet,
    padding: space[6], paddingBottom: space[8], gap: space[3],
  },
  sheetShort: { padding: space[5], paddingBottom: space[5] },
  label: { color: color.kohl, marginTop: space[2] },
  number: {
    flex: 1, minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong, paddingHorizontal: space[4],
    letterSpacing: 0.5, color: color.kohl,
  },
});
