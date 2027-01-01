"""R86: a restaurant's menu from a CSV or Excel file.

One row per dish; more rows that repeat the dish's name add options to it. ``read`` turns the file into rows,
``plan`` checks them against the menu and says what would happen (writing nothing), ``apply`` does it. Dishes are
matched by name (any case) among the restaurant's dishes that aren't deleted, so importing the same file again
changes nothing. A column left empty keeps what an existing dish already has.

Every row error has a ``code`` and ``params`` the apps word in their language, and the English ``message``.
"""
import csv
import io
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.catalog.models.menu import MenuCategory, MenuItem
from core_api.modules.catalog.models.options import MenuItemOptionGroup, OptionGroup
from core_api.modules.catalog.models.restaurant import Restaurant
from core_api.modules.catalog.service import menu as svc
from core_api.modules.catalog.service import menu_edit as edit
from shared.auth import CurrentUser

MAX_BYTES = 1024 * 1024
MAX_UNPACKED = 20 * MAX_BYTES  # an .xlsx is a zip: what it unpacks to
MAX_ROWS = 1000

COLUMNS = ("category", "dish", "description", "price", "calories", "veg", "vegan", "spice", "allergens", "available",
           "prep_minutes", "option_group", "option_required", "option_min", "option_max", "option_name", "option_price")
REQUIRED_COLUMNS = ("dish", "price")
DISH_COLUMNS = COLUMNS[:11]
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0"}

# The allergens the apps have names for; anything else is kept as written.
ALLERGENS = ("gluten", "milk", "egg", "peanut", "tree_nut", "soy", "fish", "shellfish", "sesame", "mustard")
_ALIASES = {"dairy": "milk", "eggs": "egg", "peanuts": "peanut", "tree nut": "tree_nut", "tree nuts": "tree_nut",
            "nuts": "tree_nut", "soya": "soy", "wheat": "gluten"}

# The template: a header and two dishes (one with two option lines). Prices are whole so they're valid in every currency.
EXAMPLE = (
    ("Mains", "Example rice bowl", "A dish with no options. Delete these example rows before importing.", "12", "520",
     "yes", "no", "1", "milk, sesame", "yes", "20", "", "", "", "", "", ""),
    ("Mains", "Example noodles", "One row per dish. To add options, repeat the dish name on more rows.", "10", "430",
     "yes", "yes", "2", "gluten, soy", "yes", "15", "Size", "yes", "1", "1", "Regular", "0"),
    ("", "Example noodles", "", "", "", "", "", "", "", "", "", "Size", "", "", "", "Large", "3"),
)

MESSAGES: dict[str, str] = {
    "name_missing": "The dish name is missing",
    "too_long": "This text is too long (at most {max} characters)",
    "name_short": "The dish name needs at least 2 characters",
    "category_missing": "A new dish needs a category",
    "price_missing": "A new dish needs a price",
    "not_number": "{value} is not a number",
    "price_negative": "The price must be more than 0",
    "option_price_negative": "An option's price can't be below 0",
    "price_whole": "Prices in this currency are whole numbers",
    "price_decimals": "A price has at most 2 decimals",
    "price_big": "This price is too large",
    "whole_number": "Enter a whole number from {min} to {max}",
    "yes_no": "Write yes or no, not {value}",
    "allergens": "Too many or too long allergens",
    "option_needs": "An option line needs both the option group and the option name",
    "group_differs": "Option group {group} is set differently on row {first}",
    "option_twice": "{option} is listed twice in {group}",
    "min_max": "The minimum picks is more than the maximum",
    "min_options": "The minimum picks is more than the number of options",
    "required_min": "A required group needs a minimum of at least 1",
    "dish_differs": "{name} is already on row {first} with a different {column}",
    "ambiguous": "More than one dish on your menu is called {name}",
    "price_change": "The price changes by {percent}%",
}


class FileError(ValueError):
    """The file as a whole can't be read."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def text(code: str, **params: object) -> str:
    return MESSAGES[code].format(**params)


def normal_allergen(value: str) -> str:
    v = " ".join(value.split()).lower()
    v = _ALIASES.get(v, v.replace(" ", "_") if v.replace(" ", "_") in ALLERGENS else v)
    return v


def _cells(row: tuple[str, ...] | list[str]) -> list[str]:
    return [c.strip() for c in row]


def template_csv() -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    w.writerows(EXAMPLE)
    return out.getvalue().encode("utf-8-sig")  # the mark makes spreadsheet programs read it as UTF-8


def template_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Menu"
    ws.append(COLUMNS)
    for row in EXAMPLE:
        ws.append([v or None for v in row])
    for i, name in enumerate(COLUMNS):
        ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = 40 if name == "description" else 16
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ── reading ───────────────────────────────────────────────────────────────────

def _xlsx_value(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        v = round(v, 6)  # a formula's 0.1 + 0.2
        return str(int(v)) if v.is_integer() else repr(v)
    return str(v)


def _xlsx_rows(data: bytes) -> list[list[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise FileError("file_big", "The file is too large")
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows: list[list[str]] = []
        for row in wb.worksheets[0].iter_rows(max_col=64, values_only=True):
            rows.append([_xlsx_value(v) for v in row])
            if len(rows) > MAX_ROWS * 3:  # blank rows count here; the real cap is below
                break
        wb.close()
    except FileError:
        raise
    except Exception as e:  # noqa: BLE001 - a broken or renamed file fails in many ways
        raise FileError("file_unreadable", "This file can't be read. Save it as CSV or Excel (.xlsx)") from e
    return rows


def _csv_rows(data: bytes) -> list[list[str]]:
    try:
        body = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        body = data.decode("cp1252", errors="replace")
    first = body.split("\n", 1)[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    try:
        return list(csv.reader(io.StringIO(body), delimiter=delimiter))
    except csv.Error as e:
        raise FileError("file_unreadable", "This file can't be read. Save it as CSV or Excel (.xlsx)") from e


def read(data: bytes) -> list[tuple[int, dict[str, str]]]:
    """The file's rows as (row number in the file, {column: text}); blank rows left out."""
    if len(data) > MAX_BYTES:
        raise FileError("file_big", "The file is too large (at most 1 MB)")
    rows = _xlsx_rows(data) if data[:4] == b"PK\x03\x04" else _csv_rows(data)
    if not rows:
        raise FileError("file_empty", "The file is empty")
    header = [c.strip().lower().replace(" ", "_") for c in rows[0]]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise FileError("columns_missing", f"The first row must name the columns. Missing: {', '.join(missing)}")
    out = []
    for n, raw in enumerate(rows[1:], start=2):
        cells = _cells(raw)
        row = {name: (cells[i] if i < len(cells) else "") for i, name in enumerate(header) if name in COLUMNS}
        if any(row.values()):
            out.append((n, {c: row.get(c, "") for c in COLUMNS}))
    if not out:
        raise FileError("file_empty", "The file has no dishes")
    if len(out) > MAX_ROWS:
        raise FileError("too_many_rows", f"At most {MAX_ROWS} rows in one file")
    return out


# ── planning ──────────────────────────────────────────────────────────────────

@dataclass
class Row:
    number: int
    dish: str
    category: str
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    def fail(self, column: str, code: str, **params: object) -> None:
        self.errors.append({"column": column, "code": code, "params": {k: str(v) for k, v in params.items()},
                            "message": text(code, **params)})


@dataclass
class Group:
    name: str
    first: int
    required: bool | None = None
    min: int | None = None
    max: int | None = None
    options: list[tuple[str, Decimal]] = field(default_factory=list)

    def picks(self) -> tuple[int, int]:
        low = self.min if self.min is not None else (1 if self.required else 0)
        return low, self.max if self.max is not None else max(1, low)


@dataclass
class Dish:
    name: str
    row: Row
    raw: dict[str, str]
    values: dict = field(default_factory=dict)  # only the columns the file filled
    category: str = ""
    groups: dict[str, Group] = field(default_factory=dict)
    item: MenuItem | None = None
    changes: list[str] = field(default_factory=list)


@dataclass
class Plan:
    rows: list[Row]
    dishes: list[Dish]
    categories: list[str]  # names to create, as first written
    groups_of: dict  # item id -> its option groups now

    @property
    def errors(self) -> int:
        return sum(1 for r in self.rows if r.errors)

    def summary(self) -> dict:
        new = [d for d in self.dishes if d.item is None and not d.row.errors]
        old = [d for d in self.dishes if d.item is not None and not d.row.errors]
        return {"total_rows": len(self.rows), "rows_with_errors": self.errors, "categories_to_create": self.categories,
                "dishes_to_create": len(new), "dishes_to_update": sum(1 for d in old if d.changes),
                "dishes_unchanged": sum(1 for d in old if not d.changes)}

    def out(self) -> dict:
        return {"ok": self.errors == 0, "summary": self.summary(),
                "rows": [{"row": r.number, "dish": r.dish, "category": r.category, "errors": r.errors,
                          "warnings": r.warnings} for r in self.rows]}


def _number(row: Row, column: str, value: str) -> Decimal | None:
    try:
        n = Decimal(value)
    except InvalidOperation:
        n = None
    if n is None or not n.is_finite():
        row.fail(column, "not_number", value=value[:40])
        return None
    return n


def _price(row: Row, column: str, value: str, currency: str, *, option: bool = False) -> Decimal | None:
    n = _number(row, column, value)
    if n is None:
        return None
    if n < 0 or (n == 0 and not option):
        row.fail(column, "option_price_negative" if option else "price_negative")
    elif n >= Decimal("10000000"):
        row.fail(column, "price_big")
    elif edit.price_problem(n, currency, allow_zero=option):
        row.fail(column, "price_whole" if currency.upper() in edit.WHOLE_UNIT_CURRENCIES else "price_decimals")
    else:
        return n.quantize(Decimal("0.01"))
    return None


def _int(row: Row, column: str, value: str, low: int, high: int) -> int | None:
    try:
        n = Decimal(value)
        if n.is_finite() and n == n.to_integral_value() and low <= n <= high:
            return int(n)
    except InvalidOperation:
        pass
    row.fail(column, "whole_number", min=low, max=high)
    return None


def _bool(row: Row, column: str, value: str) -> bool | None:
    v = value.lower()
    if v in YES or v in NO:
        return v in YES
    row.fail(column, "yes_no", value=value[:20])
    return None


def _length(row: Row, column: str, value: str, most: int) -> bool:
    if len(value) <= most:
        return True
    row.fail(column, "too_long", max=most)
    return False


def _dish_values(row: Row, raw: dict[str, str], currency: str, veg_marks: bool) -> dict:
    values: dict = {}
    if raw["description"] and _length(row, "description", raw["description"], 1000):
        values["description"] = raw["description"]
    if raw["price"] and (p := _price(row, "price", raw["price"], currency)) is not None:
        values["price"] = p
    for column, name, low, high in (("calories", "calories", 0, 10000), ("spice", "spice_level", 0, 3),
                                    ("prep_minutes", "prep_time_minutes", 1, 120)):
        if raw[column] and (n := _int(row, column, raw[column], low, high)) is not None:
            values[name] = (n or None) if name == "spice_level" else n
    for column, name in (("veg", "is_veg"), ("vegan", "is_vegan"), ("available", "is_available")):
        if raw[column] and (b := _bool(row, column, raw[column])) is not None:
            values[name] = b
    if values.get("is_vegan"):
        values.setdefault("is_veg", True)
    if not veg_marks:  # R49: no mark where unused
        values.pop("is_veg", None)
    if raw["allergens"]:
        found = list(dict.fromkeys(normal_allergen(a) for a in raw["allergens"].split(",") if a.strip()))
        if len(found) > 20 or any(len(a) > 40 for a in found):
            row.fail("allergens", "allergens")
        else:
            values["allergens"] = found
    return values


def _option_line(dish: Dish, row: Row, raw: dict[str, str], currency: str) -> None:
    if not any(raw[c] for c in COLUMNS[11:]):
        return
    name, option = raw["option_group"], raw["option_name"]
    if not name or not option:
        row.fail("option_group" if not name else "option_name", "option_needs")
        return
    if not (_length(row, "option_group", name, 80) and _length(row, "option_name", option, 80)):
        return
    g = dish.groups.setdefault(name.casefold(), Group(name, row.number))
    for attr, column, parse in (("required", "option_required", lambda v: _bool(row, "option_required", v)),
                                ("min", "option_min", lambda v: _int(row, "option_min", v, 0, 20)),
                                ("max", "option_max", lambda v: _int(row, "option_max", v, 1, 20))):
        if not raw[column] or (value := parse(raw[column])) is None:
            continue
        if getattr(g, attr) is None:
            setattr(g, attr, value)
        elif getattr(g, attr) != value:
            row.fail(column, "group_differs", group=g.name, first=g.first)
    price = _price(row, "option_price", raw["option_price"], currency, option=True) if raw["option_price"] else Decimal("0.00")
    if any(o.casefold() == option.casefold() for o, _ in g.options):
        row.fail("option_name", "option_twice", option=option, group=g.name)
    else:
        g.options.append((option, price if price is not None else Decimal("0.00")))


def _check_groups(dish: Dish, rows: dict[int, Row]) -> None:
    for g in dish.groups.values():
        row = rows[g.first]
        low, high = g.picks()
        if g.required and low == 0:
            row.fail("option_min", "required_min")
        if low > high:
            row.fail("option_min", "min_max")
        elif low > len(g.options):
            row.fail("option_min", "min_options")


def _signature(name: str, low: int, high: int, options: list[tuple[str, Decimal]]) -> tuple:
    return (name.casefold(), low, high, tuple((o.casefold(), Decimal(p).quantize(Decimal("0.01"))) for o, p in options))


def _group_sig(g: OptionGroup) -> tuple:
    return _signature(g.name, g.min_picks, g.max_picks, [(o.name, o.price) for o in g.options])


def _wanted_sig(g: Group) -> tuple:
    low, high = g.picks()
    return _signature(g.name, low, high, g.options)


async def plan(db: AsyncSession, r: Restaurant, rows: list[tuple[int, dict[str, str]]]) -> Plan:
    veg_marks = bool((await svc.restaurant_market(db, r))[3])
    cats = list((await db.execute(select(MenuCategory).where(MenuCategory.restaurant_id == r.id)
                                  .order_by(MenuCategory.sort_order))).scalars())
    cat_by_name = {c.name.strip().casefold(): c for c in cats}
    cat_by_id = {c.id: c for c in cats}
    items = list((await db.execute(select(MenuItem).where(MenuItem.restaurant_id == r.id, MenuItem.deleted_at.is_(None))
                                   .order_by(MenuItem.sort_order, MenuItem.name))).scalars())
    by_name: dict[str, list[MenuItem]] = {}
    for i in items:
        by_name.setdefault(i.name.strip().casefold(), []).append(i)

    out: list[Row] = []
    dishes: dict[str, Dish] = {}
    for number, raw in rows:
        name, category = " ".join(raw["dish"].split()), " ".join(raw["category"].split())
        row = Row(number, name, category)
        out.append(row)
        if not name:
            row.fail("dish", "name_missing")
            continue
        key = name.casefold()
        dish = dishes.get(key)
        if dish is None:
            dish = dishes[key] = Dish(name, row, raw, _dish_values(row, raw, r.currency, veg_marks), category)
            if len(name) < 2:
                row.fail("dish", "name_short")
            _length(row, "dish", name, 255)
            _length(row, "category", category, 100)
        else:  # an option line: the dish's own columns are empty, or as on its first row
            row.category = dish.category
            for column in DISH_COLUMNS:
                if column == "dish" or not raw[column]:
                    continue
                if raw[column].casefold() != dish.raw[column].casefold():
                    row.fail(column, "dish_differs", name=name, first=dish.row.number, column=column)
        _option_line(dish, row, raw, r.currency)

    by_number = {row.number: row for row in out}
    groups_of = await svc.groups_for_items(db, [i.id for i in items])
    new_cats: dict[str, str] = {}
    for key, dish in dishes.items():
        row = dish.row
        _check_groups(dish, by_number)
        matches = by_name.get(key, [])
        if len(matches) > 1 and dish.category:
            same = [i for i in matches if (cat_by_id[i.category_id].name if i.category_id in cat_by_id else i.category)
                    .casefold() == dish.category.casefold()]
            matches = same or matches
        if len(matches) > 1:
            row.fail("dish", "ambiguous", name=dish.name)
            continue
        dish.item = matches[0] if matches else None
        if dish.item is None:
            if not dish.category:
                row.fail("category", "category_missing")
            if not dish.raw["price"]:
                row.fail("price", "price_missing")
        if dish.category and dish.category.casefold() not in cat_by_name and len(dish.category) <= 100:
            new_cats.setdefault(dish.category.casefold(), dish.category)
        if dish.item is not None:
            _changes(dish, cat_by_name, groups_of.get(dish.item.id, []))
            price = dish.values.get("price")
            if price is not None and edit.big_change(dish.item.price, price):
                percent = int((abs(price - dish.item.price) / dish.item.price * 100).to_integral_value())
                row.warnings.append({"column": "price", "code": "price_change", "params": {"percent": str(percent)},
                                     "message": text("price_change", percent=percent)})
    return Plan(out, list(dishes.values()), list(new_cats.values()), groups_of)


def _changes(dish: Dish, cat_by_name: dict[str, MenuCategory], groups: list[OptionGroup]) -> None:
    item = dish.item
    assert item is not None
    for name, value in dish.values.items():
        now = getattr(item, name)
        if name == "allergens":
            now = list(now or [])
        if now != value:
            dish.changes.append(name)
    if dish.category:
        target = cat_by_name.get(dish.category.casefold())
        if target is None or item.category_id != target.id:
            dish.changes.append("category")
    if dish.groups and [_group_sig(g) for g in groups] != [_wanted_sig(g) for g in dish.groups.values()]:
        dish.changes.append("options")


# ── applying ──────────────────────────────────────────────────────────────────

async def apply(db: AsyncSession, r: Restaurant, user: CurrentUser, p: Plan) -> dict:
    """Do what ``plan`` said. The caller has checked there are no errors; one transaction (the request's)."""
    cats = {c.name.strip().casefold(): c for c in (await db.execute(
        select(MenuCategory).where(MenuCategory.restaurant_id == r.id))).scalars()}
    last = max((c.sort_order for c in cats.values()), default=0)
    for name in p.categories:
        last += 1
        c = MenuCategory(restaurant_id=r.id, name=name, sort_order=last)
        db.add(c)
        await db.flush()
        cats[name.casefold()] = c
        await edit.record(db, r, user, entity="category", entity_id=c.id, name=c.name, action="added",
                          changes=edit.diff({}, edit.snapshot(c, edit.CATEGORY_FIELDS)))
    orders = dict((await db.execute(select(MenuItem.category_id, func.max(MenuItem.sort_order))
                                    .where(MenuItem.restaurant_id == r.id, MenuItem.deleted_at.is_(None))
                                    .group_by(MenuItem.category_id))).all())
    all_groups = list((await db.execute(select(OptionGroup).where(OptionGroup.restaurant_id == r.id))).scalars())
    created = updated = unchanged = 0
    detached: set = set()
    for d in p.dishes:
        category = cats.get(d.category.casefold()) if d.category else None
        if d.item is None:
            assert category is not None
            orders[category.id] = (orders.get(category.id) or 0) + 1
            item = MenuItem(restaurant_id=r.id, name=d.name, category_id=category.id, category=category.name,
                            sort_order=orders[category.id], **d.values)
            db.add(item)
            await db.flush()
            await db.refresh(item)
            created += 1
            before, action = {}, "added"
        else:
            if not d.changes:
                unchanged += 1
                continue
            item = d.item
            updated += 1
            before, action = edit.snapshot(item, edit.DISH_FIELDS), "changed"
            for name, value in d.values.items():
                setattr(item, name, value)
            if category is not None and item.category_id != category.id:
                orders[category.id] = (orders.get(category.id) or 0) + 1
                item.category_id, item.category, item.sort_order = category.id, category.name, orders[category.id]
        extra = []
        if d.groups and (d.item is None or "options" in d.changes):
            old = p.groups_of.get(item.id, [])
            was = ", ".join(g.name for g in old) or None  # before a group is changed in place
            ids = await _groups(db, r, item, d, old, all_groups)
            await svc.set_item_groups(db, item, ids)
            detached |= {g.id for g in old} - set(ids)
            # same group names with other choices is still a change of options
            extra = [{"field": "options", "old": was, "new": ", ".join(g.name for g in d.groups.values())}]
        await db.flush()
        after = edit.snapshot(item, edit.DISH_FIELDS)
        changes = edit.diff(before, after) if before else [
            {"field": k, "old": None, "new": v} for k, v in after.items() if v not in (None, "", False, [])]
        await edit.record(db, r, user, entity="dish", entity_id=item.id, name=item.name, action=action,
                          changes=changes + extra)
    await _drop_unused(db, detached)
    return {"categories_created": len(p.categories), "dishes_created": created, "dishes_updated": updated,
            "dishes_unchanged": unchanged}


async def _groups(db: AsyncSession, r: Restaurant, item: MenuItem, d: Dish, old: list[OptionGroup],
                  all_groups: list[OptionGroup]) -> list:
    """The ids of the groups the file gives this dish: its own group of that name changed in place, an identical
    one the restaurant already has, or a new one. A group other dishes share is never changed."""
    ids = []
    for g in d.groups.values():
        want = _wanted_sig(g)
        low, high = g.picks()
        mine = next((x for x in old if x.name.casefold() == g.name.casefold() and x.id not in ids), None)
        found = mine if mine is not None and _group_sig(mine) == want else next(
            (x for x in all_groups if x.id not in ids and _group_sig(x) == want), None)
        if found is None and mine is not None:
            others = (await db.execute(select(func.count()).select_from(MenuItemOptionGroup).where(
                MenuItemOptionGroup.group_id == mine.id, MenuItemOptionGroup.menu_item_id != item.id))).scalar_one()
            if not others:
                kept = {o.name.casefold(): o for o in mine.options}
                options = [{"id": str(o.id) if (o := kept.get(n.casefold())) else None, "name": n, "price": price,
                            "is_default": o.is_default if o else False, "is_available": o.is_available if o else True}
                           for n, price in g.options]
                found = await svc.replace_group(db, mine, g.name, low, high, options)
                await db.refresh(found, ["options"])
        if found is None:
            found = await svc.create_group(db, r.id, g.name, low, high,
                                           [{"name": n, "price": price} for n, price in g.options])
            all_groups.append(found)
        ids.append(found.id)
    return ids


async def _drop_unused(db: AsyncSession, group_ids: set) -> None:
    """Groups this import took off every dish that had them: not left behind in the editor."""
    if not group_ids:
        return
    used = set((await db.execute(select(MenuItemOptionGroup.group_id).where(
        MenuItemOptionGroup.group_id.in_(group_ids)))).scalars())
    for g in (await db.execute(select(OptionGroup).where(OptionGroup.id.in_(group_ids - used)))).scalars():
        await db.delete(g)
    await db.flush()
