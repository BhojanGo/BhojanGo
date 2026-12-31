// The sign-in frame: a Peacock panel on the left, the form on the right; on a
// phone (portrait) the panel is a band across the top and the form below it.
import { Text, LanguagePill, Screen, space, type, useI18n, useScrollToAnchorOnKeyboard, useUsableHeight, size } from "@bhojango/mobile-core";
import React, { createContext, useContext, type ReactNode } from "react";
import { ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { useKeyboardHeight, useLayout } from "./layout";
import { color, Mark } from "./ui";

/** On a tablet (PartnerOnboarding.html, 1194 × 834) the brand panel sits beside the
 * form; on a phone held sideways the panel shrinks and the form scrolls; on a phone
 * or a tablet held upright the panel becomes a band above the form. */
export function Split({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const { width, height, expanded } = useLayout();
  // R58 (tab9 landscape): the keyboard covered "Send code" and nothing moved. Scroll to the end when it opens, so the
  // focused field and the button stay in view. On Android the app root already pads itself by the keyboard
  // (WithKeyboardInset), so the form is only padded here on iOS (padding twice left a gap and clipped the button on a
  // 360x640 phone); the phone's hero band folds away while the keyboard is up, so the form gets the room.
  const kb = useKeyboardHeight();
  const { fontScale } = useWindowDimensions();
  // The hero line is a band over a form that scrolls under it: on a short screen or a big text size it would eat the form.
  // R80: 800 (was 700): a 360 x 800 dp phone with 3-button navigation (Galaxy S21: a 752 dp window) had "By continuing you
  // agree to the Terms" just under the fold at the default text size; without the line the whole sign-in fits
  // R81: on the usable height (Android 15 counts the system bars in the window height: the S21 still showed the line); 776 =
  // 800 less the status bar
  const usable = useUsableHeight();
  const showHero = kb === 0 && usable >= 776 && fontScale <= 1.3;
  const pad = 0; // R64: the app root pads itself for the keyboard on iOS too (WithKeyboardInset): no padding here
  // R64: the input block (SplitInput: the field and its button) always sits above the keyboard; the title scrolls away first
  const keyboard = useScrollToAnchorOnKeyboard();
  const { ref: scroller, onScrollLayout: toEnd } = keyboard;
  // R27: a tablet upright gets the band too (a side panel would squeeze the form).
  if (!expanded) {
    return (
      <InputBlock.Provider value={keyboard}>
      <Screen style={[s.screen, { flexDirection: "column" }]} edges={["left", "right", "bottom"]}>
        <Screen testID="split-band" edges={["top"]} style={s.band}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
            <Mark size={size.iconXl} />
            {/* R61: the brand in the fixed band is a wordmark: capped at 1.3x, or at 2.0 on a small phone the band took a third of the screen */}
            <Text maxFontSizeMultiplier={1.3} style={[type.label, { color: color.white, flex: 1 }]}>{t("partner.brand")}</Text>
            <LanguagePill />
          </View>
          {/* R77: h3 (was h2) and a tighter form below, so the whole sign-in fits a 411 x 914 dp phone (Moto g31, Pixel 6) unscrolled */}
          {showHero ? <Text style={[type.h3, s.hero]}>{t("partner.split.hero")}</Text> : null}
        </Screen>
        <ScrollView ref={scroller} onLayout={toEnd} style={{ flex: 1 }} contentContainerStyle={[s.form, { paddingHorizontal: space[5], paddingTop: space[5], paddingBottom: space[5] + pad, gap: space[3], justifyContent: "flex-start" }]}
          keyboardShouldPersistTaps="handled">
          {children}
        </ScrollView>
      </Screen>
      </InputBlock.Provider>
    );
  }
  // R66: at large text the full panel (display hero + its line) is taller than a tablet on its side: the hero ran into the brand row
  const compact = width < size.form * 2 || height < size.content || fontScale >= 1.5;
  return (
    <InputBlock.Provider value={keyboard}>
    <Screen style={s.screen} edges={["left", "right", "bottom"]}>
      {/* R61: the brand row stays at the panel's top; the hero is centred in the room left and folds away while the keyboard is
          up (centred as one block, the panel spilled over both edges when the keyboard shrank it: the brand row went under the banner) */}
      <View style={[s.brand, compact && s.brandCompact]}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
          <Mark size={compact ? size.avatar : size.avatarLg} />
          <Text maxFontSizeMultiplier={1.3} style={[compact ? type.label : type.h3, { color: color.white, flex: 1 }]}>{t("partner.brand")}</Text>
          <LanguagePill />
        </View>
        {kb > 0 ? null : (
          <View style={{ flex: 1, justifyContent: "center", gap: compact ? space[4] : space[8] }}>
            <Text style={[compact ? type.h1 : type.display, s.hero]}>{t("partner.split.hero")}</Text>
            {compact ? null : (
              <Text style={[type.body, { color: color.onPeacock }]}>{t("partner.split.sub")}</Text>
            )}
          </View>
        )}
      </View>
      <ScrollView ref={scroller} onLayout={toEnd} style={{ flex: 1 }} contentContainerStyle={[s.form, compact && { paddingHorizontal: space[8], paddingVertical: space[6] }, { paddingBottom: space[6] + pad }]}
        keyboardShouldPersistTaps="handled">
        {children}
      </ScrollView>
    </Screen>
    </InputBlock.Provider>
  );
}

const InputBlock = createContext<ReturnType<typeof useScrollToAnchorOnKeyboard> | null>(null);

/** R81: a whole block above the input (the heading, the Email / Phone switch) the keyboard scroll never cuts in half (the
 * heading was left half under the top band). */
export function SplitTitle({ children, name = "title" }: { children: ReactNode; name?: string }) {
  const keyboard = useContext(InputBlock);
  return <View collapsable={false} ref={keyboard?.keepRef(name)}>{children}</View>;
}

/** R64: the field(s) and the submit button of a Split form: kept whole above the keyboard (the rest may scroll away). */
export function SplitInput({ children }: { children: ReactNode }) {
  const keyboard = useContext(InputBlock);
  return <View collapsable={false} ref={keyboard?.anchorRef} onLayout={keyboard?.relayout} style={{ gap: space[4] }}>{children}</View>;
}

const s = StyleSheet.create({
  screen: { flex: 1, flexDirection: "row", backgroundColor: color.white },
  brand: { width: "42%", backgroundColor: color.peacock, padding: space[12], gap: space[8], overflow: "hidden" },
  band: { backgroundColor: color.peacock, paddingHorizontal: space[5], paddingBottom: space[5], paddingTop: space[4], gap: space[3] },
  hero: { color: color.white },
  brandCompact: { width: "36%", padding: space[6], gap: space[4] },
  // R76: room above the title too (a form as tall as the screen put "Sign in to your restaurant" right under the test banner)
  form: { flexGrow: 1, paddingHorizontal: space[12] + space[6], paddingTop: space[8], justifyContent: "center", gap: space[4] },
});
