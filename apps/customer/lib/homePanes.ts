// R80: when the home splits into the restaurant list and the tapped restaurant's menu. Pure (node --test: test/homePanes.test.ts).

/** A phone's width (dp): the menu pane is never narrower (FLUID.minWidth in @bhojango/mobile-core). */
export const MENU_PANE_MIN = 360;
/** The menu's share of a medium window beside the rail (home.tsx: the list takes the rest). */
export const MENU_SHARE = 0.55;

/**
 * Two panes on an expanded window; on a medium one only when the menu's share beside the rail is at least a phone's width
 * and the text is not large (R67: at 1.5x+ the list pane was a few words wide). A 7" tablet upright (600 dp) gave the menu
 * 286 dp: dish descriptions broke a few letters a line. There a tap opens the restaurant's full page instead.
 */
export function homePanes(cls: "compact" | "medium" | "expanded", width: number, rail: number, dense: boolean): boolean {
  if (cls === "expanded") return true;
  if (cls !== "medium" || dense) return false;
  return Math.floor((width - rail) * MENU_SHARE) >= MENU_PANE_MIN;
}
