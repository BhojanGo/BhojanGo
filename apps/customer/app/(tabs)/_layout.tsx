import { color, NavRail, TabBar, useI18n, useKeyboardOpen, usesNavRail, useSession, useWindowClass } from "@bhojango/mobile-core";
import { Redirect, router, Tabs, usePathname } from "expo-router";
import { View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Icon, type IconName } from "../../lib/icons";
import { useTabBarOffsets } from "../../lib/tabbar";

// Labels are the website's tabs.* keys (packages/i18n), in the chosen language.
const ITEMS: { key: "home" | "search" | "orders" | "account"; icon: IconName }[] = [
  { key: "home", icon: "home" },
  { key: "search", icon: "search" },
  { key: "orders", icon: "orders" },
  { key: "account", icon: "account" },
];

const RAIL_TONE = { bg: color.white, border: color.line, pill: color.peacock, activeFg: color.white, inactiveFg: color.muted, activeLabel: color.white, inactiveLabel: color.muted };

export default function TabsLayout() {
  const status = useSession((s) => s.status);
  const { t } = useI18n();
  const { bar, zone } = useTabBarOffsets();
  const insets = useSafeAreaInsets(); // R67: beside the rail the screens end above the system bar (no bottom bar takes it)
  const typing = useKeyboardOpen();
  const rail = usesNavRail(useWindowClass()); // R67: medium and expanded windows get a side rail, the floating bar is for phones
  const path = usePathname();
  if (status !== "signed-in") return <Redirect href="/sign-in" />;
  const items = ITEMS.map((i) => ({ key: i.key, label: t(`tabs.${i.key}`), icon: (c: string) => <Icon name={i.icon} stroke={c} /> }));
  const tabs = (
    <Tabs
      // Every tab screen ends above the band the bar floats in (R8: nothing under the bar at rest);
      // each one leaves useTabBarSpace() at the end of its scroll. R66: while typing the bar is hidden, so its band
      // is given back (on a landscape tablet the band and the keyboard left the search list no height at all).
      screenOptions={{ headerShown: false, sceneStyle: { paddingBottom: typing ? 0 : rail ? insets.bottom : zone, backgroundColor: color.porcelain } }}
      tabBar={({ state }) => typing || rail ? null : (
        <View pointerEvents="box-none" style={{ position: "absolute", left: 0, right: 0, bottom: bar, alignItems: "center" }}>
          <TabBar
            current={state.routes[state.index]?.name ?? "home"}
            onSelect={(key) => router.navigate(`/${key}` as "/home")}
            items={items}
          />
        </View>
      )}
    >
      {ITEMS.map((i) => (
        <Tabs.Screen key={i.key} name={i.key} options={{ title: t(`tabs.${i.key}`) }} />
      ))}
    </Tabs>
  );
  if (!rail) return tabs;
  const current = ITEMS.find((i) => path.startsWith(`/${i.key}`))?.key ?? "home";
  return (
    <View style={{ flex: 1, flexDirection: "row", backgroundColor: color.porcelain }}>
      <NavRail items={items} current={current} onSelect={(key) => router.navigate(`/${key}` as "/home")} tone={RAIL_TONE} />
      <View style={{ flex: 1 }}>{tabs}</View>
    </View>
  );
}
