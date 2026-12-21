// R59 (item 4): the sign-in country follows where the phone is, but only when location was already allowed
// (never asked on the sign-in screen). Imported by sign-in.tsx for its effect.
import { setSignInPositionProvider } from "@bhojango/mobile-core";
import * as Location from "expo-location";

setSignInPositionProvider(async () => {
  const perm = await Location.getForegroundPermissionsAsync();
  if (perm.status !== "granted") return null;
  const last = await Location.getLastKnownPositionAsync({ maxAge: 24 * 60 * 60_000 });
  return last ? { lat: last.coords.latitude, lng: last.coords.longitude } : null;
});
