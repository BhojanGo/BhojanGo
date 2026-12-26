// A partner with several kitchens picks the one this tablet runs (remembered).
// R55 (the r54 review): sorted A–Z (in the tablet's language) with a search box, so a partner with many restaurants
// finds theirs without scrolling.
import { Text, field, Screen, space, useI18n, size, touch } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useMemo, useState } from "react";
import { Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";

import { useKitchen } from "../lib/data";
import { color, Icon, Mark, radius, t } from "../lib/ui";

/** Case and accent blind ("Café" matches "cafe"). */
const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLocaleLowerCase();

export default function Kitchens() {
  const { kitchens, choose } = useKitchen();
  const { t: tr, language } = useI18n();
  const [q, setQ] = useState("");
  const sorted = useMemo(
    () => [...(kitchens ?? [])].sort((a, b) => a.name.localeCompare(b.name, language, { sensitivity: "base" })),
    [kitchens, language],
  );
  const needle = fold(q.trim());
  const shown = needle ? sorted.filter((k) => fold(`${k.name} ${k.city ?? ""}`).includes(needle)) : sorted;
  return (
    <Screen testID="kitchens-screen" style={{ flex: 1, alignItems: "center", backgroundColor: color.porcelain }}>
      <View style={{ width: "100%", maxWidth: size.content, flex: 1, paddingTop: space[12], paddingHorizontal: space[6], gap: space[4] }}>
        <Mark />
        <Text accessibilityRole="header" style={t.big}>{tr("partner.kitchens.title")}</Text>
        <Text style={t.muted}>{tr("partner.kitchens.sub")}</Text>
        <TextInput testID="kitchens-search" accessibilityLabel={tr("partner.kitchens.search")} placeholder={tr("partner.kitchens.search")}
          placeholderTextColor={color.muted} value={q} onChangeText={setQ} autoCorrect={false} clearButtonMode="while-editing"
          style={[field.body, s.search]} />
        <ScrollView contentContainerStyle={{ gap: space[3], paddingVertical: space[2] }} keyboardShouldPersistTaps="handled">
          {shown.map((k) => (
            <Pressable key={k.id} testID={`kitchen-${k.id}`} accessibilityRole="button" accessibilityLabel={k.name}
              onPress={async () => { await choose(k); router.replace(k.status === "active" ? "/orders" : "/apply"); }} style={s.row}>
              <View style={{ flex: 1 }}>
                <Text style={t.title}>{k.name}</Text>
                <Text style={t.muted}>{[k.city, k.status === "active" ? tr("partner.kitchens.live") : tr("partner.kitchens.applying")].filter(Boolean).join(" · ")}</Text>
              </View>
              <Icon name="chevron" size={size.iconSm} />
            </Pressable>
          ))}
          {needle && !shown.length ? <Text testID="kitchens-none" style={t.muted}>{tr("partner.kitchens.none", { q: q.trim() })}</Text> : null}
        </ScrollView>
      </View>
    </Screen>
  );
}

const s = StyleSheet.create({
  row: {
    flexDirection: "row", alignItems: "center", padding: space[5], borderRadius: radius.card, backgroundColor: color.white,
    borderWidth: 1, borderColor: color.line,
  },
  search: {
    minHeight: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.line, backgroundColor: color.white, paddingHorizontal: space[5],
  },
});
