// One order's receipt (the website's Receipt): the kitchen and when, the items
// with their options, the full fair bill with who gets what (tax included),
// the total, how it was paid and where it went; the PDF (a tax invoice where
// the bill carries GST) through the share sheet, order again, track, rate a
// delivered order, report a problem. Money in the order's currency.
import { Text, addressLine, ApiError, Button, color, errorMessage, FairBill, inZone, num, radius, receiptRefunds, reorderToBag, measure, Screen, space, type, useBag, useCountry, useI18n } from "@bhojango/mobile-core";
import { router, useLocalSearchParams } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { ScrollView, View } from "react-native";

import {
  billLines, getBill, getOrder, isActive, itemOptions, orderCode, payLabel, reorder, shareReceipt, statusLabel,
  type Bill, type Order, type OrderItem,
} from "../../../lib/account";
import { RateOrder } from "../../../lib/account-rating";
import { ScreenBar, Section, Status, ui } from "../../../lib/account-ui";
import { okToReplaceBag } from "../../../lib/newBag";

/** The receipt of a past order. `embedded`: the detail pane beside the orders list (no back bar, no screen padding). */
export function ReceiptView({ id, embedded = false }: { id: string; embedded?: boolean }) {
  const Shell = (embedded ? View : Screen) as typeof Screen;
  const { t, bill: paise, date, time } = useI18n();
  const { countries } = useCountry();
  const [data, setData] = useState<{ order: Order; bill: Bill | null } | null | "error">(null);
  const [busy, setBusy] = useState<"pdf" | "again" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [missing, setMissing] = useState<{ notes: string[]; added: boolean } | null>(null);

  const load = useCallback(() => {
    Promise.all([getOrder(id), getBill(id)])
      .then(([order, bill]) => setData({ order, bill }))
      .catch(() => setData("error"));
  }, [id]);
  useEffect(load, [load]);

  const code = orderCode(id);
  if (data === null || data === "error") {
    return (
      <Shell style={ui.screen}>
        {embedded ? null : <ScreenBar title={code} fallback="/orders" />}
        <View style={{ padding: space[5] }}>
          <Status loading={data === null} error={data === "error" ? t("account.receipt.not_found") : null} onRetry={() => { setData(null); load(); }} />
        </View>
      </Shell>
    );
  }

  const { order, bill } = data;
  const at = order.placed_at ?? order.created_at;
  const tz = inZone(order.time_zone); // every time here is the order's city's, never the phone's
  const delivered = order.status === "delivered" && order.actual_delivery_time ? order.actual_delivery_time : null;
  const minutes = delivered ? Math.max(1, Math.round((new Date(delivered).getTime() - new Date(at).getTime()) / 60000)) : 0;
  const active = isActive(order.status);
  const cancelled = order.status === "cancelled";
  const gst = (bill?.lines ?? []).some((l) => /\bGST\b/i.test(l.label)); // the bill says which: a GST bill gets a tax invoice
  const items = (order.items ?? []) as OrderItem[];
  const addr = (order.delivery_address ?? {}) as { label?: string; street?: string; city?: string };
  const pdfTitle = gst ? t("account.receipt.tax_invoice") : t("account.receipt.receipt_pdf");
  // R27: refunds ("Refunded 4.51 · missing item") and what was paid after them; a cancelled order refunded in full has a receipt too
  const back = bill ? receiptRefunds(bill, cancelled) : { refunds: [], refunded: 0, paid: 0 };
  const hasReceipt = !cancelled || back.refunds.length > 0;

  async function pdf() {
    setBusy("pdf");
    setProblem(null);
    try {
      await shareReceipt(order.id, pdfTitle);
    } catch {
      setProblem(t("account.receipt.download_failed"));
    } finally {
      setBusy(null);
    }
  }

  async function again() {
    setBusy("again");
    setProblem(null);
    setMissing(null);
    try {
      // R27: the same items, options and quantities; what's sold out or no longer offered is named (packages/ui reorder.js)
      const { restaurant, lines, notes } = reorderToBag(await reorder(order.id));
      if (lines.length) {
        if (!(await okToReplaceBag(restaurant.id, t))) return; // R28: asks before clearing another kitchen's bag
        const bag = useBag.getState();
        bag.clear();
        for (const line of lines) bag.add({ id: restaurant.id, name: restaurant.name }, line);
      }
      if (!notes.length && lines.length) router.push("/bag");
      else setMissing({ notes: notes.map((n) => t(n.key, n.values)), added: lines.length > 0 });
    } catch (e) {
      // R27: say why when the API says (a refused request), not only "couldn't add"; anything else is logged for Metro
      if (!(e instanceof ApiError)) console.warn("order_again_failed", e);
      setProblem(e instanceof ApiError && e.status < 500 ? errorMessage(e.body, t("account.receipt.reorder_failed")) : t("account.receipt.reorder_failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Shell style={ui.screen}>
      {embedded ? null : <ScreenBar title={code} fallback="/orders" testID="receipt-title" />}
      <ScrollView testID="receipt" contentContainerStyle={[ui.scroll, embedded ? null : measure()]}>
        <View accessible accessibilityLabel={t("account.receipt.label", { code })} style={{ gap: space[1] }}>
          <Text accessibilityRole="header" style={[type.h2, { color: color.kohl }]}>{order.restaurant_name}</Text>
          <Text testID="receipt-status" style={ui.muted}>
            {delivered
              ? t("account.receipt.delivered_line", { date: date(delivered, tz), time: time(delivered, tz), minutes, code })
              : t("account.receipt.status_line", { status: statusLabel(t, order.status, order.fulfillment), date: date(at, tz), time: time(at, tz), code })}
          </Text>
        </View>

        <View style={{ gap: space[2] }}>
          {active ? <Button testID="track-order" title={t("account.receipt.track")} block onPress={() => router.push(`/order/${order.id}`)} /> : null}
          {!active ? (
            <Button testID="order-again" title={busy === "again" ? t("account.receipt.adding") : t("account.receipt.order_again")} block
              loading={busy === "again"} disabled={busy !== null} onPress={again} />
          ) : null}
          {hasReceipt ? (
            <Button testID="receipt-pdf" title={busy === "pdf" ? t("account.receipt.downloading") : pdfTitle} variant="secondary" block
              loading={busy === "pdf"} disabled={busy !== null} onPress={pdf} />
          ) : null}
          {!cancelled ? (
            <Button testID="receipt-report" title={t("account.receipt.report")} variant="secondary" block onPress={() => router.push(`/report/${order.id}`)} />
          ) : null}
          {problem ? <Text accessibilityRole="alert" style={ui.error}>{problem}</Text> : null}
          {missing ? (
            <View accessibilityRole="alert" style={{ backgroundColor: color.plate, borderRadius: radius.card, padding: space[4], gap: space[2] }}>
              {missing.notes.map((n) => <Text key={n} style={[type.body, { color: color.kohl }]}>{n}</Text>)}
              <Text testID="reorder-result" style={[type.label, { color: color.kohl }]}>
                {missing.added ? t("account.receipt.reorder.rest_added") : t("account.receipt.none_available")}
              </Text>
              {missing.added ? <Button title={t("account.receipt.continue_checkout")} variant="ghost" onPress={() => router.push("/bag")} /> : null}
            </View>
          ) : null}
        </View>

        {order.status === "delivered" ? <RateOrder key={order.id} order={order} /> : null}

        <Section title={t("account.receipt.items")} testID="receipt-items">
          {items.map((i, n) => {
            const opts = itemOptions(i);
            const line = i.total ?? (i.unit_price != null ? i.unit_price * (i.quantity ?? 1) : null);
            return (
              <View key={`${i.menu_item_id}-${n}`} style={{ flexDirection: "row", justifyContent: "space-between", gap: space[3] }}>
                <Text style={[type.body, { flex: 1, color: color.kohl }]}>
                  {i.quantity ?? 1} × {i.name}
                  {opts ? <Text style={{ color: color.muted }}> · {opts}</Text> : null}
                </Text>
                {line != null ? <Text style={[type.label, num, { color: color.kohl }]}>{paise(line, order.currency)}</Text> : null}
              </View>
            );
          })}
        </Section>

        <View testID="receipt-bill" style={{ gap: space[2] }}>
          {bill ? (
            <FairBill lines={billLines(t, bill)} currency={bill.currency}
              totalLabel={cancelled || back.refunds.length ? t("account.receipt.total") : t("account.receipt.you_paid")} />
          ) : (
            <Section title={t("account.receipt.fair_bill")}>
              <Text style={ui.muted}>{t("account.receipt.no_bill")}</Text>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={[type.h3, { color: color.kohl }]}>{t("account.receipt.total")}</Text>
                <Text style={[type.h3, num, { color: color.kohl }]}>{paise(order.total, order.currency)}</Text>
              </View>
            </Section>
          )}
          {bill && back.refunds.length ? (
            <View testID="receipt-refunds" style={{ gap: space[2] }}>
              {back.refunds.map((r, n) => (
                <View key={n} style={{ flexDirection: "row", justifyContent: "space-between", gap: space[3] }}>
                  <Text style={[type.body, { flex: 1, color: color.kohl }]}>
                    {t("account.receipt.refund_line", { amount: paise(r.amount, bill.currency), reason: t(`account.receipt.refund_reason.${r.reason}`) })}
                  </Text>
                  <Text style={[type.label, num, { color: color.kohl }]}>{paise(-r.amount, bill.currency)}</Text>
                </View>
              ))}
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={[type.h3, { color: color.kohl }]}>{t("account.receipt.total_paid")}</Text>
                <Text testID="receipt-total-paid" style={[type.h3, num, { color: color.kohl }]}>{paise(back.paid, bill.currency)}</Text>
              </View>
            </View>
          ) : null}
          {!cancelled && order.placed_at ? (
            <Text testID="receipt-time" style={ui.small}>{t("account.receipt.paid_with", { method: payLabel(t, order.payment_method), date: date(order.placed_at, tz), time: time(order.placed_at, tz) })}</Text>
          ) : null}
          {(() => {
            // R15: who operates BhojanGo in the order's country (Markets), never a name in code.
            const operator = countries.find((c) => c.currency === order.currency)?.legal?.name;
            return operator ? <Text testID="receipt-operator" style={ui.small}>{t("common.operated_by", { name: operator })}</Text> : null;
          })()}
        </View>

        {addr.street || addr.label ? (
          <Section title={delivered ? t("account.receipt.delivered_to") : t("account.receipt.deliver_to")}>
            <Text style={ui.muted}>{addressLine(addr.label, addr.street, addr.city)}</Text>
          </Section>
        ) : null}
      </ScrollView>
    </Shell>
  );
}

export default function Receipt() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <ReceiptView id={id} />;
}
