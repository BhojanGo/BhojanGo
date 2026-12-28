// R71: the Android alarm-stream player (modules/alarm-stream/android). Absent on iOS and in older
// builds: `requireOptionalNativeModule` gives null, and lib/alarmSound.ts falls back to expo-audio.
import { requireOptionalNativeModule } from "expo";

export interface AlarmStreamModule {
  /** Start a sound on the alarm stream: "playing", "silenced" (Do Not Disturb: total silence) or "error". */
  start(sound: "ring" | "offline", loop: boolean): "playing" | "silenced" | "error";
  stop(): void;
}

export default requireOptionalNativeModule<AlarmStreamModule>("AlarmStream");
