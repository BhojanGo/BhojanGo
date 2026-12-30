// R60: the QA test link's cart: put these dishes of this restaurant in the bag, one each, with their default choices.
import { defaultPicks, useBag } from "@bhojango/mobile-core";

import { loadMenu } from "./restaurants";

export async function qaFillBag(restaurantId: string, itemIds: string[]): Promise<void> {
  const menu = await loadMenu(restaurantId);
  const bag = useBag.getState();
  bag.clear();
  const dishes = menu.categories.flatMap((c) => c.items);
  for (const id of itemIds) {
    const item = dishes.find((d) => d.id === id);
    if (!item) continue;
    const picks = defaultPicks(item.option_groups);
    const extra = picks.reduce((sum, p) => {
      const option = item.option_groups.find((g) => g.name === p.group)?.options.find((o) => o.name === p.option);
      return sum + Number(option?.price ?? 0);
    }, 0);
    bag.add({ id: menu.restaurant.id, name: menu.restaurant.name, currency: menu.restaurant.currency, country: menu.restaurant.country }, {
      menuItemId: item.id, name: item.name, unitPrice: Number(item.price) + extra, quantity: 1, picks, summary: picks.map((p) => p.option).join(", "),
    });
  }
}
