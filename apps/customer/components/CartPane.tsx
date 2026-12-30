// R66: the cart beside the menu on a tablet on its side: what is in it, the total, and the one button on to checkout.
import { Text, Button, color, radius, space, Txt, type, useBag, useCountry, useI18n, num } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

export function CartPane({ restaurantId }: { restaurantId: string }) {
  const { t, money } = useI18n();
  const bag = useBag();
  const { top, bottom } = useSafeAreaInsets();
  const mine = bag.restaurantId === restaurantId ? bag.lines : [];
  const count = mine.reduce((n, l) => n + l.quantity, 0);
  const total = mine.reduce((n, l) => n + l.unitPrice * l.quantity, 0);
  const { country } = useCountry();
  // R80: the restaurant's currency (the bag keeps it), not the phone's or account's country
  const currency = bag.currency || country?.currency;
  return (
    <View testID="cart-pane" style={{ flex: 1, backgroundColor: color.white, paddingTop: top }}>
      <Txt variant="h2" accessibilityRole="header" style={{ padding: space[5] }}>{t("kitchen.your_bag")}</Txt>
      <ScrollView contentContainerStyle={{ paddingHorizontal: space[5], gap: space[3], paddingBottom: space[4] }}>
        {mine.length === 0 ? <Txt testID="cart-empty" variant="small" style={{ color: color.muted }}>{t("checkout.empty_title")}</Txt> : null}
        {mine.map((l) => (
          <View key={l.key} style={{ flexDirection: "row", gap: space[3], alignItems: "flex-start" }}>
            <Text style={[type.small, { flex: 1 }]}>
              {l.quantity > 1 ? `${l.quantity} × ` : ""}{l.name}
              {l.summary ? <Text style={{ color: color.muted }}> · {l.summary}</Text> : null}
            </Text>
            <Text style={[type.small, num]}>{money(l.unitPrice * l.quantity, currency)}</Text>
          </View>
        ))}
      </ScrollView>
      {count > 0 ? (
        <View style={{ padding: space[5], paddingBottom: space[5] + bottom, gap: space[3], borderTopWidth: 1, borderTopColor: color.line, borderRadius: radius.card }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space[3] }}>
            <Text style={type.label}>{t("common.bag_count", { count })}</Text>
            <Text testID="cart-total" style={[type.h3, num, { color: color.kohl }]}>{money(total, currency)}</Text>
          </View>
          <Button testID="view-bag" title={t("kitchen.view_bag")} size="lg" block onPress={() => router.push("/bag")} />
        </View>
      ) : null}
    </View>
  );
}
