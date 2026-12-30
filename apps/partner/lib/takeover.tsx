// R54 (the r53 review): a new order takes over the whole tablet, on any screen, until it is accepted or
// rejected (or the server's accept timer cancels it): the order, its countdown, "ready in", Reject and
// Accept, while the tablet rings (lib/board.ts: loud and looping, no mute). It replaced the R48 bar
// ("New order waiting: tap here"), which a busy kitchen could miss. Several waiting: the oldest first,
// and how many more are behind it. The screen underneath stays as it was (a half-edited dish keeps its edits).
import { Text, ApiError, KITCHEN_ROOM, loadErrorText, Screen, space, useI18n, size, useWindowClass } from "@bhojango/mobile-core";
import { Alert, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { NEW, useBoard } from "./board";
import { useKitchen } from "./data";
import { k, NewCard } from "./orderCards";
import { color } from "./ui";

/** The oldest order waiting to be accepted, and how many wait in all. */
export function useWaiting() {
  const orders = useBoard((s) => s.orders);
  const fresh = orders.filter((o) => NEW.includes(o.status)).sort((a, b) => a.created_at.localeCompare(b.created_at));
  return { first: fresh[0] ?? null, count: fresh.length };
}

export function NewOrderTakeover() {
  const kitchen = useKitchen((s) => s.kitchen);
  const today = useBoard((s) => s.today);
  const refresh = useBoard((s) => s.refresh);
  const { first, count } = useWaiting();
  const { t: tr } = useI18n();
  // R80: a tablet on its side: the card in two columns (Accept on screen), across the width; a short window trims the padding
  const wide = useWindowClass() === "expanded";
  const short = useWindowDimensions().height < KITCHEN_ROOM.full;
  if (!first || !kitchen) return null;

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
    } catch (e) {
      Alert.alert(tr("partner.orders.failed"), e instanceof ApiError ? e.message : loadErrorText(e, tr).reason);
    }
    await refresh(kitchen!.id);
  }

  return (
    <View testID="new-order-takeover" style={StyleSheet.absoluteFill} accessibilityViewIsModal>
      <Screen style={s.screen}>
        <View style={[s.bar, short && { paddingVertical: space[2] }]} accessibilityRole="alert" accessibilityLiveRegion="assertive">
          <Text style={[k.code, { color: color.white }]}>{tr("partner.orders.takeover_title")}</Text>
          {count > 1 ? (
            <Text testID="takeover-more" style={[k.label, { color: color.white }]}>{tr("partner.orders.takeover_more", { count: count - 1 })}</Text>
          ) : null}
        </View>
        <ScrollView contentContainerStyle={[s.body, wide && s.bodyWide, short && { padding: space[4], paddingBottom: space[6] }]}>
          {/* keyed by the order: the next one starts with its own "ready in" */}
          <NewCard key={first.id} order={first} first defaultPrep={today?.prep_minutes ?? 20} act={act} big wide={wide} />
        </ScrollView>
      </Screen>
    </View>
  );
}

const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.porcelain },
  bar: {
    backgroundColor: color.chili, paddingHorizontal: space[6], paddingVertical: space[4], flexDirection: "row", alignItems: "center",
    justifyContent: "space-between", gap: space[4], flexWrap: "wrap",
  },
  // R66: a text page's measure: a page-wide card stretched one order across a tablet on its side
  body: { padding: space[6], paddingBottom: space[8] + space[2], maxWidth: size.content, width: "100%", alignSelf: "center" },
  // R80: two columns need the width of two text measures
  bodyWide: { maxWidth: size.content * 2 },
});
