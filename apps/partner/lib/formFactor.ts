// Phone or tablet, portrait or landscape: pure rules (no React Native) so
// `node --test` can check them (test/formFactor.test.ts). lib/layout.ts applies
// them: the screen lock at start. The layout breakpoints are the shared window classes (lib/layout.ts).

export type Size = { width: number; height: number };
export type FormFactor = "phone" | "tablet";

/** Android's own line between phones and tablets: the shortest side under 600 dp is a phone. */
export const PHONE_MAX_DP = 600;

/** The device, from the whole screen (not the window: split-screen must not turn a tablet into a phone). */
export function formFactor(screen: Size): FormFactor {
  return Math.min(screen.width, screen.height) < PHONE_MAX_DP ? "phone" : "tablet";
}

/**
 * Phones are held upright. A kitchen tablet turns freely (R27): sideways on the counter
 * (PartnerOrders.html, 1194 × 834) or upright on a stand. Locking a tablet to landscape made
 * Android letterbox the app into a small sideways window on a tablet held upright.
 */
export function lockFor(screen: Size): "portrait" | "free" {
  return formFactor(screen) === "phone" ? "portrait" : "free";
}

/** Taller than wide: a tablet upright (or a phone). The board shows one column at a time. */
export function isPortrait(window: Size): boolean {
  return window.height > window.width;
}
