// R54 (the r53 review: a phone sign-up was "BhojanGo customer" and greeted as "Good afternoon, BhojanGo."):
// "What should we call you?" right after a new customer's code. Continue saves the first name (Account can
// change it later); Skip isn't asked again (the server keeps it, so not on another phone either).
import { Text, api, Button, color, Input, SafeAreaView, space, Txt, type, unwrap, useI18n, useSession } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, View } from "react-native";

export default function Name() {
  const { t } = useI18n();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ok = name.trim().length >= 2;

  async function done(save: boolean) {
    setBusy(true);
    setError(null);
    try {
      const me = save
        ? unwrap(await api.core.PATCH("/api/v1/users/me", { body: { full_name: name.trim().replace(/\s+/g, " ") } }))
        : unwrap(await api.core.POST("/api/v1/users/me/skip-name"));
      useSession.setState({ user: me });
      router.replace("/home");
    } catch {
      setError(t("signin.name_failed"));
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: color.white }}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <View testID="name-screen" style={{ flex: 1, padding: space[5], paddingTop: space[8] + space[2], gap: space[4] }}>
          <Txt variant="h1" accessibilityRole="header">{t("signin.name_title")}</Txt>
          <Txt style={{ color: color.muted }}>{t("signin.name_sub")}</Txt>
          <Input testID="first-name" label={t("signin.name_label")} value={name} onChangeText={setName} autoFocus maxLength={80}
            autoComplete="name-given" textContentType="givenName" autoCapitalize="words" returnKeyType="done"
            onSubmitEditing={() => { if (ok) void done(true); }} />
          {error ? <Text accessibilityRole="alert" style={[type.label, { color: color.chili }]}>{error}</Text> : null}
          <Button testID="name-continue" title={t("signin.name_continue")} size="lg" block disabled={!ok || busy} onPress={() => void done(true)} />
          <Button testID="name-skip" title={t("signin.name_skip")} variant="ghost" block disabled={busy} onPress={() => void done(false)} />
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
