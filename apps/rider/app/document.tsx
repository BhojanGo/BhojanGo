// Upload a licence or insurance photo for review (from the onboarding checklist).
import { Text, api, ApiError, Screen, touch, type, unwrap, useI18n } from "@bhojango/mobile-core";
import * as ImagePicker from "expo-image-picker";
import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { Icon } from "../lib/icons";
import { night, radius, space, formColumn, ui, size } from "../lib/theme";
import { uploadFile } from "../lib/upload";


export default function Document() {
  const { kind } = useLocalSearchParams<{ kind: "licence" | "insurance" }>();
  const { t } = useI18n();
  const known = kind === "licence" || kind === "insurance";
  const [picked, setPicked] = useState<{ uri: string; mime: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  async function choose(from: "camera" | "library") {
    setMsg(null);
    const perm = from === "camera" ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      setMsg(from === "camera" ? t("rider.document.camera_needed") : t("rider.document.photos_needed"));
      return;
    }
    const r = from === "camera"
      ? await ImagePicker.launchCameraAsync({ quality: 0.7 })
      : await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7 });
    if (!r.canceled && r.assets[0]) setPicked({ uri: r.assets[0].uri, mime: r.assets[0].mimeType ?? "image/jpeg" });
  }

  async function send() {
    if (!picked) return;
    setBusy(true);
    setMsg(null);
    try {
      const key = await uploadFile(picked.uri, picked.mime, "rider_document");
      unwrap(await api.core.POST("/api/v1/riders/me/documents", { body: { kind, file_key: key } }));
      router.back();
    } catch (e) {
      // A TypeError is fetch's "Network request failed": never shown raw.
      setMsg(e instanceof ApiError ? e.message : (!(e instanceof TypeError) && (e as Error).message) || t("rider.upload.failed"));
    } finally {
      setBusy(false);
    }
  }

  // R66: on a tablet on its side the photo box took the height and Take / Choose photo fell below the fold
  const winH = useWindowDimensions().height;
  return (
    <Screen testID="document-screen" style={ui.screen}>
      {/* R59F: the content scrolls and the send button is a footer of its own (its bottom padding clears the system
          navigation bar), so at a large text size nothing runs under the navigation buttons */}
      <ScrollView style={{ flex: 1 }} contentContainerStyle={[formColumn, { padding: space[5], gap: space[4], flexGrow: 1 }]} keyboardShouldPersistTaps="handled">
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <Text accessibilityRole="header" style={[ui.h1, { flex: 1 }]}>{known ? t(`rider.checklist.steps.${kind}`) : t("rider.document.title")}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel={t("common.close")} onPress={() => router.back()} style={styles.close}><Icon name="close" /></Pressable>
      </View>
      <Text style={[ui.body, { color: night.muted }]}>{known ? t(`rider.document.hint_${kind}`) : t("rider.document.hint")}</Text>
      <View style={[styles.preview, { minHeight: Math.min(size.map, Math.round(winH * 0.3)) }]}>
        {picked ? <Image source={{ uri: picked.uri }} style={StyleSheet.absoluteFill} resizeMode="contain" accessibilityLabel={t("rider.document.your_photo")} /> : (
          <>
            <Icon name="document" size={size.iconXl} stroke={night.link} />
            <Text style={ui.muted}>{t("rider.document.no_photo")}</Text>
          </>
        )}
      </View>
      <View style={{ flexDirection: "row", gap: space[3] }}>
        <Pressable accessibilityRole="button" onPress={() => choose("camera")} style={[ui.outline, { flex: 1 }]}>
          <Icon name="camera" size={size.icon} stroke={night.link} />
          <Text style={ui.bold}>{t("rider.document.take")}</Text>
        </Pressable>
        <Pressable accessibilityRole="button" onPress={() => choose("library")} style={[ui.outline, { flex: 1 }]}>
          <Text style={ui.bold}>{t("rider.document.choose")}</Text>
        </Pressable>
      </View>
      {msg ? <Text accessibilityRole="alert" style={[type.small, { color: night.sosText }]}>{msg}</Text> : null}
      <Text style={ui.muted}>{t("rider.document.private")}</Text>
      </ScrollView>
      <Screen edges={["bottom", "right", "left"]} style={{ paddingHorizontal: space[5], paddingTop: space[3], paddingBottom: space[5], backgroundColor: night.ground }}>
      <View style={formColumn}>
      <Pressable accessibilityRole="button" disabled={!picked || busy} onPress={send} style={[ui.cta, { opacity: picked && !busy ? 1 : 0.5 }]}>
        {busy ? <ActivityIndicator color={night.onKesar} /> : null}
        <Text style={ui.ctaText}>{busy ? t("rider.document.sending") : t("rider.document.send")}</Text>
      </Pressable>
      </View>
      </Screen>
    </Screen>
  );
}

const styles = StyleSheet.create({
  close: { width: touch.min, height: touch.min, alignItems: "center", justifyContent: "center" },
  preview: {
    minHeight: size.map, borderRadius: radius.card, borderWidth: 1.5, borderStyle: "dashed", borderColor: night.dashed, backgroundColor: night.map,
    alignItems: "center", justifyContent: "center", gap: space[2], overflow: "hidden",
  },
});
