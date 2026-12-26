// The kitchen: its photo, rating, offer and who pays, then the menu by section (components/KitchenMenu). R66: from 840 dp
// the menu has the cart beside it (Panes, side end); narrower, the bag bar at the foot as before. Full-bleed: the kitchen
// pads the system bars itself (useSafeAreaInsets in KitchenMenu), over its cover.
import { color, Panes, size, useWindowClass } from "@bhojango/mobile-core";
import { useLocalSearchParams } from "expo-router";

import { CartPane } from "../../components/CartPane";
import { KitchenMenu } from "../../components/KitchenMenu";

export default function RestaurantScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const cls = useWindowClass();
  if (cls !== "expanded") return <KitchenMenu id={id} />;
  return <Panes side="end" listWidth={size.pane} divider={color.line} list={<KitchenMenu id={id} withCart />} detail={<CartPane restaurantId={id} />} />;
}
