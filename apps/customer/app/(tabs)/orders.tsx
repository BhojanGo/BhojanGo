// Your orders (WebOrders): what's on its way first (tap to track), then past
// orders (tap for the receipt: items, the fair bill, the PDF, rate, report).
import { Text, color, inZone, num, measure, Panes, radius, Screen, size, space, StatusPill, Txt, type, useI18n, useWindowClass } from "@bhojango/mobile-core";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Pressable, RefreshControl, SectionList, View } from "react-native";

import { isActive, itemsSummary, listOrders, orderCode, statusLabel, type Order } from "../../lib/account";
import { LinkButton, ui } from "../../lib/account-ui";
import { ReceiptView } from "../account/receipt/[id]";
import { TrackingView } from "../order/[id]";
import { paidAfterRefunds } from "../../lib/contract";
import { TabEnd, useTabBarSpace } from "../../lib/tabbar";

function OrderRow({ o, index, onSelect, selected = false }: { o: Order; index: number; onSelect?: (o: Order) => void; selected?: boolean }) {
  const { t, bill, date, time } = useI18n();
  const active = isActive(o.status);
  const at = o.placed_at ?? o.created_at;
  const status = statusLabel(t, o.status, o.fulfillment);
  const tz = inZone(o.time_zone); // the order's city, never the phone's
  const { paid, refunded } = paidAfterRefunds(o); // R28: what was actually paid, after refunds
  return (
    <Pressable testID={active ? `active-order-${index}` : `past-order-${index}`} accessibilityRole="button"
      accessibilityLabel={`${o.restaurant_name}, ${status}, ${bill(paid, o.currency)}${refunded ? `, ${t("account.orders.refunded", { amount: bill(refunded, o.currency) })}` : ""}`}
      accessibilityState={{ selected }}
      onPress={() => (onSelect ? onSelect(o) : router.push(active ? `/order/${o.id}` : `/account/receipt/${o.id}`))}
      style={({ pressed }) => [{ backgroundColor: color.white, borderRadius: radius.card, padding: space[4], gap: space[2] }, (active || selected) && { borderWidth: 1.5, borderColor: color.peacock }, selected && { backgroundColor: color.peacockMist }, pressed && { opacity: 0.85 }]}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space[2] }}>
        <Txt variant="h3" style={{ flex: 1 }}>{o.restaurant_name}</Txt>
        <Text testID={`order-paid-${index}`} style={[type.label, num, { color: color.kohl }]}>{bill(paid, o.currency)}</Text>
      </View>
      {refunded ? <Text testID={`order-refunded-${index}`} style={[ui.small, num]}>{t("account.orders.refunded", { amount: bill(refunded, o.currency) })}</Text> : null}
      <Text style={ui.small}>{itemsSummary(o)}</Text>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3] }}>
        <Text style={[ui.small, { flex: 1 }]}>{t("app.orders.when", { date: date(at, tz), time: time(at, tz), code: orderCode(o.id) })}</Text>
        <StatusPill status={o.status} label={status} />
      </View>
    </Pressable>
  );
}

export default function Orders() {
  const { t } = useI18n();
  const bottom = useTabBarSpace();
  const expanded = useWindowClass() === "expanded";
  const [picked, setPicked] = useState<string | null>(null);
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    listOrders()
      .then((o) => { setOrders(o); setError(false); })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);
  useFocusEffect(load);

  const all = orders ?? [];
  const sections = [
    { key: "active", title: t("account.orders.active"), data: all.filter((o) => isActive(o.status)) },
    { key: "past", title: t("app.orders.past"), data: all.filter((o) => !isActive(o.status)) },
  ].filter((s) => s.data.length);

  // R66: a tablet on its side: the orders beside the chosen order (its tracking while active, else its receipt)
  const chosen = (expanded ? all.find((o) => o.id === picked) ?? sections[0]?.data[0] : null) ?? null;
  const list = (
    <View style={{ flex: 1 }}>
      <Txt variant="h2" accessibilityRole="header" style={{ padding: space[5] }}>{t("account.orders.title")}</Txt>
      <SectionList
        testID="orders-list"
        sections={sections}
        keyExtractor={(o) => o.id}
        stickySectionHeadersEnabled={false}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}
        contentContainerStyle={[{ paddingHorizontal: space[5], gap: space[3], paddingBottom: bottom }, expanded ? null : measure()]}
        renderSectionHeader={({ section }) => (
          <Text testID={`orders-${section.key}`} accessibilityRole="header" style={[ui.eyebrow, { marginTop: space[2] }]}>{section.title}</Text>
        )}
        renderItem={({ item, index, section }) => (
          <View testID={section === sections[sections.length - 1] && index === section.data.length - 1 ? "orders-last" : undefined}>
            <OrderRow o={item} index={index} onSelect={expanded ? (o) => setPicked(o.id) : undefined} selected={expanded && item.id === chosen?.id} />
          </View>
        )}
        ListFooterComponent={<TabEnd tab="orders" />}
        ListEmptyComponent={
          error ? (
            <View testID="orders-last" style={{ gap: space[2] }}>
              <Text testID="orders-error" accessibilityRole="alert" style={ui.muted}>{t("account.orders.error")}</Text>
              <LinkButton title={t("common.retry")} onPress={load} />
            </View>
          ) : orders ? (
            <View testID="orders-last" style={{ gap: space[2] }}>
              <Text testID="no-orders" style={ui.muted}>{t("account.orders.empty")}</Text>
              <LinkButton title={t("account.orders.find_food")} onPress={() => router.navigate("/home")} />
            </View>
          ) : (
            <Text testID="orders-last" style={ui.muted}>{t("account.loading")}</Text>
          )
        }
      />
    </View>
  );
  return (
    <Screen tab style={ui.screen}>
      {expanded ? (
        <Panes listWidth={size.railLg} divider={color.line} list={list}
          detail={chosen ? (isActive(chosen.status) ? <TrackingView key={chosen.id} id={chosen.id} embedded /> : <ReceiptView key={chosen.id} id={chosen.id} embedded />) : <View testID="pane-empty" style={{ flex: 1 }} />} />
      ) : list}
    </Screen>
  );
}
