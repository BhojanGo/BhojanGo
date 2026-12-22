// CustomerOTP.html: six boxes, filled from the SMS where the phone allows.
import { Text, Button, codeSendErrorText, color, errorMessage, formatPhone, radius, SafeAreaView, space, textFont, Txt, type, useI18n, useSession, touch } from "@bhojango/mobile-core";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useRef, useState, type ComponentRef } from "react";
import { Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";

import { Icon } from "../lib/icons";

const RESEND_AFTER = 30;

export default function Code() {
  const { phone, country } = useLocalSearchParams<{ phone: string; country: string }>();
  const verify = useSession((s) => s.verifyCode);
  const sendCode = useSession((s) => s.sendCode);
  const { t } = useI18n();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wait, setWait] = useState(RESEND_AFTER);
  const input = useRef<ComponentRef<typeof TextInput>>(null);

  useEffect(() => {
    const t = setInterval(() => setWait((w) => (w > 0 ? w - 1 : 0)), 1000);
    return () => clearInterval(t);
  }, []);

  async function submit(value = code) {
    if (value.length !== 6) return;
    setBusy(true);
    setError(null);
    try {
      await verify(phone, value, country);
      // R54: a new customer (no name yet, not skipped) is asked "What should we call you?" first
      router.replace(useSession.getState().user?.needs_name ? "/name" : "/home");
    } catch (e) {
      setError(errorMessage((e as { body?: unknown }).body, t("signin.code_failed")));
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={styles.screen}>
      <Pressable accessibilityRole="button" accessibilityLabel={t("common.back")} onPress={() => router.back()} style={styles.back}>
        <Icon name="back" />
      </Pressable>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        <Txt variant="h1" accessibilityRole="header">{t("signin.code_heading")}</Txt>
        <Txt style={{ color: color.muted }}>
          {t("signin.sent_to")} <Text style={textFont("700")}>{formatPhone(phone)}</Text>
        </Txt>
        {/* R59F: a link of its own (48 dp to tap), not words inside the sentence (20 dp) */}
        <Pressable testID="code-edit" accessibilityRole="link" accessibilityLabel={t("common.edit")} onPress={() => router.back()} style={styles.link}>
          <Text style={[type.label, textFont("700"), { color: color.peacock }]}>{t("common.edit")}</Text>
        </Pressable>
        <Pressable accessibilityLabel={t("signin.code_label")} onPress={() => input.current?.focus()} style={styles.boxes}>
          {Array.from({ length: 6 }, (_, i) => (
            <View key={i} style={[styles.box, i === code.length && styles.boxActive]}>
              <Text style={[type.h2, { color: color.kohl }]}>{code[i] ?? ""}</Text>
            </View>
          ))}
        </Pressable>
        <TextInput
          ref={input}
          testID="code"
          accessibilityLabel={t("signin.code_label")}
          autoFocus
          value={code}
          onChangeText={(v) => {
            const digits = v.replace(/\D/g, "").slice(0, 6);
            setCode(digits);
            if (digits.length === 6) void submit(digits);
          }}
          keyboardType="number-pad"
          textContentType="oneTimeCode"
          autoComplete="sms-otp"
          style={styles.hidden}
        />
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
          <Icon name="message" size={18} stroke={color.muted} />
          <Txt variant="small" style={{ color: color.muted }}>{t("signin.sms_autofill")}</Txt>
        </View>
        {error ? <Text style={[type.label, { color: color.chili }]}>{error}</Text> : null}
        <Txt variant="small" style={{ color: color.muted }}>{t("signin.didnt_get")}</Txt>
        {wait > 0 ? (
          <Txt variant="small" style={{ color: color.muted }}>{t("signin.resend_in", { time: `0:${String(wait).padStart(2, "0")}` })}</Txt>
        ) : (
          <Pressable testID="code-resend" accessibilityRole="link" accessibilityLabel={t("signin.resend")} style={styles.link}
            onPress={() => { setWait(RESEND_AFTER); sendCode(phone, country).catch((e: unknown) => setError(codeSendErrorText(e, t, errorMessage((e as { body?: unknown }).body, t("signin.send_failed"))))); }}>
            <Text style={[type.label, textFont("700"), { color: color.peacock }]}>{t("signin.resend")}</Text>
          </Pressable>
        )}
      </ScrollView>
      <View style={{ padding: space[5] }}>
        <Button title={t("signin.verify")} size="lg" block loading={busy} disabled={code.length !== 6} onPress={() => submit()} />
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  link: { minHeight: touch.min, alignSelf: "flex-start", justifyContent: "center" },
  screen: { flex: 1, backgroundColor: color.white },
  back: { width: touch.min, height: touch.min, margin: space[2], alignItems: "center", justifyContent: "center" },
  body: { flexGrow: 1, paddingHorizontal: space[5], gap: space[4] },
  boxes: { flexDirection: "row", gap: space[2], marginTop: space[2] },
  box: {
    flex: 1, minHeight: 60, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong,
    alignItems: "center", justifyContent: "center",
  },
  boxActive: { borderColor: color.peacock, borderWidth: 2 },
  hidden: { position: "absolute", opacity: 0, width: 1, height: 1 },
});
