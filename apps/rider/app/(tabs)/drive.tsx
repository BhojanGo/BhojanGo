// Drive: the checklist until the rider is approved; then go online, get offers
// (RiderOffer.html, 30 seconds to accept) and carry on to the delivery.
//
// The server's state wins: an order can move on elsewhere (the kitchen, the demo
// simulator on QA, the same rider on another phone), so this tab follows
// /riders/me (WebSocket + a poll) and shares this phone's GPS only when the
// rider went online here (lib/location.ts trackingHere).
import { Text, api, ApiError, LanguagePill, LoadError, num, Screen, serverNow, touch, type, unwrap, useI18n, useScreenLayout } from "@bhojango/mobile-core";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, AppState, Pressable, ScrollView, StyleSheet, Vibration, View, type StyleProp, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Text as SvgText } from "react-native-svg";

import { Checklist } from "../../lib/checklist";
import { BackgroundDisclosure } from "../../lib/disclosure";
import { askForBackgroundLocation, askForLocation, hasBackgroundLocation, hasForegroundLocation, lastSentAt, prepareOfferAlerts, sendNow, setOfferNotice, setTrackingNotice, startTracking, stopTracking,
  trackingHere } from "../../lib/location";
import { locationLost, mustGoOffline, SEND_EVERY_MS } from "../../lib/locationLogic";
import { offerMinutes } from "../../lib/eta";
import { RouteMap } from "../../lib/map";
import { roadMinutes } from "../../lib/roads";
import { PushOffCard } from "../../lib/pushOff";
import { resumeTarget } from "../../lib/resume";
import { useFormat, useLive, useLiveRider, useOnboarding, useWeek, type Offer } from "../../lib/rider";
import { night, radius, space, ui, size } from "../../lib/theme";

/** The background location disclosure shows by itself once per app run (going online); the banner reopens it. */
let disclosedThisRun = false;

/** R28: true while online here and BhojanGo has had no position from this phone for LOST_AFTER_MS. */
function useLocationLost(active: boolean): boolean {
  const [lost, setLost] = useState(false);
  useEffect(() => {
    if (!active) return;
    const since = Date.now();
    const timer = setInterval(() => setLost(locationLost(true, lastSentAt(), since, Date.now())), SEND_EVERY_MS);
    return () => {
      clearInterval(timer);
      setLost(false);
    };
  }, [active]);
  return lost;
}

/** R49: the offer shows a per-hour rate only for trips this long or longer. */
const RATE_MIN_MINUTES = 10;

export default function Drive() {
  const { cash, cityName, cityCentre } = useFormat();
  const { t } = useI18n();
  setTrackingNotice(t("rider.drive.notice_title"), t("rider.drive.notice_body"));
  const offerTitle = t("rider.offer.notice_title"), offerBody = t("rider.offer.notice_body");
  useEffect(() => setOfferNotice(offerTitle, offerBody), [offerTitle, offerBody]);
  const onboarding = useOnboarding();
  const week = useWeek();
  const ready = onboarding.data?.ready ?? false;
  useLiveRider(ready);
  const now = useLive((s) => s.now);
  const refresh = useLive((s) => s.refresh);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [background, setBackground] = useState(true);
  const [disclose, setDisclose] = useState(false);
  /** Does this phone share its GPS? null until known. */
  const [here, setHere] = useState<boolean | null>(null);
  // The map fills the screen; the part above the sheet is where the route is fitted.
  const [screenH, setScreenH] = useState(640);
  const [topH, setTopH] = useState(120);
  const [panelH, setPanelH] = useState(300);
  const [offerH, setOfferH] = useState(470);
  // R69: the sheets' measured top edges (in the screen, like the map): on a medium window the card floats above the window's
  // foot, so its height alone said the map was covered less than it is (the map credit's corner sat under the card)
  const [offerTop, setOfferTop] = useState<number | null>(null);
  const [panelTop, setPanelTop] = useState<number | null>(null);
  const { expanded } = useScreenLayout();
  const insets = useSafeAreaInsets();

  useFocusEffect(useCallback(() => {
    void onboarding.reload();
    void week.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []));

  const status = now?.state.status ?? "offline";
  // R28: no position reached BhojanGo for a minute while online here: "Location lost" (no offers meanwhile).
  const lost = useLocationLost(status !== "offline" && here === true);
  const known = now != null; // the server's state has arrived (until then "offline" is only a default)
  const finished = useLive((s) => s.finished);
  const busyWith = status === "busy" && !finished.includes(now?.state.order_id ?? "") ? now?.state.order_id : undefined;
  // Open the delivery only while this tab is on screen. After a batch's first drop-off the
  // live state moves on to the next order at once; pushing it then covered the "Delivered"
  // screen before the rider saw it (found on QA, where the API isn't instant).
  // The rider goes on with "Next drop-off", which brings this tab back.
  // Each order opens by itself once: a rider who goes back (to check earnings, or the
  // demo rider on QA whose order the simulator drives) stays here and reopens it from
  // the "On a delivery" card instead of being pushed back to it on every visit.
  const [focused, setFocused] = useState(true);
  const opened = useRef<string | null>(null);
  useFocusEffect(useCallback(() => {
    setFocused(true);
    return () => setFocused(false);
  }, []));
  useEffect(() => {
    if (busyWith && focused && opened.current !== busyWith) {
      opened.current = busyWith;
      router.push({ pathname: "/delivery/[id]", params: { id: busyWith } });
    }
  }, [busyWith, focused]);
  // R58: realtime forgot the delivery (it keeps who is busy in memory) but the orders service still has it: reopen it.
  const resumed = useRef<string | null>(null);
  useEffect(() => {
    if (!known || !focused || status === "busy" || status === "offered") return;
    let live = true;
    void api.core.GET("/api/v1/orders/driver/active").then((r) => {
      const id = resumeTarget(status, r?.data as { id?: string; status?: string } | undefined, finished, resumed.current);
      if (live && id) {
        resumed.current = id;
        router.push({ pathname: "/delivery/[id]", params: { id } });
      }
    }).catch(() => undefined); // none (404), or several at once on a batch: nothing to resume here
    return () => { live = false; };
  }, [known, focused, status, finished]);
  useEffect(() => {
    // Keep GPS going while the server thinks we're online (e.g. after a restart), but only
    // on the phone that went online: on a second phone, or as the demo rider whose GPS the
    // simulator sends, this phone's position would fight the other source.
    let live = true;
    void (async () => {
      const mine = await trackingHere();
      if (status !== "offline" && mine) await startTracking();
      // Offline by the server's word (another phone, a timeout, an admin) once it is
      // known: the background task stops here too. Location runs only on shift (R19).
      if (status === "offline" && known && mine) await stopTracking();
      if (live) setHere(mine);
      const bg = await hasBackgroundLocation();
      if (live) setBackground(bg);
    })();
    return () => {
      live = false;
    };
  }, [status, known]);
  // R59: location permission gone (revoked in Settings, or the app restarted without it): go offline on the server at
  // once, so the rider isn't shown online (and offered orders) while nothing tracks them. Checked when the server's
  // state arrives and each time the app comes to the front.
  useEffect(() => {
    if (!known) return;
    let live = true;
    const check = async () => {
      const mine = await trackingHere();
      const granted = await hasForegroundLocation();
      if (!live || !mustGoOffline(status, known, mine, granted)) return;
      await api.realtime.POST("/api/v1/riders/me/offline").catch(() => undefined);
      await stopTracking().catch(() => undefined);
      if (live) {
        setHere(false);
        setError(t("rider.drive.location_needed"));
        void refresh();
      }
    };
    void check();
    const sub = AppState.addEventListener("change", (st) => st === "active" && void check());
    return () => { live = false; sub.remove(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, known]);

  if (!onboarding.data) {
    return (
      <Screen style={[ui.screen, styles.center]}>
        {onboarding.failure ? <LoadError error={onboarding.failure} onRetry={onboarding.reload} tone="dark" fill style={{ alignSelf: "stretch" }} />
          : <ActivityIndicator testID="drive-loading" color={night.kesar} />}
      </Screen>
    );
  }
  const w = week.data;
  const city = cityName(w?.city);
  const floor = w?.summary.hourly_floor && city ? t("rider.drive.floor", { city, amount: cash(w.summary.hourly_floor, w.currency) }) : null;
  if (!ready) return <Checklist onboarding={onboarding.data} floor={floor} onRefresh={() => void onboarding.reload()} />;

  async function goOnline() {
    setBusy(true);
    setError(null);
    try {
      if (!(await askForLocation())) {
        setError(t("rider.drive.location_needed"));
        return;
      }
      const fix = await sendNow();
      if (!fix) {
        setError(t("rider.drive.no_fix"));
        return;
      }
      unwrap(await api.realtime.POST("/api/v1/riders/me/online", { body: fix }));
      await startTracking();
      void prepareOfferAlerts();
      setHere(true);
      await sendNow();
      await refresh();
      // On shift: offer background location, explained first (R19, Google Play's prominent disclosure).
      if (!(await hasBackgroundLocation()) && !disclosedThisRun) {
        disclosedThisRun = true;
        setDisclose(true);
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t("rider.drive.online_failed"));
    } finally {
      setBusy(false);
    }
  }

  async function goOffline() {
    setBusy(true);
    setError(null);
    try {
      unwrap(await api.realtime.POST("/api/v1/riders/me/offline"));
      await stopTracking();
      setDisclose(false);
      setHere(false);
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t("rider.drive.offline_failed"));
    } finally {
      setBusy(false);
    }
  }

  /** Online elsewhere (another phone, or the demo simulator): share this phone's GPS from now on. */
  async function shareFromThisPhone() {
    setError(null);
    if (!(await askForLocation())) {
      setError(t("rider.drive.location_needed"));
      return;
    }
    await startTracking();
    setHere(true);
    await sendNow();
    await refresh();
  }

  const openDelivery = () => {
    if (busyWith) router.push({ pathname: "/delivery/[id]", params: { id: busyWith } });
  };

  const fix = now?.location ? ([now.location.lat, now.location.lng] as [number, number]) : null;
  const online = status !== "offline";
  const today = w ? cash(w.today.total, w.currency) : "–";
  const statusText = online ? (city ? t("rider.drive.online_in", { city }) : t("rider.drive.online")) : t("rider.drive.offline");
  // R61: the offer sheet is measured too (it had fixed 470/540 and at large text grew over the top pills and the banner)
  const offered = status === "offered" && !!now?.offer;
  const sheetH = offered ? offerH : panelH;
  const sheetTop = (offered ? offerTop : panelTop) ?? screenH - sheetH;
  // R66: on an expanded window (a tablet on its side) the map and the offer / panel sit side by side: the pane takes the full height
  // beside the map, so nothing covers the route and Accept stays at the pane's foot
  // R68: on a phone the offer is compact and shows, in this order, the money, distance and time, the pickup (the restaurant),
  // the drop-off and Pass / Accept; the map gets what's left above it, never less than a quarter of the window (R67's 60% cap
  // hid the restaurant and both stops). Only at large text does the sheet reach that limit: its details scroll, Pass and Accept
  // stay at its foot. R69: the map's credit is the compact control in the map's corner (lib/map.tsx), never in the sheet.
  const phoneOffer = !expanded && offered;
  const mapMin = Math.max(120, Math.round(screenH * 0.2));
  // R66: with an offer up the tab bar hides and the sheet ends at the window's foot: clear the system bar (a tablet's taskbar is
  // taller than a phone's gesture bar)
  const sysBottom = status === "offered" ? insets.bottom : 0;
  // R69: the sheet floats this far above the window's foot (the taskbar on a medium window): its height limit leaves it out
  const lift = expanded ? 0 : Math.max(10, sysBottom + space[2]);
  const sheetMax = expanded ? Math.max(size.map, screenH - 2 * space[3])
    // R85: and the map's credit control (touch.min tall) keeps its corner between the pills and the sheet: with 16 dp left, the
    // credit's square sat over the language pill at text 2.0 (s21 at the largest text)
    : phoneOffer ? Math.max(size.map, screenH - topH - mapMin - lift) : Math.max(size.map, screenH - topH - touch.min - lift);
  const paneStyle = expanded ? [styles.pane, { marginBottom: space[3] + sysBottom }] : { bottom: lift };
  const mapLayer = (
    <>
      <RouteMap rider={fix} pickup={now?.offer?.pickup} dropoff={now?.offer?.dropoff} height={screenH}
        visible={expanded ? screenH : Math.min(screenH - sheetH, sheetTop) - 10} top={topH}
        center={cityCentre(w?.city)} label={t("rider.map.label")} creditLabel={t("rider.map.credit")} />
      <Screen tab style={styles.top} onLayout={(e) => setTopH(Math.round(e.nativeEvent.layout.height + e.nativeEvent.layout.y))}>
        <View testID={online ? "status-online" : "status-offline"} style={ui.pill} accessibilityLabel={statusText}>
          <View style={[styles.dot, { backgroundColor: online ? night.online : night.muted }]} />
          <Text style={ui.pillText}>{statusText}</Text>
        </View>
        {/* R67: on a phone the earnings and language pills step aside while an offer is up: the map above the sheet shows the route */}
        {phoneOffer ? null : <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
          <View testID="today-total" style={ui.pill}>
            <Text style={[ui.pillText, { fontVariant: ["tabular-nums"] }]}>{t("rider.drive.today", { amount: today })}</Text>
          </View>
          <LanguagePill tone="dark" style={{ minHeight: touch.min }} />
        </View>}
      </Screen>
    </>
  );
  return (
    <View style={[ui.screen, expanded && { flexDirection: "row" }]} onLayout={(e) => setScreenH(Math.round(e.nativeEvent.layout.height))}>
      <BackgroundDisclosure visible={disclose && online && here === true}
        onAllow={async () => { setDisclose(false); setBackground(await askForBackgroundLocation()); }}
        onNoThanks={() => setDisclose(false)} />
      {expanded ? <View style={styles.mapPane}>{mapLayer}</View> : mapLayer}
      {status === "offered" && now?.offer ? (
        <OfferSheet key={now.offer.order_id} offer={now.offer} rider={fix} onDone={() => void refresh()} onAccepted={(id) => { opened.current = id; }}
          maxHeight={sheetMax} onHeight={(h, y) => { setOfferH(h); setOfferTop(y); }} paneStyle={paneStyle} expandedPane={expanded} />
      ) : (
        <View testID="drive-panel" style={[ui.sheet, paneStyle, { maxHeight: sheetMax }]} onLayout={(e) => { setPanelH(Math.round(e.nativeEvent.layout.height)); setPanelTop(Math.round(e.nativeEvent.layout.y)); }}>
          <ScrollView style={expanded ? undefined : { flexGrow: 0 }} contentContainerStyle={[styles.panel, expanded && styles.panelPane]} showsVerticalScrollIndicator={false}>
          <Text testID="drive-title" style={ui.h2}>
            {busyWith ? t("rider.drive.busy_title") : online ? t("rider.drive.looking_title") : t("rider.drive.offline_title")}
          </Text>
          <Text style={ui.muted}>{busyWith ? t("rider.drive.busy_sub") : online ? t("rider.drive.looking_sub") : t("rider.drive.offline_sub")}</Text>
          {busyWith ? (
            <Pressable testID="open-delivery" accessibilityRole="button" onPress={openDelivery} style={ui.cta}>
              <Text style={ui.ctaText}>{t("rider.drive.open_delivery")}</Text>
            </Pressable>
          ) : null}
          {online && here === false ? (
            <Pressable testID="use-this-phone" accessibilityRole="button" onPress={shareFromThisPhone} style={styles.bg}>
              <Text style={ui.note}>
                <Text style={ui.bold}>{t("rider.drive.elsewhere_title")}</Text> {t("rider.drive.elsewhere_sub")}
              </Text>
            </Pressable>
          ) : null}
          {lost ? (
            <View testID="location-lost" accessibilityRole="alert" style={[styles.bg, { borderColor: night.sosText }]}>
              <Text style={ui.note}>
                <Text style={[ui.bold, { color: night.sosText }]}>{t("rider.drive.location_lost_title")}</Text> {t("rider.drive.location_lost_sub")}
              </Text>
            </View>
          ) : null}
          {online && here && !background ? (
            <Pressable testID="bg-banner" accessibilityRole="button" onPress={() => setDisclose(true)} style={styles.bg}>
              <Text style={ui.note}>
                <Text style={ui.bold}>{t("rider.drive.background_title")}</Text> {t("rider.drive.background_sub")}
              </Text>
            </Pressable>
          ) : null}
          <PushOffCard />
          {error ? <Text style={[type.label, { color: night.sosText }]}>{error}</Text> : null}
          {busyWith ? null : online ? (
            <Pressable testID="go-offline" accessibilityRole="button" onPress={goOffline} disabled={busy} style={ui.outline}>
              <Text style={ui.bold}>{busy ? "…" : t("rider.drive.go_offline")}</Text>
            </Pressable>
          ) : (
            <Pressable testID="go-online" accessibilityRole="button" onPress={goOnline} disabled={busy} style={[ui.cta, busy && { opacity: 0.6 }]}>
              <Text style={ui.ctaText}>{busy ? t("rider.drive.going_online") : t("rider.drive.go_online")}</Text>
            </Pressable>
          )}
          </ScrollView>
        </View>
      )}
    </View>
  );
}

/** R67: the routing server's driving minutes for the offer's two legs (each null until it answers, or with no server). */
function useOfferRoad(rider: [number, number] | null, pickup: [number, number] | null | undefined, dropoff: [number, number] | null | undefined) {
  const [road, setRoad] = useState<{ toKitchen: number | null; onward: number | null }>({ toKitchen: null, onward: null });
  const k = JSON.stringify([rider?.map((v) => v.toFixed(3)), pickup, dropoff]);
  useEffect(() => {
    let live = true;
    void Promise.all([rider && pickup ? roadMinutes(rider, pickup) : null, pickup && dropoff ? roadMinutes(pickup, dropoff) : null])
      .then(([toKitchen, onward]) => live && setRoad({ toKitchen, onward }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [k]);
  return road;
}

function OfferSheet({ offer, rider, onDone, onAccepted, maxHeight, onHeight, paneStyle, expandedPane }: {
  offer: Offer; rider: [number, number] | null; onDone: () => void; onAccepted: (orderId: string) => void; maxHeight: number; onHeight: (h: number, y: number) => void; paneStyle: StyleProp<ViewStyle>; expandedPane: boolean;
}) {
  const { cash, dist, unitFor } = useFormat();
  const { t } = useI18n();
  const total = offer.expires_in || 30;
  const left = useSecondsLeft(offer.expires_at, total);
  const [busy, setBusy] = useState<"accept" | "pass" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cur = offer.currency ?? null; // null: the current country's currency
  const unit = offer.distance_unit ?? unitFor(cur);
  const tripKm = (offer.distance_km ?? 0) + (offer.trip_km ?? 0);
  const batch = offer.batch && offer.batch.length > 1 ? offer.batch : null;
  // R67: never a dash: realtime's ETA, else the routing server's driving time, else an estimate from the distances (lib/eta.ts)
  const road = useOfferRoad(rider, offer.pickup, offer.dropoff);
  const minutes = offerMinutes(offer, road);
  const pay = Number(offer.rider_pay ?? 0);
  // R49 (the R48 rehearsal's S10): no per-hour rate on a short trip (195.00 an hour for a 2-minute trip misleads)
  const rate = minutes && minutes >= RATE_MIN_MINUTES ? pay / (minutes / 60) : null;
  const bags = offer.bags ?? 1;
  const ready = offer.ready_in_minutes;
  const seen = useRef(offer.order_id);
  useEffect(() => {
    seen.current = offer.order_id;
    Vibration.vibrate([0, 400, 200, 400]);
  }, [offer.order_id]);

  async function act(kind: "accept" | "pass") {
    setBusy(kind);
    setError(null);
    try {
      const path = kind === "accept" ? "/api/v1/offers/{order_id}/accept" : "/api/v1/offers/{order_id}/pass";
      unwrap(await api.realtime.POST(path, { params: { path: { order_id: offer.order_id } } }));
      if (kind === "accept") {
        onAccepted(offer.order_id);
        router.push({ pathname: "/delivery/[id]", params: { id: offer.order_id } });
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t("rider.offer.gone"));
    } finally {
      setBusy(null);
      onDone();
    }
  }

  const tip = Number(offer.tip ?? 0) > 0 ? t(batch ? "rider.offer.includes_tips" : "rider.offer.includes_tip", { amount: cash(offer.tip, cur) }) : null;
  return (
    <View testID="offer-sheet" style={[ui.sheet, styles.offer, !expandedPane && styles.offerPhone, paneStyle, { maxHeight }]} onLayout={(e) => onHeight(Math.round(e.nativeEvent.layout.height), Math.round(e.nativeEvent.layout.y))}
      accessibilityLabel={batch ? t("rider.offer.label_batch", { count: batch.length }) : t("rider.offer.label_single")}>
      {/* R61: the details scroll inside the sheet; Pass and Accept stay pinned under them */}
      <ScrollView style={expandedPane ? { flexShrink: 1 } : { flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ gap: expandedPane ? space[5] : space[3] }} showsVerticalScrollIndicator={false}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1 }}>
          {/* R68: on a phone a single offer's "New delivery" title steps aside (the card is the offer; the money comes first) */}
          {batch || expandedPane ? (
            <Text style={[type.label, { letterSpacing: 1.4, color: night.kesar }]}>
              {batch ? t("rider.offer.batch_title", { count: batch.length }) : t("rider.offer.new_delivery")}
            </Text>
          ) : null}
          <Text testID="offer-pay" style={[type.display, num, styles.pay, !expandedPane && { marginTop: 0 }]}>{cash(pay, cur)}</Text>
          <Text style={[ui.muted, { marginTop: expandedPane ? space[2] : 0 }]}>
            {[batch ? t("rider.offer.guaranteed_all") : t("rider.offer.guaranteed"), tip].filter(Boolean).join(" · ")}
          </Text>
        </View>
        <Ring left={left} total={total} side={expandedPane ? size.thumb : touch.primary} />
      </View>
      <View style={[ui.stats, !expandedPane && { paddingVertical: space[3] }]}>
        <View style={ui.stat}><Text testID="offer-distance" style={ui.statValue}>{dist(tripKm, unit)}</Text><Text style={ui.statLabel}>{t("rider.offer.distance")}</Text></View>
        <View style={[ui.stat, styles.statMid]}>
          <Text testID="offer-time" style={ui.statValue}>{minutes ? t("rider.offer.minutes", { min: minutes }) : "–"}</Text>
          <Text style={ui.statLabel}>{t("rider.offer.time")}</Text>
        </View>
        {rate ? (
          <View style={ui.stat} testID="offer-rate">
            <Text style={ui.statValue}>{t("rider.offer.per_hour", { amount: cash(rate, cur) })}</Text>
            <Text style={ui.statLabel}>{t("rider.offer.rate")}</Text>
          </View>
        ) : null}
      </View>
      <View testID="offer-stops" style={{ gap: expandedPane ? space[4] : space[3] }}>
        <View style={styles.stop} testID="offer-pickup">
          <View style={[styles.stopDot, { backgroundColor: night.kesar, borderRadius: radius.pill }]} />
          <View style={{ flex: 1 }}>
            <Text testID="offer-restaurant" style={ui.bold}>{offer.restaurant_name}</Text>
            <Text style={ui.muted}>
              {[batch ? t("rider.offer.pickup_of", { count: batch.length }) : t("rider.offer.pickup"), dist(offer.distance_km, unit),
                ready == null ? t("rider.offer.being_prepared") : ready <= 0 ? t("rider.offer.ready_now") : t("rider.offer.ready_in", { min: ready }),
                t("rider.offer.bags", { count: bags })].join(" · ")}
            </Text>
          </View>
        </View>
        {batch ? batch.map((b, i) => (
          <View key={b.order_id} style={styles.stop} testID={`offer-drop-${i + 1}`}>
            <View style={[styles.stopDot, { backgroundColor: night.text, borderRadius: space[1] }]} />
            <View style={{ flex: 1 }}>
              <Text style={ui.bold}>
                {[t("rider.offer.drop_n", { n: i + 1 }), b.batch_rate ? t("rider.offer.batch_rate") : null].filter(Boolean).join(" · ")}
              </Text>
              <Text style={ui.muted}>{[b.drop_area ? t("rider.offer.near", { area: b.drop_area }) : t("rider.offer.address_after"), b.code,
                b.trip_km != null ? t("rider.offer.from_kitchen", { distance: dist(b.trip_km, unit) }) : null,
                b.rider_pay != null ? t("rider.offer.pay", { amount: cash(b.rider_pay, cur) }) : null].filter(Boolean).join(" · ")}</Text>
            </View>
          </View>
        )) : (
        <View style={styles.stop} testID="offer-dropoff">
          <View style={[styles.stopDot, { backgroundColor: night.text, borderRadius: space[1] }]} />
          <View style={{ flex: 1 }}>
            <Text style={ui.bold}>{offer.drop_area ? t("rider.offer.near_title", { area: offer.drop_area }) : t("rider.offer.dropoff")}</Text>
            <Text style={ui.muted}>
              {[t("rider.offer.dropoff"), t("rider.offer.further", { distance: dist(offer.trip_km, unit) }), t("rider.offer.address_after")].join(" · ")}
            </Text>
          </View>
        </View>
        )}
      </View>
      {error ? <Text style={[type.label, { color: night.sosText }]}>{error}</Text> : null}
      </ScrollView>
      <View style={{ flexDirection: "row", gap: space[3] }}>
        <Pressable testID="offer-pass" accessibilityRole="button" onPress={() => act("pass")} disabled={!!busy} style={styles.pass}>
          <Text style={ui.bold}>{busy === "pass" ? "…" : t("rider.offer.pass")}</Text>
        </Pressable>
        <Pressable testID="offer-accept" accessibilityRole="button" onPress={() => act("accept")} disabled={!!busy || left <= 0} style={[ui.cta, { flex: 1 }]}>
          <Text style={ui.ctaText}>{busy === "accept" ? t("rider.offer.accepting") : t("rider.offer.accept")}</Text>
        </Pressable>
      </View>
    </View>
  );
}

function useSecondsLeft(expiresAt: string, total: number) {
  // R80: on the server's clock (the API's Date header), so a phone whose clock is off still shows the real seconds left
  const calc = useCallback(() => Math.max(0, Math.min(total, Math.round((Date.parse(expiresAt) - serverNow()) / 1000))), [expiresAt, total]);
  const [left, setLeft] = useState(calc);
  useEffect(() => {
    const t = setInterval(() => setLeft(calc()), 250);
    return () => clearInterval(t);
  }, [calc]);
  return left;
}

function Ring({ left, total, side }: { left: number; total: number; side: number }) {
  const { t } = useI18n();
  const c = 2 * Math.PI * 29;
  return (
    <Svg width={side} height={side} viewBox="0 0 68 68" accessibilityLabel={t("rider.offer.seconds_left", { count: left })}>
      <Circle cx={34} cy={34} r={29} fill="none" stroke={night.line} strokeWidth={6} />
      <Circle cx={34} cy={34} r={29} fill="none" stroke={night.kesar} strokeWidth={6} strokeLinecap="round"
        strokeDasharray={`${(c * left) / total} ${c}`} transform="rotate(-90 34 34)" />
      <SvgText x={34} y={40} textAnchor="middle" fontSize={type.h3.fontSize} fontFamily={type.h3.fontFamily} fill={night.text}>{String(left)}</SvgText>
    </Svg>
  );
}

const styles = StyleSheet.create({
  center: { alignItems: "center", justifyContent: "center", gap: space[3] },
  top: { position: "absolute", left: 16, right: 16, top: 16, flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", gap: space[2] },
  dot: { width: size.dot, height: size.dot, borderRadius: radius.pill },
  panel: { padding: space[6], gap: space[3] },
  panelPane: { flexGrow: 1, justifyContent: "center" },
  mapPane: { flex: 1, minWidth: 0 },
  // the offer / panel beside the map: in the flow (not over it), size.pane wide, the full height
  pane: { position: "relative", left: 0, right: 0, bottom: 0, width: size.pane, margin: space[3], marginLeft: 0, alignSelf: "stretch", flexShrink: 0 },
  bg: { padding: space[4], borderRadius: radius.card, backgroundColor: night.info, borderWidth: 1, borderColor: night.doneBg },
  offer: { paddingTop: space[6], paddingHorizontal: space[6], paddingBottom: space[6], gap: space[5] },
  offerPhone: { paddingTop: space[4], paddingHorizontal: space[5], paddingBottom: space[4], gap: space[3] },
  pay: { color: night.text, marginTop: space[2] },
  statMid: { borderLeftWidth: 1, borderRightWidth: 1, borderColor: night.divider },
  stop: { flexDirection: "row", gap: space[4] },
  stopDot: { marginTop: space[1], width: size.dotLg, height: size.dotLg },
  pass: {
    width: size.thumbLg, height: touch.rider, borderRadius: radius.pill, borderWidth: 1.5, borderColor: night.lineStrong,
    alignItems: "center", justifyContent: "center",
  },
});
