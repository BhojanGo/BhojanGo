// Account pieces the three apps share (R19, app store review):
// - Legal: the country's Privacy policy and Terms of use on the website (Account),
//   and R20's line under every sign-in: "By continuing you agree to the Terms and
//   Privacy policy." (the website's sign-in wording, apps/web/src/app/signin/Shell.tsx).
// - Delete account: a confirmation that says what goes and what stays (the
//   customer app's rule, apps/customer/app/account/privacy.tsx), and the server's
//   reasons to wait (money still owed on a payout, orders on their way) in words.
import { useState } from "react";
import { ActivityIndicator, Linking, Modal, Pressable, ScrollView, StyleSheet, View, type StyleProp, type TextStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { deleteAccountProblem, legalPageUrl } from "./account-text";
import { useI18n } from "./i18n";
import { urls, useSession } from "./session";
import { color, dark, radius, space, touch } from "./ui/theme";
import { type } from "./ui/type";
import { Text } from "./ui/text";

export type AccountTone = "light" | "dark";

const TONES = {
  light: { bg: color.white, text: color.kohl, muted: color.muted, line: color.lineStrong, link: color.peacock, danger: color.chili, dangerBg: color.chili },
  dark: { bg: dark.surface, text: dark.text, muted: dark.muted, line: dark.lineStrong, link: dark.link, danger: dark.danger, dangerBg: color.chili },
} as const;

/** The website's Terms or Privacy policy page for a country. */
export function legalUrl(kind: "terms" | "privacy", country?: string | null): string {
  return legalPageUrl(urls.web, kind, country);
}

/** Privacy policy and Terms of use, each opening the country's page on the website. */
export function LegalLinks({ tone = "light", country }: { tone?: AccountTone; country?: string | null }) {
  const { t } = useI18n();
  const c = TONES[tone];
  const rows = [
    { key: "privacy" as const, title: t("signin.privacy") },
    { key: "terms" as const, title: t("legal.terms") },
  ];
  return (
    <View accessibilityLabel={t("account.legal.title")}>
      {rows.map((r, i) => (
        <Pressable key={r.key} testID={`legal-${r.key}`} accessibilityRole="link" accessibilityHint={t("account.legal.opens")}
          onPress={() => void Linking.openURL(legalUrl(r.key, country)).catch(() => undefined)}
          style={[s.row, i < rows.length - 1 && { borderBottomWidth: 1, borderBottomColor: c.line }]}>
          <Text style={[type.label, { color: c.link, flexGrow: 1, flexShrink: 1 }]}>{r.title}</Text>
          <Text style={[type.small, { color: c.muted, flexShrink: 1 }]}>{t("account.legal.opens")}</Text>
        </Pressable>
      ))}
    </View>
  );
}

/**
 * Under a sign-in form (R20, all three apps): "By continuing you agree to the Terms and
 * Privacy policy.", each link opening that country's page on the website (the
 * phone number's country, else the app's). testIDs: "signin-legal", "link-terms", "link-privacy".
 */
export function SignInLegal({ tone = "light", country, style }: { tone?: AccountTone; country?: string | null; style?: StyleProp<TextStyle> }) {
  const { t } = useI18n();
  const c = TONES[tone];
  const open = (key: "terms" | "privacy") => () => void Linking.openURL(legalUrl(key, country)).catch(() => undefined);
  // R59: an inline link in a sentence is only as tall as its text line (~16dp), too small to hit. The sentence is plain
  // text (testID signin-legal, for the words), and the two links are their own 48dp-high buttons under it.
  return (
    <View style={{ alignItems: "center" }}>
      <Text testID="signin-legal" style={[type.small, { color: c.muted, textAlign: "center" }, style]}>
        {`${t("signin.agree_before")} ${t("signin.terms")} ${t("signin.agree_and")} ${t("signin.privacy")}.`}
      </Text>
      <View style={s.legalLinks}>
        <Pressable testID="link-terms" accessibilityRole="link" onPress={open("terms")} style={s.legalLink}>
          <Text style={[type.small, s.link, { color: c.link }]}>{t("signin.terms")}</Text>
        </Pressable>
        <Pressable testID="link-privacy" accessibilityRole="link" onPress={open("privacy")} style={s.legalLink}>
          <Text style={[type.small, s.link, { color: c.link }]}>{t("signin.privacy")}</Text>
        </Pressable>
      </View>
    </View>
  );
}

/**
 * "Delete my account" and its confirmation sheet. `body` says what goes and what
 * stays for this kind of account; `before` runs first (the Delivery app stops
 * sharing its location) and `undo` runs if the server refused (it starts again).
 */
export function DeleteAccount({ tone = "light", body, note, before, undo, onDeleted }: {
  tone?: AccountTone;
  body: string;
  note: string;
  before?: () => Promise<unknown>;
  undo?: () => Promise<unknown>;
  onDeleted: () => void;
}) {
  const { t } = useI18n();
  const deleteAccount = useSession((st) => st.deleteAccount);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const c = TONES[tone];
  // The sheet clears the system navigation bar and scrolls when the screen is short (a tablet held
  // sideways): the delete button must always be reachable (R19).
  const insets = useSafeAreaInsets();

  async function remove() {
    setBusy(true);
    setProblem(null);
    try {
      await before?.();
      await deleteAccount(); // signs out on this phone too
      setConfirming(false);
      onDeleted();
    } catch (e) {
      await undo?.().catch(() => undefined);
      setProblem(deleteAccountProblem(e, t));
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={{ gap: space[2] }}>
      <Pressable testID="delete-account" accessibilityRole="button" disabled={busy}
        onPress={() => { setProblem(null); setConfirming(true); }} style={[s.btn, { borderColor: c.line, backgroundColor: c.bg }]}>
        <Text style={[type.label, { color: c.danger }]}>{t("account.privacy.delete")}</Text>
      </Pressable>
      <Text style={[type.small, { color: c.muted }]}>{note}</Text>
      {problem ? <Text testID="delete-problem" accessibilityRole="alert" style={[type.small, { color: c.danger }]}>{problem}</Text> : null}

      <Modal transparent visible={confirming} animationType="slide" onRequestClose={() => { if (!busy) setConfirming(false); }}>
        <Pressable style={s.scrim} onPress={() => { if (!busy) setConfirming(false); }} accessibilityLabel={t("common.close")} />
        <ScrollView accessibilityViewIsModal testID="delete-sheet" style={[s.sheetBox, { backgroundColor: c.bg }]}
          contentContainerStyle={[s.sheet, { paddingBottom: 32 + insets.bottom }]}>
          <Text accessibilityRole="header" style={[type.h3, { color: c.text }]}>{t("account.privacy.confirm_title")}</Text>
          <Text testID="delete-body" style={[type.body, { color: c.text }]}>{body}</Text>
          <Pressable testID="keep-account" accessibilityRole="button" disabled={busy} onPress={() => setConfirming(false)}
            style={[s.btn, s.big, { backgroundColor: color.peacock, borderColor: color.peacock }]}>
            <Text style={[type.label, { color: color.white }]}>{t("app.account.keep")}</Text>
          </Pressable>
          <Pressable testID="confirm-delete" accessibilityRole="button" disabled={busy} onPress={() => void remove()}
            accessibilityState={{ busy }} style={[s.btn, { borderColor: c.dangerBg, backgroundColor: c.bg }]}>
            {busy ? <ActivityIndicator color={c.danger} /> : null}
            <Text style={[type.label, { color: c.danger }]}>{busy ? t("account.privacy.deleting") : t("account.privacy.confirm")}</Text>
          </Pressable>
        </ScrollView>
      </Modal>
    </View>
  );
}

const s = StyleSheet.create({
  link: { textDecorationLine: "underline" },
  legalLinks: { flexDirection: "row", flexWrap: "wrap", justifyContent: "center", columnGap: space[2] },
  legalLink: { minHeight: touch.min, minWidth: touch.min, justifyContent: "center", alignItems: "center", paddingHorizontal: space[3] },
  // R59G: wraps, so at 2.0x the "opens the website" note drops under the link instead of squeezing it into Priv/acy/policy
  row: { minHeight: touch.min, flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: space[3], rowGap: space[1], paddingVertical: space[3] },
  btn: { minHeight: touch.min, borderRadius: radius.pill, borderWidth: 1.5, flexDirection: "row", gap: space[2], alignItems: "center", justifyContent: "center", paddingHorizontal: space[5] },
  big: { minHeight: touch.primary },
  scrim: { flex: 1, backgroundColor: color.scrim },
  sheetBox: { flexGrow: 0, maxHeight: "85%", borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet },
  sheet: { padding: space[6], gap: space[4] },
});
