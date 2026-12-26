// CustomerOutOfArea.html: we don't deliver here yet; leave a number to hear when we do.
import { Text,
  api,
  Button,
  color,
  e164,
  errorMessage,
  Input,
  liveCityNames,
  phoneExample,
  phonePlaceholder,
  Screen,
  space,
  toE164,
  Txt,
  type,
  typePhone,
  unwrap,
  useCountry,
  useI18n, touch, size, measure, useScrollToAnchorOnKeyboard } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useState } from "react";
import { Pressable, ScrollView, View } from "react-native";

import { Icon } from "../lib/icons";
import { outOfAreaPlace } from "../lib/notices";
import { useWhere } from "../lib/where";

export default function OutOfArea() {
  const point = useWhere((s) => s.point);
  const market = useWhere((s) => s.market);
  const { t } = useI18n();
  const { country, countries } = useCountry();
  const cities = liveCityNames(countries); // where we cook now (Markets)
  // The most specific place we know, named only when it is outside every delivery zone
  // (R27: opened by a link, a served neighbourhood was named). Otherwise "your area".
  const place = outOfAreaPlace(point, market);
  const [phone, setPhone] = useState("");
  const { ref: scrollRef, onScrollLayout, anchorRef, relayout } = useScrollToAnchorOnKeyboard();
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function join() {
    if (!point) return;
    setError(null);
    try {
      // The number in the address's country (its Markets phone code) unless typed with "+".
      const phoneCode = countries.find((c) => c.code === point.country)?.phone_code ?? country?.phone_code ?? "+";
      unwrap(await api.core.POST("/api/v1/markets/waitlist", { body: { phone: toE164(phone, point.country) ?? e164(phoneCode, phone), lat: point.lat, lng: point.lng } }));
      setDone(true);
    } catch (e) {
      setError(errorMessage((e as { body?: unknown }).body, t("app.out_of_area.failed")));
    }
  }

  return (
    <Screen testID="out-of-area-screen" style={{ flex: 1, backgroundColor: color.porcelain }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space[2], padding: space[5] }}>
        <Icon name="pin" size={size.icon} stroke={color.peacock} />
        <Text style={type.label}>{place && point ? (point.label || t("app.home.current_location")) : ""}</Text>
      </View>
      <ScrollView ref={scrollRef} onLayout={onScrollLayout} style={{ flex: 1 }} contentContainerStyle={[{ flexGrow: 1, padding: space[5], justifyContent: "center", gap: space[4] }, measure(size.form)]} keyboardShouldPersistTaps="handled">
        <Icon name="map" size={size.avatarLg} stroke={color.peacock} />
        <Txt variant="h1" accessibilityRole="header">
          {place ? t("app.out_of_area.title", { place }) : t("app.out_of_area.title_here")}
        </Txt>
        <Txt style={{ color: color.muted }}>
          {cities.length ? `${t("app.out_of_area.cooking_in", { cities: cities.join(", ") })} ` : ""}{t("app.out_of_area.leave_number")}
        </Txt>
        {done ? (
          <Txt variant="label" style={{ color: color.peacock }}>{place ? t("app.out_of_area.thanks", { place }) : t("app.out_of_area.thanks_here")}</Txt>
        ) : (
          // R66: the field and its button scrolled wholly above the keyboard (on a foldable the field's foot stayed under it)
          <View ref={anchorRef} onLayout={relayout} style={{ gap: space[4] }}>
            <Input label={t("signin.mobile")} keyboardType="phone-pad" value={phone} onChangeText={(v) => setPhone((n) => typePhone(n, v, point?.country))} error={error ?? undefined}
              placeholder={phonePlaceholder(point?.country)} hint={t("common.phone_example", { example: phoneExample(point?.country) })} />
            <Button title={t("app.out_of_area.notify")} size="lg" block disabled={!point || phone.replace(/\D/g, "").length < 8} onPress={join} />
          </View>
        )}
        <Pressable testID="try-another" accessibilityRole="link" onPress={() => router.replace("/home")}
          style={{ minHeight: touch.min, justifyContent: "center", marginTop: space[3] }}>
          <Text style={[type.label, { color: color.peacock, textAlign: "center" }]}>{t("home.try_another")}</Text>
        </Pressable>
      </ScrollView>
    </Screen>
  );
}
