// The kitchen shell (PartnerOrders.html): the dark rail on the left, the screen on the right.
// On a phone (portrait, lib/layout.ts) the rail becomes a tab bar along the bottom.
import { Text, DENSE_FONT_SCALE, radius, Screen, space, touch, type, useI18n, useKeyboardOpen, useSession, size } from "@bhojango/mobile-core";
import { Redirect, router, Slot, usePathname, type Href } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useKitchen } from "../../lib/data";
import { useLayout } from "../../lib/layout";
import { NewOrderTakeover, useWaiting } from "../../lib/takeover";
import { Icon, Mark, tone, type IconName } from "../../lib/ui";

type RailItem = { href: string; key: "orders" | "menu" | "payouts" | "help"; icon: IconName };

const RAIL: RailItem[] = [
  { href: "/orders", key: "orders", icon: "orders" },
  { href: "/menu", key: "menu", icon: "menu" },
  { href: "/payouts", key: "payouts", icon: "payouts" },
];

export default function KitchenLayout() {
  const status = useSession((s) => s.status);
  const kitchen = useKitchen((s) => s.kitchen);
  const path = usePathname();
  const { t } = useI18n();
  const { narrow } = useLayout(); // R67: the bottom tab bar on compact windows only, the side rail on medium and expanded ones
  // The board's loop runs in the root layout (R27: on every screen).
  const waiting = useWaiting().count;
  const typing = useKeyboardOpen(); // the phone layout's bottom bar hides while the keyboard is open
  const insets = useSafeAreaInsets(); // R83: the rail's width adds the left inset (a camera cutout on its side) it pads itself by

  if (status !== "signed-in") return <Redirect href="/sign-in" />;
  if (!kitchen) return <Redirect href="/" />;
  // R48 (launch rehearsal): before it's live, a restaurant sets up its own menu here (Menu only; the
  // application's menu step opens it). Everything else waits for approval.
  if (kitchen.status !== "active" && !path.startsWith("/menu")) return <Redirect href="/apply" />;
  if (kitchen.status !== "active") {
    return (
      <View style={[s.screen, { flexDirection: "column" }]}>
        <Screen tab style={s.applying}>
          <Pressable testID="menu-back-to-application" accessibilityRole="button" accessibilityLabel={t("partner.apply.back_to_application")}
            onPress={() => router.replace("/apply")} style={s.back}>
            <Text style={[type.label, { color: tone.white }]}>‹ {t("partner.apply.back_to_application")}</Text>
          </Pressable>
          <Text style={[type.caption, { color: tone.railText, flexShrink: 1 }]}>{t("partner.apply.menu_before_live")}</Text>
        </Screen>
        <View style={{ flex: 1 }}>
          <Slot />
        </View>
      </View>
    );
  }

  const item = (r: RailItem, extra?: object) => {
    const on = path.startsWith(r.href);
    const title = t(`partner.rail.${r.key}`);
    return (
      <Pressable key={r.href} testID={`rail-${r.key}`} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={title}
        onPress={() => router.replace(r.href as Href)} style={[s.item, narrow && s.tab, on && { backgroundColor: tone.railOn }, extra]}>
        <Icon name={r.icon} stroke={on ? tone.white : tone.railText} />
        {/* R67: sentence case, as the other apps' rails: the caption's capitals and spacing broke "PAYOUTS" over two lines at text 1.3 */}
        <Text style={[type.small, { color: on ? tone.white : tone.railText, textAlign: "center" }]} numberOfLines={2} maxFontSizeMultiplier={DENSE_FONT_SCALE}>{title}</Text>
        {r.href === "/orders" && waiting > 0 && !on ? <View style={s.dot} /> : null}
      </Pressable>
    );
  };

  // R54: a new order takes over the whole tablet on any screen (lib/takeover.tsx); it replaced R48's bar. The
  // screen under it stays mounted (hidden), so whatever was being edited is still there afterwards.
  const takeover = waiting > 0 ? <NewOrderTakeover /> : null;
  const hide = takeover ? { display: "none" as const } : null;

  const help: RailItem = { href: "/help", key: "help", icon: "help" };
  if (narrow) {
    return (
      <View style={[s.screen, { flexDirection: "column" }]}>
        <View style={[{ flex: 1 }, hide]}>
          <Slot />
        </View>
        {typing ? null : (
          <Screen edges={["left", "right", "bottom"]} style={[s.bar, hide]}>
            {[...RAIL, help].map((r) => item(r))}
          </Screen>
        )}
        {takeover}
      </View>
    );
  }

  return (
    <View style={s.screen}>
      <Screen edges={["left", "top", "bottom"]} style={[s.rail, { width: size.column + space[2] + insets.left }, hide]}>
        <View style={{ marginBottom: space[3] }}><Mark size={size.avatar} /></View>
        {RAIL.map((r) => item(r))}
        <View style={{ flex: 1 }} />
        {item(help)}
      </Screen>
      <View style={[{ flex: 1 }, hide]}>
        <Slot />
      </View>
      {takeover}
    </View>
  );
}

const s = StyleSheet.create({
  screen: { flex: 1, flexDirection: "row", backgroundColor: tone.porcelain },
  // R63: wide enough for the longest one-word label (Telugu "Payouts") at the dense 1.5x cap; two lines for the rest, never "ORDE…"
  rail: { width: size.column + space[2], backgroundColor: tone.rail, alignItems: "center", paddingVertical: space[5], gap: space[2] },
  item: { width: size.column, minHeight: touch.rider, paddingVertical: space[2], paddingHorizontal: space[1], borderRadius: radius.card, alignItems: "center", justifyContent: "center", gap: space[1] },
  // R67: on a phone each tab's label gets the tab's whole width ("Payouts" broke over two lines on the small phone at text 2.0)
  bar: { flexDirection: "row", backgroundColor: tone.rail, paddingHorizontal: space[1], paddingTop: space[2], paddingBottom: space[2], gap: 0 },
  tab: { flex: 1, width: undefined, minHeight: touch.primary, paddingHorizontal: 0 },
  applying: { flexDirection: "row", alignItems: "center", gap: space[4], backgroundColor: tone.rail, paddingHorizontal: space[4], paddingVertical: space[2] },
  back: { minHeight: touch.min, justifyContent: "center", paddingRight: space[2] },
  dot: { position: "absolute", top: 8, right: 14, width: size.dot, height: size.dot, borderRadius: space[1], backgroundColor: tone.chili },
});
