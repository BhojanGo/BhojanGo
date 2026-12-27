// CustomerHome.html (+ CustomerLoading.html while kitchens load), with the
// website's personal home (HomeFeed): the order on its way, Order again, the
// cuisine row, offers that say who pays, and the kitchens for the drop point
// from GET /discover. The header is minimal (round 6, like the website's): the
// language pill, favourites and the account; where the food goes sits on the
// page, one line above the greeting, with one action (round 20, as on the website):
// a live city "<City>, <ST> · Change" (ST: the state's short code from Markets,
// "<City>, ID"); anything else only "Set your delivery location" (it opens Change
// city). Never a city we guessed, never a city we don't serve.
import { CONTROL_FONT_SCALE, DENSE_FONT_SCALE, fontScale, Text,
  Button, color, cuisineName, LanguagePill, LoadError, radius, Screen, space, Txt, type, useBag, useCountry, useI18n, useSession, touch, size, Panes, railWidth, windowClassFor } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, PixelRatio, Pressable, RefreshControl, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { HeartIcon } from "../../components/Heart";
import { ActiveOrderBar, CuisineRow, OfferRow, OrderAgain } from "../../components/HomeSections";
import { KitchenCard } from "../../components/KitchenCard";
import { KitchenMenu } from "../../components/KitchenMenu";
import { cityLabel } from "../../lib/cityLabel";
import { kitchenPhoto } from "../../lib/plate";
import { activeOrder, cuisineTiles, greetingZone, ofCuisine } from "../../lib/contract";
import { Icon } from "../../lib/icons";
import { useMyOrders } from "../../lib/orders";
import { useDiscover } from "../../lib/restaurants";
import { partOfDay, useWhere } from "../../lib/where";
import { TabEnd, useTabBarOffsets, useTabBarSpace } from "../../lib/tabbar";

// R59G: the one-line search hint must be fully readable on a 360 dp phone at 1.0, 1.3 and 2.0: 14 sp, capped at 1.15x.
const HINT_FONT_SCALE = 1.15;

export default function Home() {
  const { width: winWidth } = useWindowDimensions();
  // R66: the screen class decides the layout. R67: from 600 dp the whole home (search, cuisines, offers, the kitchens) is the
  // left pane and the right pane says "Pick a restaurant" until one is tapped: nothing is opened that the customer didn't choose.
  const cls = windowClassFor(winWidth);
  // R67: two panes on medium and expanded windows; at large text (1.5x+) a medium window beside the rail is a phone's width and
  // the list pane was a few words wide (pills cut, the address gone, the search hint cut at 2.0): there the home is one pane
  const panes = cls === "expanded" || (cls === "medium" && fontScale() < DENSE_FONT_SCALE);
  const [picked, setPicked] = useState<string | null>(null);
  const user = useSession((s) => s.user);
  const { t } = useI18n();
  const { country } = useCountry();
  const { point, market, status, locate, apiFailure } = useWhere();
  const [cuisine, setCuisine] = useState<string | null>(null);
  const bagCount = useBag((s) => s.lines.reduce((n, l) => n + l.quantity, 0));

  useEffect(() => {
    if (status === "idle") void locate();
  }, [status, locate]);

  useEffect(() => {
    if (status === "ready" && market && !market.serviceable) router.replace("/out-of-area");
  }, [status, market]);

  const served = status === "ready" && !!market?.serviceable;
  const { data, kitchens, loading, error, failure, reload } = useDiscover(served ? point : null);
  const orders = useMyOrders();
  const active = activeOrder(orders);
  const covers = useMemo(() => Object.fromEntries(kitchens.map((k) => [k.id, kitchenPhoto(k)])), [kitchens]);
  const tiles = useMemo(() => cuisineTiles(data?.cuisines, kitchens), [data, kitchens]);
  const shown = ofCuisine(kitchens, cuisine);
  const chosen = picked && shown.some((k) => k.id === picked) ? picked : null; // only the kitchen the customer tapped, never a default
  const currency = data?.currency ?? market?.currency;
  const unit = data?.distance_unit;

  const first = (user?.full_name ?? "").trim().split(/\s+/)[0];
  const pod = partOfDay(greetingZone(market?.timezone, country?.timezone)); // the delivery address's clock
  // The bag pill floats just above the tab bar: when it shows, the scroll leaves room for it too.
  const bottom = useTabBarSpace(bagCount > 0 ? [touch.min] : []);
  const { above } = useTabBarOffsets();
  // A live city (GET /markets/locate: the drop point is inside an open zone): "<City>, <ST>".
  const st = market?.region_short_code || market?.country_code;
  const city = market?.serviceable ? cityLabel(market.city_name, st, PixelRatio.getFontScale(), (c, s) => t("location.place", { city: c, country: s })) : null;
  const locating = status !== "ready" && status !== "failed";
  const changeCity = () => router.push("/where");

  const list = (
      <ScrollView testID="home" contentContainerStyle={{ paddingBottom: bottom }}
        refreshControl={<RefreshControl refreshing={false} onRefresh={() => void reload()} />}>
        <View style={styles.top}>
          <LanguagePill />
          <View style={{ flexDirection: "row", gap: space[2] }}>
            <Pressable testID="open-favourites" accessibilityRole="button" accessibilityLabel={t("header.favourites")} onPress={() => router.push("/favourites")} style={styles.avatar}>
              <HeartIcon on={false} size={size.icon} />
            </Pressable>
            <Pressable accessibilityRole="button" accessibilityLabel={t("common.your_account")} onPress={() => router.push("/account")} style={styles.avatar}>
              <Text style={type.label} maxFontSizeMultiplier={CONTROL_FONT_SCALE}>{initials(user?.full_name)}</Text>
            </Pressable>
          </View>
        </View>

        <View testID="location-line" style={styles.where}>
          <Icon name="pin" size={size.iconSm} stroke={color.peacock} />
          {city ? (
            <>
              <Text testID="location-city" longText numberOfLines={1} ellipsizeMode="tail" style={[type.label, { color: color.kohl, flexShrink: 1 }]}>{city}</Text>
              <Text style={[type.label, { color: color.muted }]}>·</Text>
              <Pressable testID="change-city" accessibilityRole="link" accessibilityLabel={t("location.change_city")} onPress={changeCity} hitSlop={8} style={styles.change}>
                <Text style={[type.label, { color: color.peacock }]}>{t("location.change")}</Text>
              </Pressable>
            </>
          ) : locating ? (
            <Text testID="location-finding" style={[type.label, { color: color.muted, flexShrink: 1 }]}>{t("app.home.finding_you")}</Text>
          ) : (
            <Pressable testID="set-location" accessibilityRole="button" onPress={changeCity} hitSlop={8} style={[styles.change, { flexShrink: 1 }]}>
              <Text style={[type.label, { color: color.peacock }]}>{t("location.set")}</Text>
            </Pressable>
          )}
        </View>

        {active ? <ActiveOrderBar order={active} cover={covers[active.restaurant_id] ?? null} /> : null}

        <View style={{ paddingHorizontal: space[5], paddingTop: space[3] }}>
          <Txt variant="h1" accessibilityRole="header">
            {first ? t(`app.home.hello_name.${pod}`, { name: first }) : t(`app.home.hello.${pod}`)}
          </Txt>
          <Txt variant="body" style={{ color: color.muted }}>{t(`app.home.ask.${pod}`)}</Txt>
        </View>

        <Pressable testID="home-search" accessibilityRole="search" accessibilityLabel={t("common.search_label")} onPress={() => router.push("/search")} style={styles.search}>
          <Icon name="search" size={size.iconSm} stroke={color.muted} />
          {/* R63: two lines when a language needs them (Tamil was cut to "…"); the bar grows, never cuts */}
          <Text numberOfLines={2} maxFontSizeMultiplier={HINT_FONT_SCALE} style={[type.small, { color: color.muted, flex: 1 }]}>{t("app.home.search_hint")}</Text>
        </Pressable>

        {orders ? <OrderAgain orders={orders} covers={covers} /> : null}
        <CuisineRow tiles={tiles} selected={cuisine} onSelect={setCuisine} />
        <OfferRow offers={data?.offers ?? []} currency={currency} covers={covers} />

        <View style={styles.sectionHead}>
          <Txt variant="h2" accessibilityRole="header">{cuisine ? t("app.home.cuisine_near", { cuisine: cuisineName(t, cuisine) }) : t("home.kitchens_near")}</Txt>
          {cuisine ? (
            <Text testID="clear-cuisine" accessibilityRole="button" onPress={() => setCuisine(null)} style={[type.label, { color: color.peacock }]}>
              {t("app.home.all_kitchens")}
            </Text>
          ) : null}
        </View>

        {status === "failed" && apiFailure ? (
          <View testID="home-last" style={{ paddingHorizontal: space[5] }}>
            <LoadError error={apiFailure} onRetry={locate} />
          </View>
        ) : status === "failed" ? (
          <View testID="home-last" style={{ paddingHorizontal: space[5], gap: space[3] }}>
            <Txt style={{ color: color.muted }}>{t("app.home.locate_failed")}</Txt>
            <Button title={t("app.home.choose_address")} variant="secondary" onPress={changeCity} />
          </View>
        ) : status !== "ready" || loading ? (
          <Loading near={market?.zone_name ?? point?.label?.split("· ")[1] ?? (point?.label || null)} />
        ) : error && !kitchens.length ? (
          <View testID="home-last" style={{ paddingHorizontal: space[5] }}>
            <LoadError error={failure} onRetry={reload} />
          </View>
        ) : (
          <View testID="kitchens" style={{ paddingHorizontal: space[5] }}>
            {shown.length === 0 ? (
              <View testID="home-last">
                <Txt style={{ color: color.muted }}>{kitchens.length ? t("home.no_filter_match") : t("home.no_kitchens")}</Txt>
              </View>
            ) : null}
            {/* R66: one column on a phone; R67: in the home pane beside the menu one column too (the pane is a phone's width) */}
            {(() => {
              const cards = shown.map((k, i) => (
                <View key={k.id} testID={i === shown.length - 1 ? "home-last" : undefined}>
                  <KitchenCard k={k} currency={currency} unit={unit} columns={1}
                    onSelect={panes ? setPicked : undefined} selected={panes && k.id === chosen} />
                </View>));
              return <View style={{ gap: space[4] }}>{cards}</View>;
            })()}
          </View>
        )}
        <TabEnd tab="home" />
      </ScrollView>
  );
  return (
    <Screen tab style={{ flex: 1, backgroundColor: color.porcelain }}>
      {panes ? (
        // R67: on a medium window (beside the rail) the menu takes 55% so it is never narrower than a phone; expanded: the list pane's width
        <Panes from="medium" listWidth={cls === "medium" ? Math.floor((winWidth - railWidth()) * 0.45) : size.railLg} divider={color.line} list={list}
          detail={chosen ? <KitchenMenu key={chosen} id={chosen} embedded /> : <PickOne />} />
      ) : list}
      {bagCount > 0 && !chosen ? (
        <Pressable testID="bag-pill" accessibilityRole="button" accessibilityLabel={t("common.bag_count", { count: bagCount })} onPress={() => router.push("/bag")} style={[styles.bagPill, { bottom: above }]}>
          <Icon name="cart" size={size.iconSm} stroke={color.white} />
          <Text maxFontSizeMultiplier={1.5} style={[type.label, { color: color.white }]}>{t("common.bag_count", { count: bagCount })}</Text>
        </Pressable>
      ) : null}
    </Screen>
  );
}

/** R67: the right pane before a kitchen is tapped: what to do, in the middle of the space (never a kitchen picked for them). */
function PickOne() {
  const { t } = useI18n();
  return (
    <View testID="pane-empty" style={styles.pick}>
      <Icon name="orders" size={size.iconXl} stroke={color.peacock} />
      <Txt variant="h2" accessibilityRole="header" style={{ textAlign: "center" }}>{t("app.home.pick_title")}</Txt>
      <Txt style={{ color: color.muted, textAlign: "center" }}>{t("app.home.pick_hint")}</Txt>
    </View>
  );
}

/** CustomerLoading.html: grey shapes where the cards will be, and what we're doing. */
function Loading({ near }: { near?: string | null }) {
  const { t } = useI18n();
  const label = near ? t("app.home.finding_kitchens", { place: near }) : t("app.home.finding_kitchens_here");
  return (
    <View testID="home-last" accessibilityLabel={label} style={{ paddingHorizontal: space[5], gap: space[3] }}>
      {[0, 1].map((i) => (
        <View key={i} style={{ backgroundColor: color.white, borderRadius: radius.card, overflow: "hidden" }}>
          {/* fixed-ok: a loading placeholder block */}
          <View style={{ height: size.photoLg, backgroundColor: color.divider }} />
          <View style={{ padding: space[4], gap: space[2] }}>
            <View style={{ height: size.iconSm, width: "60%", borderRadius: space[2], backgroundColor: color.divider }} />
            <View style={{ height: size.dotLg, width: "80%", borderRadius: space[2], backgroundColor: color.divider }} />
          </View>
        </View>
      ))}
      <View style={{ flexDirection: "row", gap: space[2], alignItems: "center", justifyContent: "center", marginTop: space[2] }}>
        <ActivityIndicator color={color.peacock} />
        <Txt variant="small" style={{ color: color.muted }}>{label}</Txt>
      </View>
    </View>
  );
}

function initials(name?: string | null): string {
  return (name ?? "").split(" ").filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("") || "·";
}

const styles = StyleSheet.create({
  top: { paddingHorizontal: space[5], paddingTop: space[2], flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3] },
  where: { flexDirection: "row", alignItems: "center", gap: space[2], minHeight: touch.min, paddingHorizontal: space[5] },
  // Rounded, so the Android focus highlight (after a tap) follows the link instead of a grey box.
  change: { minHeight: touch.min, minWidth: touch.min, alignItems: "center", justifyContent: "center", borderRadius: radius.pill, paddingHorizontal: space[1] },
  avatar: {
    // min, not fixed: the largest phone font setting (200 %) clipped the initial (R9).
    minWidth: touch.min, minHeight: touch.min, paddingHorizontal: space[1], borderRadius: radius.pill, borderWidth: 1, borderColor: color.line, backgroundColor: color.white,
    alignItems: "center", justifyContent: "center",
  },
  search: {
    marginHorizontal: space[5], marginTop: space[4], minHeight: touch.min, paddingVertical: space[2], borderRadius: radius.pill, backgroundColor: color.white,
    flexDirection: "row", alignItems: "center", gap: space[2], paddingHorizontal: space[4],
    borderWidth: 1, borderColor: color.line, // a hairline, not an Android elevation box
  },
  sectionHead: {
    paddingHorizontal: space[5], paddingTop: space[5], paddingBottom: space[3], flexDirection: "row", justifyContent: "space-between", alignItems: "baseline", gap: space[3],
  },
  pick: { flex: 1, alignItems: "center", justifyContent: "center", gap: space[3], padding: space[6], maxWidth: size.form, alignSelf: "center" },
  bagPill: {
    position: "absolute", right: space[5], minHeight: touch.min, paddingHorizontal: space[5], borderRadius: radius.pill, // its one label is capped at 1.5x
    backgroundColor: color.peacock, flexDirection: "row", alignItems: "center", gap: space[2],
  },
});
