// Search the kitchens that deliver to the drop point. With nothing typed: the cuisine row and every kitchen
// (the same /discover answer as home). R36: once something is typed the cuisine row goes, and
// /discover/search answers with "Restaurants" (name, cuisine, tag) and "Dishes" (dish names: "curry" finds
// every kitchen's curries), each dish with its kitchen, price and an add button.
import { Text, api, color, CONTROL_FONT_SCALE, Input, LoadError, radius, Screen, space, Txt, type, unwrap, useBag, useI18n, type CoreSchemas, touch, size, measure } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, SectionList, StyleSheet, View } from "react-native";

import { CuisineRow } from "../../components/HomeSections";
import { KitchenCard } from "../../components/KitchenCard";
import { cuisineTiles, ofCuisine, type KitchenCard as Kitchen } from "../../lib/contract";
import { photo, Photo } from "../../lib/plate";
import { useDiscover } from "../../lib/restaurants";
import { TabEnd, useTabBarSpace } from "../../lib/tabbar";
import { useWhere } from "../../lib/where";

/** R81: the search hint's cap, as on the home bar (14 sp at most 1.15x: whole on a 340 dp phone at text 2.0). */
const HINT_FONT_SCALE = 1.15;

type Hits = CoreSchemas["SearchOut"];
type Dish = CoreSchemas["DishHit"];
type Row = { kind: "kitchen"; k: Kitchen } | { kind: "dish"; d: Dish };

/** R36: the server's search for 2+ characters (debounced), for the same point as the list. */
function useSearch(lat: number | null, lng: number | null, q: string) {
  const needle = q.trim();
  const key = lat != null && lng != null && needle.length >= 2 ? `${lat},${lng},${needle}` : null;
  const [got, setGot] = useState<{ key: string; hits: Hits | null } | null>(null);
  useEffect(() => {
    if (!key || lat == null || lng == null) return;
    let live = true;
    const timer = setTimeout(() => {
      api.core.GET("/api/v1/discover/search", { params: { query: { q: needle, lat, lng } } })
        .then((r) => { if (live) setGot({ key, hits: unwrap(r) }); })
        .catch(() => { if (live) setGot({ key, hits: null }); });
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [key, lat, lng, needle]);
  const hits = key && got?.key === key ? got.hits : null;
  return { hits, busy: !!key && got?.key !== key };
}

export default function Search() {
  const { t } = useI18n();
  const bottom = useTabBarSpace();
  const point = useWhere((s) => s.point);
  const market = useWhere((s) => s.market);
  const where = market?.serviceable ? point : null;
  const { data, kitchens, loading, error, failure, reload } = useDiscover(where);
  const [q, setQ] = useState("");
  const [cuisine, setCuisine] = useState<string | null>(null);
  const tiles = useMemo(() => cuisineTiles(data?.cuisines, kitchens), [data, kitchens]);
  const needle = q.trim().toLocaleLowerCase();
  const typed = needle.length > 0;
  const { hits, busy } = useSearch(where?.lat ?? null, where?.lng ?? null, q);
  // One letter: the list filtered here; two or more: the server's restaurants and dishes.
  const local = ofCuisine(kitchens, typed ? null : cuisine).filter(
    (k) => !needle || [k.name, k.area ?? "", ...k.cuisine_types, ...k.tags].join(" ").toLocaleLowerCase().includes(needle),
  );
  const restaurants: Kitchen[] = hits ? hits.restaurants ?? [] : local;
  const dishes: Dish[] = hits ? hits.dishes ?? [] : [];
  const sections: { key: string; title: string | null; data: Row[] }[] = [
    ...(restaurants.length ? [{ key: "restaurants", title: typed ? t("app.search.restaurants") : null, data: restaurants.map((k): Row => ({ kind: "kitchen", k })) }] : []),
    ...(dishes.length ? [{ key: "dishes", title: t("app.search.dishes"), data: dishes.map((d): Row => ({ kind: "dish", d })) }] : []),
  ];
  const count = restaurants.length + dishes.length;
  return (
    <Screen tab style={{ flex: 1, backgroundColor: color.porcelain }}>
      <View style={[{ padding: space[5], gap: space[4] }, measure(size.content)]}>
        <Txt variant="h2" accessibilityRole="header">{t("tabs.search")}</Txt>
        {/* R81: the hint as the home bar has it (14 sp, capped at 1.15x, two lines if a language needs them): as the field's
            placeholder at text 2.0 it was cut to "Search food or restaur…" on a 340 dp phone. What's typed keeps the field's size. */}
        <View>
          <Input testID="search-input" shape="pill" maxFontSizeMultiplier={CONTROL_FONT_SCALE} value={q} onChangeText={setQ} autoFocus
            accessibilityLabel={t("common.search_label")} accessibilityHint={t("app.home.search_hint")} />
          {q ? null : (
            <View pointerEvents="none" style={[StyleSheet.absoluteFill, { justifyContent: "center", paddingHorizontal: space[4] }]}>
              <Text testID="search-hint" numberOfLines={2} maxFontSizeMultiplier={HINT_FONT_SCALE} style={[type.small, { color: color.muted }]}>{t("app.home.search_hint")}</Text>
            </View>
          )}
        </View>
      </View>
      <SectionList
        sections={sections}
        keyExtractor={(r) => (r.kind === "kitchen" ? `k-${r.k.id}` : `d-${r.d.id}`)}
        keyboardShouldPersistTaps="handled"
        stickySectionHeadersEnabled={false}
        // R36: the cuisine circles only before anything is typed
        ListHeaderComponent={typed ? undefined : (
          <View testID="search-cuisines" style={{ marginTop: -space[5], marginBottom: space[4], marginHorizontal: -space[5] }}>
            <CuisineRow tiles={tiles} selected={cuisine} onSelect={setCuisine} />
          </View>
        )}
        contentContainerStyle={[{ paddingHorizontal: space[5], gap: space[3], paddingBottom: bottom }, measure(size.content)]}
        renderSectionHeader={({ section }) => section.title ? (
          <Txt testID={`search-${section.key}`} variant="h3" accessibilityRole="header" style={{ paddingTop: space[2] }}>{section.title}</Txt>
        ) : null}
        ListEmptyComponent={
          <View testID="search-last">
            {/* R9: the kitchens didn't load (offline, our servers): say so and Retry, not "no restaurants". */}
            {error && !kitchens.length ? <LoadError error={failure} onRetry={reload} />
              : loading || busy ? <ActivityIndicator color={color.peacock} />
              : <Txt style={{ color: color.muted }}>{needle ? t("app.search.no_match", { q: q.trim() }) : kitchens.length ? t("home.no_filter_match") : t("home.no_kitchens")}</Txt>}
          </View>
        }
        ListFooterComponent={<TabEnd tab="search" />}
        renderItem={({ item, index, section }) => {
          const last = section.key === sections[sections.length - 1]?.key && index === section.data.length - 1 && count > 0;
          return (
            <View testID={last ? "search-last" : undefined}>
              {item.kind === "kitchen"
                ? <KitchenCard k={item.k} currency={data?.currency} unit={data?.distance_unit} compact />
                : <DishResult d={item.d} currency={data?.currency ?? null} />}
            </View>
          );
        }}
      />
    </Screen>
  );
}

/** R36: a dish found by name: its name, its kitchen, its price, and add (or open it when there's a choice to make).
 *  R47: only dishes the menu shows now (the API's rule); a sold-out one says "Sold out", with no add. */
function DishResult({ d, currency }: { d: Dish; currency: string | null }) {
  const { t, money } = useI18n();
  const bag = useBag();
  const orderable = d.open_now && (d.deliverable || d.pickup_only);
  const qty = bag.restaurantId === d.restaurant_id ? bag.lines.filter((l) => l.menuItemId === d.id).reduce((n, l) => n + l.quantity, 0) : 0;
  const open = () => router.push({ pathname: "/item", params: { restaurantId: d.restaurant_id, itemId: d.id } });
  const add = () => {
    if (!orderable || d.sold_out) return;
    if (d.has_options || (bag.restaurantId && bag.restaurantId !== d.restaurant_id)) return open();
    if (d.pickup_only) bag.setFulfillment("pickup");
    bag.add({ id: d.restaurant_id, name: d.restaurant_name, currency }, { menuItemId: d.id, name: d.name, unitPrice: Number(d.price), quantity: 1, picks: [], summary: "" });
  };
  const pic = photo(d.photo_url, 400);
  return (
    <Pressable testID={`dish-hit-${d.id}`} accessibilityRole="button" accessibilityLabel={`${d.name}, ${d.restaurant_name}${d.sold_out ? `, ${t("kitchen.sold_out")}` : ""}`}
      onPress={() => router.push(`/restaurant/${d.restaurant_id}`)}
      style={{ flexDirection: "row", alignItems: "center", gap: space[3], padding: space[3], borderRadius: radius.card, backgroundColor: color.white }}>
      {pic ? <Photo uri={pic} label={d.name} style={{ width: size.thumb, height: size.thumb, borderRadius: radius.card }} /> : null}
      <View style={{ flex: 1, gap: space[1] }}>
        <Text style={[type.label, { color: color.kohl }]}>{d.name}</Text>
        <Text testID="dish-hit-restaurant" style={[type.small, { color: color.muted }]}>{d.restaurant_name}</Text>
        <Text style={[type.label, { color: color.kohl }]}>{money(d.price, currency)}</Text>
        {d.sold_out ? <Text testID={`dish-hit-sold-out-${d.id}`} style={[type.small, { color: color.chili }]}>{t("kitchen.sold_out")}</Text>
          : !orderable ? <Text style={[type.small, { color: color.chili }]}>{d.open_now ? t("common.too_far") : t("common.closed")}</Text> : null}
      </View>
      {d.sold_out ? null : <Pressable testID={`dish-hit-add-${d.id}`} accessibilityRole="button" accessibilityLabel={t("kitchen.add_dish", { name: d.name })}
        accessibilityState={{ disabled: !orderable }} disabled={!orderable} onPress={add} hitSlop={6}
        style={{ minWidth: touch.min, height: touch.min, paddingHorizontal: qty ? space[3] : 0, borderRadius: radius.pill, borderWidth: 1.5,
          borderColor: orderable ? color.lineStrong : color.line, alignItems: "center", justifyContent: "center", opacity: orderable ? 1 : 0.5 }}>
        <Text style={[type.h3, { color: orderable ? color.peacock : color.muted }]}>{qty ? `${qty} +` : "+"}</Text>
      </Pressable>}
    </Pressable>
  );
}
