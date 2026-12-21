// The sign-in frame: a Peacock panel on the left, the form on the right; on a
// phone (portrait) the panel is a band across the top and the form below it.
import { LanguagePill, SafeAreaView, space, type, useI18n } from "@bhojango/mobile-core";
import React, { useEffect, useRef, type ReactNode } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";

import { useKeyboardHeight, useLayout } from "./layout";
import { color, Mark } from "./ui";

/** On a tablet (PartnerOnboarding.html, 1194 × 834) the brand panel sits beside the
 * form; on a phone held sideways the panel shrinks and the form scrolls; on a phone
 * or a tablet held upright the panel becomes a band above the form. */
export function Split({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const { width, height, narrow, portrait } = useLayout();
  // R58 (tab9 landscape): the keyboard covered "Send code" and nothing moved. Pad the form by the keyboard's height
  // and scroll to the end when it opens, so the focused field and the button stay in view.
  const kb = useKeyboardHeight();
  const scroller = useRef<React.ComponentRef<typeof ScrollView>>(null);
  useEffect(() => {
    if (kb > 0) setTimeout(() => scroller.current?.scrollToEnd({ animated: true }), 120);
  }, [kb]);
  // R27: a tablet upright gets the band too (a side panel would squeeze the form).
  if (narrow || portrait) {
    return (
      <SafeAreaView style={[s.screen, { flexDirection: "column" }]} edges={["left", "right", "bottom"]}>
        <SafeAreaView testID="split-band" edges={["top"]} style={s.band}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
            <Mark size={32} />
            <Text style={[type.label, { color: color.white, flex: 1 }]}>{t("partner.brand")}</Text>
            <LanguagePill />
          </View>
          <Text style={[type.h2, s.hero]}>{t("partner.split.hero")}</Text>
        </SafeAreaView>
        <ScrollView ref={scroller} style={{ flex: 1 }} contentContainerStyle={[s.form, { paddingHorizontal: space[5], paddingVertical: space[6], paddingBottom: space[6] + kb, justifyContent: "flex-start" }]}
          keyboardShouldPersistTaps="handled">
          {children}
        </ScrollView>
      </SafeAreaView>
    );
  }
  const compact = width < 1000 || height < 600;
  return (
    <SafeAreaView style={s.screen} edges={["left", "right"]}>
      <View style={[s.brand, compact && s.brandCompact]}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
          <Mark size={compact ? 36 : 44} />
          <Text style={[compact ? type.label : type.h3, { color: color.white, flex: 1 }]}>{t("partner.brand")}</Text>
          <LanguagePill />
        </View>
        <Text style={[compact ? type.h1 : type.display, s.hero]}>{t("partner.split.hero")}</Text>
        {compact ? null : (
          <Text style={[type.body, { color: color.onPeacock }]}>{t("partner.split.sub")}</Text>
        )}
      </View>
      <ScrollView ref={scroller} style={{ flex: 1 }} contentContainerStyle={[s.form, compact && { paddingHorizontal: space[8], paddingVertical: space[6] }, { paddingBottom: space[6] + kb }]}
        keyboardShouldPersistTaps="handled">
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  screen: { flex: 1, flexDirection: "row", backgroundColor: color.white },
  brand: { width: "42%", backgroundColor: color.peacock, padding: space[12], gap: space[8], justifyContent: "center" },
  band: { backgroundColor: color.peacock, paddingHorizontal: space[5], paddingBottom: space[5], paddingTop: space[4], gap: space[3] },
  hero: { color: color.white },
  brandCompact: { width: "36%", padding: space[6], gap: space[4] },
  form: { flexGrow: 1, paddingHorizontal: space[12] + space[6], justifyContent: "center", gap: space[4] },
});
