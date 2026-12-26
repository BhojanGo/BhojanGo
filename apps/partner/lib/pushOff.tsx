// R58: Android 13+ asks for the notification permission once. A kitchen that tapped "Don't allow" (or whose tablet came
// with it off) heard nothing when the app was in the background or closed, and nothing on the board said so. This bar
// shows on the orders board while notifications are off, with a button that opens the app's system settings.
import { Text, radius, space, type, useI18n, size } from "@bhojango/mobile-core";
import * as Notifications from "expo-notifications";
import { useEffect, useState } from "react";
import { AppState, Linking, Platform, View } from "react-native";

import { Btn, tone } from "./ui";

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

export function PushOffBar() {
  const { t: tr } = useI18n();
  if (!usePushOff()) return null;
  return (
    <View testID="push-off" accessibilityRole="alert" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[3], marginHorizontal: space[6], marginTop: space[2],
      padding: space[3], borderRadius: radius.card, backgroundColor: tone.kesarSoft }}>
      <Text style={[type.label, { color: tone.kesarInk, flexGrow: 1, flexShrink: 1, flexBasis: size.rail }]}>{tr("partner.orders.push_off")}</Text>
      <Btn testID="push-off-open" title={tr("partner.orders.push_off_open")} kind="dark" onPress={() => void Linking.openSettings()} />
    </View>
  );
}
