// R55 (the r54 review): when BhojanGo can't be reached, a slim bar under the status bar: "You're offline — showing saved
// info" (reach.ts decides). Wrap the root Stack in it: the bar takes the top inset while it shows, so screens below keep
// their layout; the tree never changes shape, so no screen remounts when the bar comes and goes.
import { useEffect, type ReactNode } from "react";
import { View } from "react-native";
import { SafeAreaInsetsContext, useSafeAreaInsets } from "react-native-safe-area-context";

import { useI18n } from "../i18n";
import { useReach, watchReach } from "../reach";
import { urls } from "../session";
import { color, space } from "./theme";
import { type } from "./type";
import { Text } from "./text";

export function WithOfflineBar({ children }: { children: ReactNode }) {
  const offline = useReach((s) => s.offline);
  const insets = useSafeAreaInsets();
  const { t } = useI18n();
  useEffect(() => watchReach(`${urls.core}/health`), []);
  return (
    <View style={{ flex: 1 }}>
      {offline ? (
        <View testID="offline-bar" accessibilityRole="alert" accessibilityLiveRegion="polite"
          style={{ paddingTop: insets.top, backgroundColor: color.kohl }}>
          <Text maxFontSizeMultiplier={1.5} style={[type.small, { color: color.white, textAlign: "center", paddingVertical: space[2], paddingHorizontal: space[4] }]}>
            {t("app.offline.bar")}
          </Text>
        </View>
      ) : null}
      <SafeAreaInsetsContext.Provider value={offline ? { ...insets, top: 0 } : insets}>
        <View style={{ flex: 1 }}>{children}</View>
      </SafeAreaInsetsContext.Provider>
    </View>
  );
}

/** True while BhojanGo can't be reached: money actions (Pay, Place order) wait for it. */
export function useOffline(): boolean {
  return useReach((s) => s.offline);
}
