// R62: what a cold start waits on, in the device log (logcat ReactNativeJS, release builds too): one terse line per step,
// "[boot] +<ms since the JavaScript started> <step> <detail>". tools/mobile/cold_start.py keeps these lines of every start
// that never left the splash. Never a token, a phone number or a URL query: step names and short reasons only.
// Pure: no React Native imports (test/boot.test.ts runs it under node --test).

const started = Date.now();

/** How long the splash waits for the stored session to be checked before the app shows what it knows (see session-core). */
export const BOOT_WAIT_MS = 4000;

/** How long the splash waits for the brand fonts before drawing with the system font (ui/fonts.ts). */
export const FONT_WAIT_MS = 3000;

let sink: (line: string) => void = (line) => console.log(line);

/** Tests read the lines instead of the console. */
export function setBootSink(s: (line: string) => void): void {
  sink = s;
}

export function bootLog(step: string, detail?: string | number | null): void {
  sink(`[boot] +${Date.now() - started}ms ${step}${detail === undefined || detail === null || detail === "" ? "" : ` ${detail}`}`);
}

/** A short, token-free reason for a failure: the error's name and the first words of its message. */
export function bootReason(e: unknown): string {
  if (e instanceof Error) return `${e.name}: ${e.message}`.slice(0, 80);
  return String(e).slice(0, 80);
}
