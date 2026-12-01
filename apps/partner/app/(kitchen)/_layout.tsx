// The kitchen shell (PartnerOrders.html): the dark rail on the left, the screen on the right.
// On a phone (portrait, lib/layout.ts) the rail becomes a tab bar along the bottom.
import { DENSE_FONT_SCALE, SafeAreaView, type, useI18n, useSession } from "@bhojango/mobile-core";
import { Redirect, router, Slot, usePathname, type Href } from "expo-router";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { useBoard, NEW } from "../../lib/board";
import { useKitchen } from "../../lib/data";
import { useLayout } from "../../lib/layout";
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
  const { narrow } = useLayout();
  // The board's loop runs in the root layout (R27: on every screen).
  const waiting = useBoard((s) => s.orders.filter((o) => NEW.includes(o.status)).length);

  if (status !== "signed-in") return <Redirect href="/sign-in" />;
  if (!kitchen) return <Redirect href="/" />;
  // R48 (launch rehearsal): before it's live, a restaurant sets up its own menu here (Menu only; the
  // application's menu step opens it). Everything else waits for approval.
  if (kitchen.status !== "active" && !path.startsWith("/menu")) return <Redirect href="/apply" />;
  if (kitchen.status !== "active") {
    return (
      <View style={[s.screen, { flexDirection: "column" }]}>
        <SafeAreaView edges={["left", "top", "right"]} style={s.applying}>
          <Pressable testID="menu-back-to-application" accessibilityRole="button" accessibilityLabel={t("partner.apply.back_to_application")}
            onPress={() => router.replace("/apply")} style={s.back}>
            <Text style={[type.label, { color: tone.white }]}>‹ {t("partner.apply.back_to_application")}</Text>
          </Pressable>
          <Text style={[type.caption, { color: tone.railText, flexShrink: 1 }]} numberOfLines={2}>{t("partner.apply.menu_before_live")}</Text>
        </SafeAreaView>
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
        <Text style={[type.caption, { color: on ? tone.white : tone.railText, textAlign: "center" }]} numberOfLines={1} maxFontSizeMultiplier={DENSE_FONT_SCALE}>{title}</Text>
        {r.href === "/orders" && waiting > 0 && !on ? <View style={s.dot} /> : null}
      </Pressable>
    );
  };

  // R48 (launch rehearsal): an order rang while the owner was on Menu & store, with only a dot on Orders to show it,
  // and it was cancelled after 3 minutes unanswered. Away from Orders, a bar across the screen says so.
  const banner = waiting > 0 && !path.startsWith("/orders") ? (
    <SafeAreaView edges={narrow ? ["left", "top", "right"] : ["top", "right"]} style={s.newOrder}>
      <Pressable testID="new-order-banner" accessibilityRole="button" accessibilityLabel={t("partner.orders.new_order_bar")}
        onPress={() => router.replace("/orders" as Href)} style={s.newOrderTap}>
        <Text style={[type.label, { color: tone.white }]}>{t("partner.orders.new_order_bar")}</Text>
      </Pressable>
    </SafeAreaView>
  ) : null;

  const help: RailItem = { href: "/help", key: "help", icon: "help" };
  if (narrow) {
    return (
      <View style={[s.screen, { flexDirection: "column" }]}>
        {banner}
        <View style={{ flex: 1 }}>
          <Slot />
        </View>
        <SafeAreaView edges={["left", "right", "bottom"]} style={s.bar}>
          {[...RAIL, help].map((r) => item(r))}
        </SafeAreaView>
      </View>
    );
  }

  return (
    <View style={s.screen}>
      <SafeAreaView edges={["left", "top", "bottom"]} style={s.rail}>
        <View style={{ marginBottom: 12 }}><Mark size={40} /></View>
        {RAIL.map((r) => item(r))}
        <View style={{ flex: 1 }} />
        {item(help)}
      </SafeAreaView>
      <View style={{ flex: 1 }}>
        {banner}
        <View style={{ flex: 1 }}>
          <Slot />
        </View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  screen: { flex: 1, flexDirection: "row", backgroundColor: tone.porcelain },
  rail: { width: 88, backgroundColor: tone.rail, alignItems: "center", paddingVertical: 20, gap: 8 },
  item: { width: 72, height: 64, borderRadius: 16, alignItems: "center", justifyContent: "center", gap: 4 },
  bar: { flexDirection: "row", backgroundColor: tone.rail, paddingHorizontal: 8, paddingTop: 6, paddingBottom: 6, gap: 4 },
  tab: { flex: 1, width: undefined, height: 56 },
  applying: { flexDirection: "row", alignItems: "center", gap: 16, backgroundColor: tone.rail, paddingHorizontal: 16, paddingVertical: 8 },
  back: { minHeight: 44, justifyContent: "center", paddingRight: 8 },
  newOrder: { backgroundColor: tone.chili },
  newOrderTap: { minHeight: 56, justifyContent: "center", alignItems: "center", paddingHorizontal: 16 },
  dot: { position: "absolute", top: 8, right: 14, width: 10, height: 10, borderRadius: 5, backgroundColor: tone.chili },
});
