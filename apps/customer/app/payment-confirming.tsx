// R71: a payment still pending after 30 s. Never "declined" until the provider says so: this screen
// says "Still confirming your payment" and keeps asking the server (Razorpay's or Stripe's webhook
// settles it there). Paid: the order opens (and the bag empties); paid then cancelled: the order's
// page says why; failed (the provider said so): the payment-failed screen.
import { Button, color, measure, Screen, size, space, Txt, useBag, useI18n } from "@bhojango/mobile-core";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect } from "react";
import { ActivityIndicator, StyleSheet, View } from "react-native";

import { payOutcome } from "../lib/notices";
import { paymentStatus } from "../lib/pay";
import { confirmPollMs } from "../lib/razorpayCheckout";

export default function PaymentConfirming() {
  const { t } = useI18n();
  const bag = useBag();
  const { orderId, method, provider } = useLocalSearchParams<{ orderId: string; method: "upi" | "card"; provider?: string }>();

  useEffect(() => {
    if (!orderId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const start = Date.now() - 30_000; // the bag already waited 30 s
    const ask = async () => {
      try {
        const s = await paymentStatus(orderId);
        if (!live) return;
        const outcome = payOutcome(s);
        if (outcome === "paid") {
          bag.clear();
          return router.replace(`/order/${orderId}`);
        }
        if (outcome === "cancelled") return router.replace(`/order/${orderId}`);
        if (outcome === "failed") return router.replace({ pathname: "/payment-failed", params: { orderId, method, provider: provider ?? "" } });
      } catch {
        // offline or our servers: keep asking; nothing is said about the payment until it settles
      }
      if (live) timer = setTimeout(() => void ask(), confirmPollMs(Date.now() - start));
    };
    void ask();
    return () => {
      live = false;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderId]);

  return (
    <Screen style={styles.screen}>
      <View style={[styles.sheet, measure(size.content)]}>
        <ActivityIndicator testID="payment-confirming" size="large" color={color.peacock} />
        <Txt variant="h1" accessibilityRole="header" style={{ textAlign: "center" }}>{t("checkout.return_slow_title")}</Txt>
        <Txt style={{ color: color.muted, textAlign: "center" }}>{t("checkout.payment_slow")}</Txt>
        {orderId ? (
          <Button testID="payment-confirming-order" title={t("checkout.view_order")} variant="secondary" block
            onPress={() => router.replace(`/order/${orderId}`)} />
        ) : null}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  screen: { justifyContent: "center", alignItems: "center", padding: space[5] },
  sheet: { gap: space[4], alignItems: "center", width: "100%" },
});
