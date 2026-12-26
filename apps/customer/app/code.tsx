// CustomerOTP.html: six boxes, filled from the SMS where the phone allows.
import { Text, Button, codeSendErrorText, color, errorMessage, formatPhoneUnbroken, radius, Screen, space, textFont, TextLink, Txt, type, useI18n, useSession, touch, useScrollToAnchorOnKeyboard, size, measure } from "@bhojango/mobile-core";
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
  const { ref: scrollRef, onScrollLayout, anchorRef, submitRef, keepRef, relayout, compact } = useScrollToAnchorOnKeyboard(); // R59G: the boxes stay above the keyboard on a short phone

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
    <Screen testID="code-screen" style={styles.screen}>
      <Pressable accessibilityRole="button" accessibilityLabel={t("common.back")} onPress={() => router.back()} style={styles.back}>
        <Icon name="back" />
      </Pressable>
      <ScrollView ref={scrollRef} onLayout={onScrollLayout} style={{ flex: 1 }} contentContainerStyle={[styles.body, compact && { gap: space[2] }, measure(size.form)]} keyboardShouldPersistTaps="handled">
        {/* R64: with the keyboard up the boxes and Verify always show; the title and this line scroll away whole when short of room */}
        <View collapsable={false} ref={keepRef("title")}>
          <Txt variant="h1" accessibilityRole="header" maxFontSizeMultiplier={compact ? 1.5 : undefined}>{t("signin.code_heading")}</Txt>
        </View>
        <View collapsable={false} style={styles.sent} ref={keepRef("sent")}>
          <Txt maxFontSizeMultiplier={compact ? 1.5 : undefined} style={{ color: color.muted }}>{t("signin.sent_to")} <Text style={textFont("700")}>{formatPhoneUnbroken(phone)}</Text> ·</Txt>
          <TextLink title={t("common.edit")} tone={color.peacock} onPress={() => router.back()} />
        </View>
        <Pressable testID="code-boxes" accessibilityLabel={t("signin.code_label")} onPress={() => input.current?.focus()} ref={anchorRef} onLayout={relayout} style={[styles.boxes, compact && { marginTop: 0 }]}>
          {Array.from({ length: 6 }, (_, i) => (
            <View key={i} style={[styles.box, i === code.length && styles.boxActive]}>
              <Text style={[type.h2, { color: color.kohl }]}>{code[i] ?? ""}</Text>
            </View>
          ))}
        </Pressable>
        {compact ? (
          <View collapsable={false} ref={submitRef} onLayout={relayout}>
            <Button testID="verify" title={t("signin.verify")} size="lg" block loading={busy} disabled={code.length !== 6} onPress={() => submit()} />
          </View>
        ) : null}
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
          <Icon name="message" size={size.iconSm} stroke={color.muted} />
          <Txt variant="small" style={{ color: color.muted }}>{t("signin.sms_autofill")}</Txt>
        </View>
        {error ? <Text style={[type.label, { color: color.chili }]}>{error}</Text> : null}
        <Txt variant="small" style={{ color: color.muted }}>
          {t("signin.didnt_get")}{wait > 0 ? ` ${t("signin.resend_in", { time: `0:${String(wait).padStart(2, "0")}` })}` : ""}
        </Txt>
        {wait > 0 ? null : (
          <TextLink title={t("signin.resend")} tone={color.peacock} onPress={() => { setWait(RESEND_AFTER); sendCode(phone, country).catch((e: unknown) => setError(codeSendErrorText(e, t, errorMessage((e as { body?: unknown }).body, t("signin.send_failed"))))); }} />
        )}
      </ScrollView>
      {compact ? null : (
        <View style={[{ padding: space[5] }, measure(size.form)]}>
          <Button testID="verify" title={t("signin.verify")} size="lg" block loading={busy} disabled={code.length !== 6} onPress={() => submit()} />
        </View>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.white },
  back: { width: touch.min, height: touch.min, margin: space[2], alignItems: "center", justifyContent: "center" },
  body: { flexGrow: 1, paddingHorizontal: space[5], gap: space[4] },
  sent: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: space[2] },
  boxes: { flexDirection: "row", gap: space[2], marginTop: space[2] },
  box: {
    flex: 1, minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong,
    alignItems: "center", justifyContent: "center",
  },
  boxActive: { borderColor: color.peacock, borderWidth: 2 },
  hidden: { position: "absolute", opacity: 0, width: 1, height: 1 },
});
