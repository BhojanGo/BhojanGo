// PartnerOrders.html: New (ring, accept timer, "ready in" picker), Preparing
// (time left, almost ready, mark ready), Ready for pickup (rider on the way).
// The header carries the kitchen's rating (lib/ratings.tsx): the dashboard's summary.
// On a phone (portrait, lib/layout.ts) the three columns become tabs over one list,
// and tapping an order opens its detail (the same card); Back returns to the list.
// R27: a tablet held upright gets the same tabs, with the full cards in the list.
import { Text, api, ApiError, fitChips, KITCHEN_ROOM, LanguagePill, LoadError, loadErrorText, num, Screen, space, touch, type Translate, type, unwrap, useI18n, useKeyboardOpen, size, Grid } from "@bhojango/mobile-core";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { Alert, BackHandler, Modal, Pressable, ScrollView, StyleSheet, TextInput, useWindowDimensions, View } from "react-native";

import { COOKING, NEW, READY, useBoard, waitingOrders } from "../../lib/board";
import { code, collectPickup, move, useFormat, riderEta, setPickup, useKitchen, type Order, type Today } from "../../lib/data";
import { useLayout } from "../../lib/layout";
import { acceptLeft, offlineGapNote } from "../../lib/liveness";
import { acceptText, cardTitle, k, kc, KITCHEN_BUTTON, name, NewCard, PickupBadge, useNow, type Act, type Item } from "../../lib/orderCards";
import { PushOffBar } from "../../lib/pushOff";
import { RatingChip } from "../../lib/ratings";
import { Btn, Card, color, Count, Icon, radius, t, tone } from "../../lib/ui";

export default function Orders() {
  const kitchen = useKitchen((s) => s.kitchen)!;
  const { orders, today, failure, refresh, setToday } = useBoard();
  const [pausing, setPausing] = useState(false);
  const { t: tr } = useI18n();
  const { clock } = useFormat();
  const { narrow, expanded } = useLayout();
  const { height: winHeight } = useWindowDimensions();
  // R87: with the keyboard up (the pickup code) a tablet on its side had no room left for the columns: they shrank to no
  // height and Android took the focus from the code box, so nothing could be typed. The header steps aside while typing.
  const typing = useKeyboardOpen();
  // compact and medium: the tabbed board; expanded: the three columns. R83 gave a short window (a 7" tablet on its side, 600 dp
  // tall) at a large text size the tabs (the header took the height); R84: its header is one row, the columns keep the height.
  const tabs = !expanded;
  const skew = useBoard((s) => s.skew);
  const fresh = waitingOrders(orders, useNow(), skew);
  const cooking = orders.filter((o) => COOKING.includes(o.status));
  const ready = orders.filter((o) => READY.includes(o.status));

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
    } catch (e) {
      Alert.alert(tr("partner.orders.failed"), e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    }
    await refresh(kitchen.id);
  }

  async function busy() {
    const on = !(today && today.busy_extra_minutes > 0);
    await act(async () => setToday(unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/busy", {
      params: { path: { restaurant_id: kitchen.id } }, body: { extra_minutes: on ? 10 : 0 } }))));
  }

  async function pause(minutes: number | null, paused = true) {
    setPausing(false);
    await act(async () => setToday(unwrap(await api.core.PUT("/api/v1/restaurants/{restaurant_id}/pause", {
      params: { path: { restaurant_id: kitchen.id } }, body: { paused, minutes } }))));
  }

  async function pickupToggle() {  // R32
    await act(async () => setPickup(kitchen.id, !today?.pickup_enabled));
  }

  // R28: "for a few seconds" when the gap starts and ends on the same minute (it said "2:50 pm to 2:50 pm")
  const gap = today?.offline_from && today.offline_to
    ? offlineGapNote(today.offline_from, today.offline_to, (at) => clock(at, today.time_zone)) : null;

  return (
    <Screen testID="orders-screen" edges={["top", "right", "bottom"]} style={{ flex: 1 }}>
      {/* R61: on a phone the header and its notes (an outage line, a push warning) could fill the screen at a big text size and
          push the order tabs under the tab bar: they scroll in at most 45% of the height, the board keeps the rest. */}
      <ScrollView testID="orders-head" style={[tabs ? { flexGrow: 0, flexShrink: 0, maxHeight: Math.round(winHeight * 0.45) } : { flexGrow: 0 }, typing && { display: "none" }]}
        scrollEnabled={tabs}>
        <Header today={today} onBusy={busy} onPause={() => (today?.paused ? pause(null, false) : setPausing(true))} onPickup={pickupToggle} />
        <PushOffBar />
      </ScrollView>
      {/* R80: the alert lines sit under the header's scroll area, not inside it: at the foot of the 45% it cut them mid-line
          ("Customers couldn't order for a" and the rest behind the board) on a short window. */}
      <View style={gap || (failure && today) ? { paddingBottom: space[2] } : undefined}>
        {/* R27: customers couldn't order for a while because this tablet wasn't connected: say when (for an hour). */}
        {gap ? (
          <Text testID="offline-gap" accessibilityRole="alert" style={[k.text, { color: color.chili, paddingHorizontal: space[6], paddingTop: space[2] }]}>
            {tr(gap.key, gap.values)}
          </Text>
        ) : null}
        {/* R9: the first load failed: the error state and Retry; later polls that fail: one line over the board (it keeps polling). */}
        {failure && today ? (
          <Text testID="board-offline" accessibilityRole="alert" style={[k.text, { color: color.chili, paddingHorizontal: space[6], paddingTop: space[2] }]}>
            {`${loadErrorText(failure, tr).title}. ${loadErrorText(failure, tr).reason}`}
          </Text>
        ) : null}
      </View>
      {failure && !today ? (
        <View style={{ flex: 1, padding: space[6] }}><LoadError error={failure} onRetry={() => refresh(kitchen.id)} fill /></View>
      ) : tabs ? (
        <TabBoard fresh={fresh} cooking={cooking} ready={ready} defaultPrep={today?.prep_minutes ?? 20} act={act} cards={!narrow} />
      ) : (
      <Tight.Provider value={winHeight < KITCHEN_ROOM.full}>
      <View style={[s.board, winHeight < KITCHEN_ROOM.full && { paddingVertical: space[3] }]}>
        <Column testID="column-new" title={tr("partner.orders.new")} count={fresh.length} badge={[color.peacock, color.white]}>
          {fresh.length === 0 ? <Text style={k.muted}>{tr("partner.orders.new_empty")}</Text> : null}
          {fresh.map((o, i) => <NewCard key={o.id} order={o} first={i === 0} defaultPrep={today?.prep_minutes ?? 20} act={act} />)}
        </Column>
        <Column testID="column-preparing" title={tr("partner.orders.preparing")} count={cooking.length} badge={[tone.kesarSoft, tone.kesarInk]}>
          {cooking.map((o) => <CookingCard key={o.id} order={o} act={act} />)}
        </Column>
        <Column testID="column-ready" title={tr("partner.orders.ready")} count={ready.length} badge={[color.peacockTint, color.peacockDeep]}>
          {ready.map((o) => o.fulfillment === "pickup" ? <PickupReadyCard key={o.id} order={o} act={act} /> : <ReadyCard key={o.id} order={o} />)}
          <Text style={[k.muted, { textAlign: "center", marginTop: space[1] }]}>{tr("partner.orders.ready_note")}</Text>
        </Column>
      </View>
      </Tight.Provider>
      )}
      <Modal visible={pausing} transparent animationType="fade" supportedOrientations={["landscape", "portrait"]} onRequestClose={() => setPausing(false)}>
        <Pressable style={s.scrim} onPress={() => setPausing(false)}>
          <View style={[s.sheet, narrow && { padding: space[6] }]} accessibilityLabel={tr("partner.orders.pause_title")}>
            <Text style={t.h1}>{tr("partner.orders.pause_title")}</Text>
            <Text style={k.muted}>{tr("partner.orders.pause_sub")}</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[3] }}>
              {[15, 30, 60].map((m) => <Btn key={m} title={tr("partner.orders.minutes", { min: m })} grow height={KITCHEN_BUTTON} textStyle={k.label} onPress={() => pause(m)} />)}
              <Btn title={tr("partner.orders.until_resume")} grow kind="dark" height={KITCHEN_BUTTON} textStyle={k.label} onPress={() => pause(null)} />
            </View>
          </View>
        </Pressable>
      </Modal>
    </Screen>
  );
}

function Header({ today, onBusy, onPause, onPickup }: { today: Today | null; onBusy: () => void; onPause: () => void; onPickup: () => void }) {
  const { cash, clock } = useFormat();
  const { t: tr, opens, wall } = useI18n();
  const { narrow: phone, expanded, roomy, height: winH } = useLayout();
  const short = winH < KITCHEN_ROOM.full; // R80
  const compact = !roomy; // short button labels unless the window has room for the long ones
  // A phone, or a tablet that is not expanded (R27): the name on one line, the status and the buttons below.
  const narrow = !expanded;
  const kitchen = useKitchen((s) => s.kitchen)!;
  const cur = today?.currency ?? kitchen.currency;
  const open = today && today.open_now && !today.paused;
  const closes = today?.closes_at ? wall(today.closes_at) : null;
  const status = !today ? "…" : today.paused
    ? today.paused_until ? tr("partner.orders.paused_till", { time: clock(today.paused_until, today.time_zone) }) : tr("partner.orders.paused")
    : open ? (closes ? tr("partner.orders.open_till", { time: closes }) : tr("partner.orders.open")) : closedStatus(today);

  /** R27: closed, worded in the tablet's language on the kitchen's clock, never the API's English
   *  ("Closed · opens 6:30 am", "Deliveries start 8:00 am", the city's hours as "8:00 am–11:00 pm"). */
  function closedStatus(d: Today): string {
    const hours = d.delivery_hours as { open?: string; close?: string } | null | undefined;
    if (d.reason_code === "outside_delivery_hours") {
      return opens(d.opens_at, d.time_zone, { today: "kitchen.deliveries_start", day: "kitchen.deliveries_start_day" })
        ?? (hours?.open && hours.close ? tr("partner.orders.deliveries_run", { from: wall(hours.open) ?? "", to: wall(hours.close) ?? "" })
          : tr("partner.orders.closed"));
    }
    if (d.reason_code === "closed" || d.reason_code === "closed_today") return opens(d.opens_at, d.time_zone) ?? tr("partner.orders.closed");
    if (d.reason_code === "closed_for_now") return tr("kitchen.closed_for_now");
    // open by its hours, but no tablet of this kitchen is connected (after the hours: those say when it opens)
    if (d.not_taking_orders || d.reason_code === "not_taking_orders") return tr("partner.orders.not_taking_orders");
    return tr("partner.orders.closed");
  }
  // R59F: on a phone the name has its own line (one line, an ellipsis if it is too long) and the rating and
  // language sit beneath it, at every font size: beside the chips it wrapped to two squeezed lines.
  const stacked = narrow;
  const summary = [today?.area, today ? tr("partner.orders.today_orders", { count: today.today_orders }) : null, today ? cash(today.today_sales, cur) : null,
    // R27: sales are net of the refunds charged to the kitchen; say how much came off
    today && Number(today.today_refunds ?? 0) > 0 ? tr("partner.orders.today_refunds", { amount: cash(today.today_refunds, cur) }) : null]
    .filter(Boolean).join(" · ");
  const title = (
    <View style={{ flexGrow: 1, flexShrink: 1, flexBasis: stacked ? undefined : narrow ? size.rail : 0, minWidth: 0 }}>
      {/* R54: the restaurant's name is never cut off (it wraps); the buttons sit on their own row below */}
      <Text testID="kitchen-name" accessibilityRole="header" style={t.h1} {...(stacked ? { longText: true, numberOfLines: 1, ellipsizeMode: "tail" as const } : {})}>{today?.name ?? kitchen.name}</Text>
      <Text style={[phone ? t.muted : k.muted, { marginTop: space[1] }]}>{summary}</Text>
    </View>
  );
  // R84: a short window's header is one row: its words at the tablet's cap of the scale (as the cards), not larger
  const label = short && !phone ? kc.label : k.label;
  const chip = <RatingChip kitchenId={kitchen.id} />;
  const pill = <LanguagePill />; // the kitchen's country's languages (the account's country, Markets locales)
  const statusChip = (
    <View testID="kitchen-status" style={[s.status, !open && { backgroundColor: tone.kesarSoft }, narrow && { flexGrow: 1, flexShrink: 1, alignSelf: "stretch" }, short && expanded && { alignSelf: "center" }, { minWidth: phone || short ? undefined : size.rail, minHeight: phone ? touch.min : KITCHEN_BUTTON }]}
      accessibilityLabel={status}>
      <View style={[s.dot, { backgroundColor: open ? color.peacock : tone.kesarInk }]} />
      <Text style={[phone ? type.label : label, { color: open ? color.peacockDeep : tone.kesarInk, flexShrink: 1 }]}>{status}</Text>
    </View>
  );
  const busyBtn = (
      <Btn testID="busy" height={phone ? touch.min : KITCHEN_BUTTON} textStyle={phone ? undefined : label} style={phone && { paddingHorizontal: space[4] }}
        title={today && today.busy_extra_minutes > 0 ? tr("partner.orders.busy_undo", { min: today.busy_extra_minutes })
          : compact ? tr("partner.orders.busy_short") : tr("partner.orders.busy")}
        label={today && today.busy_extra_minutes > 0 ? undefined : tr("partner.orders.busy")} onPress={onBusy} />
  );
  const pauseBtn = (
      <Btn testID="pause" height={phone ? touch.min : KITCHEN_BUTTON} textStyle={phone ? undefined : label} style={phone && { paddingHorizontal: space[4] }}
        title={today?.paused ? tr("partner.orders.resume") : compact ? tr("partner.orders.pause_short") : tr("partner.orders.pause")}
        label={today?.paused ? undefined : tr("partner.orders.pause")} kind={today?.paused ? "dark" : "outline"} onPress={onPause} />
  );
  // R32: customers may collect orders at the counter
  const pickupBtn = (
      <Btn testID="pickup-toggle" height={phone ? touch.min : KITCHEN_BUTTON} textStyle={phone ? undefined : label} style={phone && { paddingHorizontal: space[4] }}
        title={today?.pickup_enabled ? tr("partner.orders.pickup_on") : tr("partner.orders.pickup_off")}
        label={tr("partner.orders.pickup_toggle")} kind={today?.pickup_enabled ? "dark" : "outline"} onPress={onPickup} />
  );
  const buttons = <>{busyBtn}{pauseBtn}{pickupBtn}</>;
  const controls = <>{statusChip}{buttons}</>;
  // R84: a tablet with a short window (7" on its side, 600 dp): one row. The name and today's line on the left, then the status,
  // the buttons, the rating and the language in order, each whole; those that don't fit wait behind More. Two and three rows of
  // chips took over half the height at text 2.0 and cut "Pickup off" at the foot of the header's scroll.
  if (short && !phone) {
    return (
      <View testID="header-row" style={[s.header, { paddingHorizontal: space[6], paddingVertical: space[2], gap: space[4] }]}>
        <View style={{ flexShrink: 1, flexBasis: "30%", maxWidth: "34%", minWidth: 0 }}>
          <Text testID="kitchen-name" accessibilityRole="header" style={kc.item} longText numberOfLines={1} ellipsizeMode="tail">{today?.name ?? kitchen.name}</Text>
          <Text style={kc.muted} longText numberOfLines={1} ellipsizeMode="tail">{summary}</Text>
        </View>
        <ChipRow items={[["status", statusChip], ["busy", busyBtn], ["pause", pauseBtn], ["pickup", pickupBtn], ["rating", chip], ["language", pill]]} />
      </View>
    );
  }
  // R59: on a phone the status chip takes its own row, so "Open till 10:00 pm" is never cut to "Open till 1…".
  // A phone's width, and (R54) every tablet: the name and the rating on one line, the status and the buttons
  // below, so the name has the whole width (beside four buttons it was cut short).
  if (narrow || !phone) {
    return (
      <View style={[s.header, s.headerNarrow, !phone && { paddingHorizontal: space[6] }]}>
        {/* R59 font rule: at a large font the rating and language wrap under the name instead of squeezing it */}
        {stacked ? (
          <>
            {title}
            <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[3] }}>{chip}{pill}</View>
          </>
        ) : (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[3] }}>{title}{chip}{pill}</View>
        )}
        {/* the status line has its own row (never squeezed beside the buttons), the buttons wrap beneath it. R80: a tablet on its
            side with little height (7": 600 dp) puts them on one row, so the board keeps the height */}
        {short && expanded ? (
          <View testID="header-controls" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[2] }}>{statusChip}{buttons}</View>
        ) : (
          <>
            {statusChip}
            <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[2] }}>{buttons}</View>
          </>
        )}
      </View>
    );
  }
  return (
    <View style={s.header}>
      {title}
      {chip}
      {controls}
      {pill}
    </View>
  );
}

/** R84: the short window's header chips in one row, in order and each whole; the ones that don't fit open from More, a sheet
 *  with the same controls. Each chip is measured where it shows; one behind More keeps its last width. */
function ChipRow({ items }: { items: [string, ReactNode][] }) {
  const { t: tr } = useI18n();
  const [room, setRoom] = useState(0);
  const [moreWidth, setMoreWidth] = useState(0);
  const [widths, setWidths] = useState<Record<string, number>>({});
  const [sheet, setSheet] = useState(false);
  const gap = space[2];
  const shown = room ? fitChips(items.map(([key]) => widths[key] ?? 0), room, moreWidth, gap) : items.length;
  const hidden = items.slice(shown);
  const measure = (key: string, w: number) => setWidths((was) => (Math.abs((was[key] ?? -1) - w) < 1 ? was : { ...was, [key]: w }));
  return (
    <View testID="header-chips" style={{ flex: 1, minWidth: 0, flexDirection: "row", alignItems: "center", gap, overflow: "hidden" }}
      onLayout={(e) => setRoom(Math.floor(e.nativeEvent.layout.width))}>
      {items.slice(0, shown).map(([key, node], i) => (
        // each is measured at its own width (a squeezed status drew its words under "+10 min"); only a status left alone, wider
        // than the row, wraps its words
        <View key={key} style={shown === 1 && i === 0 && hidden.length ? { flexShrink: 1, minWidth: 0 } : { flexShrink: 0 }}
          onLayout={(e) => measure(key, Math.ceil(e.nativeEvent.layout.width))}>{node}</View>
      ))}
      {hidden.length ? (
        <View style={{ flexShrink: 0 }} onLayout={(e) => setMoreWidth(Math.ceil(e.nativeEvent.layout.width))}>
          <Btn testID="header-more" title={tr("partner.orders.more")} label={tr("partner.orders.more_title")} height={KITCHEN_BUTTON}
            textStyle={kc.label} onPress={() => setSheet(true)} />
        </View>
      ) : null}
      <Modal visible={sheet && hidden.length > 0} transparent animationType="fade" supportedOrientations={["landscape", "portrait"]} onRequestClose={() => setSheet(false)}>
        <Pressable style={s.scrim} onPress={() => setSheet(false)}>
          <Pressable testID="header-more-sheet" style={s.sheet} accessibilityLabel={tr("partner.orders.more_title")} onPress={() => undefined}>
            <Text accessibilityRole="header" style={t.h1}>{tr("partner.orders.more_title")}</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[3] }}>
              {hidden.map(([key, node]) => <View key={key}>{node}</View>)}
            </View>
            <Btn testID="header-more-close" title={tr("common.close")} height={KITCHEN_BUTTON} textStyle={kc.label} onPress={() => setSheet(false)} />
          </Pressable>
        </Pressable>
      </Modal>
    </View>
  );
}

function Column({ title, count, badge, children, testID }: { title: string; count: number; badge: [string, string]; children: React.ReactNode; testID?: string }) {
  return (
    <View testID={testID} style={s.col} accessibilityLabel={title}>
      <View style={s.colHead}>
        {/* R83: a long title wraps beside its count; the count never leaves the column */}
        <Text style={[k.label, { flexShrink: 1 }]}>{title}</Text>
        <View style={{ flexShrink: 0 }}><Count n={count} bg={badge[0]} fg={badge[1]} /></View>
      </View>
      {/* R83: each column scrolls on its own (flex 1 inside a column the board's height), its bar showing there is more below */}
      <ScrollView testID={testID ? `${testID}-scroll` : undefined} style={{ flex: 1, minHeight: 0 }} nestedScrollEnabled
        contentContainerStyle={{ gap: space[3], paddingBottom: space[6] }} showsVerticalScrollIndicator persistentScrollbar>{children}</ScrollView>
    </View>
  );
}

type Tab = "new" | "preparing" | "ready";

/** R81: the three columns on a short window (a 7" tablet on its side, 600 dp tall): a one-line title at label size, item lines
 * at body size, less padding, no rider avatar or progress bar, Mark ready first: a card fits the column whole. */
const Tight = createContext(false);

/**
 * The board on a phone: New / Preparing / Ready as tabs (the same testIDs as the
 * tablet's columns), one list of orders, and an order's detail (its full card:
 * accept, ready in, mark ready, the rider) with Back, or the phone's back button.
 * `cards` (a tablet upright, R27): the same tabs, and the list shows each order's full
 * card (accept / mark ready right there), as the landscape columns do.
 */
function TabBoard({ fresh, cooking, ready, defaultPrep, act, cards = false }: {
  fresh: Order[]; cooking: Order[]; ready: Order[]; defaultPrep: number; act: Act; cards?: boolean;
}) {
  const { t: tr } = useI18n();
  // R83: on a short window (a 7" tablet on its side) the tabs use the scale's label: the kitchen label's short-window size is off the
  // scale, and at text 2.0 its line box cut the descenders ("Preparing", "Ready for pickup")
  const winH = useWindowDimensions().height;
  const tabText = cards && winH >= KITCHEN_ROOM.full ? k.label : type.label;
  const [tab, setTab] = useState<Tab>("new");
  const [openId, setOpenId] = useState<string | null>(null);
  // Picked up (or cancelled) while open: it leaves the board, and the list shows again.
  const open = openId ? [...fresh, ...cooking, ...ready].find((o) => o.id === openId) ?? null : null;
  const shown = open?.id;
  useEffect(() => {
    if (!shown) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      setOpenId(null);
      return true;
    });
    return () => sub.remove();
  }, [shown]);

  if (open && !cards) {
    return (
      <ScrollView testID="order-detail" contentContainerStyle={{ padding: space[4], gap: space[3], paddingBottom: space[8] }}>
        <Pressable testID="order-back" accessibilityRole="button" accessibilityLabel={tr("common.back")} onPress={() => setOpenId(null)}
          hitSlop={8} style={s.back}>
          <Icon name="back" size={size.icon} />
          <Text style={type.label}>{tr("common.back")}</Text>
        </Pressable>
        {NEW.includes(open.status) ? <NewCard order={open} first defaultPrep={defaultPrep} act={act} />
          : COOKING.includes(open.status) ? <CookingCard order={open} act={act} />
          : open.fulfillment === "pickup" ? <PickupReadyCard order={open} act={act} /> : <ReadyCard order={open} />}
      </ScrollView>
    );
  }

  const tabs: { key: Tab; title: string; short: string; list: Order[]; badge: [string, string] }[] = [
    { key: "new", title: tr("partner.orders.new"), short: tr("partner.orders.new"), list: fresh, badge: [color.peacock, color.white] },
    { key: "preparing", title: tr("partner.orders.preparing"), short: cards ? tr("partner.orders.preparing") : tr("partner.orders.preparing_short"), list: cooking, badge: [tone.kesarSoft, tone.kesarInk] },
    { key: "ready", title: tr("partner.orders.ready"), short: cards ? tr("partner.orders.ready") : tr("partner.orders.ready_short"), list: ready, badge: [color.peacockTint, color.peacockDeep] },
  ];
  const current = tabs.find((x) => x.key === tab)!;
  // R61: at large text, or in an Indian script on a phone, three tabs do not fit across: they scroll sideways in one row, so the
  // words stay whole and the row keeps one tab's height (stacked, they pushed "Ready" under the tab bar on a small phone at 2.0)
  // R67: always that row: the tabs share the width when they fit and scroll when they don't ("Preparing" broke as "Prepa ring"
  // on a small phone at text 1.0, and "Ready for pickup" stood three lines beside the side rail on a medium tablet)
  const tabsStyle = [s.tabs, { flexGrow: 1 }, cards && { paddingHorizontal: space[6], paddingTop: space[4], gap: space[3] }];
  // R84: a tablet upright (the full cards) has the height: its tabs wrap to a second row, each whole at its own width (no flex: 1,
  // which squeezed them to "Prepar ing"); sideways they left "Ready for pickup" cut at the edge (7" upright, text 2.0). A phone
  // keeps the one scrolling row.
  const row = (kids: ReactNode) => (cards
    ? <View accessibilityRole="tablist" testID="order-tabs" style={[tabsStyle, { flexWrap: "wrap", flexGrow: 0 }]}>{kids}</View>
    : <ScrollView horizontal accessibilityRole="tablist" style={{ flexGrow: 0 }} contentContainerStyle={tabsStyle} showsHorizontalScrollIndicator={false}>{kids}</ScrollView>
  );
  return (
    <View style={{ flex: 1 }}>
      {row(<>
        {tabs.map((x) => {
          const on = x.key === tab;
          // New orders waiting while another tab is open: the count turns red.
          const badge: [string, string] = x.key === "new" && !on && x.list.length > 0 ? [color.chili, color.white] : x.badge;
          return (
            <Pressable key={x.key} testID={`column-${x.key}`} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={x.title}
              onPress={() => setTab(x.key)} style={[s.tab, cards && { minHeight: KITCHEN_BUTTON, flex: undefined, minWidth: undefined }, { flexGrow: 1, flexShrink: 0, flexBasis: "auto", paddingHorizontal: space[4] }, on && s.tabOn]}>
              <Text style={[tabText, { color: on ? color.kohl : color.muted, flexShrink: 0 }]}>{x.short}</Text>
              <Count n={x.list.length} bg={badge[0]} fg={badge[1]} />
            </Pressable>
          );
        })}
      </>)}
      <ScrollView testID="order-list" contentContainerStyle={cards ? { padding: space[6], gap: space[3], paddingBottom: space[8] } : { padding: space[4], gap: space[3], paddingBottom: space[6] }}>
        {tab === "new" && fresh.length === 0 ? <Text style={k.muted}>{tr("partner.orders.new_empty")}</Text> : null}
        {/* R66: a medium window (a tablet upright, a foldable) shows the full cards in two columns */}
        {cards ? <Grid min={size.card} max={2}>{current.list.map((o, i) => (
          tab === "new" ? <NewCard key={o.id} order={o} first={i === 0} defaultPrep={defaultPrep} act={act} />
            : tab === "preparing" ? <CookingCard key={o.id} order={o} act={act} />
            : o.fulfillment === "pickup" ? <PickupReadyCard key={o.id} order={o} act={act} /> : <ReadyCard key={o.id} order={o} />
        ))}</Grid> : current.list.map((o, i) => <OrderRow key={o.id} order={o} index={i} onOpen={() => setOpenId(o.id)} />)}
        {tab === "ready" ? <Text style={[k.muted, { textAlign: "center", marginTop: space[1] }]}>{tr("partner.orders.ready_note")}</Text> : null}
      </ScrollView>
    </View>
  );
}

/** One order in the phone's list: code, customer, the items, and its clock (to accept, left, ready at). */
function OrderRow({ order: o, index, onOpen }: { order: Order; index: number; onOpen: () => void }) {
  const { clock } = useFormat();
  const { t: tr } = useI18n();
  const fresh = NEW.includes(o.status);
  const now = useNow(fresh ? 1000 : 15000);
  const skew = useBoard((s) => s.skew);
  const items = (o.items ?? []) as Item[];
  const who = `${code(o.id)} · ${name(o, tr("partner.orders.customer"))}`;
  let when: string, tint: string;
  if (fresh) {
    when = acceptText(acceptLeft(o.accept_due_at, now, skew), tr);
    tint = color.chili;
  } else if (COOKING.includes(o.status)) {
    when = cookingLabel(o, now + skew, tr); // R80: server clock
    tint = tone.kesarInk;
  } else {
    when = tr("partner.orders.ready_at", { time: clock(o.actual_ready_at) });
    tint = color.peacockDeep;
  }
  return (
    <Pressable testID={`order-row-${index}`} accessibilityRole="button" accessibilityLabel={tr("partner.orders.open_order", { order: who })} onPress={onOpen}
      style={({ pressed }) => [s.orderRow, fresh && index === 0 && { borderColor: color.peacock, borderWidth: 2 }, pressed && { opacity: 0.85 }]}>
      <View style={{ flex: 1, minWidth: 0, gap: space[1] }}>
        <Text style={t.title}>{who}</Text>
        <Text style={t.muted}>{items.map((i) => `${i.quantity ?? 1}× ${i.name}`).join(" · ")}</Text>
      </View>
      <Text style={[fresh ? type.h3 : type.small, num, { color: tint }]}>{when}</Text>
      <Icon name="chevron" size={size.iconSm} stroke={color.muted} />
    </Pressable>
  );
}

/** "12 min left", "3 min late" or "almost ready": a cooking order's clock. */
function cookingLabel(o: Order, now: number, tr: Translate) {
  if (o.status === "almost_ready") return tr("partner.orders.almost_ready_label");
  const start = o.restaurant_accepted_at ? Date.parse(o.restaurant_accepted_at) : now;
  const left = Math.round((start + (o.estimated_prep_minutes ?? 20) * 60000 - now) / 60000);
  return left < 0 ? tr("partner.orders.late", { min: -left }) : tr("partner.orders.left", { min: left });
}

function CookingCard({ order: o, act }: { order: Order; act: Act }) {
  const { t: tr } = useI18n();
  const tight = useContext(Tight);
  const skew = useBoard((s) => s.skew);
  const now = useNow(15000) + skew; // R80: on the server's clock, like the accept timer
  const start = o.restaurant_accepted_at ? Date.parse(o.restaurant_accepted_at) : now;
  const total = (o.estimated_prep_minutes ?? 20) * 60000;
  const left = Math.round((start + total - now) / 60000);
  const done = Math.min(1, Math.max(0, (now - start) / total));
  const items = (o.items ?? []) as Item[];
  const almost = o.status === "almost_ready";
  return (
    <Card style={tight ? s.cardTight : undefined}>
      <View style={s.head}>
        <Text style={[tight ? kc.label : kc.code, s.headTitle]}>{cardTitle(o, tr("partner.orders.customer"))}</Text>
        <Text style={[kc.item, num, { color: left < 0 ? color.chili : tone.kesarInk }]}>{cookingLabel(o, now, tr)}</Text>
      </View>
      <PickupBadge order={o} />
      <Text style={tight ? kc.text : kc.item}>{items.map((i) => `${i.quantity ?? 1}× ${i.name}`).join(" · ")}</Text>
      {/* R81: no bar on a short window: "18 min left" above says it, and the card's buttons need the room */}
      {tight ? null : <View style={s.track}><View style={[s.fill, { width: `${Math.round(done * 100)}%` }]} /></View>}
      {/* R81: on a short window Mark ready comes first (the one every order needs): "Almost ready" under it is optional */}
      <View style={{ flexDirection: tight ? "column-reverse" : "row", flexWrap: tight ? "nowrap" : "wrap", gap: space[2], marginTop: tight ? 0 : space[1] }}>
        {!almost ? (
          <Btn title={tr("partner.orders.almost_ready")} height={KITCHEN_BUTTON} textStyle={kc.label} style={s.cardBtn} onPress={() => act(async () => {
            if (o.status === "accepted") await move(o.id, "preparing");
            await move(o.id, "almost_ready");
          })} />
        ) : null}
        <Btn title={tr("partner.orders.mark_ready")} kind="dark" grow={!tight} height={KITCHEN_BUTTON} textStyle={kc.label} style={s.cardBtn} onPress={() => act(async () => {
          if (o.status === "accepted") await move(o.id, "preparing");
          await move(o.id, "ready");
        })} />
      </View>
    </Card>
  );
}

function PickupReadyCard({ order: o, act }: { order: Order; act: Act }) {
  const { clock } = useFormat();
  const { t: tr } = useI18n();
  const tight = useContext(Tight);
  const [pin, setPin] = useState("");
  const [why, setWhy] = useState<string | null>(o.pickup_locked ? tr("partner.orders.code_locked") : null);
  const [busy, setBusy] = useState(false);
  const locked = o.pickup_locked || why === tr("partner.orders.code_locked");
  const items = (o.items ?? []) as Item[];
  async function handOver() {
    setBusy(true);
    try {
      await act(async () => {
        try {
          await collectPickup(o.id, pin);
        } catch (e) {
          const c = (e as { body?: { detail?: { code?: string } } }).body?.detail?.code;
          if (c === "PICKUP_CODE_WRONG" || c === "PICKUP_LOCKED") {
            setWhy(tr(c === "PICKUP_LOCKED" ? "partner.orders.code_locked" : "partner.orders.code_wrong"));
            setPin("");
            return;
          }
          throw e;
        }
      });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card style={tight ? s.cardTight : undefined}>
      <View style={s.head}>
        <Text style={[tight ? kc.label : kc.code, s.headTitle]}>{cardTitle(o, tr("partner.orders.customer"))}</Text>
        <Text style={[kc.item, num, { color: color.peacockDeep }]}>{tr("partner.orders.ready_at", { time: clock(o.actual_ready_at, o.time_zone) })}</Text>
      </View>
      <PickupBadge order={o} />
      <Text style={tight ? kc.text : kc.item}>{items.map((i) => `${i.quantity ?? 1}× ${i.name}`).join(" · ")}</Text>
      <View style={[s.rider, { flexDirection: "column", alignItems: "stretch", gap: space[2] }]}>
        <Text style={kc.label}>{locked ? tr("partner.orders.waiting_customer") : tr("partner.orders.enter_code")}</Text>
        {!locked ? (
          // R87: in a narrow column the button goes under the code box: beside it the four digits didn't fit
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2], alignItems: "center" }}>
            <TextInput testID="pickup-code-input" value={pin} onChangeText={(v) => { setPin(v.replace(/\D/g, "").slice(0, 4)); setWhy(null); }}
              keyboardType="number-pad" maxLength={4} accessibilityLabel={tr("partner.orders.enter_code")} placeholder="0000"
              style={[type.h2, { flex: 1, minWidth: size.column, minHeight: touch.primary, letterSpacing: 8, textAlign: "center", borderRadius: space[3], borderWidth: 1.5, borderColor: color.line, backgroundColor: color.white }]} />
            <Btn testID="pickup-hand-over" title={tr("partner.orders.hand_over")} kind="primary" height={KITCHEN_BUTTON} textStyle={kc.label} grow style={s.cardBtn} busy={busy}
              onPress={() => { if (pin.length === 4) void handOver(); }} />
          </View>
        ) : null}
        {why ? <Text testID="pickup-code-error" accessibilityRole="alert" style={[kc.text, { color: color.chili }]}>{why}</Text> : null}
      </View>
    </Card>
  );
}

function ReadyCard({ order: o }: { order: Order }) {
  const { clock } = useFormat();
  const { t: tr } = useI18n();
  const tight = useContext(Tight);
  const [eta, setEta] = useState<number | null>(null);
  useEffect(() => {
    if (!o.driver_id) return;
    let live = true;
    const tick = () => riderEta(o.id).then((m) => live && setEta(m));
    void tick();
    const id = setInterval(tick, 15000);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [o.id, o.driver_id]);
  const items = (o.items ?? []) as Item[];
  const n = items.reduce((a, i) => a + (i.quantity ?? 1), 0);
  const bags = Math.max(1, Math.ceil(n / 4));
  const rider = o.rider as { name?: string; first_name?: string } | null;
  const rname = rider?.name ?? rider?.first_name;
  return (
    <Card style={tight ? s.cardTight : undefined}>
      <View style={s.head}>
        <Text style={[tight ? kc.label : kc.code, s.headTitle]}>{cardTitle(o, tr("partner.orders.customer"))}</Text>
        <Text style={[kc.item, num, { color: color.peacockDeep }]}>{tr("partner.orders.ready_at", { time: clock(o.actual_ready_at, o.time_zone) })}</Text>
      </View>
      <Text style={tight ? kc.text : kc.item}>{[...items.map((i) => `${i.quantity ?? 1}× ${i.name}`), tr("partner.orders.bags", { count: bags })].join(" · ")}</Text>
      <View style={[s.rider, tight && { padding: space[2] }]}>
        {tight ? null : <View style={s.avatar}><Text style={[type.label, { color: color.peacockDeep }]}>{rname ? rname.split(/\s+/).filter(Boolean).map((p) => [...p][0]).join("").slice(0, 2).toUpperCase() : "…"}</Text></View>}
        <View style={{ flex: 1, minWidth: 0 }}>{/* R83: the status line wraps inside the card */}
          <Text style={kc.label}>
            {rname ? `${rname} · ${eta == null ? tr("partner.orders.on_the_way") : eta <= 1 ? tr("partner.orders.arriving") : tr("partner.orders.min_away", { min: eta })}`
              : tr("partner.orders.finding_rider")}
          </Text>
          <Text style={kc.muted}>{tr("partner.orders.order_code", { code: code(o.id) })}</Text>
        </View>
      </View>
    </Card>
  );
}

const s = StyleSheet.create({
  header: {
    minHeight: size.thumb, paddingHorizontal: space[6], paddingVertical: space[2], backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line,
    flexDirection: "row", alignItems: "center", gap: space[4],
  },
  headerNarrow: { flexDirection: "column", alignItems: "stretch", paddingHorizontal: space[4], paddingVertical: space[3], gap: space[3] },
  tabs: { flexDirection: "row", gap: space[2], paddingHorizontal: space[4], paddingTop: space[3] },
  tab: { flex: 1, minWidth: 0, minHeight: touch.min, borderRadius: radius.pill, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: space[2],
    paddingHorizontal: space[2], paddingVertical: space[1], borderWidth: 1.5, borderColor: color.line, backgroundColor: color.white },
  tabOn: { borderColor: color.kohl },
  orderRow: { flexDirection: "row", alignItems: "center", gap: space[3], padding: space[4], borderRadius: radius.card, borderWidth: 1, borderColor: color.line,
    backgroundColor: color.white },
  back: { flexDirection: "row", alignItems: "center", gap: space[2], alignSelf: "flex-start", minHeight: touch.min },
  status: { flexDirection: "row", alignItems: "center", gap: space[2], minHeight: touch.min, paddingVertical: space[1], paddingHorizontal: space[4], borderRadius: radius.pill, backgroundColor: color.peacockTint },
  dot: { width: size.dot, height: size.dot, borderRadius: space[1] },
  board: { flex: 1, flexDirection: "row", padding: space[6], gap: space[4] },
  col: { flex: 1, minWidth: 0, minHeight: 0, gap: space[3] },
  colHead: { minHeight: size.iconLg, flexDirection: "row", alignItems: "center", gap: space[2] },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start", gap: space[3] },
  // R58: the card's title, then its status/time on the next line. Side by side, Tamil "ready at 5:28 pm" squeezed the title
  // ("#5AD4F8 · Asha R.") to a letter or two per line; stacked, the title has the whole card width in every language.
  head: { gap: space[1] },
  cardTight: { padding: space[4], gap: space[2] },
  // R83: a card's button never wider than the card: it shrinks and its words wrap (the label wraps inside Btn)
  cardBtn: { flexShrink: 1, minWidth: 0, maxWidth: "100%" },
  headTitle: { alignSelf: "stretch" },
  note: { padding: space[3], borderRadius: radius.chip, backgroundColor: tone.kesarSoft },
  track: { height: size.dotSm, borderRadius: space[1], backgroundColor: color.divider },
  fill: { height: size.dotSm, borderRadius: space[1], backgroundColor: color.kesar },
  rider: { flexDirection: "row", alignItems: "center", gap: space[3], padding: space[3], borderRadius: space[3], backgroundColor: color.porcelain },
  avatar: { width: size.avatar, height: size.avatar, borderRadius: space[5], backgroundColor: color.peacockTint, alignItems: "center", justifyContent: "center" },
  scrim: { flex: 1, backgroundColor: color.scrim, alignItems: "center", justifyContent: "center" },
  sheet: { width: size.content, maxWidth: "92%", backgroundColor: color.white, borderRadius: radius.sheet, padding: space[8], gap: space[4] },
});
