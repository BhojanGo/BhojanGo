// R61: THE screen container: every screen of the three apps renders inside it (a test fails the build on a route file that
// does not, or on the native SafeAreaView). It pads the phone's system bars (status bar, navigation bar, punch-hole cut-out,
// tablet and landscape side insets) from useSafeAreaInsets(), so content is never under them.
//   <Screen>                  a stack screen or modal: all four edges
//   <Screen tab>              a tab screen: the tab bar zone ends the screen above the navigation bar, so no bottom edge
//   <Screen footer>           a screen that ends with its own sticky bar: the bar pads the navigation inset itself (useStickyBar)
//   <Screen edges={[...]}>    a rail or a band that sits beside another container (the partner kitchen's side rail)
import { type ViewProps } from "react-native";

import { useKeyboardOpen } from "./keyboard-inset";
import { ALL_EDGES, type Edge, withoutBottom } from "./safe-area-pad";
import { SafeAreaView } from "./safe-area";

const NO_BOTTOM: readonly Edge[] = ["top", "left", "right"];

export interface ScreenProps extends ViewProps {
  /** A tab screen: the tab bar's zone is the bottom, so no bottom inset. */
  tab?: boolean;
  /** The screen ends with a sticky bar that pads the navigation inset itself. */
  footer?: boolean;
  /** Only for a container beside another (a side rail): the edges it owns. */
  edges?: readonly Edge[];
}

export function Screen({ tab, footer, edges, ...rest }: ScreenProps) {
  const own = edges ?? (tab || footer ? NO_BOTTOM : ALL_EDGES);
  // R84: with the keyboard up the app root is already padded by all the keyboard covers, the navigation bar's zone included
  // (WithKeyboardInset): the bottom inset again left a blank band over the keyboard, and a 7" tablet on its side kept 62 dp of
  // scroll for the restaurant's call-back note, which sat half under the header.
  return <SafeAreaView {...rest} edges={useKeyboardOpen() ? withoutBottom(own) : own} />;
}
