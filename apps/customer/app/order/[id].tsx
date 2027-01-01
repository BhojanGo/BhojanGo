// CustomerTracking.html with the website's tracking (Tracking.tsx + LiveMap):
// where the food is, when it arrives, how far is left, who's bringing it.
// Live from realtime's /ws/track/{order}: a snapshot, then rider assigned,
// location + ETA and status changes (a slow poll as a safety net). The map is
// MapLibre over OpenFreeMap's free tiles (components/LiveMap.tsx).
import { Text, api, cancelReasonKey, DENSE_FONT_SCALE, fontScale, color, inZone, laterOrder, liveSocket, LoadError, loadFailure, nextLiveStatus, QuickChat, radius, shownStatus, space, StatusPill, textFont, trackingSteps, Txt, type, unwrap, useI18n, touch, size, useScreenLayout, measure, serverNow } from "@bhojango/mobile-core";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useMemo, useState } from "react";
import { Linking, PanResponder, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { CancelOrder, RefundLine } from "../../components/CancelOrder";
import { LiveMap } from "../../components/LiveMap";
import { statusLabel } from "../../lib/account";
import { distanceLeft, isArrivingNow, nextStop, partnerToRestaurantMinutes, riderFirstName, trackHeadline, type Eta, type Order, type Pt } from "../../lib/contract";
import { Icon } from "../../lib/icons";

interface Live { status: string | null; pickup: Pt | null; dropoff: Pt | null; rider: Pt | null; trail: Pt[]; eta: Eta | null; searching: boolean; assigned: boolean; slow: boolean }


/**
 * Where the food is. R66: on a phone the status sheet rises over the map; on a tablet on its side (≥ 840 dp) the map and the
 * status card sit side by side. `embedded`: the detail pane beside the orders list (the phone's layout inside the pane).
 */
export function TrackingView({ id, embedded = false }: { id: string; embedded?: boolean }) {
  const { t, time, number, distance } = useI18n();
  const { height: windowHeight, expanded: wide } = useScreenLayout();
  const sideBySide = wide && !embedded;
  // R58: the screen's real height (under the QA banner and the system bars), not the window's: the map's foot, with its
  // credit, must sit just above the sheet, not behind it.
  const [boxHeight, setBoxHeight] = useState(0);
  const [cardWidth, setCardWidth] = useState(0); // side by side: Help sits over the map, clear of the status card as drawn
  const screen = boxHeight || windowHeight;
  // Under the test banner this top inset is 0 (the banner has the status bar); in production it is the status bar.
  const insets = useSafeAreaInsets();
  const safeTop = embedded ? 0 : insets.top;
  const safeBottom = embedded ? 0 : insets.bottom;
  const floatTop = safeTop + space[3];
  const [order, setOrder] = useState<Order | null>(null);
  /** What the order's load threw: 403/404 is "not found"; anything else (offline, our servers) gets Retry. */
  const [failure, setFailure] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [open, setOpen] = useState(false); // R68: the phone's sheet, collapsed until swiped up
  const [summaryH, setSummaryH] = useState(0);
  const pan = useMemo(() => PanResponder.create({
    onMoveShouldSetPanResponder: (_e, g) => Math.abs(g.dy) > 8 && Math.abs(g.dy) > Math.abs(g.dx),
    onPanResponderRelease: (_e, g) => { if (g.dy < -24) setOpen(true); else if (g.dy > 24) setOpen(false); },
  }), []);
  const [live, setLive] = useState<Live>({ status: null, pickup: null, dropoff: null, rider: null, trail: [], eta: null, searching: false, assigned: false, slow: false });

  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 15000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    let alive = true;
    const load = () =>
      api.core.GET("/api/v1/orders/{order_id}", { params: { path: { order_id: id } } })
        .then((r) => {
          if (!alive) return;
          const next = unwrap(r) as Order; // outside the updater: an error reaches catch
          setOrder((o) => laterOrder(o, next)); // never an older copy (a late refresh after a cancel)
          setFailure(null);
        })
        .catch((e: unknown) => alive && setFailure(e));
    void load();
    // Live; reopens with a fresh token when realtime closes it at the token's expiry (R22 S10).
    const stopSocket = liveSocket(`/ws/track/${id}`, (e) => {
      let m: { type: string; payload: Record<string, unknown> };
      try {
        m = JSON.parse(String(e.data)) as typeof m;
      } catch {
        return;
      }
      const p = m.payload ?? {};
      if (m.type === "rider_assigned" || m.type === "status_change") void load();
      setLive((s) => {
        switch (m.type) {
          case "connected": {
            const loc = p.location as { lat: number; lng: number } | null;
            return {
              ...s, status: nextLiveStatus(s.status, p.status as string | undefined), pickup: (p.pickup as Pt) ?? null, dropoff: (p.dropoff as Pt) ?? null,
              rider: loc ? [loc.lat, loc.lng] : null, eta: (p.eta as Eta) ?? null,
              trail: ((p.trail as [number, number, string][]) ?? []).map((x) => [x[0], x[1]] as Pt),
              slow: !!p.searching_slow,
            };
          }
          case "searching_rider":
            return { ...s, searching: true };
          case "partner_search_slow": // R28: no partner after the city's minutes: said honestly, with the later time
            return { ...s, slow: true, eta: (p.eta as Eta) ?? s.eta };
          case "rider_assigned":
            return { ...s, searching: false, assigned: true, slow: false, eta: (p.eta as Eta) ?? s.eta };
          case "location_update": {
            const pt: Pt = [Number(p.lat), Number(p.lng)];
            return { ...s, rider: pt, trail: [...s.trail, pt].slice(-200), eta: (p.eta as Eta) ?? s.eta };
          }
          case "status_change":
            return { ...s, status: nextLiveStatus(s.status, p.status as string | undefined) };
          case "eta_update": // realtime recomputes the ETA from the rider's last fix on a status change
            return { ...s, status: nextLiveStatus(s.status, p.status as string | undefined), eta: (p.eta as Eta) ?? s.eta };
          default:
            return s;
        }
      });
    });
    const poll = setInterval(load, 15000);
    return () => {
      alive = false;
      clearInterval(poll);
      stopSocket();
    };
  }, [id, attempt]);

  const back = () => (router.canGoBack() ? router.back() : router.replace("/orders"));

  if (failure && !order && loadFailure(failure) !== "refused") {
    return (
      <View style={[styles.screen, { padding: space[6] }]}>
        <LoadError error={failure} onRetry={() => setAttempt((a) => a + 1)} fill />
      </View>
    );
  }
  if (failure && !order) {
    return (
      <View style={[styles.screen, { alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }]}>
        <Txt variant="h2" style={{ textAlign: "center" }}>{t("track.not_found")}</Txt>
        <Pressable accessibilityRole="button" onPress={() => router.replace("/orders")} style={styles.report}>
          <Text style={[type.label, { color: color.peacockDeep, paddingHorizontal: space[5] }]}>{t("track.your_orders")}</Text>
        </Pressable>
      </View>
    );
  }

  // R44: the later of the order's status and the socket's (a late message for an earlier step never takes it back)
  const status = shownStatus(order?.status, live.status);
  const delivered = status === "delivered";
  const cancelled = status === "cancelled";
  const finished = delivered || cancelled;
  // R55 (the r54 review): one step per real status, the same as the website (packages/ui trackingSteps): the current
  // step is the order's status; "Picked up" only once the partner confirmed it.
  const assigned = !!order?.driver_id || !!order?.rider || live.assigned;
  const steps = trackingSteps(status, order?.fulfillment, order?.status_history as { status?: unknown; at?: unknown }[] | undefined, assigned);
  const stepIndex = steps.findIndex((st) => st.state === "current");
  const doneSteps = steps.filter((st) => st.state === "done").length;
  const progress = steps.length ? Math.min(1, (doneSteps + (stepIndex >= 0 ? 0.5 : 0)) / steps.length) : 0;
  // R28: a partner who accepted is heading to the kitchen at once, named or not ("Your delivery partner"):
  // never "Finding a delivery partner" after someone took the order (rider_assigned reloads the order).
  const rider = riderFirstName(order);
  const who = rider ?? (assigned ? t("track.your_rider") : null);
  const kitchen = order?.restaurant_name ?? "";
  const tz = inZone(order?.time_zone); // the order's city clock, never the phone's
  const pickup = live.pickup ?? (order?.pickup_lat != null && order.pickup_lng != null ? [order.pickup_lat, order.pickup_lng] as Pt : null);
  // R86: a pickup order has no drop-off: the map is the restaurant (the customer's home pin only confused the way there)
  const dropoff = order?.fulfillment === "pickup" ? null
    : live.dropoff ?? (order?.delivery_lat != null && order.delivery_lng != null ? [order.delivery_lat, order.delivery_lng] as Pt : null);
  const riderAt = finished ? null : live.rider;
  const next = finished ? null : nextStop(status, pickup, dropoff);
  const estimate = live.eta?.arrives_at ?? order?.estimated_delivery_time ?? null;
  const minutes = live.eta ? live.eta.to_customer_minutes : estimate ? Math.max(1, Math.round((Date.parse(estimate) - serverNow(now)) / 60000)) : null; // R80: server clock
  // "Around …" is never in the past: a stale estimate moves to now + the minutes left.
  const arrivesAt = estimate && minutes != null ? new Date(Math.max(Date.parse(estimate), serverNow(now) + minutes * 60000)).toISOString() : estimate;
  const left = finished ? null : distanceLeft(live.eta, riderAt, next);
  const arriving = isArrivingNow(left);
  const leftText = left ? (arriving ? t("track.arriving_now") : left.km ? distance(left.value) : t(`app.units.${left.unit}`, { value: number(left.value, 1) })) : null;

  const partnerMin = partnerToRestaurantMinutes(live.eta, status, assigned);
  const [headKey, headValues] = trackHeadline(status, who, kitchen);
  // R34: a pickup order never "arrives": "Ready in about N min" until it's ready, then "Ready for pickup"
  // with the restaurant's address; collected says "Picked up".
  const isPickup = order?.fulfillment === "pickup";
  const pickupReady = isPickup && status === "ready";
  const pickupWhere = [kitchen, order?.pickup_address?.street, order?.pickup_address?.city].filter(Boolean).join(", ");
  const headline = pickupReady ? t("track.order")
    : isPickup && !finished ? t("track.ready_in_about")
    : headKey === "s_picked_up" && !headValues
    ? t("track.s_picked_up", { rider: t("track.your_rider") }) : t(`track.${headKey}`, headValues);
  // The door PIN only once the rider has the food (R27; the API holds it back before that too).
  const pin = order?.pin && status === "picked_up" ? order.pin : null;
  // R68: on a phone the sheet starts collapsed (status, arrival, the door PIN) and the map, the whole screen behind it, fits the
  // partner, the route and home above it; a swipe up (or a tap on the handle) shows the progress and the steps. R67's sheet was
  // 400-520 dp tall and on a small phone left a strip of map with the partner and the route under it.
  // at large text the summary may take 60% (the PIN must stay in it); the map keeps the rest
  const dense = fontScale() >= DENSE_FONT_SCALE;
  const collapsedH = Math.min(Math.round(screen * (dense ? 0.6 : 0.5)), touch.min + summaryH + space[4] + safeBottom);
  const openH = Math.max(collapsedH, screen - floatTop - touch.min - space[3]);
  const shown = open || finished; // a finished order has nothing moving on the map: its sheet shows everything
  const sheetH = shown ? openH : collapsedH;
  // R85: side by side, the box pads the taskbar and the map ends above it (its height is the box's, less that pad)
  const mapHeight = sideBySide ? screen - safeBottom : screen;

  if (cancelled && order) {
    // R55: a cancelled order: "Cancelled", why, and what happens to the money. No progress bar, no live map.
    return (
      // R85: the scroll ends above the navigation bar or taskbar (under it, "Report a problem" showed cut at a tablet's taskbar)
      <View testID="tracking" style={[styles.screen, { backgroundColor: color.white, paddingBottom: safeBottom }]}>
        <ScrollView contentContainerStyle={[{ padding: space[5], paddingTop: floatTop + 64, paddingBottom: space[5], gap: space[4] }, measure(size.content)]}>
          <View testID="cancelled-card" style={{ gap: space[2] }}>
            <Text testID="eta" style={[type.display, { color: color.kohl }]}>{t("track.cancelled")}</Text>
            <Text style={[type.label, { color: color.muted }]}>{kitchen}</Text>
            <Text testID="cancel-reason" style={[type.bodyLg, { color: color.kohl }]}>{t(cancelReasonKey(order.cancellation_reason))}</Text>
          </View>
          <RefundLine order={order} />
          <Pressable testID="report-problem" accessibilityRole="button" onPress={() => router.push(`/report/${id}`)} style={styles.report}>
            <Text style={[type.label, { color: color.peacockDeep }]}>{t("track.report")}</Text>
          </Pressable>
        </ScrollView>
        <Pressable accessibilityRole="button" accessibilityLabel={t("track.back")} onPress={back} style={[styles.float, { top: floatTop, left: space[5] }]}>
          <Icon name="back" />
        </Pressable>
      </View>
    );
  }

  // R68: what the collapsed sheet shows (status, arrival, the door PIN), then the rest (progress, partner, steps, cancel).
  // At large text the collapsed phone sheet keeps to the status, the minutes and the PIN (with the short label), so the PIN
  // shows without scrolling; the arrival time and the distance come back when the sheet is pulled up.
  const brief = dense && !sideBySide && !shown;
  const summary = (
    <>
      {/* R68: at large text the distance goes under the arrival (beside it the headline was a few words a line) */}
      <View style={dense ? { gap: space[1] } : { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-end", gap: space[3] }}>
        <View style={{ flex: 1 }}>
          <Text testID="track-headline" style={[type.label, { color: color.muted }]}>{headline}</Text>
          {!cancelled ? (
            <Text testID="eta" style={[type.display, { color: color.kohl, marginTop: space[2] }]}>
              {delivered ? t(isPickup ? "track.collected" : "track.delivered") : pickupReady ? t("track.s_pickup_ready") : minutes != null ? t("track.minutes", { count: minutes }) : "—"}
            </Text>
          ) : null}
          {/* R59: the headline is always the customer's arrival; the partner's drive to the restaurant is the line below */}
          {partnerMin != null && who ? (
            <Text testID="partner-to-restaurant" style={[type.small, { color: color.muted }]}>{t("track.partner_min", { rider: who, min: partnerMin })}</Text>
          ) : null}
          {pickupReady ? (
            <Text testID="pickup-ready-where" style={[type.small, { color: color.muted }]}>{pickupWhere}</Text>
          ) : !finished && arrivesAt && !brief ? (
            <Text style={[type.small, { color: color.muted }]}>{t("track.around", { time: time(arrivesAt, tz) })}</Text>
          ) : null}
        </View>
        <View style={{ alignItems: dense ? "flex-start" : "flex-end", gap: space[1] }}>
          {leftText && !brief ? <Text testID="distance-left" style={[type.label, { color: color.kohl }]}>{arriving ? leftText : t("track.away", { left: leftText })}</Text> : null}
          {live.slow && !assigned ? <Text testID="slow-search" style={[type.small, { color: color.chili, maxWidth: size.rail, textAlign: "right" }]}>{t("track.s_slow_search")}</Text> : null}
          {/* R55: no separate "Finding a delivery partner" line: the steps say "Waiting for delivery partner" */}
        </View>
      </View>
      {/* R86: the pickup code in the collapsed sheet too, like the door PIN: it's what the counter asks for */}
      {isPickup && order?.pickup_code && !delivered && !order.pickup_locked ? (
        <View testID="pickup-code-brief" style={[styles.pinRow, dense && styles.pinStacked]}
          accessibilityLabel={`${t("track.pickup_code")} ${order.pickup_code.split("").join(" ")}`}>
          <Text style={[type.small, { color: color.muted }, !dense && { flex: 1 }]}>{t("track.pickup_code")}</Text>
          <Text style={[type.h2, { letterSpacing: 6, color: color.kohl }]}>{order.pickup_code}</Text>
        </View>
      ) : null}
      {pin ? (
        <View style={[styles.pinRow, dense && styles.pinStacked]} accessibilityLabel={t("app.track.pin_a11y", { pin: pin.split("").join(" ") })}>
          {/* R68: at large text the PIN goes under its label; beside it the label was one or two words a line */}
          <Text style={[type.small, { color: color.muted }, !dense && { flex: 1 }]}>{t(brief ? "track.pin_short" : "track.pin_long")}</Text>
          <Text testID="delivery-pin" style={[type.h2, { letterSpacing: 6, color: color.kohl }]}>{pin}</Text>
        </View>
      ) : null}
    </>
  );
  const details = (
    <>
      {/* R55: the progress bar here; the step list sits below the partner and the pickup card */}
      <View testID="track-progress"
        accessibilityLabel={stepIndex >= 0 ? t("app.track.progress", { step: t(steps[stepIndex]!.label), n: stepIndex + 1, total: steps.length }) : undefined}>
        <View style={styles.track}>
          <View style={[styles.fill, { width: `${progress * 100}%` }]} />
          {delivered ? null : <View style={[styles.knob, { left: `${progress * 100}%` }]} />}
        </View>
      </View>
      {rider ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }} accessibilityLabel={t("track.rider_card", { rider })}>
          <View style={styles.avatar}><Text style={[type.h3, { color: color.peacockDeep }]}>{rider.slice(0, 2).toUpperCase()}</Text></View>
          <View style={{ flex: 1 }}>
            <Text testID="rider-name" style={type.label}>{rider}</Text>
            <Text style={[type.small, { color: color.muted }]}>{t("track.your_rider")}</Text>
          </View>
          {/* No calls and no phone numbers: quick messages while the order is on its way (B2). */}
          {!finished ? <QuickChat orderId={id} /> : null}
        </View>
      ) : (
        // R55 (the r54 review): the pill on its own line, the restaurant's name below it in full (never "Sawtooth Sma…")
        <View testID="status-row" style={{ alignItems: "flex-start", gap: space[2] }}>
          <StatusPill status={status} label={statusLabel(t, status, order?.fulfillment)} />
          <Txt testID="status-kitchen" variant="small" style={{ color: color.muted }}>{kitchen}</Txt>
        </View>
      )}
      {/* R32: a pickup order: where to collect it, and the code once it's ready */}
      {order?.fulfillment === "pickup" && !cancelled ? (
        <View testID="pickup-card" style={styles.pinRow}>
          <View style={{ flex: 1, gap: space[1] }}>
            <Text style={[type.small, { color: color.muted }]}>{t("checkout.pickup_at")}</Text>
            <Text style={type.label}>{[order.pickup_address?.street, order.pickup_address?.city].filter(Boolean).join(", ") || kitchen}</Text>
            {order.pickup_address?.lat != null && order.pickup_address?.lng != null ? (
              <Pressable accessibilityRole="link" hitSlop={8} onPress={() => void Linking.openURL(
                `https://www.google.com/maps/search/?api=1&query=${String(order.pickup_address?.lat)},${String(order.pickup_address?.lng)}`)}>
                <Text style={[type.label, { color: color.peacock }]}>{t("checkout.open_in_maps")}</Text>
              </Pressable>
            ) : null}
            <Text style={[type.small, { color: order.pickup_locked ? color.chili : color.muted }]}>
              {delivered ? t("track.collected") : order.pickup_locked ? t("track.pickup_locked")
                : order.pickup_code ? t("track.pickup_code_note") : t("track.pickup_waiting")}
            </Text>
          </View>
          {order.pickup_code && !delivered && !order.pickup_locked ? (
            <View style={{ alignItems: "flex-end" }} accessibilityLabel={`${t("track.pickup_code")} ${order.pickup_code.split("").join(" ")}`}>
              <Text style={[type.caption, { color: color.muted }]}>{t("track.pickup_code")}</Text>
              <Text testID="pickup-code" style={[type.h2, { letterSpacing: 6, color: color.kohl }]}>{order.pickup_code}</Text>
            </View>
          ) : null}
        </View>
      ) : null}
      <View testID={order?.fulfillment === "pickup" ? "pickup-steps" : "delivery-steps"}>
        <View style={styles.steps}>
          {steps.map((st) => {
            const current = st.state === "current";
            const label = st.key === "on_the_way" && current && leftText && !arriving ? t("track.step_on_way_left", { left: leftText }) : t(st.label);
            return (
              <View key={st.key} testID={`step-${st.key}`} style={styles.stepRow}
                accessibilityState={{ selected: current }} accessibilityLabel={`${label}${st.at ? `, ${time(st.at, tz)}` : ""}`}>
                <View style={[styles.dot, st.state === "done" ? styles.dotDone : current ? styles.dotNow : null]} />
                <Text style={[type.body, { flex: 1, color: st.state === "todo" ? color.muted : color.kohl, ...textFont(current ? "700" : "400") }]}>{label}</Text>
                {st.at ? <Text style={[type.small, { color: color.muted }]}>{time(st.at, tz)}</Text> : null}
              </View>
            );
          })}
        </View>
      </View>
      {/* R8: cancel while the API says the customer may; after it, the refund line */}
      {!finished && order ? (
        <CancelOrder order={order} onDone={(o) => setOrder((cur) => laterOrder(cur, o))} onRefresh={() => {
          api.core.GET("/api/v1/orders/{order_id}", { params: { path: { order_id: id } } })
            .then((r) => { const next = unwrap(r) as Order; setOrder((o) => laterOrder(o, next)); }).catch(() => undefined);
        }} />
      ) : null}
      {cancelled && order ? <RefundLine order={order} /> : null}
      {delivered ? (
        <Pressable testID="report-problem" accessibilityRole="button" onPress={() => router.push(`/report/${id}`)} style={styles.report}>
          <Text style={[type.label, { color: color.peacockDeep }]}>{t("track.report")}</Text>
        </Pressable>
      ) : null}
    </>
  );
  return (
    // R85: side by side, the map and the status card both end above the taskbar: under it, 11% of the map was hidden and the
    // card's next step ("Picked up") showed cut at the bar's edge (7" on its side)
    <View testID="tracking" style={[styles.screen, sideBySide && { flexDirection: "row", paddingBottom: safeBottom }]} onLayout={(e) => setBoxHeight(Math.round(e.nativeEvent.layout.height))}>
      {/* R66: side by side, Help sits over the map, not the status card (R85: the map itself ends above the taskbar) */}
      <LiveMap
        pickup={pickup}
        dropoff={dropoff}
        rider={riderAt}
        trail={live.trail}
        leg={finished ? null : status === "picked_up" ? "home" : "kitchen"}
        height={mapHeight}
        style={sideBySide ? { flex: 1 } : undefined}
        coverBottom={sideBySide ? 0 : collapsedH}
        creditBottom={sideBySide ? 0 : sheetH}
        creditLeft={!sideBySide && shown ? space[5] + touch.min + space[2] : undefined}
        coverTop={floatTop + touch.min + space[2]}
        labels={{ map: t("track.map"), kitchen: t("track.map_kitchen", { kitchen }), home: t("track.map_home"), credit: t("track.map_credit"), rider: rider ? t("track.map_rider", { rider }) : t("track.your_rider") }}
      />
      {embedded ? null : (
        <Pressable accessibilityRole="button" accessibilityLabel={t("track.back")} onPress={back} style={[styles.float, { top: floatTop, left: space[5] }]}>
          <Icon name="back" />
        </Pressable>
      )}
      {delivered ? (
        <Pressable accessibilityRole="button" onPress={() => router.push(`/report/${id}`)} style={[styles.float, { top: floatTop, right: sideBySide ? (cardWidth || size.pane) + space[5] : space[5], width: undefined, paddingHorizontal: space[5] }]}>
          <Text style={type.label}>{t("track.help")}</Text>
        </Pressable>
      ) : null}
      {sideBySide ? (
        <ScrollView testID="track-card" style={styles.card} onLayout={(e) => setCardWidth(Math.round(e.nativeEvent.layout.width))} contentContainerStyle={{ padding: space[6], paddingHorizontal: space[5], paddingBottom: space[6], gap: space[5] }} accessibilityLabel={t("track.status")}>
          {summary}
          {details}
        </ScrollView>
      ) : (
        <View testID="track-sheet" style={[styles.sheet, { height: sheetH }]} {...(shown ? {} : pan.panHandlers)} accessibilityLabel={t("track.status")}>
          {finished ? <View style={{ height: space[5] }} /> : <Pressable testID={shown ? "track-handle-open" : "track-handle"} accessibilityRole="button" accessibilityLabel={t(shown ? "app.track.sheet_less" : "app.track.sheet_more")}
            accessibilityState={{ expanded: shown }} onPress={() => setOpen((o) => !o)} style={styles.handleHit} {...pan.panHandlers}>
            <View style={styles.handle} />
          </Pressable>}
          <ScrollView scrollEnabled={shown || collapsedH >= Math.round(screen * (dense ? 0.6 : 0.5))} contentContainerStyle={{ paddingHorizontal: space[5], paddingBottom: space[6] + safeBottom, gap: space[5] }}>
            <View onLayout={(e) => setSummaryH(Math.round(e.nativeEvent.layout.height))} style={{ gap: space[4] }}>{summary}</View>
            {shown ? details : null}
          </ScrollView>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  report: { minHeight: touch.min, borderRadius: radius.pill, borderWidth: 1.5, borderColor: color.line, alignItems: "center", justifyContent: "center", paddingHorizontal: space[4] },
  pinRow: {
    flexDirection: "row", alignItems: "center", gap: space[3], paddingHorizontal: space[4], paddingVertical: space[3], borderRadius: radius.card,
    backgroundColor: color.peacockMist,
  },
  pinStacked: { flexDirection: "column", alignItems: "flex-start", gap: space[1] },
  screen: { flex: 1, backgroundColor: color.mapGround },
  float: {
    position: "absolute", width: touch.min, height: touch.min, borderRadius: radius.pill, backgroundColor: color.white,
    alignItems: "center", justifyContent: "center", shadowColor: color.kohl, shadowOpacity: 0.1, shadowRadius: 14, elevation: 4,
  },
  card: { width: size.pane, backgroundColor: color.white, shadowColor: color.kohl, shadowOpacity: 0.08, shadowRadius: space[8], elevation: 12 },
  sheet: {
    position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: color.white, overflow: "hidden", // its height: collapsed or open (R68); its content scrolls inside it
    borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet,
    shadowColor: color.kohl, shadowOpacity: 0.08, shadowRadius: 40, elevation: 12,
  },
  handleHit: { alignItems: "center", justifyContent: "center", minHeight: touch.min, alignSelf: "stretch" },
  handle: { width: space[12], height: space[1], borderRadius: radius.pill, backgroundColor: color.line },
  track: { height: size.dot, borderRadius: radius.pill, backgroundColor: color.divider },
  fill: { height: size.dot, borderRadius: radius.pill, backgroundColor: color.peacock },
  knob: { position: "absolute", top: -6, width: size.icon, height: size.icon, marginLeft: -space[2], borderRadius: radius.pill, backgroundColor: color.kesar, borderWidth: 3, borderColor: color.white },
  steps: { marginTop: space[4], gap: space[3] },
  stepRow: { flexDirection: "row", alignItems: "center", gap: space[3], minHeight: size.iconMd },
  dot: { width: size.dotLg, height: size.dotLg, borderRadius: radius.pill, backgroundColor: color.divider },
  dotDone: { backgroundColor: color.peacock },
  dotNow: { backgroundColor: color.kesar, borderWidth: 3, borderColor: color.white, width: size.iconXs, height: size.iconXs, marginLeft: -space[1], marginRight: -space[1] },
  avatar: { width: size.avatarLg, height: size.avatarLg, borderRadius: radius.pill, backgroundColor: color.peacockTint, alignItems: "center", justifyContent: "center" },
});

export default function Tracking() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <TrackingView id={id} />;
}
