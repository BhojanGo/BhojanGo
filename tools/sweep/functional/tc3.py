"""Two countries (spec 03 section 6): the admin "All countries" page, one row per country, totals only, finance
and super admins only. (The peer being down shows "unavailable": checked in the backend tests with a real peer.)"""
from __future__ import annotations

from datetime import date

from framework import T, amounts_backed, api, fn, na, ok, token

A = "admin"
AC = "/finance/all-countries"
FIN = {"us": "finance_us", "in": "finance_in"}


def _period() -> str:
    today = date.today()
    return f"from={today.replace(day=1).isoformat()}&to={today.isoformat()}"


@fn(A, AC, "all-countries-totals", kind="number", users=("us",),
    action="A finance admin opens Finance > All countries (this month so far)",
    expected="One row per country the API lists, each in its own currency, with its totals and when they were fetched; "
             "every number and amount is the API's (money from minor units); nothing is added across currencies",
    verify="UI: the rows; API: GET /admin/all-countries/totals?from=&to=")
def _(t: T) -> str:
    who = FIN[t.user]
    p = t.open(AC, who=who)
    p.get_by_test_id("all-countries").wait_for()
    doc = api("GET", f"/admin/all-countries/totals?{_period()}", token(who))
    rows = doc["countries"]
    ok(rows, "the API lists no country")
    for r in rows:
        row = p.get_by_test_id(f"row-{r['country']}")
        row.wait_for()
        ok(row.get_attribute("data-status") == r["status"], f"{r['country']}: status")
        if r["status"] == "ok":
            ok(str(r["totals"]["orders_placed"]) in row.inner_text().replace(",", ""), f"{r['country']}: orders placed")
        else:
            ok(row.get_by_test_id("unavailable").count() == 1, f"{r['country']}: unavailable shown as such")
    ok(p.get_by_test_id("all-countries").locator("tbody tr").count() == len(rows), "one row per country")
    amounts_backed(p.get_by_test_id("all-countries").inner_text(), doc)
    return f"{len(rows)} countries"


@fn(A, AC, "all-countries-refused", kind="permission", users=("us",),
    action="A viewer (no finance.all_countries) opens Finance > All countries",
    expected="The page says it is not available to them and shows no country; the API refuses with 403",
    verify="UI: no table; API: GET /admin/all-countries/totals -> 403")
def _(t: T) -> str:
    p = t.open(AC, who="viewer_us")
    p.wait_for_load_state("networkidle")
    ok(p.get_by_test_id("all-countries").locator("tbody tr").count() == 0, "a viewer saw country rows")
    status, _ = api("GET", f"/admin/all-countries/totals?{_period()}", token("viewer_us"), raw=True)
    ok(status == 403, f"API answered {status}")
    return "refused"


na(A, AC, "action", "read-only: nothing on the page changes data (the dates only change which period is read)")
na(A, AC, "empty", "the deployment's own country is always listed, so there is always at least one row")
na(A, AC, "error", "a country that does not answer is one unavailable row, proved against a real peer in backend test_two_country_totals.py; "
   "the page's own load error is the console's shared one")
