// Kitchen partners sign in with their email (first: the kitchen's account is an email
// and a password) or the kitchen's phone and a code by SMS (round 8, D5).
import { Text, codeSendErrorText, EmailSignIn, errorMessage, field, LoadError, PhoneCountryButton, usePhoneRowStyle, phoneExample, phonePlaceholder, reformatPhone, SignInLegal, type SignInWay, SignInWays, space, toE164, type, typePhone, useCountry, useI18n, useSession, useSignInCountry, touch } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useState } from "react";
import { StyleSheet, TextInput, View } from "react-native";

import { useKitchen } from "../lib/data";
import { Split, SplitInput, SplitTitle } from "../lib/split";
import { Btn, color, radius, t } from "../lib/ui";

export default function SignIn() {
  const sendCode = useSession((s) => s.sendCode);
  const signOut = useSession((s) => s.signOut);
  const loadKitchen = useKitchen((s) => s.load);
  // Spec 03: the countries are markets.json's; the phone country picks the server.
  const { country, pick } = useSignInCountry();
  // R62: market words ("Phone number" / "Mobile number") follow the number's country, as the country code beside it does
  const { t: tr } = useI18n({ market: country?.code });
  // The phone number's country code (not a site country: there is none to choose): Markets' countries, from the detected one.
  const { countries, error: marketsDown, failure, reload } = useCountry();
  // R9: no countries (the API can't be reached): the error state and Retry, never a form that can't send.
  const unreachable = marketsDown && !countries.length;
  const [way, setWay] = useState<SignInWay>("email");
  const phoneRow = usePhoneRowStyle();
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const digits = number.replace(/\D/g, "");

  async function send() {
    if (!country) return;
    setBusy(true);
    setError(null);
    const phone = toE164(number, country.code);  // R38: a real number, as E.164
    if (!phone) {
      setError(tr("common.phone_invalid", { example: phoneExample(country.code) }));
      setBusy(false);
      return;
    }
    try {
      // a wrong_country answer may have moved it to the number's country: the code is checked there
      const sentTo = await sendCode(phone, country.code);
      router.push({ pathname: "/code", params: { phone, country: sentTo } });
    } catch (e) {
      setError(codeSendErrorText(e, tr, errorMessage((e as { body?: unknown }).body, tr("partner.sign_in.send_failed")), country.code));
    } finally {
      setBusy(false);
    }
  }

  // Signed in by email: a new account applies with a kitchen; only kitchen accounts get in.
  async function signedIn() {
    const role = useSession.getState().user?.role;
    if (role === "customer") {
      router.replace("/join");
      return;
    }
    if (role !== "restaurant_owner") {
      await signOut();
      setError(tr("partner.code.wrong_account_email"));
      return;
    }
    await loadKitchen();
    router.replace("/");
  }

  return (
    <Split>
      <SplitTitle><Text testID="sign-in-title" accessibilityRole="header" style={t.big}>{tr("partner.sign_in.title")}</Text></SplitTitle>
      {unreachable ? <LoadError error={failure} onRetry={reload} /> : null}
      {unreachable ? null : <SplitTitle name="ways"><SignInWays value={way} onChange={(w) => { setWay(w); setError(null); }} order={["email", "phone"]} /></SplitTitle>}
      {/* R80 (Moto g31, text 1.3): the input block is just the field(s) and Send: with the intro and the "new here" line in it the
          block was taller than the room above the keyboard and Send code stayed under it */}
      {unreachable ? null : way === "email" ? (
        <SplitInput>
          <EmailSignIn country={country?.code ?? null} onSignedIn={() => void signedIn()} />
          {error ? <Text accessibilityRole="alert" style={[type.small, { color: color.chili }]}>{error}</Text> : null}
        </SplitInput>
      ) : (
        <>
          <SplitTitle name="sub"><Text style={t.muted}>{tr("partner.sign_in.sub")}</Text></SplitTitle>
          <SplitInput>
            <Text style={[t.label, { marginTop: space[2] }]}>{tr("partner.sign_in.mobile")}</Text>
            <View style={phoneRow.row}>
              <PhoneCountryButton value={country} onChange={(c) => { pick(c); setNumber((n) => reformatPhone(n, c?.code)); }} />
              <TextInput disableFullscreenUI testID="phone" accessibilityLabel={tr("partner.sign_in.mobile")} value={number} onChangeText={(v) => setNumber((n) => typePhone(n, v, country?.code))} keyboardType="phone-pad"
                placeholder={phonePlaceholder(country?.code)} placeholderTextColor={color.muted} maxLength={20}
                style={[field.bodyLg, s.number, phoneRow.field]} />
            </View>
            {error ? <Text style={[type.small, { color: color.chili }]}>{error}</Text> : null}
            <Btn testID="send-code" title={tr("partner.sign_in.send")} kind="primary" height={touch.primary} busy={busy} disabled={!country || digits.length < 6 || digits.length > 15} onPress={send} />
          </SplitInput>
          <Text style={t.muted}>{tr("partner.sign_in.new")}</Text>
        </>
      )}
      {/* R20: the Terms and Privacy policy of the phone number's country, on the website. */}
      {unreachable ? null : <SignInLegal country={country?.code} style={{ marginTop: space[2] }} />}
    </Split>
  );
}

const s = StyleSheet.create({
  number: { flex: 1, minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong, paddingHorizontal: space[4] },
});
