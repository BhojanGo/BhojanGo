// Help and settings: ask BhojanGo to call you back (B3: a ticket in the admin
// support console), this tablet (kitchen, the alert sound, the language: the
// country's languages from Markets), sign out, and Account and legal (R19:
// Privacy policy, Terms, delete the account: app/account.tsx).
import { Text, api, ApiError, type CoreSchemas, field, LanguagePicker, LoadError, Screen, space, type, unwrap, useFirstLoad, useI18n, useScrollToAnchorOnKeyboard, useSession, size, touch, type KeyboardAnchor } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";

import { useKitchen } from "../../lib/data";
import { useLayout } from "../../lib/layout";
import { Btn, color, radius, t } from "../../lib/ui";

export default function Help() {
  const { kitchen, kitchens } = useKitchen();
  const user = useSession((s) => s.user);
  const signOut = useSession((s) => s.signOut);
  const { t: tr } = useI18n();
  const { expanded } = useLayout();
  const stacked = !expanded; // a phone, or a tablet upright: one column
  // R80 (Moto g31, text 1.3): the call-back note and its button stay above the keyboard
  const keyboard = useScrollToAnchorOnKeyboard();
  const { ref: scroller, onScrollLayout } = keyboard;
  return (
    <Screen testID="help-screen" edges={["top", "right", "bottom"]} style={{ flex: 1 }}>
      <View style={s.header}><Text accessibilityRole="header" style={t.h1}>{tr("partner.help.title")}</Text></View>
      <ScrollView ref={scroller} onLayout={onScrollLayout} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: stacked ? space[4] : space[6], gap: space[4], flexDirection: stacked ? "column" : "row", alignItems: stacked ? "stretch" : "flex-start" }}>
        {kitchen ? <CallBack restaurantId={kitchen.id} keyboard={keyboard} /> : null}
        <View style={{ flex: 1, gap: space[4] }}>
          <View style={s.panel}>
            <Text style={type.h3}>{tr("partner.help.tablet")}</Text>
            <Text style={t.body}>{tr("partner.help.signed_in_as", { kitchen: kitchen?.name ?? "", name: user?.full_name ?? "" })}</Text>
            <Text style={t.muted}>{tr("partner.help.rings")}</Text>
            {kitchens && kitchens.length > 1 ? <Btn title={tr("partner.help.switch")} onPress={() => router.replace("/kitchens")} /> : null}
            <Btn testID="sign-out" title={tr("partner.help.sign_out")} kind="danger" onPress={async () => { await signOut(); router.replace("/sign-in"); }} />
            <Text style={t.muted}>{tr("partner.help.sign_out_note")}</Text>
          </View>
          <View testID="language-section" style={s.panel}>
            <Text accessibilityRole="header" style={type.h3}>{tr("partner.help.language")}</Text>
            <LanguagePicker />
          </View>
          <View testID="account-section" style={s.panel}>
            <Text accessibilityRole="header" style={type.h3}>{tr("partner.help.account")}</Text>
            <Text style={t.muted}>{tr("partner.help.account_detail")}</Text>
            <Btn testID="open-account" title={tr("partner.help.account")} onPress={() => router.push("/account")} />
          </View>
        </View>
      </ScrollView>
    </Screen>
  );
}

type Ticket = CoreSchemas["TicketOut"];
const TOPICS = ["order", "payout", "menu", "account", "other"] as const;

/** Ask BhojanGo to call the kitchen back: it lands in the admin support console. */
function CallBack({ restaurantId, keyboard }: { restaurantId: string; keyboard: KeyboardAnchor }) {
  const { anchorRef, relayout, keepRef } = keyboard;
  const { t: tr } = useI18n();
  // The open request, if any (R10: a failed load says so, with Retry, instead of
  // looking like "no request"); a request sent from here replaces it.
  const earlier = useFirstLoad(async () => unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/callback",
    { params: { path: { restaurant_id: restaurantId } } })) ?? null, [restaurantId]);
  const [sent, setSent] = useState<Ticket | null>(null);
  const open = sent ?? earlier.data ?? null;
  const [topic, setTopic] = useState<(typeof TOPICS)[number]>("order");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const path = { params: { path: { restaurant_id: restaurantId } } };

  async function ask() {
    setBusy(true);
    setError(null);
    try {
      setSent(unwrap(await api.core.POST("/api/v1/restaurants/{restaurant_id}/callback", { ...path, body: { topic, note: note.trim() || null } })));
      setNote("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : tr("partner.help.callback_failed"));
    } finally {
      setBusy(false);
    }
  }

  const topicLabel = (k: string) => ((TOPICS as readonly string[]).includes(k) ? tr(`partner.help.topics.${k}`) : k);
  return (
    <View style={[s.panel, { flex: 1 }]} accessibilityLabel={tr("partner.help.support")}>
      <Text style={type.h3}>{tr("partner.help.support")}</Text>
      {earlier.status === "error" && !open ? (
        <LoadError inline testID="callback-load-error" error={earlier.error} onRetry={earlier.retry} title={tr("partner.help.earlier_failed")}
          style={{ borderWidth: 1, borderColor: color.line }} />
      ) : null}
      {open ? (
        <>
          <View style={s.done}>
            <Text style={[type.label, { color: color.peacockDeep }]}>{tr("partner.help.call_back_title")}</Text>
            <Text style={t.body}>{tr("partner.help.call_back_body")}</Text>
            <Text style={t.muted}>
              {tr("partner.help.about", { topic: topicLabel(open.topic) })}{open.note ? ` · “${open.note}”` : ""}
            </Text>
          </View>
          <View collapsable={false} ref={keepRef("again")}><Text style={t.muted}>{tr("partner.help.ask_again")}</Text></View>
        </>
      ) : (
        <View collapsable={false} ref={keepRef("intro")}><Text style={t.body}>{tr("partner.help.ask_intro")}</Text></View>
      )}
      {/* R81: the intro and the topics are whole blocks: with the keyboard up the scroll stops at an edge, not mid-paragraph */}
      <View collapsable={false} ref={keepRef("topics")} accessibilityRole="radiogroup" accessibilityLabel={tr("partner.help.what_about")} style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
        {TOPICS.map((k) => (
          <Pressable key={k} accessibilityRole="radio" accessibilityState={{ checked: topic === k }} onPress={() => setTopic(k)}
            style={[s.chip, topic === k && { borderColor: color.peacock, backgroundColor: color.peacockMist }]}>
            <Text style={type.label}>{topicLabel(k)}</Text>
          </Pressable>
        ))}
      </View>
      <View collapsable={false} ref={anchorRef} onLayout={relayout} style={{ gap: space[4] }}>
        <TextInput disableFullscreenUI testID="callback-note" accessibilityLabel={tr("partner.help.note")} value={note} onChangeText={setNote} maxLength={300}
          placeholder={tr("partner.help.note")} placeholderTextColor={color.muted} style={[field.body, s.input]} onFocus={() => setTimeout(relayout, 300)} />
        {error ? <Text style={[type.small, { color: color.chili }]}>{error}</Text> : null}
        <Btn testID="callback-ask" title={open ? tr("partner.help.update_request") : tr("partner.help.request")} kind="primary" height={touch.primary} busy={busy} onPress={ask} />
      </View>
      <Text style={t.muted}>{tr("partner.help.refund_note")}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  done: { padding: space[4], borderRadius: radius.card, backgroundColor: color.peacockMist, gap: space[2] },
  chip: { paddingHorizontal: space[4], minHeight: touch.min, justifyContent: "center", borderRadius: radius.pill, borderWidth: 1.5, borderColor: color.line, backgroundColor: color.white },
  input: { minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong, paddingHorizontal: space[4], backgroundColor: color.white },
  header: { minHeight: size.thumb, paddingHorizontal: space[6], backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line, justifyContent: "center" },
  panel: { backgroundColor: color.white, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: space[5], gap: space[3] },
});
