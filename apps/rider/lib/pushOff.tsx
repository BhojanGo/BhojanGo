// R59: Android 13+ asks for the notification permission once. A delivery partner who tapped "Don't allow" (or whose phone
// came with it off) hears nothing about new offers when the app is in the background or closed. This card shows on the
// Drive tab while notifications are off, with a button that opens the app's system settings (the kitchen app's bar, R58).
import { radius, space, useI18n } from "@bhojango/mobile-core";
import * as Notifications from "expo-notifications";
import { useEffect, useState } from "react";
import { AppState, Linking, Platform, Pressable, Text, View } from "react-native";

import { night, ui } from "./theme";

export function usePushOff(): boolean {
  const [off, setOff] = useState(false);
  useEffect(() => {
    if (Platform.OS !== "android") return;
    let live = true;
    const check = () => {
      Notifications.getPermissionsAsync().then((p) => live && setOff(p.status !== "granted")).catch(() => undefined);
    };
    check();
    const sub = AppState.addEventListener("change", (st) => st === "active" && check());
    return () => { live = false; sub.remove(); };
  }, []);
  return off;
}

export function PushOffCard() {
  const { t } = useI18n();
  if (!usePushOff()) return null;
  return (
    <View testID="push-off" accessibilityRole="alert" style={{ gap: space[2], padding: space[3], borderRadius: radius.card, borderWidth: 1, borderColor: night.kesar, backgroundColor: night.noteBg }}>
      <Text style={ui.note}>{t("rider.drive.push_off")}</Text>
      <Pressable testID="push-off-open" accessibilityRole="button" onPress={() => void Linking.openSettings()} style={ui.outline}>
        <Text style={ui.bold}>{t("rider.drive.push_off_open")}</Text>
      </Pressable>
    </View>
  );
}
