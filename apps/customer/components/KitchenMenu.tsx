// The kitchen: its photo (photo_url, or the branded tile), "New" or its rating, the offer
// and who pays, then the menu by section. A dish shows a photo only when it has
// its own (image_url); otherwise a clean text row. Tap a dish to customise it.
// R36: under the name the rating, distance and minutes, then Delivery / Pickup (the delivery fee /
// "Pickup · 5% fee"); every dish has a visible "+" (on its photo's corner, or round), which becomes
// "− 1 +" once added. Too far: "Too far to deliver · Pickup available" (locked to Pickup), or no adds at
// all; closed: "Closed · opens 11:00 am", browse only.
import { Text, color, LoadError, radius, Screen, Segmented, space, Txt, type, useBag, useI18n, type BagLine, type BagRestaurant, touch, size, Content, Grid } from "@bhojango/mobile-core";
import { useEffect, useRef, useState, type ComponentRef } from "react";
import { router } from "expo-router";
import { ActivityIndicator, Pressable, ScrollView, SectionList, StyleSheet, useWindowDimensions, View, type NativeScrollEvent, type NativeSyntheticEvent } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { DishFacts } from "./DishFacts";
import { FavouriteHeart } from "./Heart";
import { useCardDistance } from "./KitchenCard";
import { useKitchenBlock } from "./PauseBanner";
import { offerBadge, ratingOf } from "../lib/contract";
import { Icon } from "../lib/icons";
import { kitchenPhoto, KitchenCover, photo, Photo } from "../lib/plate";
import { useAvailability, useDiscoverStore, useKitchenCard, useMenu, type MenuItem } from "../lib/restaurants";
import { notTakingKey } from "../lib/ordering";
import { useTabBarOffsets, useTabBarSpace } from "../lib/tabbar";

/** The kitchen's page: cover, facts, menu. `embedded`: a pane beside the restaurant list (no back button, no status-bar inset). `withCart`: the cart sits beside it (no bag bar). */
export function KitchenMenu({ id, embedded = false, withCart = false, onClose }: { id: string; embedded?: boolean; withCart?: boolean; onClose?: () => void }) {
  const { t, money, number } = useI18n();
  const dist = useCardDistance();
  const unit = useDiscoverStore((s) => s.data?.distance_unit ?? null);
  const { menu, failure, reload } = useMenu(id);
  const card = useKitchenCard(id);
  // Over the cover: below the status bar in production; under the test banner (which has it) the inset is 0.
  const insets = useSafeAreaInsets();
  const floatTop = (embedded ? 0 : insets.top) + space[3];
  // embedded beside the restaurant list (a tab screen): the tab bar's zone is the bottom, not the navigation inset
  const tabSpace = useTabBarSpace();
  const { above } = useTabBarOffsets();
  const bottom = embedded ? 0 : insets.bottom;
  const bag = useBag();
  const inBag = bag.restaurantId === id ? bag.lines.reduce((n, l) => n + l.quantity, 0) : 0;
  // R85: with no bag bar over the foot (the cart beside it, or an empty bag) the menu's scroll ends above the navigation bar or
  // taskbar: under it, a dish's price showed cut at a tablet's taskbar edge (7" on its side) and a closed kitchen's dish line at a
  // phone's navigation bar. With the bag bar, the bar covers that zone.
  const foot = withCart || inBag === 0 ? bottom : 0;
  // R19: the city's ordering paused, or the kitchen closed: every dish's "+" is off, with the reason.
  // R27: and a kitchen closed by its own hours or the city's delivery hours ("Closed · opens 6:30 am").
  const avail = useAvailability(id);
  // R27: the kitchen's tablet isn't connected: its availability says so (its discover card until that's known).
  const notTaking = avail ? Boolean(notTakingKey(avail)) : Boolean(card?.not_taking_orders);
  // R49: its tablet answers but can't fetch orders: "Restaurant temporarily unavailable"
  const stuck = notTakingKey(avail) === "kitchen.temporarily_unavailable" || Boolean(card?.temporarily_unavailable);
  const closedBlock = useKitchenBlock(menu?.restaurant as { is_open?: boolean; closed_for_now?: boolean } | undefined, avail, notTaking);
  // R36: delivery or pickup. Too far to deliver: pickup only when the kitchen takes it (the switch is locked).
  const pickupOn = Boolean(card?.pickup_enabled ?? (menu?.restaurant as { pickup_enabled?: boolean } | undefined)?.pickup_enabled);
  const tooFar = card?.deliverable === false;
  const lockPickup = tooFar && pickupOn;
  const how = lockPickup ? "pickup" : pickupOn ? bag.fulfillment : "delivery";
  const setHow = bag.setFulfillment;
  useEffect(() => {
    if (lockPickup && bag.fulfillment !== "pickup") setHow("pickup");
  }, [lockPickup, bag.fulfillment, setHow]);
  const blocked = closedBlock ?? (tooFar && !pickupOn ? t("common.too_far") : null);
  // R67: a pane at least two dish cards wide (the menu beside the cart on a tablet on its side) gets the wide page: a short
  // header (the photo at most a quarter of the window's height, the facts beside it), the categories as tabs that stay at
  // the top, and the dishes in a grid. Narrower: the phone's page.
  const [paneW, setPaneW] = useState(0);
  const { height: winH } = useWindowDimensions();
  const wide = paneW >= 2 * size.card + 3 * space[5];
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  const sectionY = useRef<number[]>([]);
  const [tab, setTab] = useState(0);

  if (!menu) {
    return (
      <Screen style={styles.center}>
        {failure ? <LoadError error={failure} onRetry={reload} fill style={{ alignSelf: "stretch" }} /> : <ActivityIndicator color={color.peacock} />}
      </Screen>
    );
  }
  const r = menu.restaurant;
  const offer = card?.offer ?? null;
  const forNow = Boolean((r as { closed_for_now?: boolean }).closed_for_now || avail?.closed_for_now); // R17: paused by BhojanGo
  const open = r.is_open !== false && !forNow && avail?.open_now !== false && !notTaking;
  const total = bag.lines.reduce((n, l) => n + l.unitPrice * l.quantity, 0);
  const rating = ratingOf(r);
  const fee = card?.delivery_fee != null ? Number(card.delivery_fee) : null;
  const meta = [rating.new ? t("common.new") : t("common.rating_short", { stars: number(rating.stars, 1), count: rating.count }),
    dist(card?.distance, unit), t("common.minutes", { min: r.delivery_time_min, max: r.delivery_time_max })].filter(Boolean).join(" · ");
  const deliveryLabel = card?.free_delivery || fee === 0 ? t("common.free_delivery")
    : fee != null ? t("common.delivery_fee", { fee: money(fee, r.currency) }) : t("checkout.delivery");
  const pickupPct = card?.pickup_fee_percent ? number(Number(card.pickup_fee_percent), 1) : null;
  const pickupLabel = !pickupPct ? t("checkout.pickup")
    : card?.pickup_fee_min ? t("kitchen.pickup_fee_min", { pct: pickupPct, min: money(card.pickup_fee_min, r.currency) })
    : t("kitchen.pickup_fee", { pct: pickupPct });
  const mine = bag.restaurantId === r.id ? bag.lines : [];
  const sections = menu.categories.map((c) => ({ title: c.name || t("kitchen.more"), data: c.items }));
  const dish = (item: MenuItem, inGrid = false) => (
    <DishRow item={item} restaurant={{ id: r.id, name: r.name, currency: r.currency, country: r.country }} currency={r.currency} blocked={blocked} inGrid={inGrid}
      lines={mine.filter((l) => l.menuItemId === item.id)} otherCart={bag.restaurantId != null && bag.restaurantId !== r.id} />
  );
  const facts = (
    <>
              <Text testID="kitchen-meta" style={[type.label, { color: color.kohl }]}>{meta}</Text>
              {offer ? (
                <View testID="kitchen-offer" style={styles.offer}>
                  <Text style={[type.label, { color: color.kohl }]}>{offerBadge(offer, t, money, r.currency)}</Text>
                </View>
              ) : null}
              {!open && closedBlock ? (
                <View testID="kitchen-banner-closed" accessibilityRole="alert" style={styles.banner}>
                  <Txt testID="kitchen-status" variant="label" style={{ color: color.chili }}>{closedBlock}</Txt>
                </View>
              ) : null}
              {open && tooFar ? (
                <View testID={pickupOn ? "kitchen-banner-pickup" : "kitchen-banner-too-far"} accessibilityRole="alert" style={styles.banner}>
                  <Txt variant="label" style={{ color: color.chili }}>{pickupOn ? t("kitchen.too_far_pickup") : t("common.too_far")}</Txt>
                </View>
              ) : null}
              {pickupOn ? (
                <View testID="kitchen-how" style={{ marginTop: space[1] }}>
                  <Segmented label={t("checkout.how")} value={how} onChange={setHow} disabled={lockPickup ? ["delivery"] : []}
                    options={[{ value: "delivery", label: deliveryLabel, testID: "how-delivery" }, { value: "pickup", label: pickupLabel, testID: "how-pickup" }]} />
                </View>
              ) : open && tooFar ? null /* R77: the banner above already says it (the Moto showed it twice) */ : (
                <Text testID="kitchen-delivery-fee" style={[type.small, { color: color.muted }]}>{tooFar ? t("common.too_far") : deliveryLabel}</Text>
              )}
              {!open && avail?.closed_note ? <Txt testID="kitchen-closed-note" variant="small" style={{ color: color.muted }}>{avail.closed_note}</Txt> : null}
              {!open ? <Txt testID={forNow ? "kitchen-closed-for-now" : undefined} variant="small" style={{ color: color.chili }}>{t(forNow ? "kitchen.closed_for_now_note" : notTaking ? (stuck ? "kitchen.temporarily_unavailable_note" : "kitchen.not_taking_orders_note") : "kitchen.closed_note")}</Txt> : null}
              {r.description ? <Txt variant="small" style={{ color: color.muted }}>{r.description}</Txt> : null}
    </>
  );
  const phonePage = (
      <SectionList
        sections={sections}
        keyExtractor={(i) => i.id}
        stickySectionHeadersEnabled={false}
        style={foot ? { marginBottom: foot } : undefined}
        contentContainerStyle={{ paddingBottom: space[12] * 2.5 + (embedded ? tabSpace : bottom - foot) }}
        ListHeaderComponent={
          <View>
            <KitchenCover name={r.name} cover={kitchenPhoto(r)} height={size.photoLg} resolution={1600} />
            <Content style={styles.head}>
              <Txt variant="h1" accessibilityRole="header">{r.name}</Txt>
              {facts}
            </Content>
          </View>
        }
        renderSectionHeader={({ section }) => (
          <Content><Txt variant="h2" accessibilityRole="header" style={{ paddingHorizontal: space[5], paddingTop: space[6], paddingBottom: space[2] }}>{section.title}</Txt></Content>
        )}
        renderItem={({ item }) => <Content>{dish(item)}</Content>}
      />
  );
  // R68: embedded beside the list, Back (onClose) closes the menu pane and the home goes back to the full-width grid
  const back = embedded && !onClose ? null : (
    <Pressable testID="kitchen-back" accessibilityRole="button" accessibilityLabel={t(embedded ? "common.close" : "common.back")}
      onPress={() => (onClose ? onClose() : router.canGoBack() ? router.back() : router.replace("/home"))}
      style={[styles.round, wide ? styles.roundInline : { left: space[4], top: floatTop }]}>
      <Icon name="back" />
    </Pressable>
  );
  const heart = <FavouriteHeart kind="restaurant" id={r.id} name={r.name} size={touch.min} testID="kitchen-heart" />;
  const onScroll = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const y = e.nativeEvent.contentOffset.y + space[6]; // a section counts once its heading reaches the top
    let i = 0;
    sectionY.current.forEach((top, n) => { if (top <= y) i = n; });
    if (i !== tab) setTab(i);
  };
  const goTo = (i: number) => {
    setTab(i);
    scroller.current?.scrollTo({ y: Math.max(0, (sectionY.current[i] ?? 0) - space[2]), animated: true });
  };
  const coverH = Math.min(size.photoLg, Math.round(winH * 0.25));
  // the category tabs (with Back) in a bar above the scroller: always in view while the header and the dishes scroll under it
  const tabBar = (
    <View testID="menu-tabs" style={[styles.tabs, { paddingTop: (embedded ? 0 : insets.top) + space[2] }]}>
      {back}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flex: 1 }} contentContainerStyle={{ gap: space[2], paddingRight: space[5], alignItems: "center" }}>
        {sections.map((sec, i) => (
          <Pressable key={`${sec.title}${i}`} testID={`menu-tab-${i}`} accessibilityRole="tab" accessibilityState={{ selected: i === tab }} onPress={() => goTo(i)}
            style={[styles.tab, i === tab && styles.tabOn]}>
            <Text numberOfLines={1} maxFontSizeMultiplier={1.5} style={[type.label, { color: i === tab ? color.white : color.kohl }]}>{sec.title}</Text>
          </Pressable>
        ))}
      </ScrollView>
    </View>
  );
  const widePage = (
    <View style={{ flex: 1 }}>
      {tabBar}
      <ScrollView ref={scroller} onScroll={onScroll} scrollEventThrottle={64}
        style={foot ? { marginBottom: foot } : undefined}
        contentContainerStyle={{ paddingBottom: space[12] * 2.5 + (embedded ? tabSpace : bottom - foot) }}>
        <View testID="kitchen-head" style={[styles.wideHead, { paddingTop: space[4] }]}>
          <View style={{ width: size.railLg, height: coverH, borderRadius: radius.card, overflow: "hidden" }}>
            <KitchenCover name={r.name} cover={kitchenPhoto(r)} height={coverH} rounded={radius.card} resolution={800} />
          </View>
          <View style={{ flex: 1, minWidth: 0, gap: space[2] }}>
            <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space[3] }}>
              <Txt variant="h1" accessibilityRole="header" style={{ flex: 1 }}>{r.name}</Txt>
              {heart}
            </View>
            {facts}
          </View>
        </View>
        {sections.map((sec, i) => (
          <View key={`${sec.title}${i}`} testID={`menu-section-${i}`} onLayout={(e) => { sectionY.current[i] = e.nativeEvent.layout.y; }}>
            <Txt variant="h2" accessibilityRole="header" style={{ paddingHorizontal: space[5], paddingTop: space[6], paddingBottom: space[3] }}>{sec.title}</Txt>
            <Grid width={paneW} min={size.card} max={3} gap={space[4]} style={{ paddingHorizontal: space[5] }}>
              {sec.data.map((item) => <View key={item.id} style={{ flex: 1 }}>{dish(item, true)}</View>)}
            </Grid>
          </View>
        ))}
      </ScrollView>
    </View>
  );
  return (
    <View testID={embedded ? "kitchen-pane" : "kitchen"} style={{ flex: 1, backgroundColor: color.porcelain }}
      onLayout={(e) => setPaneW(Math.round(e.nativeEvent.layout.width))}>
      {wide ? widePage : phonePage}
      {wide ? null : back}
      {wide ? null : <View style={{ position: "absolute", right: space[4], top: floatTop }}>{heart}</View>}
      {inBag > 0 && !withCart ? (
        <Pressable testID="view-bag" accessibilityRole="button" onPress={() => router.push("/bag")} style={[styles.bagBar, { bottom: embedded ? above : Math.max(space[6], bottom + space[3]) }]}>
          {/* As the website's bar: "View cart", then the summary; no "·" between them (R12). */}
          <Text style={[type.label, { color: color.white }]}>{t("kitchen.view_bag")}</Text>
          <Text style={[type.label, { color: color.white, flexShrink: 1 }]}>
            {t("kitchen.bar_summary", { count: inBag, total: money(total, r.currency) })}
          </Text>
        </Pressable>
      ) : null}
    </View>
  );
}

function DishRow({ item, restaurant, currency, blocked, lines, otherCart, inGrid = false }: {
  item: MenuItem; restaurant: BagRestaurant; currency: string; blocked: string | null; lines: BagLine[]; otherCart: boolean;
  /** R67: a cell of the wide page's grid: no side margins, as tall as its row */
  inGrid?: boolean;
}) {
  const { t, money, time } = useI18n();
  const bag = useBag();
  // R43: outside its hours (breakfast 7-11): listed with its hours, not orderable
  const later = item.available_now === false && !!item.schedule;
  const wall = (hm: string) => time(`2000-01-01T${hm}:00Z`, { timeZone: "UTC" });
  const hours = item.schedule ? t("kitchen.served_between", { from: wall(item.schedule.from ?? ""), until: wall(item.schedule.until ?? "") }) : null;
  const off = !item.is_available || !!item.sold_out_today || later;
  const qty = lines.reduce((n, l) => n + l.quantity, 0);
  const choose = item.option_groups.some((g) => g.min_picks > 0); // a size or spice to pick first
  const open = () => router.push({ pathname: "/item", params: { restaurantId: restaurant.id, itemId: item.id } });
  // R36: "+" adds the dish as it is; one with a choice to make (or a cart from another kitchen) opens it first.
  const add = () => {
    if (blocked || off) return;
    if (choose || otherCart) return open();
    bag.add(restaurant, { menuItemId: item.id, name: item.name, unitPrice: Number(item.price), quantity: 1, picks: [], summary: "" });
  };
  const less = () => {
    const last = lines[lines.length - 1];
    if (last) bag.setQuantity(last.key, last.quantity - 1);
  };
  const disabled = !!blocked || off;
  const control = qty > 0 && !disabled ? (
    <View testID={`dish-stepper-${item.id}`} style={styles.stepper}>
      <Pressable testID={`dish-minus-${item.id}`} accessibilityRole="button" accessibilityLabel={t("kitchen.one_less", { name: item.name })}
        onPress={less} hitSlop={6} style={styles.stepBtn}>
        <Text style={[type.h3, { color: color.peacock }]}>−</Text>
      </Pressable>
      <Text testID={`dish-qty-${item.id}`} style={[type.label, { color: color.kohl, minWidth: size.iconXs, textAlign: "center" }]}>{qty}</Text>
      <Pressable testID={`dish-plus-${item.id}`} accessibilityRole="button" accessibilityLabel={t("kitchen.add_dish", { name: item.name })}
        onPress={add} hitSlop={6} style={styles.stepBtn}>
        <Text style={[type.h3, { color: color.peacock }]}>+</Text>
      </Pressable>
    </View>
  ) : (
    <Pressable testID={disabled ? (blocked ? "dish-add-blocked" : undefined) : `dish-add-${item.id}`} accessibilityRole="button"
      accessibilityLabel={t("kitchen.add_dish", { name: item.name })} accessibilityState={{ disabled }} disabled={disabled} onPress={add} hitSlop={6}
      style={[styles.add, disabled ? styles.addOff : null]}>
      <Text style={[type.h2, { color: disabled ? color.muted : color.peacock }]}>+</Text>
    </Pressable>
  );
  // Only the dish's own photo, never a stand-in.
  const pic = photo(item.image_url, 400);
  return (
    <Pressable
      testID={`dish-${item.id}`}
      accessibilityRole="button"
      accessibilityLabel={item.name}
      accessibilityHint={later ? hours! : off ? t("kitchen.sold_out_today") : blocked ?? t("kitchen.add_dish", { name: item.name })}
      accessibilityState={{ disabled: off }}
      disabled={off}
      onPress={open}
      style={[styles.item, inGrid && styles.itemCell, off && { opacity: 0.5 }]}
    >
      <View style={{ flex: 1, gap: space[1] }}>
        <Text style={[type.label, { color: color.kohl }]}>{item.name}</Text>
        <Text style={[type.label, { color: color.kohl }]}>
          {off && !later ? t("kitchen.sold_out_today") : money(item.price, currency)}
        </Text>
        {item.spice_level ? <Text testID="dish-spice" style={[type.small, { color: color.chili }]}>{"🌶".repeat(item.spice_level)} {t(`kitchen.spice_${item.spice_level}`)}</Text> : null}
        <DishFacts item={item} />
        {hours ? <Text testID="dish-hours" style={[type.small, { color: later ? color.chili : color.muted }]}>{hours}</Text> : null}
        {item.description ? (
          <Text style={[type.small, { color: color.muted }]}>{item.description}</Text>
        ) : null}
        {blocked && !off ? <Text testID="dish-blocked-reason" style={[type.small, { color: color.chili }]}>{blocked}</Text> : null}
      </View>
      {pic ? (
        <View testID="dish-photo-wrap" style={styles.dishPhotoWrap}>
          <Photo uri={pic} label={item.name} style={styles.dishPhoto} testID="photo-dish"
            fallback={<View style={[styles.dishPhoto, { backgroundColor: color.porcelain }]} />} />
          <View testID="dish-on-photo" style={styles.onPhoto}>{control}</View>
        </View>
      ) : control}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  head: {
    marginTop: -space[6], backgroundColor: color.white, borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet,
    padding: space[5], gap: space[2],
  },
  offer: { alignSelf: "flex-start", marginTop: space[1], borderRadius: radius.pill, backgroundColor: color.plate, paddingHorizontal: space[3], paddingVertical: space[2] },
  item: {
    marginHorizontal: space[5], marginBottom: space[3], padding: space[4], borderRadius: radius.card, backgroundColor: color.white,
    flexDirection: "row", gap: space[3], alignItems: "center",
  },
  itemCell: { flex: 1, marginHorizontal: 0, marginBottom: 0 },
  // R67: the wide page's header (photo beside the facts) and its category tabs (they stay at the top while the dishes scroll)
  wideHead: { flexDirection: "row", gap: space[5], paddingHorizontal: space[5], paddingBottom: space[4], backgroundColor: color.white, alignItems: "flex-start" },
  tabs: {
    flexDirection: "row", alignItems: "center", gap: space[3], paddingHorizontal: space[5], paddingVertical: space[2],
    backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line,
  },
  tab: { minHeight: touch.min, minWidth: size.chipMin, paddingHorizontal: space[4], borderRadius: radius.pill, borderWidth: 1, borderColor: color.line,
    alignItems: "center", justifyContent: "center", backgroundColor: color.white },
  tabOn: { backgroundColor: color.peacock, borderColor: color.peacock },
  roundInline: { position: "relative", flexShrink: 0, borderWidth: 1, borderColor: color.line },
  dishPhotoWrap: { width: size.artLg, height: size.art },
  dishPhoto: { width: size.artLg, height: size.art, borderRadius: radius.card },
  // R36: the "+" (or "− 1 +") sits on the photo's bottom-right corner
  onPhoto: { position: "absolute", right: -6, bottom: -6 },
  stepper: {
    flexDirection: "row", alignItems: "center", height: touch.min, borderRadius: radius.pill,
    backgroundColor: color.white, borderWidth: 1.5, borderColor: color.lineStrong,
  },
  stepBtn: { width: touch.min, height: touch.min, alignItems: "center", justifyContent: "center" },
  banner: { alignSelf: "stretch", marginTop: space[2], borderRadius: radius.card, backgroundColor: color.chiliTint, paddingHorizontal: space[3], paddingVertical: space[2] },
  add: { width: touch.min, height: touch.min, borderRadius: radius.pill, borderWidth: 1.5, borderColor: color.lineStrong, backgroundColor: color.white,
    alignItems: "center", justifyContent: "center" },
  addOff: { borderColor: color.line, backgroundColor: color.porcelain, opacity: 0.6 },
  round: {
    position: "absolute", width: touch.min, height: touch.min, borderRadius: radius.pill, backgroundColor: color.white,
    alignItems: "center", justifyContent: "center",
  },
  bagBar: {
    position: "absolute", left: space[5], right: space[5], bottom: space[6], minHeight: touch.primary, paddingVertical: space[2], borderRadius: radius.pill,
    backgroundColor: color.peacock, flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3], paddingHorizontal: space[6],
  },
});
