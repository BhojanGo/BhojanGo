// R71: which way the kitchen's new-order ring and offline alarm play.
// Android with the native alarm-stream module (modules/alarm-stream): on the ALARM stream, so it is loud
// with the media volume down, and Android mutes it itself when Do Not Disturb blocks alarms; under total
// silence the module doesn't play. Without the module (iOS, an older build) or if it errors: expo-audio, as before.
import type { AlarmStreamModule } from "../modules/alarm-stream";

export type StartResult = "playing" | "silenced" | "error";
export type SoundPath = "alarm-stream" | "media";

/** The first thing to try: the alarm stream when the native module is there, else the media player. */
export function firstPath(native: Pick<AlarmStreamModule, "start"> | null | undefined): SoundPath {
  return native ? "alarm-stream" : "media";
}

/** After the alarm-stream try: "silenced" stays silent (the restaurant chose that); only an error falls back to media. */
export function afterStart(result: StartResult): SoundPath | "none" {
  if (result === "playing" || result === "silenced") return "none";
  return "media";
}

/** True when the alarm stream took the sound (nothing more to play); false: play it on the media player. */
export function playOnAlarmStream(native: AlarmStreamModule | null | undefined, sound: "ring" | "offline", loop: boolean): boolean {
  if (firstPath(native) !== "alarm-stream") return false;
  let result: StartResult;
  try {
    result = native!.start(sound, loop);
  } catch {
    result = "error";
  }
  return afterStart(result) === "none";
}

export function stopAlarmStream(native: AlarmStreamModule | null | undefined): void {
  try {
    native?.stop();
  } catch {
    // nothing to stop
  }
}
