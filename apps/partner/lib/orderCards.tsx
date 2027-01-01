// A new order's card (accept timer, items, "ready in", Reject / Accept), shared by the orders board
// and the full-screen new-order takeover (lib/takeover.tsx).
// R54 (the r53 review: a kitchen reads the tablet from across the counter): the board's text is at
// least 18 dp, an order's number, items and countdown at least 24 dp (mobile-core KITCHEN_FLOOR),
// and its buttons at least 56 dp tall.
import { Text, KITCHEN_FLOOR, kitchenStyles, num, space, type Translate, useI18n, useWindowClass } from "@bhojango/mobile-core";
import { useEffect, useState } from "react";
import { PixelRatio, StyleSheet, View } from "react-native";

import { useBoard } from "./board";
import { code, move, reject, REJECT_REASONS, useFormat, type Order, type RejectReason } from "./data";
import { acceptLeft, mmss } from "./liveness";
import { Btn, Card, color, radius, Segmented, textFont, tone } from "./ui";

export const PREP = [15, 20, 25, 30];
/** The kitchen's touch targets (R54): never under 56 dp. */
export const KITCHEN_BUTTON = 56;

/** The board's text styles (R54 floors: 18 dp text, 24 dp for what a cook must read at a glance). */
const KITCHEN_TEXT = {
  text: ["bodyLg", KITCHEN_FLOOR.text, { color: color.kohl }],
  muted: ["bodyLg", KITCHEN_FLOOR.text, { color: color.muted }],
  label: ["label", KITCHEN_FLOOR.text, { color: color.kohl }],
  code: ["h2", KITCHEN_FLOOR.big, { color: color.kohl }],
  item: ["h3", KITCHEN_FLOOR.big, { color: color.kohl }],
  timer: ["h1", KITCHEN_FLOOR.big, { color: color.chili }],
  huge: ["display", KITCHEN_FLOOR.huge, { color: color.chili }],
  caption: ["caption", KITCHEN_FLOOR.text, { color: color.muted }],
} as const;
export const k = kitchenStyles(KITCHEN_TEXT);
/** R83: the board's order cards: the same roles at most at the fluid scale's tablet size (the header and the new-order alert keep k) */
export const kc = kitchenStyles(KITCHEN_TEXT, { cap: true });

export function useNow(every = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(id);
  }, [every]);
  return now;
}

export type Item = { name?: string; quantity?: number; options?: string[] };
export type Act = (fn: () => Promise<unknown>) => Promise<void>;

/**
 * The accept timer's words (R27): "2:05" while there is time, "Accept now" once the server's
 * deadline has passed (the order can still be accepted until the server's 10-second sweep
 * cancels it), never "0:00". Seconds from acceptLeft (server time, lib/liveness.ts).
 */
export function acceptText(left: number | null, tr: Translate): string {
  if (left == null) return "";
  return left > 0 ? mmss(left) : tr("partner.orders.accept_now");
}

/**
 * The customer as the kitchen sees them (R54: first name and last initial, "Priya S."; never a
 * placeholder like "BhojanGo customer"), or "Customer ···1234" when the account has no name.
 */
export function name(o: Order, customer: string) {
  const c = o.customer as { name?: string | null; phone_last4?: string | null } | null;
  return c?.name || (c?.phone_last4 ? `${customer} ···${c.phone_last4}` : customer);
}

/** R81: a card's title, "#5C23C5 · Sana F.": the line may break after the code, never inside the name (a 7" tablet on its
 * side split it "Sana / F."). The name's spaces are no-break spaces. */
export function cardTitle(o: Order, customer: string) {
  return `${code(o.id)} · ${name(o, customer).replace(/ /g, "\u00A0")}`;
}

/** R32: "Customer pickup" on a pickup order's card (no delivery partner comes for it). */
export function PickupBadge({ order: o }: { order: Order }) {
  const { t: tr } = useI18n();
  if (o.fulfillment !== "pickup") return null;
  return (
    <View testID="pickup-badge" style={{ alignSelf: "flex-start", paddingHorizontal: space[3], paddingVertical: space[1], borderRadius: radius.pill, backgroundColor: tone.kesarSoft }}>
      <Text style={[kc.label, { color: tone.kesarInk }]}>{tr("partner.orders.pickup_badge")}</Text>
    </View>
  );
}

/**
 * A new order: who, when it was paid, the accept countdown, the items, "ready in", Reject and Accept.
 * `big` (the takeover): the countdown at display size and the buttons taller still.
 */
export function NewCard({ order: o, first, defaultPrep, act, big = false, wide = false }: { order: Order; first: boolean; defaultPrep: number; act: Act; big?: boolean; wide?: boolean }) {
  const { cash, clock } = useFormat();
  const { t: tr } = useI18n();
  const now = useNow();
  const skew = useBoard((s) => s.skew);
  const [prep, setPrep] = useState(() => PREP.reduce((a, b) => (Math.abs(b - defaultPrep) < Math.abs(a - defaultPrep) ? b : a)));
  const [busy, setBusy] = useState<string | null>(null);
  const [decideW, setDecideW] = useState(0);
  const [choosing, setChoosing] = useState(false); // R86: Reject asks why, on the card itself
  const left = acceptLeft(o.accept_due_at, now, skew);
  const items = (o.items ?? []) as Item[];
  const run = (key: string, fn: () => Promise<unknown>) => async () => {
    setBusy(key);
    await act(fn);
    setBusy(null);
  };
  const button = big ? 72 : KITCHEN_BUTTON;
  const tx = big ? k : kc; // R83: a card on the board at the tablet cap; the full-screen alert (big) keeps the larger sizes
  // R66: a phone (compact window): the countdown goes under the order's name, not beside it; side by side the two squeezed each
  // other onto three lines and Accept fell below the fold on a small phone
  const stack = useWindowClass() === "compact";
  // R80: `wide` (the takeover on a tablet on its side): the order on the left, the countdown, "ready in", Reject and Accept on the
  // right, so Accept is on screen without scrolling (stacked, a 7" tablet on its side, 600 dp tall, put Accept under the fold)
  const head = (
      <View style={stack || wide ? { gap: space[2] } : { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start", gap: space[3] }}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text testID="new-order-code" style={tx.code}>{cardTitle(o, tr("partner.orders.customer"))}</Text>
          <Text style={[tx.muted, { marginTop: space[1] }]}>{tr(o.fulfillment === "pickup" ? "partner.orders.pickup_paid" : "partner.orders.delivery_paid", { time: clock(o.placed_at ?? o.created_at, o.time_zone) })}</Text>
          <PickupBadge order={o} />
        </View>
        {left != null ? (
          <View testID="accept-timer" style={stack ? { flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", columnGap: space[2] } : { alignItems: "flex-end" }}
            accessibilityLabel={left > 0 ? tr("partner.orders.left_to_accept", { min: tr("common.n_minutes", { count: Math.floor(left / 60) }), sec: tr("common.n_seconds", { count: left % 60 }) }) : tr("partner.orders.accept_now")}>
            <Text style={[big ? tx.huge : tx.timer, num]}>{acceptText(left, tr)}</Text>
            {left > 0 ? <Text style={tx.caption}>{tr("partner.orders.to_accept")}</Text> : null}
          </View>
        ) : null}
      </View>
  );
  const order = (
      <View style={{ gap: space[3] }}>
        {items.map((it, i) => (
          <View key={i}>
            <Text style={tx.item}><Text style={textFont("700")}>{it.quantity ?? 1}×</Text> {it.name}</Text>
            {it.options?.length ? <Text style={[tx.muted, { marginTop: space[1] }]}>{it.options.join(" · ")}</Text> : null}
          </View>
        ))}
        {o.special_instructions ? (
          <View style={{ padding: space[3], borderRadius: radius.chip, backgroundColor: tone.kesarSoft }}>
            <Text style={[tx.text, { color: tone.kesarInk }]}>{tr("partner.orders.note", { note: o.special_instructions })}</Text>
          </View>
        ) : null}
      </View>
  );
  // R80 (a Samsung pop-up window, about 310 dp wide): where four "20 min" chips can't fit, the chips show the number only and the
  // heading says the minutes ("Ready in · 20 min"); Accept shrinks and wraps its words instead of running past the card.
  const chipNeed = (StyleSheet.flatten(tx.label)?.fontSize ?? 18) * PixelRatio.getFontScale() * 4;
  const narrow = decideW > 0 && decideW < PREP.length * chipNeed;
  const why = (
    <View testID="reject-reasons" style={{ gap: space[3] }}>
      <Text style={tx.label}>{tr("partner.orders.reason_title")}</Text>
      <Text style={tx.muted}>{tr("partner.orders.reject_body")}</Text>
      {(Object.keys(REJECT_REASONS) as RejectReason[]).map((r) => (
        <Btn key={r} testID={`reject-${r}`} title={tr(`partner.orders.reason_${r}`)} kind="danger" height={button} textStyle={tx.label}
          busy={busy === `reject-${r}`} disabled={busy != null} onPress={run(`reject-${r}`, () => reject(o.id, r))} />
      ))}
      <Btn testID="reject-keep" title={tr("partner.orders.keep")} height={button} textStyle={tx.label} disabled={busy != null} onPress={() => setChoosing(false)} />
    </View>
  );
  const decide = choosing ? why : (
    <>
      <View onLayout={(e) => setDecideW(Math.round(e.nativeEvent.layout.width))}>
        <Text style={[tx.label, { marginBottom: space[2] }]}>
          {narrow ? `${tr("partner.orders.ready_in")} · ${tr("partner.orders.minutes", { min: prep })}` : tr("partner.orders.ready_in")}
        </Text>
        <Segmented label={tr("partner.orders.ready_in")} value={prep} onChange={setPrep} height={KITCHEN_BUTTON} textStyle={tx.label}
          options={PREP.map((m) => ({ value: m, label: m === prep && !narrow ? tr("partner.orders.minutes", { min: m }) : String(m) }))} />
      </View>
      <View style={{ flexDirection: "row", gap: space[3] }}>
        <Btn testID={first ? "reject" : undefined} title={tr("partner.orders.reject")} kind="danger" height={button} textStyle={tx.label}
          onPress={() => setChoosing(true)} />
        <Btn testID={first ? "accept" : undefined} title={tr("partner.orders.accept", { amount: cash(o.subtotal, o.currency) })} kind="primary" height={button} textStyle={tx.label} grow
          style={{ flexShrink: 1, minWidth: 0 }} busy={busy === "accept"} onPress={run("accept", async () => { await move(o.id, "accepted", prep); await move(o.id, "preparing"); })} />
      </View>
    </>
  );
  const pad = big ? { padding: stack ? space[4] : space[6], gap: stack ? space[4] : space[5] } : undefined;
  if (wide) {
    return (
      <Card highlight={first} style={[pad, { flexDirection: "row", alignItems: "flex-start" }]}>
        <View testID="new-order-left" style={{ flex: 3, minWidth: 0, gap: space[4] }}>{head}{order}</View>
        <View testID="new-order-right" style={{ flex: 2, minWidth: 0, gap: space[4] }}>{decide}</View>
      </Card>
    );
  }
  return (
    <Card highlight={first} style={pad}>
      {head}
      {order}
      {decide}
    </Card>
  );
}
