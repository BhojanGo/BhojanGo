"""R47: what customers can find, checked on the website as the US and India users (the restaurant's own clock:
Boise, Hyderabad).

* the city page's search and the restaurant page's menu search show only the dishes the menu shows now: never one
  outside its own hours, in a category outside its hours, in a hidden category, hidden, or deleted; a sold-out dish
  shows "Sold out" with no Add. Inside their hours the timed dishes show, with Add.

Each function makes its own dishes and categories ("R47 … <tag>") on the market's restaurant, as its partner over the
API, and deletes them afterwards (pass or fail)."""
from __future__ import annotations

import uuid

from framework import MARKET, T, api, fn, ok, token
from r43 import open_kitchen
from web import restaurant

W = "web"
CITY = "/[country]/[city]"
K = "/[country]/[city]/[kitchen]"
HIDDEN = ("Timed", "Brunchy", "Tucked", "Shy", "Deleted")  # never found while hidden
SHOWN = ("Gone", "Plain")  # Gone: sold out today ("Sold out", no Add)


class Cases:
    """Seven dishes and two categories on the market's restaurant, one per case (the restaurant's clock):
    Plain (shown), Timed (its own hours aren't now), Brunchy (its category "R47 Brunch"'s hours aren't now),
    Tucked (its category "R47 Hidden" is hidden), Gone (sold out today), Shy (hidden), Deleted (deleted)."""

    def __init__(self, market: str) -> None:
        self.tok, self.rid = token(MARKET[market]["partner"]), restaurant(market)["id"]
        self.base = f"/restaurants/{self.rid}"
        self.tag = "Zq" + uuid.uuid4().hex[:5]
        self.price = "9.00" if market == "us" else "150"
        local = api("GET", f"{self.base}/availability")["local_time"]
        self.local, h = local[11:16], int(local[11:13])
        self.later = {"available_from": f"{(h + 2) % 24:02d}:00", "available_until": f"{(h + 3) % 24:02d}:00"}
        self.around = {"available_from": f"{h:02d}:00", "available_until": f"{(h + 1) % 24:02d}:00"}
        self.cats: dict[str, dict] = {}
        self.dishes: dict[str, dict] = {}

    def name(self, k: str) -> str:
        return f"R47 {k} {self.tag}"

    def __enter__(self) -> "Cases":
        try:
            for k in ("Brunch", "Hidden"):
                self.cats[k] = api("POST", f"{self.base}/categories", self.tok, {"name": f"R47 {k} {self.tag}"})
            for k, cat, more in (("Plain", None, {}), ("Timed", None, self.later), ("Brunchy", "Brunch", {}),
                                 ("Tucked", "Hidden", {}), ("Gone", None, {}), ("Shy", None, {}), ("Deleted", None, {})):
                c = self.cats.get(cat) if cat else None
                body = {"name": self.name(k), "price": self.price, "category": c["name"] if c else "R47", **more}
                if c:
                    body["category_id"] = c["id"]
                self.dishes[k] = api("POST", f"{self.base}/menu-items", self.tok, body)
            api("PUT", f"{self.base}/categories/{self.cats['Brunch']['id']}", self.tok, self.later)
            api("PUT", f"{self.base}/categories/{self.cats['Hidden']['id']}", self.tok, {"is_active": False})
            api("PUT", f"{self.base}/menu-items/{self.dishes['Gone']['id']}/sold-out", self.tok, {"sold_out": True})
            api("PUT", f"{self.base}/menu-items/{self.dishes['Shy']['id']}", self.tok, {"is_available": False})
            api("DELETE", f"{self.base}/menu-items/{self.dishes['Deleted']['id']}", self.tok, raw=True)
        except BaseException:
            self.__exit__()
            raise
        return self

    def inside(self) -> None:
        """Timed's and Brunch's hours become the hour around now."""
        api("PUT", f"{self.base}/menu-items/{self.dishes['Timed']['id']}", self.tok, self.around)
        api("PUT", f"{self.base}/categories/{self.cats['Brunch']['id']}", self.tok, self.around)

    def menu(self) -> dict[str, dict]:
        m = api("GET", f"{self.base}/menu")
        return {i["name"]: i for i in [*m["uncategorized_items"], *(x for c in m["categories"] for x in c["items"])] if self.tag in i["name"]}

    def found(self, market: str, q: str | None = None) -> dict[str, dict]:
        to = MARKET[market]["to"]
        r = api("GET", f"/discover/search?q={(q or self.tag).replace(' ', '%20')}&lat={to['lat']}&lng={to['lng']}")
        return {d["name"]: d for d in r["dishes"]}

    def __exit__(self, *_: object) -> None:
        for k, d in self.dishes.items():
            if k != "Deleted":
                api("DELETE", f"{self.base}/menu-items/{d['id']}", self.tok, raw=True)
        for c in self.cats.values():
            api("DELETE", f"{self.base}/categories/{c['id']}", self.tok, raw=True)


def names(c: Cases, ks: tuple[str, ...]) -> list[str]:
    return sorted(c.name(k) for k in ks)


def api_checks(t: T, c: Cases, inside: bool) -> None:
    menu, found = c.menu(), c.found(t.user)
    want = names(c, SHOWN + (("Timed", "Brunchy") if inside else ()))
    ok(sorted(menu) == want, f"the menu API lists {sorted(menu)}, not {want}")
    ok(sorted(found) == want, f"/discover/search finds {sorted(found)}, not {want}")
    ok(found[c.name("Gone")]["sold_out"] is True and not any(d["sold_out"] for n, d in found.items() if n != c.name("Gone")),
       f"sold_out flags: {[(n, d['sold_out']) for n, d in found.items()]}")
    if not inside:
        for k in HIDDEN:  # each by its own full name, too
            ok(c.name(k) not in c.found(t.user, c.name(k)), f"{c.name(k)} found by its name while hidden")


@fn(W, CITY, "dish-search-hidden", kind="filter",
    action="Seven dishes: shown; outside its own hours; in a category outside its hours; in a hidden category; sold out; "
           "hidden; deleted. Search the city page for them; then the timed dish's and the category's hours become now",
    expected="Only the shown dish (with Add) and the sold-out one ('Sold out', no Add); never a hidden one. Inside their "
             "hours the timed dish and the category's dish are found too, with Add",
    verify="UI: the city page's Dishes results; API: GET /discover/search (each hidden dish also by its own name), "
           "GET /restaurants/{id}/menu (the same dishes)")
def _(t: T) -> str:
    with Cases(t.user) as c:
        def ui() -> dict[str, object]:
            p = t.open(f"{t.m['path']}?q={c.tag}#kitchens")
            p.reload(wait_until="networkidle")  # the same URL again (with #kitchens) is only a scroll, not a load
            rows = p.get_by_test_id("dish-hit")
            return {rows.nth(i).locator("b").first.inner_text(): rows.nth(i) for i in range(rows.count())}

        def check(inside: bool) -> None:
            rows = ui()
            want = names(c, SHOWN + (("Timed", "Brunchy") if inside else ()))
            ok(sorted(rows) == want, f"the page shows {sorted(rows)}, not {want}")
            gone = rows[c.name("Gone")]
            ok(gone.get_by_test_id("dish-hit-sold-out").inner_text().strip() == "Sold out", "the sold-out dish doesn't say 'Sold out'")  # type: ignore[attr-defined]
            ok(gone.get_by_test_id("dish-hit-add").count() == 0, "the sold-out dish has an Add button")  # type: ignore[attr-defined]
            for n, row in rows.items():
                if n != c.name("Gone"):
                    ok(row.get_by_role("button", name=f"Add {n}").count() == 1, f"{n} has no Add button")  # type: ignore[attr-defined]
            api_checks(t, c, inside)

        check(False)
        t.shot("outside")
        c.inside()
        check(True)
        t.shot("inside")
        return (f"local {c.local}: found Plain (Add) and Gone ('Sold out', no Add); not Timed, Brunchy, Tucked, Shy, Deleted "
                f"(page, API, each by its name); hours {c.around['available_from']}-{c.around['available_until']}: "
                f"Timed and Brunchy found with Add")


@fn(W, K, "menu-search-hidden", kind="filter",
    action="The same seven dishes; search the restaurant page's menu for them; then the timed dish's and the "
           "category's hours become now",
    expected="Only the shown dish (with Add) and the sold-out one ('Sold out', no Add); inside their hours the timed "
             "dish and the category's dish too, with Add",
    verify="UI: the menu search's dish rows; API: GET /restaurants/{id}/menu")
def _(t: T) -> str:
    from r43 import dish_row

    with Cases(t.user) as c:
        def check(inside: bool) -> None:
            p = open_kitchen(t)
            box = p.get_by_role("searchbox").first
            box.fill(c.tag)
            p.wait_for_timeout(600)
            shown = sorted(x.split(chr(10))[0] for x in p.get_by_role("main").locator("b.text-h3").all_inner_texts())
            want = names(c, SHOWN + (("Timed", "Brunchy") if inside else ()))
            ok(shown == want, f"the menu search shows {shown}, not {want}")
            gone = dish_row(p, c.name("Gone"))
            ok("Sold out" in gone.inner_text(), "the sold-out dish doesn't say 'Sold out'")  # type: ignore[attr-defined]
            ok(gone.get_by_role("button", name=f"Add {c.name('Gone')}").count() == 0, "the sold-out dish has Add")  # type: ignore[attr-defined]
            for n in want:
                if n != c.name("Gone"):
                    ok(dish_row(p, n).get_by_role("button", name=f"Add {n}").count() == 1, f"{n} has no Add")  # type: ignore[attr-defined]
            menu = c.menu()
            ok(sorted(menu) == want, f"the menu API lists {sorted(menu)}")

        check(False)
        t.shot("outside")
        c.inside()
        check(True)
        t.shot("inside")
        return (f"local {c.local}: Plain (Add) and Gone ('Sold out') only; hours {c.around['available_from']}-"
                f"{c.around['available_until']}: Timed and Brunchy too, with Add")
