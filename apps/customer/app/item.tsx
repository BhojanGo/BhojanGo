// CustomerMenu.html: customise a dish (size cards, segmented choices, add-ons), then add to bag.
// The dish's own photo on top when it has one; otherwise no photo frame at all.
import { Text,
  color, defaultPicks, num, type OptionGroup, type Pick, radius, Segmented, space, Txt, type, useBag, useI18n, touch, useStickyBar, size, useWindowClass } from "@bhojango/mobile-core";
import { router, useLocalSearchParams } from "expo-router";
import { useMemo, useState } from "react";
import { Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { DishFacts } from "../components/DishFacts";
import { FavouriteHeart } from "../components/Heart";
import { useKitchenBlock } from "../components/PauseBanner";
import { Icon } from "../lib/icons";
import { okToReplaceBag } from "../lib/newBag";
import { photo, Photo } from "../lib/plate";
import { useAvailability, useMenu } from "../lib/restaurants";

export default function Item() {
  const wide = useWindowClass() !== "compact"; // R66: a tablet: the dish's picture beside the options
  // R85: beside the panel, the strip left of it holds Back and the heart side by side only when there is room for both (a 7"
  // upright leaves 80 dp: the heart sat on Back); else the heart sits under Back
  const strip = useWindowDimensions().width - size.form;
  const stacked = wide && strip < 2 * touch.min + 3 * space[4];
  const { t, money } = useI18n();
  const bar = useStickyBar();
  const { restaurantId, itemId } = useLocalSearchParams<{ restaurantId: string; itemId: string }>();
  const { menu } = useMenu(restaurantId);
  const item = menu?.categories.flatMap((c) => c.items).find((i) => i.id === itemId);
  const groups = useMemo(() => (item?.option_groups ?? []).filter((g) => g.options.length > 0), [item]);
  const [picks, setPicks] = useState<Pick[] | null>(null);
  const [qty, setQty] = useState(1);
  const [failedPhoto, setFailedPhoto] = useState<string | null>(null);
  const add = useBag((s) => s.add);
  // R19: the city's ordering paused or the kitchen closed: no adding, and the button says why.
  const avail = useAvailability(restaurantId); // R27: closed by its hours too
  const blocked = useKitchenBlock(menu?.restaurant as { is_open?: boolean; closed_for_now?: boolean } | undefined, avail);
  if (!menu || !item) return null;
  const chosen = picks ?? defaultPicks(groups);
  const currency = menu.restaurant.currency;
  // R59: a photo that fails to load leaves no empty frame: the sheet moves up as if the dish had none
  const pic = failedPhoto === item.image_url ? null : photo(item.image_url, 800);

  const isPicked = (g: OptionGroup, o: string) => chosen.some((p) => p.group === g.name && p.option === o);
  const toggle = (g: OptionGroup, o: string) => {
    const others = chosen.filter((p) => p.group !== g.name);
    const mine = chosen.filter((p) => p.group === g.name);
    if (g.max_picks === 1) return setPicks([...others, { group: g.name, option: o }]);
    const on = mine.some((p) => p.option === o);
    if (!on && mine.length >= g.max_picks) return;
    setPicks([...others, ...(on ? mine.filter((p) => p.option !== o) : [...mine, { group: g.name, option: o }])]);
  };
  const extras = chosen.reduce((sum, p) => {
    const o = groups.find((g) => g.name === p.group)?.options.find((x) => x.name === p.option);
    return sum + Number(o?.price ?? 0);
  }, 0);
  const unit = Number(item.price) + extras;
  const complete = groups.every((g) => chosen.filter((p) => p.group === g.name).length >= g.min_picks);

  return (
    <View style={{ flex: 1, backgroundColor: pic ? color.plate : color.porcelain }}>
      {/* fixed-ok: the dish photo */}
      {pic ? <Photo uri={pic} label={item.name} style={wide ? styles.photoSide : { height: size.hero }} testID="item-photo" onFail={() => setFailedPhoto(item.image_url)} /> : null}
      <Pressable accessibilityRole="button" accessibilityLabel={t("common.back")} onPress={() => router.back()} style={styles.back}>
        <Icon name="back" />
      </Pressable>
      <View style={stacked ? { position: "absolute", left: space[4], top: space[4] + touch.min + space[2] }
        : { position: "absolute", right: wide ? size.form + space[4] : space[4], top: space[4] }}>
        <FavouriteHeart kind="item" id={item.id} name={item.name} size={touch.min} testID="item-heart" />
      </View>
      <View testID="item" style={[styles.sheet, !pic && styles.sheetTop, wide && styles.sheetSide]} accessibilityLabel={t("app.item.customise", { name: item.name })}>
        <ScrollView contentContainerStyle={{ padding: space[5], paddingTop: space[6], gap: space[5] }}>
          <View>
            <Text style={[type.small, { color: color.muted }]}>{menu.restaurant.name}</Text>
            <Txt variant="h1" accessibilityRole="header" style={{ marginTop: space[1] }}>{item.name}</Txt>
            {item.description ? <Txt style={{ color: color.muted, marginTop: space[2] }}>{item.description}</Txt> : null}
            <View style={{ marginTop: space[2], gap: space[1] }}>
              {item.spice_level ? <Text testID="dish-spice" style={[type.small, { color: color.chili }]}>{"🌶".repeat(item.spice_level)} {t(`kitchen.spice_${item.spice_level}`)}</Text> : null}
              <DishFacts item={item} />
            </View>
          </View>
          {groups.map((g) => (
            <View key={g.id} accessibilityRole="radiogroup" accessibilityLabel={g.name}>
              <View style={styles.legend}>
                <Text style={type.label}>{g.name}</Text>
                <Text style={[type.small, { color: color.muted }]}>
                  {g.min_picks > 0
                    ? (g.min_picks === g.max_picks ? t("kitchen.required_pick", { count: g.min_picks }) : t("kitchen.required_range", { min: g.min_picks, max: g.max_picks }))
                    : t("kitchen.optional_upto", { count: g.max_picks })}
                </Text>
              </View>
              {g.max_picks === 1 && g.options.every((o) => Number(o.price) === 0) && g.options.length <= 4 ? (
                <Segmented
                  label={g.name}
                  value={chosen.find((p) => p.group === g.name)?.option ?? ""}
                  onChange={(o) => toggle(g, o)}
                  options={g.options.filter((o) => o.is_available).map((o) => ({ value: o.name, label: o.name }))}
                />
              ) : g.max_picks === 1 ? (
                <View style={styles.cards}>
                  {g.options.filter((o) => o.is_available).map((o) => {
                    const on = isPicked(g, o.name);
                    const [title, sub] = o.name.split(" · ");
                    return (
                      <Pressable key={o.id} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={o.name}
                        onPress={() => toggle(g, o.name)} style={[styles.card, on && styles.cardOn]}>
                        <Text style={type.label}>{title}</Text>
                        <Text style={[type.small, { color: color.muted }]}>
                          {sub ? `${sub[0]?.toUpperCase()}${sub.slice(1)} · ` : ""}{money(Number(item.price) + Number(o.price), currency)}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
              ) : (
                g.options.filter((o) => o.is_available).map((o) => {
                  const on = isPicked(g, o.name);
                  return (
                    <Pressable key={o.id} accessibilityRole="checkbox" accessibilityState={{ checked: on }} accessibilityLabel={o.name}
                      onPress={() => toggle(g, o.name)} style={styles.addon}>
                      <Text style={[type.body, { flex: 1 }]}>{o.name}</Text>
                      <Text style={[type.label, num]}>+{money(o.price, currency)}</Text>
                      <View style={[styles.check, on && styles.checkOn]}>{on ? <Icon name="check" size={size.iconXs} stroke={color.white} /> : null}</View>
                    </Pressable>
                  );
                })
              )}
            </View>
          ))}
        </ScrollView>
        <View style={[styles.footer, { paddingBottom: bar.padBottom(space[6]) }]}>
          <View style={styles.stepper}>
            <Pressable accessibilityRole="button" accessibilityLabel={t("kitchen.less")} onPress={() => setQty((q) => Math.max(1, q - 1))} style={styles.step}>
              <Text style={type.h2}>−</Text>
            </Pressable>
            <Text style={[type.label, num, { minWidth: size.iconXs, textAlign: "center" }]}>{qty}</Text>
            <Pressable accessibilityRole="button" accessibilityLabel={t("kitchen.more_qty")} onPress={() => setQty((q) => Math.min(20, q + 1))} style={styles.step}>
              <Text style={[type.h2, { color: color.peacock }]}>+</Text>
            </Pressable>
          </View>
          <Pressable
            testID={blocked ? "add-to-bag-blocked" : "add-to-bag"}
            accessibilityRole="button"
            accessibilityState={{ disabled: !complete || !!blocked }}
            disabled={!complete || !!blocked}
            onPress={async () => {
              if (!(await okToReplaceBag(menu.restaurant.id, t))) return; // R28: asks before clearing another kitchen's bag
              const summary = chosen.map((p) => p.option.split(" · ")[0]).join(", "); // R55: the option's own case ("Double"), as on the website
              add({ id: menu.restaurant.id, name: menu.restaurant.name, currency: menu.restaurant.currency, country: menu.restaurant.country },
                { menuItemId: item.id, name: item.name, unitPrice: unit, quantity: qty, picks: chosen, summary });
              router.back();
            }}
            style={[styles.addBtn, (!complete || !!blocked) && { opacity: 0.5 }]}
          >
            <Text style={[type.label, num, { color: color.white, flexShrink: 1, textAlign: "center" }]}>
              {blocked ?? t("kitchen.add_to_bag", { price: money(unit * qty, currency) })}
            </Text>
          </Pressable>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  back: {
    position: "absolute", left: space[4], top: space[4], width: touch.min, height: touch.min, borderRadius: radius.pill, backgroundColor: color.white,
    alignItems: "center", justifyContent: "center",
  },
  sheet: { position: "absolute", left: 0, right: 0, top: size.hero - size.iconLg, bottom: 0, borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet, backgroundColor: color.white },
  // No photo: the sheet starts under the back button (no empty frame above it).
  sheetTop: { top: touch.min + space[6] },
  // R66: wide screens: the picture fills the left, the options sit in a panel on the right
  photoSide: { position: "absolute", left: 0, top: 0, bottom: 0, right: size.form },
  sheetSide: { left: undefined, top: 0, width: size.form, borderTopLeftRadius: 0, borderTopRightRadius: 0 },
  legend: { flexDirection: "row", justifyContent: "space-between", alignItems: "baseline", marginBottom: space[2] },
  cards: { flexDirection: "row", gap: space[3] },
  card: { flex: 1, padding: space[4], borderRadius: radius.card, borderWidth: 1.5, borderColor: color.line, gap: space[1] },
  cardOn: { borderWidth: 2, borderColor: color.peacock, backgroundColor: color.peacockMist },
  addon: { flexDirection: "row", alignItems: "center", gap: space[3], minHeight: touch.min, borderBottomWidth: 1, borderBottomColor: color.divider },
  check: { width: size.icon, height: size.icon, borderRadius: space[2], borderWidth: 1.5, borderColor: color.lineStrong, alignItems: "center", justifyContent: "center" },
  checkOn: { backgroundColor: color.peacock, borderColor: color.peacock },
  footer: { flexDirection: "row", gap: space[3], alignItems: "center", paddingHorizontal: space[5], paddingTop: space[3], paddingBottom: space[6] },
  stepper: { flexDirection: "row", alignItems: "center", borderRadius: radius.pill, backgroundColor: color.porcelain, minHeight: touch.primary },
  step: { width: touch.min, height: touch.primary, alignItems: "center", justifyContent: "center" },
  addBtn: {
    flex: 1, minHeight: touch.primary, paddingVertical: space[2], borderRadius: radius.pill, backgroundColor: color.peacock, flexDirection: "row",
    alignItems: "center", justifyContent: "center", paddingHorizontal: space[6],
  },
});
