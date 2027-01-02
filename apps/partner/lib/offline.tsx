// R27: the red, full-width "Not receiving orders: reconnecting" banner over every Kitchen screen
// while the tablet hears nothing from the server (no socket message and no good poll for 15 s:
// lib/board.ts, lib/liveness.ts). It goes away by itself once updates come back. The alarm that
// goes with it is board.ts's. Like the test-site banner (mobile-core WithTestBanner) it takes the
// status bar's inset, and the screens under it get a top inset of 0.
import { Text, color, space, type, useI18n, size } from "@bhojango/mobile-core";
import { usePathname } from "expo-router";
import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import { SafeAreaInsetsContext, useSafeAreaInsets } from "react-native-safe-area-context";

import { useBoard } from "./board";
import { NO_BANNER_ROUTES } from "./offline-routes";

export function WithOfflineBanner({ children, watching }: { children: ReactNode; watching: boolean }) {
  const insets = useSafeAreaInsets();
  const path = usePathname();
  const offline = useBoard((s) => s.offline) && watching && !NO_BANNER_ROUTES.test(path);
  const { t } = useI18n();
  // R87: one tree whether the banner shows or not. Wrapping the screens only while offline remounted them all, so an
  // open sheet or a half-typed form was lost (back from the file picker after 15 s the menu import closed itself).
  return (
    <View style={{ flex: 1 }}>
      {offline ? (
        <View testID="offline-banner" accessibilityRole="alert" accessibilityLiveRegion="assertive"
          style={[s.banner, { paddingTop: insets.top + 10, paddingLeft: insets.left + 16, paddingRight: insets.right + 16 }]}>
          <View style={s.dot} />
          <Text style={[type.label, s.text]} maxFontSizeMultiplier={1.6}>{t("partner.offline.banner")}</Text>
        </View>
      ) : null}
      <SafeAreaInsetsContext.Provider value={offline ? { ...insets, top: 0 } : insets}>
        <View style={{ flex: 1 }}>{children}</View>
      </SafeAreaInsetsContext.Provider>
    </View>
  );
}

const s = StyleSheet.create({
  banner: {
    flexDirection: "row", alignItems: "center", justifyContent: "center", gap: space[3], paddingBottom: space[3],
    backgroundColor: color.chili, alignSelf: "stretch",
  },
  dot: { width: size.dot, height: size.dot, borderRadius: space[1], backgroundColor: color.white },
  text: { color: color.white, textAlign: "center", flexShrink: 1 },
});
