// RiderEarnings.html: the week so far, by day, the hourly floor, today's
// deliveries and the next payout. Money and dates by the country (Markets).
import { Text, DENSE_FONT_SCALE, fontScale, inZone, LoadError, num, railWidth, Screen, touch, type, useI18n, useWindowClass } from "@bhojango/mobile-core";
import { router, useFocusEffect } from "expo-router";
import { useCallback } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { Icon } from "../../lib/icons";
import { useFormat, useRatings, useWeek, type Week } from "../../lib/rider";
import { night, radius, space, ui, size } from "../../lib/theme";

type DateFn = ReturnType<typeof useFormat>["date"];

/** "Nov 10 – Nov 16" or "10 Nov – 16 Nov" (the country's order) for the week [start, end). */
function range(w: Week, date: DateFn) {
  const end = new Date(`${w.period_end}T12:00:00`);
  end.setDate(end.getDate() - 1);
  return `${date(w.period_start)} – ${date(end)}`;
}

/** The day's initial ("M") in the country's locale. */
function dayInitial(iso: string, date: DateFn) {
  return date(iso, { weekday: "narrow", day: undefined, month: undefined });
}

export default function Earnings() {
  const { cash, cashShort, cityName, date, time, unitFor } = useFormat();
  const { t, number } = useI18n();
  const stack = fontScale() >= 1.5;
  const cls = useWindowClass();
  // two columns on expanded only: half a medium window cramped the figures ("DELIVERI/ES") and cut the chart's labels at text 1.3
  // R67: and only with room for two list panes beside the side rail: on the foldable on its side the week's half was too narrow
  // for the day amounts (cut with an ellipsis at text 1.3 and 2.0); at large text always one wide column
  const { width } = useWindowDimensions();
  const two = cls === "expanded" && !stack && width - railWidth() >= 2 * size.railLg + 3 * space[5];
  const { data: w, failure, reload } = useWeek();
  useFocusEffect(useCallback(() => void reload(), [reload]));
  const ratings = useRatings(); // R86
  const reloadRatings = ratings.reload;
  useFocusEffect(useCallback(() => void reloadRatings(), [reloadRatings]));

  if (!w) {
    return (
      <Screen style={[ui.screen, styles.center]}>
        {failure ? <LoadError error={failure} onRetry={reload} tone="dark" fill style={{ alignSelf: "stretch" }} />
          : <ActivityIndicator testID="earnings-loading" color={night.kesar} />}
      </Screen>
    );
  }
  const cur = w.currency;
  const s = w.summary;
  const todayIso = w.today.date; // in the city's time zone
  const max = Math.max(...w.days.map((d) => Number(d.total)), 1);
  const city = cityName(w.city) ?? t("rider.earnings.your_city");
  // A rate from a few minutes of work means nothing: wait for half an hour.
  const perHour = s.per_active_hour && Number(s.active_hours) >= 0.5 ? Number(s.per_active_hour) : null;
  const lines = [...w.today.lines].reverse(); // newest first
  const floor = s.hourly_floor ? Number(s.hourly_floor) : null;
  const topUp = Number(s.floor_top_up);
  const hours = Number(s.active_hours);

  return (
    <Screen tab testID="earnings-screen" style={ui.screen}>
      {/* The scroll ends above the payout card (R8: the card sat over "Today" when it floated over the list). */}
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingBottom: space[6] }}>
        <View style={styles.head}>
          <Text testID="earnings-title" accessibilityRole="header" style={[type.h2, { color: night.text, letterSpacing: -0.3 }]}>
            {t("rider.earnings.title")}
          </Text>
          <Pressable testID="past-weeks" accessibilityRole="button" accessibilityLabel={t("rider.earnings.week_label", { range: range(w, date) })}
            onPress={() => router.push("/payouts")} style={styles.week}>
            <Text style={ui.bold}>{range(w, date)}</Text>
            <Icon name="chevronDown" size={size.iconXs} weight={2.4} />
          </Pressable>
        </View>
        {/* R66: expanded: the week (total, figures, chart, floor) beside today's deliveries; a phone stacks them */}
        <View style={two && styles.twoCol}>
        <View style={two && styles.col}>
        <View style={{ paddingHorizontal: space[5], paddingTop: space[6] }}>
          <Text style={ui.muted}>{t("rider.earnings.so_far")}</Text>
          <Text testID="week-total" style={[type.display, num, styles.big]}>{cash(w.total, cur)}</Text>
        </View>
        {/* R59 font rule: at a large font the three figures stack (a column is too narrow for "DELIVERIES") */}
        <View style={[ui.stats, styles.box, { borderRadius: radius.card, backgroundColor: night.surface, paddingVertical: space[4] }, stack && { flexDirection: "column", gap: space[3] }]}>
          <View style={ui.stat}>
            <Text style={ui.statValue}>{t("rider.earnings.hours", { value: number(hours, hours < 10 ? 1 : 0) })}</Text>
            <Text style={ui.statLabel}>{t("rider.earnings.active")}</Text>
          </View>
          <View style={[ui.stat, stack ? styles.midStacked : styles.mid]}>
            <Text style={ui.statValue}>{number(s.deliveries, 0)}</Text>
            <Text style={ui.statLabel}>{t("rider.earnings.deliveries")}</Text>
          </View>
          <View style={ui.stat}>
            <Text style={ui.statValue}>{cash(s.tips, cur)}</Text>
            <Text style={ui.statLabel}>{t("rider.earnings.tips")}</Text>
          </View>
        </View>

        <View style={[styles.box, styles.chart]}
          accessibilityLabel={t("rider.earnings.daily", { days: w.days.map((d) => `${date(d.date, { weekday: "short" })} ${cash(d.total, cur)}`).join(", ") })}>
          <View style={styles.bars}>
            {w.days.map((d) => {
              const v = Number(d.total);
              const today = d.date === todayIso;
              const future = d.date > todayIso;
              return (
                <View key={d.date} style={styles.barCol}>
                  {/* R55: whole units on one line (a full amount wrapped as "52.5 0"); the chart's label reads the full amounts */}
                  <Text testID={future ? `bar-future-${d.date}` : `bar-${d.date}`} numberOfLines={1} maxFontSizeMultiplier={DENSE_FONT_SCALE}
                    style={[type.caption, num, styles.barAmount, { color: today ? night.text : night.muted }]}>{future ? "–" : cashShort(v, cur)}</Text>
                  <View style={{ width: "100%", borderRadius: space[2], height: future || v === 0 ? size.tick : Math.max(size.dot, (v / max) * size.thumbLg),
                    backgroundColor: today ? night.kesar : future ? night.raised : night.line }} />
                </View>
              );
            })}
          </View>
          <View style={[styles.bars, { height: undefined, marginTop: space[2] }]}>
            {w.days.map((d) => (
              <Text key={d.date} style={[type.caption, styles.dayLabel, d.date === todayIso && { color: night.text }]}>
                {dayInitial(d.date, date)}
              </Text>
            ))}
          </View>
        </View>

        <View testID="floor-card" style={[styles.box, styles.floor]}>
          <Icon name="shield" size={size.iconMd} stroke={night.link} />
          <Text style={[ui.note, { flex: 1 }]}>
            {floor == null ? (
              <Text>{t("rider.earnings.floor_none")}</Text>
            ) : perHour == null ? (
              <Text>
                <Text style={ui.bold}>{t("rider.earnings.floor_amount", { amount: cash(floor, cur) })}</Text>
                {" "}{t("rider.earnings.floor_in", { city })}
              </Text>
            ) : (
              <Text>
                <Text style={ui.bold}>{t("rider.earnings.per_hour", { amount: cash(perHour, cur) })}</Text>
                {" "}{topUp > 0
                  ? t("rider.earnings.below_floor", { city, floor: cash(floor, cur), top_up: cash(topUp, cur) })
                  : t("rider.earnings.above_floor", { city, floor: cash(floor, cur) })}
              </Text>
            )}
          </Text>
        </View>

        {ratings.data ? (
          <View testID="rating-card" style={[styles.box, styles.ratings]}>
            <Text style={ui.bold}>{t("rider.earnings.rating_title")}</Text>
            <Text style={ui.note}>
              {ratings.data.count > 0
                ? t("rider.earnings.rating_value", { stars: number(ratings.data.average ?? 0, 1), count: ratings.data.count })
                : t("rider.earnings.rating_none")}
            </Text>
            {ratings.data.recent.map((c) => (
              <Text key={c.created_at} style={ui.muted}>{"★".repeat(c.stars)} “{c.comment}”</Text>
            ))}
          </View>
        ) : null}

        </View>
        <View style={[{ marginHorizontal: space[5], marginTop: space[6] }, two && styles.col]}>
          <Text style={[ui.bold, { marginBottom: space[2] }]}>{t("rider.earnings.today")}</Text>
          {lines.length === 0 ? <Text style={ui.muted}>{t("rider.earnings.none_today")}</Text> : null}
          {lines.map((ln, i) => (
            <View key={ln.order_id} style={[styles.line, i < lines.length - 1 && styles.lineBorder]}>
              <View style={{ flex: 1 }}>
                <Text style={ui.bold}>{ln.restaurant_name}{ln.drop_area ? ` → ${ln.drop_area}` : ""}</Text>
                <Text style={[ui.muted, num]}>
                  {[
                    // R30: a trip pays its delivery fee (and the tip); older trips show base + distance + waiting
                    `${time(ln.delivered_at, inZone(w.time_zone))} · ${ln.delivery_fee != null && Number(ln.base) === 0
                      ? `${t("rider.earnings.delivery_fee", { amount: cash(ln.delivery_fee, cur) })}${ln.distance_units != null && unitFor(cur)
                        ? ` · ${t(`common.${unitFor(cur)}`, { n: Number(ln.distance_units).toFixed(2) })}` : ""}` // R31: road distance (the country's unit, Markets), 2 decimals
                      : t("rider.earnings.base", { amount: cash(ln.base, cur) })}`,
                    Number(ln.distance) > 0 ? `${t("rider.earnings.distance")} ${cash(ln.distance, cur)}` : null,
                    Number(ln.waiting) > 0 ? t("rider.earnings.wait", { amount: cash(ln.waiting, cur) }) : null,
                    Number(ln.tip) > 0 ? t("rider.earnings.tip", { amount: cash(ln.tip, cur) }) : null,
                  ].filter(Boolean).join(" + ")}
                </Text>
              </View>
              <Text style={[ui.bold, num]}>{cash(ln.total, cur)}</Text>
            </View>
          ))}
        </View>
        </View>
      </ScrollView>
      {/* B6: payouts are weekly only; there's no instant cash-out, so no button that suggests one. */}
      <View style={styles.footer} accessibilityLabel={t("rider.earnings.payout_label")}>
        <View style={styles.payout}>
          <Text testID="next-payout" style={ui.bold}>
            {t("rider.earnings.paid_weekly", { day: date(w.payout_date, { weekday: "short" }) })}
          </Text>
          <Text style={[ui.muted, { textAlign: "center" }]}>{t("rider.earnings.no_cashout")}</Text>
        </View>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  twoCol: { flexDirection: "row", alignItems: "flex-start", width: "100%", maxWidth: size.page, alignSelf: "center" },
  col: { flex: 1, minWidth: 0 },
  center: { alignItems: "center", justifyContent: "center" },
  head: { paddingHorizontal: space[5], paddingTop: space[4], flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: space[2] },
  week: { minHeight: touch.min, paddingHorizontal: space[4], borderRadius: radius.pill, backgroundColor: night.surface, flexDirection: "row", alignItems: "center", gap: space[2] },
  big: { color: night.text, marginTop: space[1] },
  box: { marginHorizontal: space[5], marginTop: space[4] },
  mid: { borderLeftWidth: 1, borderRightWidth: 1, borderColor: night.line },
  midStacked: { borderTopWidth: 1, borderBottomWidth: 1, borderColor: night.line, paddingVertical: space[3] },
  ratings: { padding: space[4], borderRadius: radius.card, backgroundColor: night.surface, gap: space[2] },
  chart: { padding: space[5], borderRadius: radius.card, backgroundColor: night.surface },
  bars: { height: size.artLg, flexDirection: "row", gap: space[2], alignItems: "flex-end" }, // fixed-ok: a chart bar, no text
  barCol: { flex: 1, alignItems: "center", gap: space[2] },
  // R80 (Moto g31, text 1.3 + Large display): a seventh of the width cut a three-digit amount to its first digit: the amount also takes the half gaps
  // beside its bar (the bars stay apart)
  barAmount: { alignSelf: "stretch", marginHorizontal: -space[1], textAlign: "center" },
  dayLabel: { flex: 1, textAlign: "center", color: night.muted },
  floor: { padding: space[4], borderRadius: radius.card, backgroundColor: night.info, borderWidth: 1, borderColor: night.doneBg, flexDirection: "row", gap: space[3], alignItems: "center" },
  line: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: space[3], gap: space[3] },
  lineBorder: { borderBottomWidth: 1, borderBottomColor: night.raised },
  footer: { paddingHorizontal: space[5], paddingTop: space[3], paddingBottom: space[4], flexDirection: "row", gap: space[3], borderTopWidth: 1, borderTopColor: night.raised, backgroundColor: night.ground },
  payout: { flex: 1, minHeight: touch.rider, paddingHorizontal: space[4], paddingVertical: space[2], gap: space[1], borderRadius: radius.card, borderWidth: 1.5, borderColor: night.lineStrong, alignItems: "center", justifyContent: "center", backgroundColor: night.ground },
});
