// Account and legal (R19, app store review): the country's Privacy policy and Terms
// on the website, and deleting the account (the kitchen closes and leaves BhojanGo;
// the server waits while a payout is still owed or orders are on their way).
// Reached from Help and settings, and from the application screen.
import { Text, DeleteAccount, LegalLinks, Screen, space, type, useI18n, useSession, size, touch } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";

import { useKitchen } from "../lib/data";
import { color, Icon, radius, t } from "../lib/ui";

export default function Account() {
  const { t: tr } = useI18n();
  const user = useSession((s) => s.user);
  return (
    <Screen testID="account-screen" style={{ flex: 1, backgroundColor: color.porcelain }}>
      <View style={s.header}>
        <Pressable testID="account-back" accessibilityRole="button" accessibilityLabel={tr("common.back")} onPress={() => router.back()} style={s.back}>
          <Icon name="back" />
        </Pressable>
        <Text accessibilityRole="header" style={t.h1}>{tr("partner.account.title")}</Text>
      </View>
      <ScrollView contentContainerStyle={{ padding: space[4], gap: space[4], width: "100%", maxWidth: size.content, alignSelf: "center" }}>
        <View testID="legal-section" style={s.panel}>
          <Text accessibilityRole="header" style={type.h3}>{tr("account.legal.title")}</Text>
          <LegalLinks country={user?.country} />
        </View>
        <View testID="delete-section" style={s.panel}>
          <Text accessibilityRole="header" style={type.h3}>{tr("partner.account.delete")}</Text>
          <DeleteAccount body={tr("account.delete.kitchen_body")} note={tr("account.delete.kitchen_note")}
            onDeleted={() => { useKitchen.setState({ kitchens: null, kitchen: null }); router.replace("/sign-in"); }} />
        </View>
      </ScrollView>
    </Screen>
  );
}

const s = StyleSheet.create({
  header: {
    minHeight: size.thumb, paddingHorizontal: space[4], backgroundColor: color.white, borderBottomWidth: 1, borderBottomColor: color.line,
    flexDirection: "row", alignItems: "center", gap: space[2],
  },
  back: { width: touch.min, height: touch.min, alignItems: "center", justifyContent: "center" },
  panel: { backgroundColor: color.white, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: space[5], gap: space[3] },
});
