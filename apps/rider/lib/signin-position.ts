// R59 (item 4): the sign-in country follows where the phone is, but only when location was already allowed
// (never asked on the sign-in screen). R59G: a signed-out phone has no cached fix, so when there is none the position is read
// once (low accuracy, 5 s at most). Imported by sign-in.tsx for its effect.
import { setSignInPositionProvider } from "@bhojango/mobile-core";
import * as Location from "expo-location";

setSignInPositionProvider(async () => {
  const perm = await Location.getForegroundPermissionsAsync();
  if (perm.status !== "granted") return null;
  const last = await Location.getLastKnownPositionAsync({ maxAge: 24 * 60 * 60_000 });
  if (last) return { lat: last.coords.latitude, lng: last.coords.longitude };
  const now = await Promise.race([
    Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Low }),
    new Promise<null>((resolve) => setTimeout(() => resolve(null), 5000)),
  ]);
  return now ? { lat: now.coords.latitude, lng: now.coords.longitude } : null;
});
