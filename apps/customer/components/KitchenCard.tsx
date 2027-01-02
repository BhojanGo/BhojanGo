// A kitchen on home and search, as the website's KitchenCard: its own cover or
// initials tile, the offer with who pays, the heart, "New" or "★4.6 (23)",
// cuisines and distance, minutes and the delivery fee, closed until when.
import { Text, color, cuisineName, radius, space, textFont, touch, Txt, type, useI18n } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useState } from "react";
import { Pressable, useWindowDimensions, View } from "react-native";

import { offerBadge, ratingOf, type KitchenCard as Kitchen } from "../lib/contract";
import { kitchenPhoto, KitchenCover } from "../lib/plate";
import { useDiscoverStore } from "../lib/restaurants";
import { FavouriteHeart } from "./Heart";

/** "New" until a kitchen has 5 ratings, then "★4.6 (23)". */
export function RatingBadge({ x, testID }: { x: Parameters<typeof ratingOf>[0]; testID?: string }) {
  const { t, number } = useI18n();
  const r = ratingOf(x);
  if (r.new) {
    return (
      <View testID={testID ?? "rating-new"} style={{ borderRadius: space[2], backgroundColor: color.peacockTint, paddingHorizontal: space[2], paddingVertical: space[1] }}>
        <Text style={[type.caption, { color: color.peacockDeep }]}>{t("common.new")}</Text>
      </View>
    );
  }
  const stars = number(r.stars, 1);
  return (
    <Text testID={testID ?? "rating"} accessibilityLabel={t("common.rating_label", { stars, count: r.count })} style={[type.label, { color: color.kohl }]}>
      {t("common.rating_short", { stars, count: r.count })}
    </Text>
  );
}

/** A distance as /discover sends it (already in the country's unit). */
export function useCardDistance() {
  const { t, number } = useI18n();
  return (value: number | null | undefined, unit: string | null | undefined) =>
    value != null && unit ? t(`app.units.${unit}`, { value: number(value, 1) }) : null;
}

/** R36: the list's photo ratio (wide, so about three restaurants show on a phone screen). */
export const CARD_PHOTO_RATIO = 2.4;

/** R36: what the card's third line says: minutes and fee, pickup only, closed until when, or too far. */
// "Opening soon · opens Jan 22 10:00 am": no "Closed" in front of a restaurant that isn't open yet.
const OPENS = { today: "common.opens", day: "common.opens_day" };

export function cardStatus(k: Pick<Kitchen, "open_now" | "deliverable" | "closed_for_now" | "not_taking_orders" | "opens_at"> & { pickup_only?: boolean; paused?: boolean; busy?: boolean; opening_soon?: boolean }):
  "open" | "pickup_only" | "closed" | "too_far" {
  // too far and no pickup can never be ordered here, open or not; a pickup-only kitchen that's closed says when it opens
  if (k.deliverable === false && !k.pickup_only) return "too_far";
  if (!k.open_now) return "closed";
  if (k.deliverable === false) return "pickup_only";
  return "open";
}

export function KitchenCard({ k, currency, unit, compact = false, columns = 1, onSelect, selected = false }: {
  k: Kitchen; currency?: string | null; unit?: string | null; compact?: boolean; columns?: number;
  /** R66: beside a menu (a tablet on its side): choosing a card shows its menu in the pane, it does not navigate. */
  onSelect?: (id: string) => void; selected?: boolean;
}) {
  const { t, money, opens } = useI18n();
  const dist = useCardDistance();
  const { width } = useWindowDimensions();
  const [cardWidth, setCardWidth] = useState(0); // R66: the card's own width (a grid cell, a pane), not the window's
  // R27: "Closed · opens 6:30 am" (another day: "Closed · opens Sat 6:30 am") on the kitchen's city clock.
  const zone = useDiscoverStore((s) => s.data?.timezone ?? null);
  const fee = k.delivery_fee != null ? Number(k.delivery_fee) : null;
  const status = cardStatus(k);
  // R36: one line under the name: rating, first cuisine, distance (the rating never shares the name's line)
  const meta = [k.cuisine_types[0] ? cuisineName(t, k.cuisine_types[0]) : null, dist(k.distance, unit) ?? k.area].filter(Boolean).join(" · ");
  const own = cardWidth || (width - space[5] * 2 - space[4] * (columns - 1)) / columns;
  const height = Math.round(Math.min(own, 560) / CARD_PHOTO_RATIO) - (compact ? 8 : 0);
  const dim = status !== "open";
  return (
    <View testID={`kitchen-card-${k.slug}`} onLayout={(e) => setCardWidth(Math.round(e.nativeEvent.layout.width))}>
      <Pressable accessibilityRole="button" accessibilityLabel={k.name} onPress={() => (onSelect ? onSelect(k.id) : router.push(`/restaurant/${k.id}`))}
        accessibilityState={{ selected }}
        style={{ backgroundColor: color.white, borderRadius: radius.card, overflow: "hidden", borderWidth: selected ? 2 : 0, borderColor: color.peacock }}>
        <View testID="card-photo" style={{ height }}>
          <KitchenCover name={k.name} cover={kitchenPhoto(k)} height={height} />
          {k.offer ? (
            // the heart sits at the photo's top right: the badge wraps to a second line before it reaches it
            <View style={{ position: "absolute", left: space[3], top: space[3], right: space[3] + touch.min + space[2] }} pointerEvents="none">
              <View testID="offer-badge" style={{ alignSelf: "flex-start", paddingHorizontal: space[3], paddingVertical: space[1], borderRadius: radius.pill, backgroundColor: color.kohl }}>
                <Text style={[type.caption, { color: color.white }]}>{offerBadge(k.offer, t, money, currency)}</Text>
              </View>
            </View>
          ) : null}
          {dim ? <View style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: `${color.white}66` }} /> : null}
        </View>
        <View style={{ paddingHorizontal: space[4], paddingTop: space[3], paddingBottom: space[4], gap: space[1] }}>
          <Txt testID="card-name" variant="h3">{k.name}</Txt>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[2], flexWrap: "wrap" }}>
            <RatingBadge x={k} />
            {/* R81: no leading "·": when the row wraps at a big text size the line started with it, before the cuisine */}
            {meta ? <Text style={[type.small, { color: color.muted, flexShrink: 1 }]}>{meta}</Text> : null}
          </View>
          <Text testID="card-status" style={[type.small, { color: color.kohl }]}>
            {status === "open" ? (
              <>
                {k.busy ? <Text testID="busy" style={[textFont("700"), { color: color.kohl }]}>{t("common.busy")} · </Text> : null}
                <Text style={textFont("700")}>{t("common.minutes", { min: k.eta_min, max: k.eta_max })}</Text>
                {fee !== null ? " · " : ""}
                {fee !== null ? (
                  k.free_delivery || fee === 0 ? (
                    <Text style={[textFont("700"), { color: color.peacock }]}>{t("common.free_delivery")}</Text>
                  ) : (
                    t("common.delivery_fee", { fee: money(fee, currency) })
                  )
                ) : null}
              </>
            ) : status === "pickup_only" ? (
              <Text testID="pickup-only" style={[textFont("700"), { color: color.peacock }]}>{t("common.pickup_only")}</Text>
            ) : status === "too_far" ? (
              <Text testID="too-far" style={{ color: color.muted }}>{t("common.too_far")}</Text>
            ) : k.closed_for_now ? (
              <Text testID="closed-for-now" style={{ color: color.muted }}>{t("kitchen.closed_for_now")}</Text>
            ) : k.opening_soon ? (
              <Text testID="opening-soon" style={{ color: color.muted }}>{[t("common.opening_soon"), k.opens_at ? opens(k.opens_at, zone, OPENS) : null].filter(Boolean).join(" · ")}</Text>
            ) : k.paused ? (
              <Text testID="paused" style={{ color: color.muted }}>{[t("common.paused"), k.opens_at ? opens(k.opens_at, zone, OPENS) : null].filter(Boolean).join(" · ")}</Text>
            ) : k.not_taking_orders ? (
              <Text testID="not-taking-orders" style={{ color: color.muted }}>{t(k.temporarily_unavailable ? "kitchen.temporarily_unavailable" : "kitchen.not_taking_orders")}</Text>
            ) : (
              <Text testID="closed" style={{ color: color.muted }}>{k.opens_at ? opens(k.opens_at, zone) : t("common.closed")}</Text>
            )}
          </Text>
        </View>
      </Pressable>
      <View style={{ position: "absolute", right: space[3], top: space[3] }}>
        <FavouriteHeart kind="restaurant" id={k.id} name={k.name} />
      </View>
    </View>
  );
}
