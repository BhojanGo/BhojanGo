// R64: a phone shows only its own wallet. The market lists every way to pay (Apple Pay and Google Pay run on cards); an iPhone
// showed "Google Pay" and an Android phone would have shown "Apple Pay".
const OTHER: Record<string, string> = { ios: "google_pay", android: "apple_pay" };

export function methodsForPlatform(methods: readonly string[], os: string): string[] {
  const other = OTHER[os];
  return methods.filter((m) => m !== other);
}
