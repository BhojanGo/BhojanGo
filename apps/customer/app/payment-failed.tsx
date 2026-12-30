// CustomerPaymentFailed.html: not charged, price still held, try again.
// R27: one message only. The provider's words on a failed retry replace ours (not a
// second line), and a status that doesn't load (or no order: opened by a link) shows
// no load error, only the way back to the bag (and "Try again" when there is an order).
import { Text,
  appEnv, Button, color, errorMessage, num, radius, Screen, Sheet, space, textFont, Txt, type, useI18n, size, measure, serverNow } from "@bhojango/mobile-core";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";

import { Icon } from "../lib/icons";
import { payFailedLine, payOutcome } from "../lib/notices";
import { paymentStatus, payWithRazorpay, payWithStripe, startPayment, waitForPayment, type PayOutcome, type PayStatus } from "../lib/pay";

export default function PaymentFailed() {
  const { bill, t } = useI18n();
  const { orderId, method, provider, reason } = useLocalSearchParams<{ orderId: string; method: "upi" | "card"; provider?: string; reason?: string }>();
  const [status, setStatus] = useState<PayStatus | null>(null);
  /** The payment's status didn't load (offline, our servers): Retry, not a "0:00 left" timer. */
  const [failure, setFailure] = useState<unknown>(null);
  const [now, setNow] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sheet, setSheet] = useState<"upi" | "card" | null>(null);

  const loadStatus = () => (orderId ? paymentStatus(orderId).then((s) => {
    // settled after the bag stopped waiting: paid, or paid then cancelled and refunded (the order's page says why)
    if (payOutcome(s) === "paid" || payOutcome(s) === "cancelled") return router.replace(`/order/${orderId}`);
    setStatus(s);
    setFailure(null);
  }, setFailure) : Promise.resolve());
  useEffect(() => {
    void loadStatus();
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderId]);

  const left = status?.price_held_until ? Math.max(0, Math.floor((new Date(status.price_held_until).getTime() - serverNow(now)) / 1000)) : 0; // R80: server clock
  const total = status ? bill(status.amount / 100, status.currency) : "";

  /** What a retry settled to; R71: still pending is "Still confirming", never a second "declined". */
  function afterRetry(s: PayStatus) {
    const o = payOutcome(s);
    if (o === "paid" || o === "cancelled") router.replace(`/order/${orderId}`);
    else if (o === "pending") router.replace({ pathname: "/payment-confirming", params: { orderId, method, provider: provider ?? "" } });
    else setStatus(s);
  }

  async function retry(with_: "upi" | "card", outcome: PayOutcome) {
    setSheet(null);
    setBusy(true);
    setError(null);
    try {
      await startPayment(orderId, with_, outcome);
      const s = await waitForPayment(orderId);
      afterRetry(s);
    } catch (e) {
      setError(errorMessage((e as { body?: unknown }).body));
    } finally {
      setBusy(false);
    }
  }

  /** Stripe (US): PaymentSheet again, for a new attempt on the same order. */
  async function retryStripe() {
    setBusy(true);
    setError(null);
    try {
      const r = await payWithStripe(orderId, "card");
      if (r.kind === "paid") {
        const s = await waitForPayment(orderId);
        afterRetry(s);
      } else if (r.kind === "failed") setError(r.message);
      else if (r.kind === "unavailable") setError(t("checkout.stripe_update_app"));
    } catch (e) {
      setError(errorMessage((e as { body?: unknown }).body));
    } finally {
      setBusy(false);
    }
  }
  /** R71: Razorpay Checkout again, for a new attempt on the same order; the webhook settles it. */
  async function retryRazorpay() {
    setBusy(true);
    setError(null);
    try {
      const r = await payWithRazorpay(orderId, method);
      if (r.kind === "done") afterRetry(await waitForPayment(orderId));
      else if (r.kind === "cancelled") {
        const s = await waitForPayment(orderId, 0);
        if (payOutcome(s) !== "pending" && payOutcome(s) !== "failed") afterRetry(s);
      } else if (r.kind === "unavailable") setError(t("checkout.update_app_to_pay"));
      else if (r.message) setError(r.message);
    } catch (e) {
      setError(errorMessage((e as { body?: unknown }).body));
    } finally {
      setBusy(false);
    }
  }
  const line = payFailedLine({ error, reason, method, provider });
  const stripe = provider === "stripe";
  const razorpay = provider === "razorpay";
  const live = stripe || razorpay; // the provider's own sheet already offers every way to pay
  // R19: the test sheet never opens in production; there, a non-Stripe retry goes back to the bag.
  const testSheet = !live && appEnv() !== "production";

  return (
    <Screen style={styles.screen}>
      <View style={[styles.sheet, measure(size.content)]}>
        <View style={styles.icon}><Icon name="alert" size={size.iconLg} stroke={color.chili} /></View>
        <Txt variant="h1" accessibilityRole="header">{t("app.payment_failed.title")}</Txt>
        <Txt testID="payment-failed-message" style={{ color: color.muted }}>
          {"text" in line ? line.text : t(line.key)}{" "}
          <Text style={[textFont("700"), { color: color.kohl }]}>{t("app.payment_failed.not_charged")}</Text>
        </Txt>
        {status ? (
          <View style={styles.held}>
            <Text style={type.small}>{t("app.payment_failed.held")}</Text>
            <Text style={[type.label, num]}>
              {t("app.payment_failed.left", { total, time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` })}
            </Text>
          </View>
        ) : null}
        {status && left > 0 && status.can_retry !== false && (live || testSheet) ? (
          <View style={{ gap: space[2] }}>
            <Button title={razorpay ? t("common.retry") : method === "upi" ? t("app.payment_failed.try_upi") : t("app.payment_failed.try_card")} size="lg" block loading={busy}
              onPress={() => (stripe ? void retryStripe() : razorpay ? void retryRazorpay() : setSheet(method))} />
            {/* Stripe's sheet already offers every way to pay (cards, Google Pay) */}
            {live ? null : (
              <Button title={t("app.payment_failed.another_way")} variant="secondary" block disabled={busy} onPress={() => setSheet(method === "upi" ? "card" : "upi")} />
            )}
          </View>
        ) : status || failure || !orderId ? (
          <View style={{ gap: space[2] }}>
            <Button title={t("app.payment_failed.back_to_bag")} size="lg" block onPress={() => router.replace("/bag")} />
            {/* the price and timer didn't load: try again quietly, no second message */}
            {failure && orderId ? <Button testID="payment-failed-reload" title={t("common.retry")} variant="secondary" block onPress={() => void loadStatus()} /> : null}
          </View>
        ) : null}
      </View>
      <Sheet visible={sheet != null && testSheet} onClose={() => setSheet(null)} title={sheet === "card" ? t("app.payment_failed.sheet_card") : t("app.payment_failed.sheet_upi")}
        footer={
          <View style={{ gap: space[2] }}>
            <Button title={t("app.payment_failed.approve", { total })} size="lg" block onPress={() => sheet && retry(sheet, "approve")} />
            <Button title={t("app.payment_failed.decline")} variant="secondary" block onPress={() => sheet && retry(sheet, "decline")} />
          </View>
        }>
        <Txt variant="small" style={{ color: color.muted }}>{t("app.payment_failed.test_note")}</Txt>
      </Sheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.porcelain, justifyContent: "flex-end" },
  sheet: { backgroundColor: color.white, borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet, padding: space[6], gap: space[4] },
  icon: { width: size.avatarLg, height: size.avatarLg, borderRadius: radius.pill, backgroundColor: color.chiliTint, alignItems: "center", justifyContent: "center" },
  held: { flexDirection: "row", justifyContent: "space-between", padding: space[4], borderRadius: radius.card, backgroundColor: color.porcelain },
});
