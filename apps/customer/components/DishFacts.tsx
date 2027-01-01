// R86: what a dish contains, only what the restaurant filled in: veg (where the market marks it) and vegan,
// calories and allergens.
import { Text, color, dishFacts, radius, space, type, useI18n } from "@bhojango/mobile-core";
import { StyleSheet, View } from "react-native";

export function DishFacts({ item }: { item: { is_veg?: boolean | null; is_vegan?: boolean; calories?: number | null; allergens?: string[] } }) {
  const { t } = useI18n();
  const { kcal, vegan, contains } = dishFacts(t, item);
  const veg = !vegan && item.is_veg ? t("common.veg") : null;
  if (!kcal && !vegan && !veg && !contains) return null;
  return (
    <View testID="dish-facts" style={styles.row}>
      {vegan || veg ? <View style={styles.badge}><Text style={[type.caption, { color: color.veg }]}>{vegan ?? veg}</Text></View> : null}
      {kcal ? <Text testID="dish-kcal" style={[type.small, { color: color.muted }]}>{kcal}</Text> : null}
      {contains ? <Text testID="dish-allergens" style={[type.small, { color: color.muted, flexShrink: 1 }]}>{contains}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[2] },
  // R86 (the R86 sweep): room above and below the letters, like the other badges (at text 2.0 the border sat on the caps)
  badge: { borderWidth: 1, borderColor: color.veg, borderRadius: radius.pill, paddingHorizontal: space[2], paddingVertical: space[1] },
});
