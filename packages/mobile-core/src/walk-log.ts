// R64: a line for the screen walk's checks ("[truncated] ...", "[api] ..."), outside production only. Android's log keeps every
// console line; an iOS release build keeps only error-level ones (React Native's log threshold), so on iOS the line goes to
// React Native's native log hook at that level (no console.error: that would report a soft exception).
import { Platform } from "react-native";

type Hook = (message: string, level: number) => void;

export function walkLog(message: string): void {
  const hook = (globalThis as { nativeLoggingHook?: Hook }).nativeLoggingHook;
  if (Platform.OS === "ios" && hook) hook(message, 3);
  else console.info(message); // eslint-disable-line no-console
}
