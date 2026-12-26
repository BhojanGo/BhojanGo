import { Text, DENSE_FONT_SCALE, NavRail, space, type, useI18n, useKeyboardOpen, usesNavRail, useSession, useWindowClass } from "@bhojango/mobile-core";
import { Redirect, router, Tabs, usePathname, type Href } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Icon, type IconName } from "../../lib/icons";
import { useLive } from "../../lib/rider";
import { night, touch } from "../../lib/theme";

const TABS: { name: "drive" | "earnings" | "account"; icon: IconName }[] = [
  { name: "drive", icon: "drive" },
  { name: "earnings", icon: "wallet" },
  { name: "account", icon: "account" },
];

const RAIL_TONE = { bg: night.surface, border: night.line, pill: night.ground, activeFg: night.kesar, inactiveFg: night.muted, activeLabel: night.text, inactiveLabel: night.muted };

export default function TabsLayout() {
  const status = useSession((s) => s.status);
  const offered = useLive((s) => s.now?.state.status === "offered" && !!s.now.offer);
  const insets = useSafeAreaInsets();
  const typing = useKeyboardOpen();
  const { t: tr } = useI18n();
  const rail = usesNavRail(useWindowClass()); // R67: a side rail on medium and expanded windows, the bottom bar on phones
  const path = usePathname();
  if (status !== "signed-in") return <Redirect href="/sign-in" />;

  const tabs = (
    <Tabs
      // R67: beside the rail there is no bottom bar to take the system bar's inset: the screen ends above it (an offer's sheet does its own)
      screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: night.ground, paddingBottom: rail && !offered ? insets.bottom : 0 } }}
      tabBar={({ state }) =>
        offered || typing || rail ? null : (
          <View style={[styles.bar, { paddingBottom: insets.bottom > 0 ? insets.bottom + space[1] : space[2] }]}>
            {TABS.map((t, i) => {
              const on = state.index === i;
              const title = tr(`rider.tabs.${t.name}`);
              return (
                <Pressable key={t.name} testID={`tab-${t.name}`} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={title}
                  onPress={() => router.navigate(`/${t.name}` as Href)} style={styles.tab}>
                  <Icon name={t.icon} stroke={on ? night.kesar : night.muted} />
                  <Text numberOfLines={1} maxFontSizeMultiplier={DENSE_FONT_SCALE} style={[type.small, { color: on ? night.text : night.muted }]}>{title}</Text>
                </Pressable>
              );
            })}
          </View>
        )
      }
    >
      {TABS.map((t) => <Tabs.Screen key={t.name} name={t.name} options={{ title: tr(`rider.tabs.${t.name}`) }} />)}
    </Tabs>
  );
  if (!rail) return tabs;
  const current = TABS.find((x) => path.startsWith(`/${x.name}`))?.name ?? "drive";
  // Hidden while an offer is up, as the bar is: the offer's map then has the full width. The same tree either way, so an offer
  // arriving never remounts the tabs (and the Drive screen under it).
  return (
    <View style={{ flex: 1, flexDirection: "row", backgroundColor: night.ground }}>
      {offered ? null : (
        <NavRail items={TABS.map((x) => ({ key: x.name, label: tr(`rider.tabs.${x.name}`), icon: (c: string) => <Icon name={x.icon} stroke={c} /> }))}
          current={current} onSelect={(key) => router.navigate(`/${key}` as Href)} tone={RAIL_TONE} />
      )}
      <View style={{ flex: 1 }}>{tabs}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: "row", backgroundColor: night.surface, borderTopWidth: 1, borderTopColor: night.line, paddingTop: space[2] },
  tab: { flex: 1, alignItems: "center", gap: space[1], minHeight: touch.min, justifyContent: "center" },
});
