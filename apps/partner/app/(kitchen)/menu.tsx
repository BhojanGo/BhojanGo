// PartnerMenu.html: items by category with "In stock / Sold out today", store
// hours and prep time, and offers the kitchen funds (weekly cap). Tapping a dish
// opens its photo: pick one (library or camera), see the dish exactly as customers
// will (lib/dish.tsx), then save it as the item's image_url. On a phone (portrait,
// lib/layout.ts) it is one column: the search under the title, each dish on two
// lines (name, then price and stock), then the store hours and offers.
import { Text, api, ApiError, field, LoadError, loadErrorText, num, Screen, space, touch, type Translate, type, unwrap, useI18n, size, fontScale } from "@bhojango/mobile-core";
import * as ImagePicker from "expo-image-picker";
import { useMemo, useState } from "react";
import { ActivityIndicator, Alert, Image, Modal, Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";

import { imageUri, useFormat, useKitchen, useLoad, type Offer } from "../../lib/data";
import { DishPreview } from "../../lib/dish";
import { useLayout } from "../../lib/layout";
import { servedCheck } from "../../lib/servedHours";
import { MenuImport } from "../../lib/menuImport";
import { bulkDishes, CategoriesEditor, DishEditor, DishOrderEditor, HistorySheet, HoursSheet, loadManage, MoveSheet, type BulkAction, type BulkResult, type ManageCategory, type ManageItem } from "../../lib/menuEdit";
import { Btn, color, Icon, radius, Segmented, t, tone } from "../../lib/ui";
import { menuPhotoUrl, uploadFile } from "../../lib/upload";

type MenuItem = { id: string; name: string; description?: string | null; price: number | string; is_veg?: boolean;
  is_available: boolean; sold_out_today?: boolean; image_url?: string | null; option_groups?: { name: string }[] };
// R43: the menu as the restaurant edits it (GET /menu/manage): hidden categories, dishes off the menu, schedules
type Row = ManageItem & { groupNames: string[] };
type Hours = { weekly: { weekday: number; opens: string; closes: string }[]; overrides: { day: string; closed: boolean; opens: string | null; closes: string | null; note: string | null }[] };
type Clock = (hhmm: string) => string;

/** A Monday (any will do): weekday d (0 = Monday) is this date + d days, named in the country's locale. */
const MONDAY = "2024-01-01";

/** "Mon – Thu  11:00 am – 11:00 pm" rows: days with the same hours grouped (the country's day names and clock). */
/** R63: "11:00 am – 11:00 pm", and a range that ends where it starts (00:00-00:00) is the whole day: "Open 24 hours". */
function span(opens: string, closes: string, hm: Clock, allDay: string): string {
  return opens.slice(0, 5) === closes.slice(0, 5) ? allDay : `${hm(opens)} – ${hm(closes)}`;
}

function hourRows(h: Hours, day: (d: number) => string, hm: Clock, closed: string, allDay: string): { days: string; hours: string }[] {
  const by = [0, 1, 2, 3, 4, 5, 6].map((d) => h.weekly.filter((w) => w.weekday === d).map((w) => span(w.opens, w.closes, hm, allDay)).join(", ") || closed);
  const rows: { days: string; hours: string }[] = [];
  let start = 0;
  for (let d = 1; d <= 7; d++) {
    if (d === 7 || by[d] !== by[start]) {
      rows.push({ days: start === d - 1 ? day(start) : `${day(start)} – ${day(d - 1)}`, hours: by[start]! });
      start = d;
    }
  }
  return rows;
}

export default function MenuScreen() {
  const { cash, menuCash, clock, date } = useFormat();
  const { t: tr } = useI18n();
  const { narrow: phone, roomy, cls } = useLayout();
  // R67: beside the side rail a medium window is little more than a phone's width: the items table squeezed the dish names to a
  // few letters a line (8" tablet, foldable), so the menu takes the phone's list there
  const narrow = phone || cls === "medium";
  // a phone, a small tablet, or large text (R66: at 1.5x+ the store column beside the menu is too narrow for "Edit hours"): the menu
  // first, the store panels below
  const stacked = !roomy || fontScale() >= 1.5;
  const kitchen = useKitchen((s) => s.kitchen)!;
  const id = kitchen.id;
  const menu = useLoad(() => loadManage(id), id);
  const hours = useLoad(async () => unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/hours", { params: { path: { restaurant_id: id } } })) as unknown as Hours, id);
  const today = useLoad(async () => unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/today", { params: { path: { restaurant_id: id } } })), id);
  const offers = useLoad(async () => unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/offers", { params: { path: { restaurant_id: id } } })), id);
  const [cat, setCat] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<MenuItem | null>(null); // the photo screen
  const [dish, setDish] = useState<ManageItem | "new" | null>(null); // R43: the dish editor
  const [sheet, setSheet] = useState<"categories" | "dishes" | "import" | "move" | "hours" | { history: { id: string; name: string } | null } | null>(null);
  // R48: "Select dishes": tick several (across categories), then Move to… / Hide / Show them together
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const [bulkMsg, setBulkMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const [bulkBusy, setBulkBusy] = useState<BulkAction | null>(null);
  const cur = kitchen.currency;
  const hm: Clock = (hhmm) => clock(`2000-01-01T${hhmm.slice(0, 5)}:00`);
  const day = (d: number) => {
    const x = new Date(`${MONDAY}T12:00:00`);
    x.setDate(x.getDate() + d);
    return date(x, { weekday: "short", day: undefined, month: undefined });
  };

  const more = tr("partner.menu.more");
  const cats = useMemo(() => {
    const m = menu.data;
    if (!m) return [];
    const names = Object.fromEntries(m.option_groups.map((g) => [g.id, g.name]));
    const rows = m.items.map((i): Row => ({ ...i, groupNames: i.option_group_ids.map((g) => names[g] ?? "").filter(Boolean) }));
    const loose = rows.filter((i) => !i.category_id);
    return [...m.categories.map((c) => ({ name: c.name, hidden: !c.is_active, items: rows.filter((i) => i.category_id === c.id) })),
      ...(loose.length ? [{ name: more, hidden: false, items: loose }] : [])];
  }, [menu.data, more]);
  const current = cat ?? cats[0]?.name ?? null;
  const currentCategory = menu.data?.categories.find((c) => c.name === current) ?? null; // not the loose dishes' "More"
  const items = (q ? cats.flatMap((c) => c.items) : cats.find((c) => c.name === current)?.items ?? [])
    .filter((i) => !q || i.name.toLowerCase().includes(q.toLowerCase()));

  async function toggle(i: Row) {
    const out = !(i.sold_out_today ?? false);
    try {
      unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/menu-items/{item_id}/sold-out", {
        params: { path: { restaurant_id: id, item_id: i.id } }, body: { sold_out: out } }));
      await menu.reload();
    } catch (e) {
      Alert.alert(tr("partner.menu.change_failed"), e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    }
  }

  function pick(i: Row) {
    const next = new Set(picked ?? []);
    if (next.has(i.id)) next.delete(i.id); else next.add(i.id);
    setPicked(next);
    setBulkMsg(null);
  }

  function said(res: BulkResult): string {
    const n = res.changed.length, same = res.unchanged.length;
    const main = res.action === "move" ? tr("partner.bulk.moved", { count: n, name: res.category?.name ?? "" })
      : res.action === "hide" ? tr("partner.bulk.hidden", { count: n }) : tr("partner.bulk.shown", { count: n });
    const already = tr("partner.bulk.already", { count: same });
    return !n ? already : same ? `${main} ${already}` : main;
  }

  async function bulk(action: BulkAction, c?: ManageCategory) {
    const ids = [...(picked ?? [])];
    if (!ids.length) return;
    setBulkBusy(action);
    try {
      const res = await bulkDishes(id, ids, action, c?.id);
      setPicked(new Set());
      setBulkMsg({ text: said(res) });
      await menu.reload();
    } catch (e) {
      if (action === "move") throw e; // the move sheet shows it
      setBulkMsg({ text: e instanceof ApiError ? e.message : loadErrorText(e, tr).reason, bad: true });
    } finally {
      setBulkBusy(null);
    }
  }

  async function setPrep(minutes: number) {
    unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/prep-time", { params: { path: { restaurant_id: id } }, body: { minutes } }));
    await today.reload();
  }

  async function endOffer(o: Offer) {
    Alert.alert(tr("partner.offers.end_title", { name: o.name }), tr("partner.offers.end_body"), [{ text: tr("partner.offers.keep"), style: "cancel" }, {
      text: tr("partner.offers.end"), style: "destructive", onPress: async () => {
        offers.setData(unwrap(await api.core.POST("/api/v1/restaurants/{restaurant_id}/offers/{offer_id}/end", {
          params: { path: { restaurant_id: id, offer_id: o.id } } })));
      } }]);
  }

  const prep = today.data ? today.data.prep_minutes - today.data.busy_extra_minutes : 20;
  // R66: the items table takes the wider share and its stock column only what the switch needs: the item names stood three words a line on an 11" tablet
  const itemsPanel = (
    <View style={[s.panel, stacked ? { minHeight: size.mapLg } : { flex: 2 }, narrow && s.panelNarrow]} accessibilityLabel={tr("partner.menu.items")}>
      {/* R87: while selecting, only the selection bar: with both (and the store panels beside them) the dishes were pushed
          off the bottom of a tablet on its side and couldn't be ticked */}
      {picked ? null : <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2], paddingBottom: space[3] }}>
        <Btn testID="add-dish" title={tr("partner.edit.add_dish")} kind="primary" onPress={() => setDish("new")} disabled={!menu.data} />
        <Btn testID="manage-categories" title={tr("partner.edit.categories")} onPress={() => setSheet("categories")} disabled={!menu.data} />
        <Btn testID="reorder-dishes" title={tr("partner.edit.reorder_dishes")} onPress={() => setSheet("dishes")}
          disabled={!!q || !currentCategory || (menu.data?.items.filter((x) => x.category_id === currentCategory.id).length ?? 0) < 2} />
        <Btn testID="import-menu" title={tr("partner.import.open")} onPress={() => setSheet("import")} disabled={!menu.data} />
        <Btn testID="menu-history" title={tr("partner.edit.history")} onPress={() => setSheet({ history: null })} disabled={!menu.data} />
        <Btn testID="select-dishes" title={tr("partner.bulk.select")} onPress={() => { setPicked(new Set()); setBulkMsg(null); }} disabled={!menu.data} />
      </View>}
      {picked ? (
        <View testID="bulk-bar" style={s.bulkBar}>
          <Text testID="bulk-count" style={[type.label, { minWidth: size.column }]}>{tr("partner.bulk.selected", { count: picked.size })}</Text>
          <Btn testID="bulk-move" title={tr("partner.bulk.move")} kind="primary" disabled={!picked.size || bulkBusy !== null} onPress={() => setSheet("move")} />
          <Btn testID="bulk-hide" title={tr("partner.bulk.hide")} disabled={!picked.size || (bulkBusy !== null && bulkBusy !== "hide")} busy={bulkBusy === "hide"} onPress={() => void bulk("hide")} />
          <Btn testID="bulk-show" title={tr("partner.bulk.show")} disabled={!picked.size || (bulkBusy !== null && bulkBusy !== "show")} busy={bulkBusy === "show"} onPress={() => void bulk("show")} />
          <Btn testID="bulk-all" title={tr("partner.bulk.all")} disabled={!items.length} onPress={() => { setPicked(new Set([...picked, ...items.map((i) => i.id)])); setBulkMsg(null); }} />
          <Btn testID="bulk-done" title={tr("partner.bulk.done")} onPress={() => { setPicked(null); setBulkMsg(null); }} />
          {bulkMsg ? (
            <Text testID="bulk-msg" accessibilityRole="alert" accessibilityLiveRegion="polite"
              style={[type.label, { width: "100%", color: bulkMsg.bad ? color.chili : color.peacockDeep }]}>{bulkMsg.text}</Text>
          ) : <Text style={[t.muted, { width: "100%" }]}>{tr("partner.bulk.hint")}</Text>}
        </View>
      ) : null}
      {/* R62: the chip row never shrinks (squeezed in the tablet's panel at large text, its chips were cut); the dish list below takes what is left */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, flexShrink: 0 }} contentContainerStyle={{ gap: space[2], paddingTop: space[1], paddingBottom: space[3] }}>
        {cats.map((c, ci) => {
          const on = !q && c.name === current;
          return (
            <Pressable key={c.name} testID={`category-${ci}`} accessibilityRole="button" accessibilityState={{ selected: on }} onPress={() => { setQ(""); setCat(c.name); }}
              style={[s.chip, on && { backgroundColor: color.kohl, borderColor: color.kohl }]}>
              <Text style={[type.label, { color: on ? color.white : color.kohl }]}>{c.name} · {c.items.length}{c.hidden ? ` · ${tr("partner.edit.hidden")}` : ""}</Text>
            </Pressable>
          );
        })}
      </ScrollView>
      {narrow ? null : (
        <View style={[s.th, { flexShrink: 0 }]}>
          <Text style={[type.caption, s.thText, { flex: 1 }]}>{tr("partner.menu.item")}</Text>
          <Text style={[type.caption, s.thText, { minWidth: size.column }]}>{tr("partner.menu.price")}</Text>
          <Text style={[type.caption, s.thText, { width: size.column + space[8] }]}>{tr("partner.menu.available")}</Text>
        </View>
      )}
      <ScrollView nestedScrollEnabled style={stacked ? undefined : { flex: 1, minHeight: touch.min * 2 }} contentContainerStyle={{ paddingBottom: space[3] }}>
        {menu.data && items.length === 0 ? <Text style={[t.muted, { paddingVertical: space[4] }]}>{tr("partner.menu.none")}</Text> : null}
        {/* R9: the menu didn't load (offline, our servers): say so and Retry. */}
        {!menu.data && menu.failure ? <LoadError error={menu.failure} onRetry={menu.reload} /> : null}
        {!menu.data && !menu.failure ? <ActivityIndicator accessibilityLabel={tr("common.loading")} color={color.peacock} style={{ paddingVertical: space[4] }} /> : null}
        {items.map((i, n) => {
          const inStock = i.is_available && !i.sold_out_today;
          const groups = i.groupNames.map((g) => g.toLowerCase());
          // R43: why customers don't see it, or when it's served
          const tags = [!i.is_available ? tr("partner.edit.off_tag") : null,
            i.available_from && i.available_until ? `${hm(i.available_from)} – ${hm(i.available_until)}` : null].filter(Boolean);
          const price = <Text style={[type.label, num, { minWidth: narrow ? undefined : size.column, flexShrink: 0, paddingLeft: narrow ? 0 : space[2], paddingRight: narrow ? 0 : space[2] }]}>{menuCash(i.price, cur)}</Text>;
          const stock = (
            <Pressable accessibilityRole="switch" accessibilityState={{ checked: inStock }} accessibilityLabel={tr("partner.menu.in_stock_label", { name: i.name })}
              onPress={() => toggle(i)} style={{ width: narrow ? undefined : size.column + space[8], flexDirection: "row", alignItems: "center", gap: space[3], minHeight: touch.min }}>
              <View style={[s.switch, inStock && { backgroundColor: color.peacock }]}><View style={[s.knob, inStock && { left: 22 }]} /></View>
              <Text style={[type.label, { color: inStock ? color.kohl : color.muted, flexShrink: 1 }]}>
                {inStock ? tr("partner.menu.in_stock") : tr("partner.menu.sold_out")}
              </Text>
            </Pressable>
          );
          return (
            <View key={i.id} style={[s.tr, narrow && s.trNarrow, picked?.has(i.id) && s.trPicked]}>
              <Pressable testID={picked ? `pick-${i.name}` : n === 0 ? "menu-item-0" : `menu-item-${i.id}`}
                accessibilityRole={picked ? "checkbox" : "button"} accessibilityState={picked ? { checked: picked.has(i.id) } : undefined}
                accessibilityLabel={picked ? tr("partner.bulk.pick", { name: i.name }) : tr("partner.edit.open", { name: i.name })}
                onPress={() => (picked ? pick(i) : setDish(i))}
                style={({ pressed }) => [{ flex: narrow ? undefined : 1, flexDirection: "row", gap: space[3], alignItems: "center", minHeight: narrow ? touch.min : touch.rider },
                  pressed && { opacity: 0.7 }]}>
                {picked ? (
                  <View style={[s.box, picked.has(i.id) && s.boxOn]}>
                    {picked.has(i.id) ? <Icon name="check" size={size.iconXs} stroke={color.white} /> : null}
                  </View>
                ) : null}
                {/* R48: veg / non-veg marks only where the market uses them (Markets: veg_marks); a market without them showed every dish as non-veg */}
                {menu.data?.veg_marks ? <View style={[s.veg, { borderColor: i.is_veg ? color.veg : color.chiliDeep }]}><View style={[s.vegDot, { backgroundColor: i.is_veg ? color.veg : color.chiliDeep }]} /></View> : null}
                <View style={{ flex: 1 }}>
                  <Text style={type.label}>{i.name}{tags.length ? <Text style={[type.caption, { color: tone.kesarInk }]}>{`  ${tags.join(" · ")}`}</Text> : null}</Text>
                  {(() => {
                    // R49 (the R48 rehearsal's S18): served while the restaurant is closed (its own hours, else its category's)
                    const c = menu.data?.categories.find((x) => x.id === i.category_id);
                    const check = servedCheck(i.available_from ?? c?.available_from, i.available_from ? i.available_until : c?.available_until, hours.data?.weekly ?? []);
                    return check !== "ok" ? (
                      <Text testID={`served-warning-${i.name}`} style={[type.caption, { color: tone.kesarInk }]}>
                        {tr(check === "never" ? "partner.edit.served_never" : "partner.edit.served_partly")}
                      </Text>
                    ) : null;
                  })()}
                  <Text style={t.muted}>
                    {i.sold_out_today ? tr("partner.menu.back_tomorrow") : groups.length ? groups.join(", ") : i.description || (menu.data?.veg_marks && i.is_veg ? tr("common.veg") : "")}
                  </Text>
                </View>
                <View style={[s.photoTag, i.image_url ? s.photoTagOn : null]}>
                  <Text style={[type.caption, { color: i.image_url ? color.peacockDeep : color.muted }]}>
                    {i.image_url ? tr("partner.photo.has_photo") : tr("partner.photo.add_photo")}
                  </Text>
                </View>
              </Pressable>
              {narrow ? (
                // A phone: the price and the stock switch on a second line, under the name.
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3], paddingLeft: space[6] + space[1] }}>{price}{stock}</View>
              ) : (
                <>{price}{stock}</>
              )}
            </View>
          );
        })}
        {/* R66: at the list's end, inside the scroll: under it, a tablet on its side at text 1.3 pushed it out of the card */}
        <Text style={[t.muted, { marginTop: space[2] }]}>{tr("partner.menu.price_note")}</Text>
      </ScrollView>
    </View>
  );
  const storePanels = (
    <>
      <View testID="hours-panel" style={[s.panel, narrow && s.panelNarrow]} accessibilityLabel={tr("partner.menu.hours")}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[2] }}>
          <Text style={type.h3}>{tr("partner.menu.hours")}</Text>
          <Btn testID="hours-edit" title={tr("partner.hours.edit")} height={touch.min} disabled={!hours.data} onPress={() => setSheet("hours")} />
        </View>
        {hours.data && !hours.data.weekly.length ? <Text testID="hours-none" style={[type.label, { color: tone.kesarInk }]}>{tr("partner.hours.none")}</Text> : null}
        {hours.data ? hourRows(hours.data, day, hm, tr("partner.menu.closed"), tr("common.open_24_hours")).map((r) => (
          <View key={r.days} style={s.hoursRow}><Text style={t.body}>{r.days}</Text><Text style={[t.label, { flexShrink: 1, textAlign: "right" }]}>{r.hours}</Text></View>
        )) : null}
        {hours.data?.overrides.slice(0, 3).map((o) => (
          <View key={o.day} style={s.hoursRow}>
            <Text style={[t.body, { flexShrink: 1 }]}>{date(o.day)} · {o.note ?? tr("partner.menu.special_hours")}</Text>
            <Text style={[t.label, o.closed && { color: color.chili }]}>{o.closed ? tr("partner.menu.closed") : span(o.opens!, o.closes!, hm, tr("common.open_24_hours"))}</Text>
          </View>
        ))}
        <Text style={[t.label, { marginTop: space[2] }]}>{tr("partner.menu.prep")}</Text>
        <Segmented label={tr("partner.menu.prep")} value={prep} onChange={(m) => void setPrep(m)}
          options={[15, 20, 25, 30, 40].map((m) => ({ value: m, label: !narrow || m === prep ? tr("partner.orders.minutes", { min: m }) : String(m) }))} />
      </View>

      <View testID="offers-panel" style={[s.panel, narrow && s.panelNarrow]} accessibilityLabel={tr("partner.offers.title")}>
        <Text style={type.h3}>{tr("partner.offers.title")}</Text>
        {(offers.data ?? []).length === 0 ? <Text style={t.muted}>{tr("partner.offers.none")}</Text> : null}
        {(offers.data ?? []).map((o) => {
          const cap = Number(o.weekly_cap ?? 0), used = Number(o.used_this_week);
          return (
            <Pressable key={o.id} onLongPress={() => endOffer(o)} accessibilityHint={tr("partner.offers.long_press")} style={s.offer}>
              <View style={s.hoursRow}>
                <Text style={[type.label, { flexShrink: 1 }]}>{o.name}</Text>
                <Text style={[type.caption, { color: o.live ? color.peacockDeep : tone.kesarInk }]}>
                  {o.paused ? tr("partner.offers.paused") : o.live ? tr("partner.offers.live") : tr("partner.offers.cap_reached")}
                </Text>
              </View>
              <Text style={t.muted}>{describe(o, cur, cash, tr)}</Text>
              {o.paused ? <Text style={[type.label, { color: tone.kesarInk }]}>{o.paused_reason} {tr("partner.offers.paused_note")}</Text> : null}
              <View style={s.track}><View style={[s.fill, { width: `${cap ? Math.min(100, (used / cap) * 100) : 0}%` }]} /></View>
              <View style={s.hoursRow}>
                <Text style={t.muted}>{tr("partner.offers.used", { amount: cash(used, cur) })}</Text>
                <Text style={t.muted}>{tr("partner.offers.cap", { amount: cash(cap, cur) })}</Text>
              </View>
              <Pressable accessibilityRole="button" onPress={() => endOffer(o)}><Text style={[type.label, { color: tone.reject }]}>{tr("partner.offers.end")}</Text></Pressable>
            </Pressable>
          );
        })}
        <Text style={t.muted}>{tr("partner.offers.payout_note")}</Text>
        <Btn testID="create-offer" title={tr("partner.offers.create")} onPress={() => setCreating(true)} />
      </View>
    </>
  );
  return (
    <Screen testID="menu-screen" edges={["top", "right", "bottom"]} style={{ flex: 1 }}>
      <View style={[s.header, narrow && s.headerNarrow]}>
        <Text accessibilityRole="header" style={[t.h1, { flex: narrow ? undefined : 1 }]}>{tr("partner.menu.title")}</Text>
        <View style={[s.search, stacked && { width: size.rail }, narrow && { width: "100%" }]}>
          <Icon name="search" size={size.iconSm} stroke={color.muted} />
          <TextInput disableFullscreenUI testID="menu-search" accessibilityLabel={tr("partner.menu.search")} placeholder={tr("partner.menu.search")} placeholderTextColor={color.muted}
            value={q} onChangeText={setQ} style={[type.body, { flex: 1, minHeight: touch.min }]} />
        </View>
      </View>
      {stacked ? (
        <ScrollView testID="menu-scroll" contentContainerStyle={{ padding: narrow ? space[3] : space[4], gap: narrow ? space[3] : space[4] }}>
          {itemsPanel}
          {storePanels}
        </ScrollView>
      ) : (
        <View style={s.body}>
          {itemsPanel}
          {picked ? null : <ScrollView style={{ flex: 1 }} contentContainerStyle={{ gap: space[4] }}>{storePanels}</ScrollView>}
        </View>
      )}
      <CreateOffer visible={creating} currency={cur} onClose={() => setCreating(false)} onCreate={async (body) => {
        offers.setData(unwrap(await api.core.POST("/api/v1/restaurants/{restaurant_id}/offers", { params: { path: { restaurant_id: id } }, body })));
        setCreating(false);
      }} />
      {dish && menu.data ? (
        <DishEditor key={dish === "new" ? "editor-new" : `editor-${dish.id}`} data={menu.data} dish={dish === "new" ? null : dish} weekly={hours.data?.weekly ?? []} onClose={() => setDish(null)}
          onSaved={async () => { setDish(null); await menu.reload(); }}
          onPhoto={(d) => setEditing({ ...d, price: d.price })}
          onHistory={(d) => setSheet({ history: { id: d.id, name: d.name } })} />
      ) : null}
      {sheet === "categories" && menu.data ? (
        <CategoriesEditor data={menu.data} onClose={() => setSheet(null)} onChanged={async () => { await menu.reload(); }} />
      ) : null}
      {sheet === "dishes" && menu.data && currentCategory ? (
        <DishOrderEditor data={menu.data} category={currentCategory} onClose={() => setSheet(null)} onChanged={async () => { await menu.reload(); }} />
      ) : null}
      {sheet === "import" ? <MenuImport rid={id} onClose={() => setSheet(null)} onImported={async () => { await menu.reload(); }} /> : null}
      {sheet === "move" && menu.data && picked ? (
        <MoveSheet data={menu.data} count={picked.size} onClose={() => setSheet(null)}
          onPick={async (c) => { await bulk("move", c); setSheet(null); }} />
      ) : null}
      {sheet === "hours" && hours.data ? (
        <HoursSheet rid={id} weekly={hours.data.weekly} day={day} onClose={() => setSheet(null)}
          served={[...(menu.data?.categories ?? []).filter((c) => c.available_from).map((c) => ({ name: c.name, from: c.available_from, until: c.available_until })),
            ...(menu.data?.items ?? []).filter((x) => x.available_from).map((x) => ({ name: x.name, from: x.available_from, until: x.available_until }))]}
          onSaved={async () => { setSheet(null); await hours.reload(); }} />
      ) : null}
      {sheet && typeof sheet === "object" ? (
        <HistorySheet rid={id} currency={cur} item={sheet.history} onClose={() => setSheet(null)} />
      ) : null}
      {editing ? (
        <DishPhoto key={`photo-${editing.id}`} item={editing} currency={cur} kitchenId={id} vegMarks={Boolean(menu.data?.veg_marks)} onClose={() => setEditing(null)}
          onSaved={async () => { setEditing(null); setDish(null); await menu.reload(); }} />
      ) : null}
    </Screen>
  );
}

/**
 * A dish's photo: the current one (or none), pick another from the library or take
 * one, see the dish row exactly as customers will, then save. Picking uploads the
 * photo (menu_photo: a public file); nothing changes on the menu until "Save photo".
 */
function DishPhoto({ item, currency, kitchenId, vegMarks, onClose, onSaved }: {
  item: MenuItem; currency: string; kitchenId: string; vegMarks: boolean; onClose: () => void; onSaved: () => Promise<void>;
}) {
  const { cash } = useFormat();
  const { t: tr } = useI18n();
  const { width, height, narrow, expanded } = useLayout();
  const wide = expanded;
  // The photo the dish will have: undefined = unchanged, null = removed, else a picked one.
  const [next, setNext] = useState<{ uri: string; url: string | null } | null | undefined>(undefined);
  const [busy, setBusy] = useState<"upload" | "save" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const currentUri = imageUri(item.image_url);
  const shown = next === undefined ? currentUri : next?.uri ?? null;
  const elsewhere = next === undefined && !!item.image_url && !currentUri; // a website library photo
  const changed = next !== undefined && (next === null ? !!item.image_url : !!next.url);

  async function pick(from: "library" | "camera") {
    setMsg(null);
    const perm = from === "camera" ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      setMsg(from === "camera" ? tr("partner.photo.camera_needed") : tr("partner.photo.photos_needed"));
      return;
    }
    const opts: ImagePicker.ImagePickerOptions = { mediaTypes: ["images"], quality: 0.7, allowsEditing: true, aspect: [14, 13] };
    const r = from === "camera" ? await ImagePicker.launchCameraAsync(opts) : await ImagePicker.launchImageLibraryAsync(opts);
    const a = r.canceled ? null : r.assets[0];
    if (!a) return;
    setNext({ uri: a.uri, url: null });
    setBusy("upload");
    try {
      const up = await uploadFile(a.uri, a.mimeType ?? "image/jpeg", "menu_photo");
      if (!up.public_path) throw new Error("");
      setNext({ uri: a.uri, url: menuPhotoUrl(up.public_path) });
    } catch (e) {
      setNext(undefined);
      setMsg((!(e instanceof TypeError) && (e as Error).message) || tr("partner.upload.failed"));
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy("save");
    setMsg(null);
    try {
      // "" clears the photo (the API keeps a field it isn't sent): the row goes text-only.
      unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/menu-items/{item_id}", {
        params: { path: { restaurant_id: kitchenId, item_id: item.id } }, body: { image_url: next?.url ?? "" } }));
      await onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : tr("partner.photo.save_failed"));
      setBusy(null);
    }
  }

  return (
    <Modal visible transparent animationType="fade" supportedOrientations={["landscape", "portrait"]} onRequestClose={onClose}>
      <View style={s.scrim}>
        <View testID="dish-photo" style={[s.editor, { width: Math.min(size.page, width - (narrow ? 16 : 32)), maxHeight: height - 32 }, narrow && { padding: space[5] }]}>
          <ScrollView contentContainerStyle={{ gap: space[5] }} keyboardShouldPersistTaps="handled">
            <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
              <Text accessibilityRole="header" style={[t.h1, { flex: 1 }]}>{tr("partner.photo.title", { name: item.name })}</Text>
              <Btn testID="photo-cancel" title={tr("common.cancel")} onPress={onClose} />
            </View>
            <View style={{ flexDirection: wide ? "row" : "column", gap: narrow ? space[4] : space[6] }}>
              <View style={{ width: wide ? size.railLg : undefined, gap: space[3] }}>
                <Text style={t.label}>{tr("partner.photo.photo")}</Text>
                <View style={s.photoFrame}>
                  {busy === "upload" ? <ActivityIndicator color={color.peacock} /> : shown ? (
                    <PreviewImage uri={shown} label={tr("partner.photo.photo")} />
                  ) : (
                    <Text style={[t.muted, { textAlign: "center", padding: space[4] }]}>
                      {elsewhere ? tr("partner.photo.library_photo") : tr("partner.photo.no_photo")}
                    </Text>
                  )}
                </View>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
                  <Btn testID="photo-choose" title={tr("partner.photo.choose")} onPress={() => pick("library")} disabled={!!busy} grow />
                  <Btn testID="photo-take" title={tr("partner.photo.take")} onPress={() => pick("camera")} disabled={!!busy} grow />
                </View>
                {item.image_url || next ? (
                  <Btn testID="photo-remove" title={tr("partner.photo.remove")} kind="danger" disabled={!!busy || next === null} onPress={() => setNext(null)} />
                ) : null}
                <Text style={t.muted}>{tr("partner.photo.tips")}</Text>
              </View>
              <View style={{ flex: 1, gap: space[3] }}>
                <Text style={t.label}>{tr("partner.photo.preview")}</Text>
                <View testID="photo-preview" style={[s.previewCard, narrow && { paddingHorizontal: space[4] }]}>
                  <DishPreview testID={shown || elsewhere ? "preview-with-photo" : "preview-text-only"} dish={{
                    name: item.name, price: cash(item.price, currency), description: item.description, is_veg: vegMarks ? item.is_veg : undefined, // R49: no mark where unused
                    photo: shown, photoElsewhere: elsewhere, soldOut: !item.is_available || !!item.sold_out_today,
                  }} />
                </View>
                <Text style={t.muted}>{shown || elsewhere ? tr("partner.photo.preview_photo_note") : tr("partner.photo.preview_text_note")}</Text>
              </View>
            </View>
            {msg ? <Text style={[type.small, { color: color.chili }]}>{msg}</Text> : null}
            <View style={{ flexDirection: "row", justifyContent: "flex-end", gap: space[3] }}>
              <Btn testID="photo-save" title={next === null ? tr("partner.photo.save_removed") : tr("partner.photo.save")} kind="primary" height={touch.primary}
                busy={busy === "save"} disabled={!changed || !!busy} onPress={save} />
            </View>
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

/** The picked photo, cropped like the menu row's 112 × 104 tile, larger. */
function PreviewImage({ uri, label }: { uri: string; label: string }) {
  return <Image source={{ uri }} accessibilityLabel={label} style={{ width: "100%", height: "100%" }} resizeMode="cover" />;
}

function describe(o: Offer, cur: string, cash: ReturnType<typeof useFormat>["cash"], tr: Translate) {
  const p = o.params as { percent?: string; amount?: string; min_subtotal?: string };
  const min = Number(p.min_subtotal ?? 0) > 0 ? cash(p.min_subtotal, cur) : null;
  if (o.template === "free_delivery") return min ? tr("partner.offers.free_delivery_over", { amount: min }) : tr("partner.offers.free_delivery_all");
  if (o.template === "percent_off") {
    return min ? tr("partner.offers.percent_over", { percent: Number(p.percent), amount: min }) : tr("partner.offers.percent_all", { percent: Number(p.percent) });
  }
  return min ? tr("partner.offers.flat_over", { off: cash(p.amount, cur), amount: min }) : tr("partner.offers.flat_all", { off: cash(p.amount, cur) });
}

type OfferBody = { template: "free_delivery" | "percent_off" | "flat_off"; name: string; percent?: string; amount?: string; weekly_cap: string };

function CreateOffer({ visible, currency, onClose, onCreate }: { visible: boolean; currency: string; onClose: () => void; onCreate: (b: OfferBody) => Promise<void> }) {
  const [kind, setKind] = useState<OfferBody["template"]>("free_delivery");
  const [value, setValue] = useState("");
  const [cap, setCap] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { cash } = useFormat();
  const { t: tr } = useI18n(); // lib/ui's `t` is the text styles
  const { narrow } = useLayout();
  const ok = Number(cap) > 0 && (kind === "free_delivery" || Number(value) > 0);
  async function save() {
    setBusy(true);
    setError(null);
    const name = kind === "free_delivery" ? tr("partner.offers.free_delivery") : kind === "percent_off"
      ? tr("partner.offers.percent_name", { percent: value }) : tr("partner.offer.amount_off", { amount: cash(value, currency) });
    try {
      await onCreate({ template: kind, name, weekly_cap: cap, ...(kind === "percent_off" ? { percent: value } : kind === "flat_off" ? { amount: value } : {}) });
      setValue("");
      setCap("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal visible={visible} transparent animationType="fade" supportedOrientations={["landscape", "portrait"]} onRequestClose={onClose}>
      <View style={s.scrim}>
        <View style={[s.sheet, narrow && { padding: space[5] }]} accessibilityLabel={tr("partner.offers.create_title")}>
          <Text style={t.h1}>{tr("partner.offers.create_title")}</Text>
          <Segmented label={tr("partner.offers.kind")} value={kind} onChange={setKind}
            options={[{ value: "free_delivery", label: tr("partner.offers.free_delivery") }, { value: "percent_off", label: tr("partner.offers.percent_off") },
              { value: "flat_off", label: tr("partner.offer.flat_off") }]} />
          {kind !== "free_delivery" ? (
            <TextInput disableFullscreenUI testID="offer-value" accessibilityLabel={kind === "percent_off" ? tr("partner.offers.percent_label") : tr("partner.offers.amount_label")}
              value={value} onChangeText={setValue} keyboardType="numeric"
              placeholder={kind === "percent_off" ? tr("partner.offers.percent_hint") : tr("partner.offers.amount_hint", { amount: cash(50, currency) })}
              placeholderTextColor={color.muted} style={[field.bodyLg, s.input]} />
          ) : null}
          <TextInput disableFullscreenUI testID="offer-cap" accessibilityLabel={tr("partner.offers.cap_label")} value={cap} onChangeText={setCap} keyboardType="numeric"
            placeholder={tr("partner.offers.cap_hint", { amount: cash(5000, currency) })} placeholderTextColor={color.muted} style={[field.bodyLg, s.input]} />
          <Text style={t.muted}>{tr("partner.offers.cap_note")}</Text>
          {error ? <Text style={[type.small, { color: color.chili }]}>{error}</Text> : null}
          <View style={{ flexDirection: "row", gap: space[3] }}>
            <Btn title={tr("common.cancel")} onPress={onClose} />
            <Btn testID="offer-start" title={tr("partner.offers.start")} kind="primary" grow busy={busy} disabled={!ok} onPress={save} />
          </View>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  header: { minHeight: size.thumb, paddingHorizontal: space[6], backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line, flexDirection: "row", alignItems: "center", gap: space[4] },
  headerNarrow: { height: undefined, flexDirection: "column", alignItems: "stretch", paddingHorizontal: space[4], paddingVertical: space[3], gap: space[3] },
  search: { width: size.pane, minHeight: touch.min, borderRadius: radius.pill, borderWidth: 1.5, borderColor: color.lineStrong, flexDirection: "row", alignItems: "center", gap: space[2], paddingHorizontal: space[4] },
  body: { flex: 1, flexDirection: "row", padding: space[6], gap: space[4] },
  panel: { backgroundColor: color.white, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: space[5], gap: space[3] },
  panelNarrow: { padding: space[4] },
  chip: { minHeight: touch.min, paddingHorizontal: space[4], borderRadius: radius.pill, borderWidth: 1.5, borderColor: color.lineStrong, justifyContent: "center" },
  th: { flexDirection: "row", paddingVertical: space[2], borderBottomWidth: 1, borderBottomColor: color.line },
  thText: { color: color.muted },
  tr: { flexDirection: "row", alignItems: "center", minHeight: touch.rider, borderBottomWidth: 1, borderBottomColor: color.divider },
  trNarrow: { flexDirection: "column", alignItems: "stretch", paddingBottom: space[2] },
  // R48: select mode
  trPicked: { backgroundColor: color.peacockMist },
  bulkBar: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[2], padding: space[3], marginBottom: space[3], borderRadius: radius.card,
    borderWidth: 1.5, borderColor: color.peacock, backgroundColor: color.white },
  box: { width: size.iconMd, height: size.iconMd, borderRadius: space[2], borderWidth: 2, borderColor: color.lineStrong, alignItems: "center", justifyContent: "center" },
  boxOn: { backgroundColor: color.peacock, borderColor: color.peacock },
  veg: { width: size.iconXs, height: size.iconXs, borderWidth: 1.5, borderRadius: space[1], alignItems: "center", justifyContent: "center" },
  vegDot: { width: size.dotSm, height: size.dotSm, borderRadius: space[1] },
  photoTag: { paddingHorizontal: space[3], minHeight: size.iconLg, borderRadius: radius.pill, borderWidth: 1, borderColor: color.line, justifyContent: "center" },
  photoTagOn: { borderColor: color.peacockTint, backgroundColor: color.peacockMist },
  switch: { width: size.avatar, height: size.iconMd, borderRadius: space[3], backgroundColor: color.lineStrong },
  knob: { position: "absolute", top: 3, left: 3, width: size.icon, height: size.icon, borderRadius: space[3], backgroundColor: color.white },
  hoursRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space[3] },
  offer: { padding: space[4], borderRadius: space[3], backgroundColor: color.porcelain, gap: space[2] },
  track: { height: size.dotSm, borderRadius: space[1], backgroundColor: color.divider },
  fill: { height: size.dotSm, borderRadius: space[1], backgroundColor: color.kesar },
  scrim: { flex: 1, backgroundColor: color.scrim, alignItems: "center", justifyContent: "center" },
  sheet: { width: size.form, maxWidth: "92%", backgroundColor: color.white, borderRadius: radius.sheet, padding: space[8], gap: space[4] },
  editor: { backgroundColor: color.white, borderRadius: radius.sheet, padding: space[6] },
  photoFrame: { width: "100%", aspectRatio: 14 / 13, maxHeight: size.mapLg, borderRadius: radius.card, overflow: "hidden", backgroundColor: color.porcelain,
    borderWidth: 1.5, borderStyle: "dashed", borderColor: color.lineStrong, alignItems: "center", justifyContent: "center" },
  previewCard: { borderRadius: radius.card, borderWidth: 1, borderColor: color.line, paddingHorizontal: space[5], paddingBottom: space[2], backgroundColor: color.white },
  input: { minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.lineStrong, paddingHorizontal: space[4] },
});
