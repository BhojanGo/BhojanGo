// Payouts: the payout account and weekly statements (food sales, commission, card fees (R29, order by order),
// offers you funded, refunds that were the kitchen's fault). On a phone (lib/layout.ts)
// the account sits above the statements.
// R23: a week below zero pays nothing and is carried into the next week's statement as
// "Carried from last week" (never taken from the kitchen's bank).
// R24: below zero, this week's own result and the balance still owed from earlier weeks are
// separate lines (belowZeroLines, shared with admin); "never from your bank" is said once.
// R25: an invoice refused because our legal name isn't set yet says it isn't ready (not "try again").
import { Text, api, ApiError, belowZeroLines, LoadError, num, payoutCopy, type PayoutCopy, type PayoutSetup, providerName, repayDay, Screen, space, STATEMENT_NOTES, textFont, touch, type, unwrap, useI18n, weekLabel, size } from "@bhojango/mobile-core";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { ActivityIndicator, AppState, Linking, Pressable, ScrollView, StyleSheet, View } from "react-native";

import { useFormat, useKitchen, useLoad } from "../../lib/data";
import { useLayout } from "../../lib/layout";
import { Btn, color, radius, t, tone } from "../../lib/ui";

type Statement = { id: string; payee_id: string; amount: number; currency: string; status: string; period_start: string; period_end: string; repay_on?: string | null;
  /** R27: the week's one status (the same as admin Finance's) and the transfer's day */
  shown_status?: string | null; paid_on?: string | null;
  /** R23: minor units, <= 0, already in amount */
  carried_in?: number; negative_weeks?: number;
  summary: { orders?: number; food?: string; commission?: string; restaurant_funded_offers?: string; refunds?: string;
    commission_tax?: string; tds?: string; net?: string; card_fee?: string };
  /** R29: order by order: food − commission − card fee (− offers, refunds, taxes) = payout */
  lines?: { order_id: string; food: string; packaging?: string; commission: string; card_fee?: string; net: string }[];
  /** R50: the payout line by line, the same as "Week so far" (the API's statements.breakdown) */
  breakdown?: Line[] };
type Line = { code: string; amount: string };

// The set-up badge's colours per state (R10).
const BADGE: Record<PayoutCopy["tone"], { bg: string; fg: string }> = {
  neutral: { bg: color.porcelain, fg: color.kohl }, progress: { bg: color.peacockTint, fg: color.peacockDeep },
  warning: { bg: tone.kesarSoft, fg: tone.kesarInk }, good: { bg: color.peacockTint, fg: color.peacockDeep },
};

function week(s: Statement, date: ReturnType<typeof useFormat>["date"]) {
  const end = new Date(`${s.period_end}T12:00:00`);
  end.setDate(end.getDate() - 1);
  return `${date(s.period_start)} – ${date(end)}`;
}

export default function Payouts() {
  const { cash, date } = useFormat();
  const { t: tr } = useI18n();
  const { narrow, roomy } = useLayout();
  // R27: the account above the statements on a phone, a tablet upright or a small tablet; side by
  // side only where the account panel is wide enough for "Set up payouts with Stripe" in full.
  const stack = !roomy;
  const kitchen = useKitchen((s) => s.kitchen)!;
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null); // R29: the statement showing its orders
  /** Ask Stripe (through our API) on the next load: back from its pages, or "Check again". */
  const refreshNext = useRef(false);
  /** We sent the kitchen to Stripe's pages; refresh when the app comes back to the front. */
  const away = useRef(false);
  const data = useLoad(async () => {
    const refresh = refreshNext.current;
    refreshNext.current = false;
    const [st, setup] = await Promise.all([
      api.core.GET("/api/v1/finance/statements/me"),
      api.core.GET("/api/v1/finance/payout-accounts/me/setup", { params: { query: { payee_type: "restaurant", restaurant_id: kitchen.id, refresh } } }),
    ]);
    return {
      statements: (unwrap(st) as unknown as Statement[]).filter((x) => x.payee_id === kitchen.id),
      setup: unwrap(setup) as unknown as PayoutSetup,
    };
  }, kitchen.id);
  // R49 (the R48 rehearsal's S15): this week so far, as the payout run will work it out (not final until then)
  const soFar = useLoad(async () => unwrap(await api.core.GET("/api/v1/restaurants/{restaurant_id}/week-so-far", {
    params: { path: { restaurant_id: kitchen.id } } })) as unknown as { currency: string; orders: number; earned: string; to_pay: string;
    carried_in: string; amount: string; breakdown: Line[]; week: { start: string; end: string } }, kitchen.id, 60_000);
  const { reload } = data;

  async function check() {
    setChecking(true);
    refreshNext.current = true;
    await reload();
    setChecking(false);
  }

  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active" && away.current) {
        away.current = false;
        refreshNext.current = true;
        void reload();
      }
    });
    return () => sub.remove();
  }, [reload]);

  /** R16: the commission tax invoice, opened in the browser through a link that works for an hour. */
  async function openInvoice(statementId: string) {
    setMsg(null);
    try {
      const r = unwrap(await api.core.POST("/api/v1/finance/statements/{statement_id}/commission-invoice/link",
        { params: { path: { statement_id: statementId } } })) as { url: string };
      await Linking.openURL(r.url);
    } catch (e) {
      // R25: no invoice is issued without our legal name (Markets); say it isn't ready, not "try again".
      setMsg(tr(e instanceof ApiError && e.code === "LEGAL_ENTITY_MISSING" ? "partner.payouts.tax_invoice_not_ready" : "partner.payouts.tax_invoice_failed"));
    }
  }

  async function setUp() {
    setBusy(true);
    setMsg(null);
    try {
      const r = unwrap(await api.core.POST("/api/v1/finance/payout-accounts", { body: { payee_type: "restaurant", restaurant_id: kitchen.id } })) as { onboarding_url?: string | null };
      if (r.onboarding_url) {
        away.current = true;
        await Linking.openURL(r.onboarding_url);
      }
      await reload();
    } catch {
      setMsg(tr("payout_setup.open_failed", { provider: providerName(tr, data.data?.setup.account?.provider ?? data.data?.setup.provider) }));
    } finally {
      setBusy(false);
    }
  }

  const setup = data.data?.setup;
  const copy = setup ? payoutCopy(tr, setup) : null;
  return (
    <Screen testID="payouts-screen" edges={["top", "right", "bottom"]} style={{ flex: 1 }}>
      <View style={[s.header, narrow && { minHeight: touch.rider, paddingHorizontal: space[4] }]}><Text accessibilityRole="header" style={t.h1}>{tr("partner.payouts.title")}</Text></View>
      {/* R9: until the account and statements load, a spinner (or the error and Retry), never "Set up payouts" for an account we haven't read. */}
      {!data.data || !copy || !setup ? (
        <View style={{ flex: 1, padding: space[6], justifyContent: "center" }}>
          {data.failure ? <LoadError error={data.failure} onRetry={data.reload} /> : <ActivityIndicator accessibilityLabel={tr("common.loading")} color={color.peacock} />}
        </View>
      ) : (
      // R76: side by side, the account panel stays put (its own height) and only the statements scroll; before, it
      // stretched to the statements' height and read as an empty column once scrolled.
      <Side stack={stack} pad={narrow ? space[3] : stack ? space[4] : space[6]} gap={narrow ? space[3] : space[4]} account={
        <View testID="payout-account" style={[s.panel, narrow && { padding: space[4] }]}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[2], flexWrap: "wrap" }}>
            <Text style={[type.h3, { flexShrink: 1 }]}>{tr("partner.payouts.where")}</Text>
            <View testID={`payout-state-${setup.state}`} style={[s.badge, { backgroundColor: BADGE[copy.tone].bg }]}>
              <Text style={[type.caption, { color: BADGE[copy.tone].fg }]}>{copy.badge}</Text>
            </View>
          </View>
          <Text style={t.body}>{copy.body}</Text>
          {copy.action ? <Btn testID="payout-set-up" title={busy ? tr("payout_setup.opening", { provider: providerName(tr, setup.account?.provider ?? setup.provider) }) : copy.action} kind="primary" busy={busy} onPress={setUp} /> : null}
          {copy.comeBack && setup.account ? <Text style={t.muted}>{tr("payout_setup.come_back")}</Text> : null}
          {setup.state !== "ready" && setup.account ? <Btn testID="payout-check" title={tr("payout_setup.check_again")} busy={checking} onPress={() => void check()} /> : null}
          {msg ? <Text accessibilityRole="alert" style={[type.small, { color: tone.reject }]}>{msg}</Text> : null}
        </View>
      } statements={
        <View testID="payout-statements" style={[s.panel, narrow && { padding: space[4] }]}>
          {soFar.data ? (
            <View testID="week-so-far" style={{ gap: space[1], padding: space[4], borderRadius: space[4], backgroundColor: color.porcelain }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space[2], flexWrap: "wrap" }}>
                <Text style={type.label}>{tr("partner.payouts.week_so_far")}</Text>
                <View style={[s.badge, { backgroundColor: tone.kesarSoft }]}><Text style={[type.caption, { color: tone.kesarInk }]}>{tr("partner.payouts.not_final")}</Text></View>
              </View>
              <Text testID="week-so-far-amount" style={[type.h3, num]}>{cash(soFar.data.to_pay, soFar.data.currency)}</Text>
              <Breakdown id="week" lines={soFar.data.breakdown} currency={soFar.data.currency} total="partner.payouts.line.total_week" />
              <Text style={t.muted}>{tr("partner.payouts.week_so_far_orders", { count: soFar.data.orders })}</Text>
            </View>
          ) : null}
          <Text style={type.h3}>{tr("partner.payouts.statements")}</Text>
          {data.data && data.data.statements.length === 0 ? <Text style={t.muted}>{tr("partner.payouts.none_yet")}</Text> : null}
          {data.data?.statements.map((st) => (
            <View key={st.id} style={s.row}>
              <View style={{ flex: 1 }}>
                <Text style={type.label}>{week(st, date)}</Text>
                <Text style={t.muted}>
                  {[st.summary.orders != null ? tr("partner.payouts.orders", { count: st.summary.orders }) : null,
                    Number(st.summary.restaurant_funded_offers ?? 0) > 0 ? tr("partner.payouts.offers", { amount: cash(st.summary.restaurant_funded_offers, st.currency) }) : null,
                    // R16: what the platform took for the government (tax on its commission; TDS)
                    Number(st.summary.commission_tax ?? 0) > 0 ? tr("partner.payouts.commission_tax", { amount: cash(st.summary.commission_tax, st.currency) }) : null,
                    Number(st.summary.tds ?? 0) > 0 ? tr("partner.payouts.tds", { amount: cash(st.summary.tds, st.currency) }) : null,
                    weekLabel(tr, "partner.payouts.status", st, (d) => date(d))].filter(Boolean).join(" · ")}
                </Text>
                {st.breakdown?.length ? <Breakdown id={st.id} lines={st.breakdown} currency={st.currency} total="partner.payouts.line.total_statement" /> : null}
                {!st.breakdown?.length && st.carried_in ? (
                  // R23: the balance an earlier week left below zero, netted into this week's amount
                  <View testID={`carried-in-${st.id}`} style={s.carry}>
                    <Text style={[t.body, { flex: 1 }]}>{tr("partner.payouts.carried_in")}</Text>
                    <Text style={[t.body, num]}>{cash(st.carried_in / 100, st.currency)}</Text>
                  </View>
                ) : null}
                {st.amount < 0 ? (
                  <View testID={`payout-note-carried-${st.id}`} style={{ marginTop: space[1], gap: space[1] }}>
                    {belowZeroLines(st.amount, st.carried_in).map((l) => (
                      <Text key={l.kind} testID={`below-zero-${l.kind}-${st.id}`} style={t.body}>
                        {l.kind === "carried" ? tr("partner.payouts.carried_next")
                          : tr(`partner.payouts.${l.kind === "week" ? "week_below" : "still_below"}`, { amount: cash((l.amount ?? 0) / 100, st.currency) })}
                      </Text>
                    ))}
                    {(st.negative_weeks ?? 0) >= 4 ? <Text style={t.body}>{tr("partner.payouts.carried_collect", { weeks: st.negative_weeks ?? 4 })}</Text> : null}
                  </View>
                ) : null}
                {st.lines?.length ? (
                  <View style={{ marginTop: space[1], gap: space[1] }}>
                    <Pressable testID={`statement-orders-${st.id}`} accessibilityRole="button" onPress={() => setOpen(open === st.id ? null : st.id)}
                      style={{ minHeight: touch.min, justifyContent: "center", alignSelf: "flex-start" }}>
                      <Text style={[t.body, { color: color.peacockDeep, ...textFont("600") }]}>
                        {tr(open === st.id ? "partner.payouts.hide_orders" : "partner.payouts.show_orders")}
                      </Text>
                    </Pressable>
                    {open === st.id ? st.lines.map((l) => (
                      <Text key={l.order_id} testID={`statement-line-${l.order_id}`} style={[t.muted, num]}>
                        {tr(Number(l.commission) === 0 ? "partner.payouts.order_line_no_commission" : "partner.payouts.order_line", {
                          code: `#${l.order_id.replace(/-/g, "").slice(0, 6).toUpperCase()}`,
                          food: cash(Number(l.food) + Number(l.packaging ?? 0), st.currency), commission: cash(Math.abs(Number(l.commission)), st.currency),
                          card: cash(Math.abs(Number(l.card_fee ?? 0)), st.currency), net: cash(Number(l.net), st.currency),
                        })}
                      </Text>
                    )) : null}
                  </View>
                ) : null}
                {Number(st.summary.commission_tax ?? 0) > 0 ? (
                  <Btn testID={`tax-invoice-${st.id}`} title={tr("partner.payouts.tax_invoice")} onPress={() => void openInvoice(st.id)} />
                ) : null}
                {STATEMENT_NOTES.includes(st.status) && repayDay(st.repay_on) ? (
                  <Text testID={`payout-note-${st.status}`} style={[t.body, { marginTop: space[1] }]}>
                    {tr(`partner.payouts.status.${st.status}`, { amount: cash(st.amount / 100, st.currency), date: date(repayDay(st.repay_on)!) })}
                  </Text>
                ) : null}
              </View>
              {/* R76: a week with a breakdown shows its amount on the breakdown's total line, inside the card */}
              {st.breakdown?.length ? null : <Text testID={`statement-amount-${st.id}`} style={[type.label, num, { flexShrink: 0 }]}>{cash(st.amount / 100, st.currency)}</Text>}
            </View>
          ))}
          {/* R24: said once for the screen, not on every line below zero */}
          {data.data?.statements.some((st) => st.amount < 0) ? (
            <Text testID="payout-never-bank" style={[t.muted, { marginTop: space[1] }]}>{tr("partner.payouts.never_bank")}</Text>
          ) : null}
        </View>
      } />
      )}
    </Screen>
  );
}

/** The account panel and the statements: one scrolling column when stacked; side by side, the account panel keeps
 *  its own height on the right; each side scrolls on its own (R76, R80). */
function Side({ stack, pad, gap, account, statements }: { stack: boolean; pad: number; gap: number; account: ReactNode; statements: ReactNode }) {
  if (stack) {
    return <ScrollView contentContainerStyle={{ padding: pad, gap }}>{account}{statements}</ScrollView>;
  }
  return (
    // the statements (what the screen is for) take the wide left side, so a swipe in the middle scrolls them; the
    // account is a side panel on the right
    <View style={{ flex: 1, flexDirection: "row", gap, padding: pad, paddingBottom: 0 }}>
      {/* flexGrow, not flex: ScrollView's own flexGrow 1 wins over the flex shorthand (the columns came out equal) */}
      <ScrollView style={{ flexGrow: 2, flexBasis: 0 }} contentContainerStyle={{ paddingBottom: pad }}>{statements}</ScrollView>
      {/* R80 (7-8in tablet on its side, text 2.0): the panel scrolls too when it is taller than the screen; it ran under the
          navigation bar ("Add your bank details on our payments partner's secure pages" cut off) */}
      <ScrollView style={{ flexGrow: 1, flexBasis: 0 }} contentContainerStyle={{ paddingBottom: pad }}>{account}</ScrollView>
    </View>
  );
}

/** R50: Food sales − Card fees − Refunds − Held for disputes ± Carried from last week = the amount, the same lines
 *  as admin Finance (the R49 card showed an amount beside a larger "earned" one and never said why). */
function Breakdown({ id, lines, currency, total }: { id: string; lines: Line[]; currency: string; total: string }) {
  const { t: tr } = useI18n();
  const { cash } = useFormat();
  const signed = (v: string) => (Number(v) < 0 ? `− ${cash(Math.abs(Number(v)), currency)}` : cash(Number(v), currency));
  const label = (l: Line) => tr(l.code === "total" ? total : `partner.payouts.line.${l.code}`);
  return (
    <View testID={`breakdown-${id}`} style={{ marginTop: space[1], gap: space[1] }}>
      {/* 0% commission: no commission lines to show */}
      {lines.filter((l) => !(l.code.startsWith("commission") && Number(l.amount) === 0)).map((l) => (
        <View key={l.code} testID={`breakdown-${id}-${l.code}`} style={[s.line, l.code === "total" && s.total]}>
          <Text style={[l.code === "total" ? type.label : t.body, { flex: 1 }]}>{label(l)}</Text>
          <Text testID={`breakdown-${id}-${l.code}-amount`} style={[l.code === "total" ? type.label : t.body, num]}>{signed(l.amount)}</Text>
        </View>
      ))}
    </View>
  );
}

const s = StyleSheet.create({
  line: { flexDirection: "row", alignItems: "center", gap: space[2] },
  total: { borderTopWidth: 1, borderTopColor: color.line, paddingTop: space[1], marginTop: space[1] },
  badge: { borderRadius: radius.pill, paddingHorizontal: space[3], paddingVertical: space[1] },
  header: { minHeight: size.thumb, paddingHorizontal: space[6], backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line, justifyContent: "center" },
  panel: { backgroundColor: color.white, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: space[5], gap: space[3] },
  row: { flexDirection: "row", alignItems: "flex-start", gap: space[3], paddingVertical: space[3], borderBottomWidth: 1, borderBottomColor: color.divider },
  carry: { flexDirection: "row", alignItems: "center", gap: space[2], marginTop: space[1], paddingHorizontal: space[3], paddingVertical: space[2], borderRadius: radius.chip,
    backgroundColor: tone.kesarSoft },
});
