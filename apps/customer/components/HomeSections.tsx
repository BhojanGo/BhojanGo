// The personal home's parts (the website's HomeFeed / PersonalHome): the
// active-order bar, Order again, the cuisine row and the offers near you.
import { Text, color, CONTROL_FONT_SCALE, cuisineName, DENSE_FONT_SCALE, fontScale, dark, errorMessage, num, radius, space, touch, Txt, type, useI18n, size } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, useWindowDimensions, View } from "react-native";

import {
  HOME_FILTERS, minutesUntil, offerPayer, offerSubtitle, offerTitle, orderAgain, riderFirstName, type CuisineTileData, type HomeFilter, type Offer, type Order,
} from "../lib/contract";
import { okToReplaceBag } from "../lib/newBag";
import { reorder } from "../lib/orders";
import { BrandTile, photo, Photo, Thumb } from "../lib/plate";

const OFFER_TINTS = [color.plate, color.peacockTint, color.chiliTint];

/** The order on its way: kitchen, status, minutes, the rider's first name and the door PIN. Taps to tracking. */
export function ActiveOrderBar({ order, cover }: { order: Order; cover: string | null }) {
  const { t } = useI18n();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(tick);
  }, []);
  const onWay = order.status === "picked_up";
  const minutes = minutesUntil(order.estimated_delivery_time, now);
  const rider = riderFirstName(order);
  const pin = onWay ? order.pin ?? null : null; // the door PIN once picked up (R27)
  const sub = [
    minutes != null && minutes < 600 ? t("home.order_minutes", { count: minutes }) : null,
    rider ? t("home.order_rider", { rider }) : null,
    pin ? t("home.order_pin", { pin }) : null,
  ].filter(Boolean).join(" · ");
  const title = t(onWay ? "home.order_on_way" : "home.order_preparing", { kitchen: order.restaurant_name });
  // R80 (Galaxy S21, largest text): beside the photo and "Track" the title stood one word a line: Track goes under it
  const big = fontScale() >= DENSE_FONT_SCALE;
  return (
    <Pressable
      testID="active-order"
      accessibilityRole="button"
      accessibilityLabel={[title, sub, t("home.track_order")].filter(Boolean).join(". ")}
      onPress={() => router.push(`/order/${order.id}`)}
      style={{ marginHorizontal: space[5], marginTop: space[4], borderRadius: radius.card, backgroundColor: color.kohl, padding: space[3], flexDirection: "row", alignItems: "center", gap: space[3] }}
    >
      <Thumb name={order.restaurant_name} uri={cover} size={size.avatar} />
      <View style={{ flex: 1 }}>
        <Text style={[type.label, { color: dark.text }]}>{title}</Text>
        {sub ? <Text testID="active-order-sub" style={[type.small, { color: dark.muted, marginTop: space[1] }]}>{sub}</Text> : null}
        {big ? <Text style={[type.label, { color: color.kesarBright, marginTop: space[2] }]}>{t("home.track")}</Text> : null}
      </View>
      {big ? null : <Text style={[type.label, { color: color.kesarBright }]}>{t("home.track")}</Text>}
    </Pressable>
  );
}

/** The latest delivered order from up to three kitchens, each one tap from a new bag. */
export function OrderAgain({ orders, covers }: { orders: Order[]; covers: Record<string, string | null> }) {
  const { t, money } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { width: winWidth } = useWindowDimensions();
  const past = orderAgain(orders);
  if (!past.length) return null;
  // Equal cards in one horizontal row: a lone card is the full width; with more, each is the same width and the next peeks in.
  const inner = winWidth - space[5] * 2;
  const cardWidth = past.length === 1 ? inner : Math.min(280, Math.round(inner * 0.78));

  async function again(o: Order) {
    if (!(await okToReplaceBag(o.restaurant_id, t))) return; // R28: asks before clearing another kitchen's bag
    setBusy(o.id);
    setProblem(null);
    try {
      const { added, notes } = await reorder(o);
      const said = notes.map((n) => t(n.key, n.values));
      if (!added) setProblem([...said, t("home.reorder_none")].join(" "));
      else if (said.length) setProblem([...said, t("account.receipt.reorder.rest_added")].join(" "));
      else router.push("/bag");
    } catch (e) {
      setProblem(errorMessage((e as { body?: unknown }).body, t("common.error")));
    } finally {
      setBusy(null);
    }
  }

  return (
    <View style={{ marginTop: space[5] }} testID="order-again">
      <View style={{ paddingHorizontal: space[5], flexDirection: "row", justifyContent: "space-between", alignItems: "baseline" }}>
        <Txt variant="h2" accessibilityRole="header">{t("home.order_again")}</Txt>
        <Text accessibilityRole="link" onPress={() => router.push("/orders")} style={[type.label, { color: color.peacock }]}>{t("home.all_orders")}</Text>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: space[5], gap: space[3], paddingTop: space[3] }}>
        {past.map((o) => (
          <View key={o.id} style={{ width: cardWidth, flexDirection: "row", alignItems: "center", gap: space[3], padding: space[3], borderRadius: radius.card, backgroundColor: color.white, borderWidth: 1, borderColor: color.line }}>
            <Thumb name={o.restaurant_name} uri={covers[o.restaurant_id] ?? null} />
            <View style={{ flex: 1 }}>
              {/* R81: two lines (one cut "Taqueria Río…" at text 2.0); a name longer still ends in "…" on the second */}
              <Text longText numberOfLines={2} ellipsizeMode="tail" style={[type.h3, { color: color.kohl }]}>{o.restaurant_name}</Text>
              <Text style={[type.small, num, { color: color.muted }]}>{money(o.total, o.currency)}</Text>
              <Pressable
                testID={`order-again-${o.id}`}
                accessibilityRole="button"
                accessibilityLabel={t("home.order_again_from", { kitchen: o.restaurant_name })}
                disabled={busy !== null}
                onPress={() => void again(o)}
                hitSlop={8}
                style={{ minHeight: touch.min, justifyContent: "center" }}
              >
                <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: color.peacock, opacity: busy && busy !== o.id ? 0.5 : 1 }]}>
                  {busy === o.id ? t("common.loading") : t("home.order_again_button")}
                </Text>
              </Pressable>
            </View>
          </View>
        ))}
      </ScrollView>
      {problem ? <Text accessibilityRole="alert" style={[type.small, { color: color.chili, paddingHorizontal: space[5], marginTop: space[2] }]}>{problem}</Text> : null}
    </View>
  );
}

/** Cuisines with 2+ kitchens, each with its own photo; a tap filters the kitchens (again: all of them). */
export function CuisineRow({ tiles, selected, onSelect }: { tiles: CuisineTileData[]; selected: string | null; onSelect: (name: string | null) => void }) {
  const { t } = useI18n();
  if (!tiles.length) return null;
  return (
    <View style={{ marginTop: space[5] }}>
      <Txt variant="h2" accessibilityRole="header" style={{ paddingHorizontal: space[5] }}>{t("home.craving")}</Txt>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: space[5], gap: space[4], paddingTop: space[3] }}>
        {tiles.map((c) => {
          const on = selected === c.name;
          return (
            <Pressable key={c.name} testID={`cuisine-${c.name}`} accessibilityRole="button" accessibilityState={{ selected: on }}
              accessibilityLabel={cuisineName(t, c.name)} onPress={() => onSelect(on ? null : c.name)} style={{ minWidth: size.chipMin, maxWidth: size.columnLg, alignItems: "center" }}>
              <View style={{ width: size.cuisine, height: size.cuisine, borderRadius: space[8] + space[1], borderWidth: 3, borderColor: on ? color.peacock : color.white, overflow: "hidden", backgroundColor: color.peacockTint, alignItems: "center", justifyContent: "center" }}>
                <Photo uri={photo(c.photo, 400)} style={{ width: size.cuisinePhoto, height: size.cuisinePhoto }}
                  fallback={<BrandTile width={size.cuisinePhoto} height={size.cuisinePhoto} rounded={33} />} />
              </View>
              {/* R63: the tile grows with its name (a sideways row), two lines at most: "North Indi…" was cut at 76 dp */}
              <Text numberOfLines={2} maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { marginTop: space[2], textAlign: "center", color: on ? color.peacockDeep : color.kohl }]}>{cuisineName(t, c.name)}</Text>
            </Pressable>
          );
        })}
      </ScrollView>
    </View>
  );
}

/** R86: the website's filter chips (Open now, Under 30 min, Offers, Veg only, Free delivery), a sideways row; each
 * toggles; "Free delivery" only when a restaurant here funds it. */
export function FilterChips({ on, onToggle, free }: { on: ReadonlySet<HomeFilter>; onToggle: (f: HomeFilter) => void; free: boolean }) {
  const { t } = useI18n();
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} testID="home-filters" accessibilityLabel={t("home.filters")}
      contentContainerStyle={{ paddingHorizontal: space[5], gap: space[2], paddingTop: space[3] }}>
      {HOME_FILTERS.filter((f) => f !== "free" || free).map((f) => {
        const pressed = on.has(f);
        return (
          <Pressable key={f} testID={`filter-${f}`} accessibilityRole="button" accessibilityState={{ selected: pressed }} onPress={() => onToggle(f)}
            style={{ minHeight: touch.min, justifyContent: "center", paddingHorizontal: space[4], paddingVertical: space[1], borderRadius: radius.pill,
              borderWidth: 1, borderColor: pressed ? color.kohl : color.line, backgroundColor: pressed ? color.kohl : color.white }}>
            <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: pressed ? color.white : color.kohl }]}>{t(`home.filter_${f}`)}</Text>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

/** Offers near you; every one says who pays for it. */
const OFFER_PHOTO_WIDTH = 96;

export function OfferRow({ offers, currency, covers }: { offers: Offer[]; currency?: string | null; covers: Record<string, string | null> }) {
  const { t, money } = useI18n();
  if (!offers.length) return null;
  return (
    <View style={{ marginTop: space[5] }} testID="offers">
      <View style={{ paddingHorizontal: space[5] }}>
        <Txt variant="h2" accessibilityRole="header">{t("offers.near_you")}</Txt>
        <Txt variant="small" style={{ color: color.muted, marginTop: space[1] }}>{t("offers.who_pays")}</Txt>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: space[5], gap: space[3], paddingTop: space[3] }}>
        {offers.slice(0, 6).map((o, i) => {
          const kitchenId = o.restaurant?.id as string | undefined;
          const cover = kitchenId ? (covers[kitchenId] ?? null) : null;
          return (
            <Pressable key={o.id} testID={`offer-${o.id}`} accessibilityRole="button" disabled={!kitchenId}
              onPress={() => kitchenId && router.push(`/restaurant/${kitchenId}`)}
              style={{ width: size.card, minHeight: size.art, flexDirection: "row", borderRadius: radius.card, overflow: "hidden", backgroundColor: OFFER_TINTS[i % 3] }}>
              <View style={{ flex: 1, padding: space[4], justifyContent: "center", marginRight: cover ? OFFER_PHOTO_WIDTH : 0 }}>
                <Text style={[type.h3, { color: color.kohl }]}>{offerTitle(o, t, money, currency)}</Text>
                <Text style={[type.small, { color: dark.line, marginTop: space[1] }]}>{offerSubtitle(o, t, money, currency)}</Text>
                <Text style={[type.caption, { color: color.muted, marginTop: space[2] }]}>{offerPayer(o, t)}</Text>
              </View>
              {cover ? <Photo uri={photo(cover, 400)} style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: OFFER_PHOTO_WIDTH }} /> : null}
            </Pressable>
          );
        })}
      </ScrollView>
    </View>
  );
}
