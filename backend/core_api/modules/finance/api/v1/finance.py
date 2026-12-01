"""Finance API (P13): payout runs, statements, payee accounts, reconciliation.

  finance.view     runs, statements, reconciliation (the admin's countries)
  finance.edit     create a run
  payouts.approve  approve and pay a run (not the admin who created it)
  payees           their own statements and payout account (set-up state, a fresh Stripe link)
  payee set-up     finance, or partners.* (the kitchen's city) / riders.* (the delivery partner's country):
                   see a payee's payout set-up, copy or send them a link (R10)
  webhooks         Stripe Connect (accounts) and Stripe (transfers): finance/service/connect.py
  to collect       R23: kitchens below zero for 4 weeks in a row (finance.view); never charged automatically
"""
import csv
import io
import uuid
from decimal import Decimal
from datetime import date
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.audit import service as audit
from core_api.modules.finance.models import PayoutAccount, PayoutRun, PayoutStatement
from core_api.modules.finance.service import connect, payouts
from core_api.modules.finance.service import statements as S
from core_api.modules.finance.service.payouts import FinanceError
from core_api.modules.finance.service.providers import ConnectSetupError, PayoutError
from core_api.modules.identity.api.dependencies import AdminContext, get_admin, require_permission
from core_api.modules.orders.api.dependencies import CurrentUser, get_current_user
from shared import authz
from shared.db import get_db
from shared.providers import ProviderConfigError

router = APIRouter(prefix="/finance", tags=["Finance"])
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
User = Annotated[CurrentUser, Depends(get_current_user)]


class RunCreate(BaseModel):
    country: str = Field(pattern=r"^[A-Z]{2}$")
    period_start: date = Field(description="Local date, included")
    period_end: date = Field(description="Local date, not included (a week: Monday to the next Monday)")


class AccountCreate(BaseModel):
    payee_type: Literal["restaurant", "rider"]
    restaurant_id: uuid.UUID | None = None
    # R48 (launch rehearsal): Stripe needs a contact email for the account; a delivery partner who signed up with a
    # phone number has none, so the app asks for one (Stripe checks it during its own onboarding).
    contact_email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AdminLink(BaseModel):
    send: bool = Field(False, description="Also send the link to the payee (push, email and the app's inbox)")


def _bad(e: FinanceError) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail={"code": "FINANCE_RULE", "message": str(e)})


def _provider_failed(e: PayoutError) -> HTTPException:
    """The payout provider refused or didn't answer. Connect not set up on the platform
    account is the admins' to fix (the message says where); the rest: try again."""
    if isinstance(e, ConnectSetupError):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail={"code": "CONNECT_NOT_SET_UP", "message": str(e)})
    return HTTPException(status.HTTP_502_BAD_GATEWAY, detail={"code": "PAYOUT_PROVIDER_ERROR", "message": str(e)})


def run_out(r: PayoutRun) -> dict:
    return {"id": str(r.id), "country": r.country, "currency": r.currency, "period_start": r.period_start.isoformat(),
            "period_end": r.period_end.isoformat(), "status": r.status, "totals": r.totals,
            "created_by": str(r.created_by), "approved_by": str(r.approved_by) if r.approved_by else None,
            "paid_at": r.paid_at.isoformat() if r.paid_at else None}


def statement_out(s: PayoutStatement, with_lines: bool = True) -> dict:
    out = {"id": str(s.id), "run_id": str(s.run_id), "payee_type": s.payee_type, "payee_id": str(s.payee_id),
           "payee_name": s.payee_name, "currency": s.currency, "amount": s.amount, "summary": s.summary,
           "status": s.status, "transfer_id": s.transfer_id, "error": s.error, "attempts": s.attempts,
           "transferred_at": s.transferred_at.isoformat() if s.transferred_at else None,
           # R23: "Carried from last week" (minor units, <= 0; already in amount), and the weeks below zero in a row
           "carried_in": s.carried_in, "carried": s.carried_to is not None, "negative_weeks": s.negative_weeks,
           "negative_since": s.negative_since.isoformat() if s.negative_since else None}
    if s.payee_type == "restaurant":  # R50: the same lines as "Week so far" (statements.breakdown)
        out["breakdown"] = S.breakdown(s.summary or {}, round(Decimal(str((s.summary or {}).get("disputes", 0))) * 100),
                                       s.carried_in or 0)
    if with_lines:
        out["lines"] = s.lines
    return out


async def _zone(db: AsyncSession, country: str, cache: dict[str, ZoneInfo | None]) -> ZoneInfo | None:
    if country not in cache:
        try:
            # R27: the payout zone (US: America/Boise), the same one the weeks are counted in
            cache[country] = payouts.payout_tz(await payouts._country(db, country))
        except (FinanceError, ValueError, KeyError):  # no zone: the date is the UTC day
            cache[country] = None
    return cache[country]


def shown(s: PayoutStatement, run: PayoutRun, setup_state: str | None, tz: ZoneInfo | None) -> dict:
    """R27: the week's one status (statements.shown_status), as admin Finance and both apps show it."""
    code = S.shown_status(s.status, run.status, s.amount, s.transfer_id, setup_state)
    return {"shown_status": code, "paid_on": S.paid_on(code, s.transferred_at, tz)}


async def _run(db: AsyncSession, run_id: uuid.UUID) -> PayoutRun:
    r = await db.get(PayoutRun, run_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Payout run not found")
    return r


@router.post("/payout-runs", status_code=status.HTTP_201_CREATED)
async def create_run(data: RunCreate, admin: Annotated[AdminContext, Depends(require_permission("finance.edit"))], db: DB) -> dict:
    """Prepare payouts for a period: a statement per restaurant and rider."""
    admin.require("finance.edit", data.country)
    try:
        run = await payouts.create_run(db, admin.user.id, data.country, data.period_start, data.period_end)
    except FinanceError as e:
        raise _bad(e)
    return run_out(run)


@router.get("/payout-preview/restaurants/{restaurant_id}")
async def payout_preview(
    restaurant_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
    country: str = Query(pattern=r"^[A-Z]{2}$"), start: date = Query(...), end: date = Query(...),
) -> dict:
    """What a payout run for this period would pay the restaurant, line by line, without
    making the run (the same statement code)."""
    admin.require("finance.view", country)
    try:
        return await payouts.preview_restaurant(db, country, start, end, restaurant_id)
    except FinanceError as e:
        raise _bad(e)


@router.get("/week-so-far")
async def week_so_far(admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
                      country: str = Query(pattern=r"^[A-Z]{2}$")) -> dict:
    """R49: this week's running amounts for every restaurant and delivery partner (the run's own formulas):
    "Week so far · not final"."""
    admin.require("finance.view", country)
    try:
        return await payouts.week_so_far(db, country)
    except FinanceError as e:
        raise _bad(e)


@router.get("/payout-weeks")
async def payout_weeks(admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
                       country: str = Query(pattern=r"^[A-Z]{2}$")) -> dict:
    """The weeks a run may cover (R12): the last 8 that have ended, Monday to Sunday in the
    country's payout time zone (Markets), newest first; `end` is the next Monday (not included)."""
    admin.require("finance.view", country)
    try:
        c = await payouts._country(db, country)
    except FinanceError as e:
        raise _bad(e)
    zone = payouts.payout_tz(c)  # R27: weeks are counted in the country's payout zone
    today = payouts.local_today(zone)
    from core_api.modules.markets.service import legal

    return {"timezone": zone.key, "today": today.isoformat(),
            "weeks": [{"start": a.isoformat(), "end": b.isoformat()} for a, b in payouts.ended_weeks(today)],
            # R25: no legal name in Markets → no commission tax invoice can be issued (admin Finance flags it;
            # a finance admin may not read Markets, so it is said here).
            "legal_name_missing": not legal.entity(c.settings, c.tax_regime).get("name"), "country_name": c.name}


@router.get("/payout-runs")
async def list_runs(admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
                    country: str | None = None) -> list[dict]:
    rows = (await db.execute(select(PayoutRun).order_by(PayoutRun.period_start.desc()))).scalars().all()
    return [run_out(r) for r in rows if admin.can("finance.view", r.country) and (country is None or r.country == country)]


@router.get("/to-collect")
async def to_collect(admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
                     country: str = Query(pattern=r"^[A-Z]{2}$")) -> list[dict]:
    """R23: kitchens whose statements have been below zero for 4 weeks in a row or more, with the
    amount (minor units, what they owe), the weeks and since when. Finance collects it by
    arrangement; the platform never charges a kitchen automatically."""
    admin.require("finance.view", country)
    return await payouts.to_collect(db, country)


@router.get("/payout-runs/{run_id}")
async def get_run(run_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB) -> dict:
    run = await _run(db, run_id)
    admin.require("finance.view", run.country)
    stmts = (await db.execute(select(PayoutStatement).where(PayoutStatement.run_id == run_id)
                              .order_by(PayoutStatement.payee_type, PayoutStatement.payee_name))).scalars().all()
    # Each payee's payout set-up (R10), so finance sees who is waiting for onboarding.
    accounts = {(a.payee_type, a.payee_id): a for a in (await db.execute(select(PayoutAccount).where(
        PayoutAccount.country == run.country, PayoutAccount.payee_id.in_([s.payee_id for s in stmts])))).scalars()} if stmts else {}
    tz = await _zone(db, run.country, {})
    out = []
    for s in stmts:
        setup = connect.state(accounts.get((s.payee_type, s.payee_id)))
        out.append({**statement_out(s, with_lines=False), "payout_setup": setup, **shown(s, run, setup, tz)})
    return {**run_out(run), "statements": out}


@router.post("/payout-runs/{run_id}/approve")
async def approve(run_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("payouts.approve"))], db: DB) -> dict:
    """Approve and pay. Must be a different admin from the one who prepared it."""
    run = await _run(db, run_id)
    admin.require("payouts.approve", run.country)
    try:
        run = await payouts.approve_and_pay(db, admin.user.id, run_id)
    except FinanceError as e:
        raise _bad(e)
    return await get_run(run.id, admin, db)


@router.post("/payout-runs/{run_id}/retry")
async def retry(run_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("payouts.approve"))], db: DB) -> dict:
    """Pay statements that failed or were waiting for the payee's account."""
    run = await _run(db, run_id)
    admin.require("payouts.approve", run.country)
    try:
        await payouts.retry(db, admin.user.id, run_id)
    except FinanceError as e:
        raise _bad(e)
    return await get_run(run_id, admin, db)


async def _payee_ids(db: AsyncSession, user: CurrentUser) -> list[tuple[str, uuid.UUID]]:
    from core_api.modules.catalog.models.restaurant import Restaurant

    ids: list[tuple[str, uuid.UUID]] = [("rider", user.id)] if user.role == "driver" else []
    if user.role == "restaurant_owner":
        ids += [("restaurant", r) for (r,) in (await db.execute(select(Restaurant.id).where(Restaurant.owner_id == user.id))).all()]
    return ids


@router.get("/statements/me")
async def my_statements(user: User, db: DB) -> list[dict]:
    """A partner's statements for their restaurants, or a rider's own (newest first)."""
    payees = await _payee_ids(db, user)
    out = []
    zones: dict[str, ZoneInfo | None] = {}
    setups: dict[tuple[str, uuid.UUID, str], str] = {}
    for kind, pid in payees:
        rows = (await db.execute(select(PayoutStatement, PayoutRun).join(PayoutRun, PayoutRun.id == PayoutStatement.run_id).where(
            PayoutStatement.payee_type == kind, PayoutStatement.payee_id == pid)
            .order_by(PayoutRun.period_start.desc()))).all()
        for s, r in rows:
            if (kind, pid, r.country) not in setups:
                setups[(kind, pid, r.country)] = connect.state(await _account_for(db, kind, pid, r.country))
            # R27: shown_status is the week's status, the same as admin Finance's (never "on its way" without a transfer)
            out.append({**statement_out(s), "period_start": r.period_start.isoformat(), "period_end": r.period_end.isoformat(),
                        "run_status": r.status, "country": r.country,
                        **shown(s, r, setups[(kind, pid, r.country)], await _zone(db, r.country, zones))})
    # Sent back or didn't go through: the date it is paid again (the country's next payout day; R12).
    days: dict[str, str] = {}
    for st in out:
        if st["status"] in ("reversed", "failed"):
            if st["country"] not in days:
                days[st["country"]] = (await payouts.next_payout_day(db, st["country"])).isoformat()
            st["repay_on"] = days[st["country"]]
    return out


@router.get("/earnings/me")
async def my_earnings(user: User, db: DB) -> dict:
    """A rider's week so far: what the next weekly payout will pay, by day, with
    the hourly-floor top-up (engaged time: from accepting an offer to drop-off)."""
    if user.role != "driver":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Delivery partners only")
    try:
        return await payouts.rider_week(db, user.id, user.country)
    except FinanceError as e:
        raise _bad(e)


@router.get("/statements/{statement_id}")
async def get_statement(statement_id: uuid.UUID, user: User, db: DB) -> dict:
    s = await db.get(PayoutStatement, statement_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Statement not found")
    run = await _run(db, s.run_id)
    mine = (s.payee_type, s.payee_id) in await _payee_ids(db, user)
    if not mine and not authz.can([authz.Assignment.parse(a) for a in user.admin], "finance.view", run.country):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Statement not found")
    # R43: the payout time zone (the week's and each line's date and delivered time are shown in it) and the week
    zone = await _zone(db, run.country, {})
    return statement_out(s) | {"timezone": zone.key if zone else "UTC", "period_start": run.period_start.isoformat(),
                               "period_end": run.period_end.isoformat()}


async def _invoice_statement(db: AsyncSession, statement_id: uuid.UUID, user: CurrentUser | None):  # type: ignore[no-untyped-def]
    """The kitchen statement and its run, if ``user`` may see it (None: a signed link already decided)."""
    s = await db.get(PayoutStatement, statement_id)
    if s is None or s.payee_type != "restaurant":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Statement not found")
    run = await _run(db, s.run_id)
    if user is not None:
        mine = (s.payee_type, s.payee_id) in await _payee_ids(db, user)
        if not mine and not authz.can([authz.Assignment.parse(a) for a in user.admin], "finance.view", run.country):
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Statement not found")
    if Decimal(str((s.summary or {}).get("commission_tax") or 0)) <= 0:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "NO_COMMISSION_TAX",
                                                              "message": "No tax was charged on the commission in this statement"})
    await _invoice_supplier(db, run.country)  # R25: refused before a link is made, too
    return s, run


async def _invoice_supplier(db: AsyncSession, country: str) -> dict:
    """The country's legal entity (Markets) for a commission tax invoice; 409 LEGAL_ENTITY_MISSING
    when it has no legal name (R25: never a placeholder; admin Finance flags it)."""
    from core_api.modules.markets.service import legal

    c = await payouts._country(db, country)
    supplier = legal.entity(c.settings, c.tax_regime)
    if not supplier.get("name"):
        raise HTTPException(status.HTTP_409_CONFLICT, detail={
            "code": "LEGAL_ENTITY_MISSING",
            "message": f"Commission tax invoices can't be issued: the legal entity name for {c.name} is missing in Markets"})
    return supplier


async def _invoice_pdf(db: AsyncSession, s, run) -> Response:  # type: ignore[no-untyped-def]
    from core_api.modules.catalog.service.lookup import restaurant_brief
    from core_api.modules.finance.service import commission_invoice as ci

    # R25: everything from this one statement row (period, orders, commission, GST, balance).
    inv = ci.for_statement(s, run, await _invoice_supplier(db, run.country),
                           await restaurant_brief(db, s.payee_id) or {"name": s.payee_name})
    from starlette.concurrency import run_in_threadpool

    pdf = await run_in_threadpool(ci.render, inv)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{inv.invoice_no}.pdf"', "Cache-Control": "private, no-store"})


@router.post("/statements/{statement_id}/commission-invoice/link")
async def commission_invoice_link(statement_id: uuid.UUID, user: User, db: DB) -> dict:
    """R16: a link (one hour) that opens the commission tax invoice in a browser (the Kitchen app)."""
    from core_api.modules.finance.service.commission_invoice import make_token
    from shared.config import get_settings

    await _invoice_statement(db, statement_id, user)
    api = get_settings().payments.PUBLIC_API_URL.rstrip("/")
    return {"url": f"{api}/api/v1/finance/commission-invoice?t={make_token(statement_id)}"}


@router.get("/commission-invoice", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
async def commission_invoice_by_link(db: DB, t: str = Query(..., max_length=200)) -> Response:
    """The commission tax invoice from a signed link (commission-invoice/link)."""
    from core_api.modules.finance.service.commission_invoice import read_token

    statement_id = read_token(t)
    if statement_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This link has expired: open the invoice again from the app")
    s, run = await _invoice_statement(db, statement_id, None)
    return await _invoice_pdf(db, s, run)


@router.get("/statements/{statement_id}/commission-invoice", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
async def commission_invoice(statement_id: uuid.UUID, user: User, db: DB) -> Response:
    """R16: the tax invoice for the tax on our commission, to the kitchen, for a weekly statement
    (India: GST; issued where the statement charged it). Supplier: the country's legal entity."""
    s, run = await _invoice_statement(db, statement_id, user)
    return await _invoice_pdf(db, s, run)


async def _payee(db: AsyncSession, kind: str, payee_id: uuid.UUID) -> tuple[uuid.UUID, str, str | None, dict]:
    """(payee id, country, city code or None, profile for the provider) of a kitchen or a delivery partner."""
    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.identity.models.user import User as UserRow
    from core_api.modules.identity.service.profile import user_profile

    if kind == "restaurant":
        r = await db.get(Restaurant, payee_id)
        if r is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Restaurant not found")
        owner = (await user_profile(db, r.owner_id)) or {}
        return r.id, r.country, None, {**owner, "name": r.name}
    u = await db.get(UserRow, payee_id)
    if u is None or u.role != "driver":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Delivery partner not found")
    return u.id, u.country, None, await user_profile(db, u.id) or {}


async def _hosted(db: AsyncSession, country: str) -> bool:
    """The country's payout provider has its own hosted onboarding (Stripe), which needs a contact email."""
    from core_api.modules.finance.service.providers import NoPayoutProvider, country_payout_provider

    try:
        return bool((await country_payout_provider(db, country)).hosted_onboarding)
    except (NoPayoutProvider, ProviderConfigError):
        return False


async def _account_for(db: AsyncSession, kind: str, payee_id: uuid.UUID, country: str) -> PayoutAccount | None:
    rows = (await db.execute(select(PayoutAccount).where(PayoutAccount.payee_type == kind, PayoutAccount.payee_id == payee_id,
                                                         PayoutAccount.country == country)
                             .order_by(PayoutAccount.created_at.desc()))).scalars().all()
    return next((a for a in rows if a.status == "active"), rows[0] if rows else None)


async def _setup(db: AsyncSession, kind: str, payee_id: uuid.UUID, country: str, refresh: bool) -> dict:
    """What the payout screens show: the country's provider and the payee's account."""
    from core_api.modules.finance.service.providers import NoPayoutProvider, country_payout_provider

    try:
        provider = await country_payout_provider(db, country)
        name, hosted = provider.name, provider.hosted_onboarding
    except (NoPayoutProvider, ProviderConfigError):
        name, hosted = None, False
    acct = await _account_for(db, kind, payee_id, country)
    if acct is not None and refresh and connect.state(acct) != "ready":
        await connect.sync(db, acct)
    return {"payee_type": kind, "payee_id": str(payee_id), "country": country, "provider": name,
            "hosted_onboarding": hosted, "state": connect.state(acct), "account": connect.account_out(acct)}


@router.post("/payout-accounts", status_code=status.HTTP_201_CREATED)
async def open_account(data: AccountCreate, user: User, db: DB) -> dict:
    """Set up where you're paid, with your country's payout provider in Markets
    (Stripe Connect Express, Razorpay Route). Opens the account once and reuses it;
    with Stripe, ``onboarding_url`` is a fresh link to Stripe's pages (bank, identity),
    null once payouts are enabled. 409 FINANCE_RULE when the country has no payout
    provider; 503 CONNECT_NOT_SET_UP when the platform's Stripe account can't open
    connected accounts yet; 502 when the provider fails."""
    from core_api.modules.catalog.models.restaurant import Restaurant

    if data.payee_type == "restaurant":
        r = await db.get(Restaurant, data.restaurant_id) if data.restaurant_id else None
        if r is None or r.owner_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Restaurant not found")
        payee_id = r.id
    else:
        if user.role != "driver":
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Delivery partners only")
        payee_id = user.id
    payee_id, country, _, profile = await _payee(db, data.payee_type, payee_id)
    if not profile.get("email"):
        if data.contact_email:
            profile = {**profile, "email": data.contact_email.strip()}
        elif await _hosted(db, country) and await _account_for(db, data.payee_type, payee_id, country) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={
                "code": "EMAIL_NEEDED", "message": "Add an email address: Stripe sends your payout notices there"})
    try:
        acct, url = await payouts.open_account(db, data.payee_type, payee_id, country, profile)
    except FinanceError as e:  # the country has no payout provider in Markets
        raise _bad(e) from e
    except PayoutError as e:
        raise _provider_failed(e) from e
    return {"id": str(acct.id), "provider": acct.provider, "status": acct.status, "state": connect.state(acct),
            "onboarding_url": url, "account": connect.account_out(acct)}


@router.get("/payout-accounts/me")
async def my_accounts(user: User, db: DB, refresh: bool = Query(False, description="Ask the provider now (back from Stripe)")) -> list[dict]:
    """Your payout accounts with their set-up state (not_started, in_progress, action_needed, ready)."""
    out = []
    for kind, pid in await _payee_ids(db, user):
        for a in (await db.execute(select(PayoutAccount).where(PayoutAccount.payee_type == kind, PayoutAccount.payee_id == pid))).scalars():
            if refresh and connect.state(a) != "ready":
                await connect.sync(db, a)
            out.append(connect.account_out(a))
    return out


@router.get("/payout-accounts/me/setup")
async def my_setup(user: User, db: DB, payee_type: Literal["restaurant", "rider"] = Query(...),
                   restaurant_id: uuid.UUID | None = None, refresh: bool = False) -> dict:
    """The Payouts screen: your country's payout provider (stripe_connect, razorpay_route,
    fake; null when it has none yet), whether set-up happens on the provider's pages,
    and your account's state. ``refresh`` asks the provider first (back from Stripe)."""
    pid = restaurant_id if payee_type == "restaurant" else user.id
    if pid is None or (payee_type, pid) not in await _payee_ids(db, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found")
    payee_id, country, _, _ = await _payee(db, payee_type, pid)
    return await _setup(db, payee_type, payee_id, country, refresh)


# ── admins: a payee's payout set-up, and a link to finish it (R10) ─────────────

def _admin_scope(admin: AdminContext, kind: str, country: str, city: str | None, edit: bool) -> None:
    """Finance for the country, or the people who look after the payee: partners
    (kitchens, their city) and riders (delivery partners, their country)."""
    need = ("finance.edit", "partners.edit" if kind == "restaurant" else "riders.edit") if edit \
        else ("finance.view", "partners.view" if kind == "restaurant" else "riders.view")
    if admin.can(need[0], country) or admin.can(need[1], city or country) or (kind == "rider" and authz.can_within(admin.assignments, need[1], country)):
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, detail={"code": "FORBIDDEN_SCOPE", "message": f"You need {need[0]} or {need[1]} for {city or country}"})


async def _city_code(db: AsyncSession, payee_kind: str, payee_id: uuid.UUID) -> str | None:
    if payee_kind != "restaurant":
        return None
    from core_api.modules.catalog.models.restaurant import Restaurant
    from core_api.modules.catalog.service.access import scope_of

    r = await db.get(Restaurant, payee_id)
    return await scope_of(db, r) if r else None


@router.get("/payees/{kind}/{target_id}/payout-account")
async def payee_setup(kind: Literal["restaurant", "rider"], target_id: uuid.UUID,
                      admin: Annotated[AdminContext, Depends(get_admin)], db: DB, refresh: bool = False) -> dict:
    """A kitchen's or delivery partner's payout set-up (finance.view for the country, or
    partners.view for the kitchen's city / riders.view for the delivery partner's country)."""
    payee_id, country, _, _ = await _payee(db, kind, target_id)
    _admin_scope(admin, kind, country, await _city_code(db, kind, payee_id), edit=False)
    return await _setup(db, kind, payee_id, country, refresh)


@router.post("/payees/{kind}/{target_id}/payout-account/link")
async def payee_link(kind: Literal["restaurant", "rider"], target_id: uuid.UUID, data: AdminLink,
                     admin: Annotated[AdminContext, Depends(get_admin)], db: DB) -> dict:
    """A link for the payee to set up payouts on the provider's pages (opens the account
    if there isn't one). It works for 7 days and makes a fresh Stripe link each time it
    is opened. ``send`` also sends it to them. null when the provider has no hosted
    set-up or the account is already ready."""
    from shared import outbox

    payee_id, country, city, profile = await _payee(db, kind, target_id)
    _admin_scope(admin, kind, country, await _city_code(db, kind, payee_id), edit=True)
    try:
        acct, url = await payouts.open_account(db, kind, payee_id, country, profile)
    except FinanceError as e:
        raise _bad(e) from e
    except PayoutError as e:
        raise _provider_failed(e) from e
    link = connect.kept_link(acct) if url else None
    sent = False
    if link and data.send:
        await outbox.add(db, "payout.setup_link", kind, payee_id, {
            "payee_type": kind, "payee_id": str(payee_id), "link": link, "provider": acct.provider, "user_id": None}, "finance")
        sent = True
    from core_api.modules.audit import service as audit

    await audit.record(db, actor_id=admin.user.id, action="payout_account.link", entity_type="payout_account", entity_id=acct.id,
                       scope=country, after={"payee_type": kind, "sent": sent})
    return {"link": link, "expires_in_days": connect.LINK_DAYS if link else None, "sent": sent,
            **(await _setup(db, kind, payee_id, country, False))}


@router.get("/payout-onboarding", response_class=RedirectResponse, status_code=status.HTTP_302_FOUND)
async def payout_onboarding(db: DB, t: str = Query(..., max_length=200)) -> RedirectResponse:
    """The link people keep (and Stripe's refresh_url): checks the signed token and
    redirects to a fresh Stripe onboarding page, or to the website's /payouts/done page
    (already set up, link expired, or Stripe unavailable)."""
    from shared.config import get_settings

    web = get_settings().identity.PUBLIC_WEB_URL.rstrip("/") + connect.WEB_PAGE
    acct_id = connect.read_token(t)
    acct = await db.get(PayoutAccount, acct_id) if acct_id else None
    if acct is None:
        return RedirectResponse(f"{web}?status=expired", status.HTTP_302_FOUND)
    app = connect.APP_OF.get(acct.payee_type, "kitchen")
    try:
        if connect.state(acct) != "ready":
            await connect.sync(db, acct)
        url = await connect.fresh_link(acct)
    except PayoutError:
        return RedirectResponse(f"{web}?app={app}&status=unavailable", status.HTTP_302_FOUND)
    return RedirectResponse(url or f"{web}?app={app}", status.HTTP_302_FOUND)


# ── Stripe webhooks for payouts (R10) ─────────────────────────────────────────

async def _stripe_event(request: Request, db: AsyncSession, secret: str) -> dict:
    import json

    import stripe

    payload = await request.body()
    try:
        stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""), secret)
    except Exception:  # noqa: BLE001 - a bad signature, an empty secret or a body that isn't JSON
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Invalid signature")
    event = json.loads(payload)
    return {"received": True, "result": await connect.apply_event(db, event)}


@router.post("/stripe/connect/webhook")
async def stripe_connect_webhook(request: Request, db: DB) -> dict:
    """Connect endpoint (events on connected accounts): account.updated,
    account.application.deauthorized, payout.failed, payout.paid. Signed with
    STRIPE_CONNECT_WEBHOOK_SECRET (else STRIPE_WEBHOOK_SECRET); each event applied once."""
    from shared.config import get_settings

    p = get_settings().payments
    return await _stripe_event(request, db, p.STRIPE_CONNECT_WEBHOOK_SECRET or p.STRIPE_WEBHOOK_SECRET)


@router.post("/stripe/webhook")
async def stripe_payouts_webhook(request: Request, db: DB) -> dict:
    """Account endpoint for payouts: transfer.created, transfer.updated, transfer.reversed
    (a reversed transfer shows as reversed; retry pays it again). Signed with
    STRIPE_PAYOUTS_WEBHOOK_SECRET (else STRIPE_WEBHOOK_SECRET); each event applied once."""
    from shared.config import get_settings

    p = get_settings().payments
    return await _stripe_event(request, db, p.STRIPE_PAYOUTS_WEBHOOK_SECRET or p.STRIPE_WEBHOOK_SECRET)


@router.get("/contribution")
async def contribution(
    admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
    scope: str = Query(pattern=r"^[A-Z]{2}(-[A-Z0-9]{1,3}(-[A-Z0-9]{2,5})?)?$"), start: date = Query(...), end: date = Query(...),
) -> dict:
    """Contribution per order, by city: what the platform keeps after payment fees, rider
    pay (tips excluded), platform-funded offers and the refunds it pays."""
    from core_api.modules.finance.service.contribution import contribution as build

    admin.require("finance.view", scope)
    try:
        return await build(db, scope, start, end)
    except FinanceError as e:
        raise _bad(e)


@router.get("/reconciliation", response_model=None)
async def reconciliation(
    admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
    country: str = Query(pattern=r"^[A-Z]{2}$"), start: date = Query(...), end: date = Query(...),
    format: Literal["json", "csv"] = "json",
) -> dict | PlainTextResponse:
    """Captured vs refunded vs owed (tax, restaurants, riders, platform), by
    provider, with every order that doesn't line up. CSV for spreadsheets."""
    admin.require("finance.view", country)
    try:
        report = await payouts.reconciliation(db, country, start, end)
    except FinanceError as e:
        raise _bad(e)
    if format == "json":
        return report
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "key", "value"])
    for section in ("orders", "money"):
        for k, v in report[section].items():
            w.writerow([section, k, v])
    for provider, vals in report["by_provider"].items():
        for k, v in vals.items():
            w.writerow([f"provider:{provider}", k, v])
    for issue in report["issues"]:
        w.writerow(["issue", issue["issue"], issue["order_id"]])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=reconciliation-{country}-{start}-{end}.csv"})


# ── R39: chargebacks (payments/service/disputes.py) ──────────────────────────

EVIDENCE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}
EVIDENCE_MAX = 5 * 1024 * 1024


async def _dispute(db: AsyncSession, admin: AdminContext, dispute_id: uuid.UUID, permission: str, lock: bool = False):  # type: ignore[no-untyped-def]
    from core_api.modules.payments.models import PaymentDispute

    d = await db.get(PaymentDispute, dispute_id, with_for_update=lock)
    if d is None or not admin.can(permission, d.market_city or d.country or "*"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Dispute not found")
    return d


async def _names(db: AsyncSession, ids: set) -> dict:  # type: ignore[type-arg]
    from core_api.modules.catalog.models.restaurant import Restaurant

    if not ids:
        return {}
    return {r.id: r.name for r in (await db.execute(select(Restaurant).where(Restaurant.id.in_(ids)))).scalars()}


@router.get("/disputes")
async def list_disputes(admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB,
                        country: str = Query(pattern=r"^[A-Z]{2}$"),
                        state: Literal["open", "closed", "all"] = "all") -> list[dict]:
    """Chargebacks in a country, newest first: open ones hold the restaurant's share from its next payout."""
    from core_api.modules.payments.models import PaymentDispute
    from core_api.modules.payments.service.disputes import dispute_out

    admin.require("finance.view", country)
    q = select(PaymentDispute).where(PaymentDispute.country == country).order_by(PaymentDispute.opened_at.desc()).limit(200)
    if state == "open":
        q = q.where(PaymentDispute.outcome.is_(None))
    elif state == "closed":
        q = q.where(PaymentDispute.outcome.is_not(None))
    rows = (await db.execute(q)).scalars().all()
    names = await _names(db, {d.restaurant_id for d in rows if d.restaurant_id})
    return [dispute_out(d, names.get(d.restaurant_id)) for d in rows]


@router.get("/disputes/{dispute_id}")
async def get_dispute(dispute_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("finance.view"))],
                      db: DB) -> dict:
    from core_api.modules.payments.service.disputes import dispute_out

    d = await _dispute(db, admin, dispute_id, "finance.view")
    return dispute_out(d, (await _names(db, {d.restaurant_id} if d.restaurant_id else set())).get(d.restaurant_id))


@router.post("/disputes/{dispute_id}/evidence", status_code=status.HTTP_201_CREATED)
async def add_dispute_evidence(dispute_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("finance.edit"))],
                               db: DB, note: Annotated[str, Form(max_length=4000)] = "",
                               file: Annotated[UploadFile | None, File()] = None) -> dict:
    """A file (photo or PDF: the receipt, a delivery photo, the chat...) and/or a note for the dispute's evidence."""
    from datetime import UTC, datetime

    from core_api.modules.payments.service.disputes import dispute_out
    from shared.providers.storage import get_storage

    d = await _dispute(db, admin, dispute_id, "finance.edit", lock=True)
    if d.outcome is not None or d.evidence_submitted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "DISPUTE_CLOSED", "message": "Evidence was already sent for this dispute"})
    if file is None and not note.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "EVIDENCE_EMPTY", "message": "Add a file or a note"})
    entry: dict = {"n": len(d.evidence or []) + 1, "note": note.strip()[:4000], "uploaded_at": datetime.now(UTC).isoformat(),
                   "by": str(admin.user.id)}
    if file is not None:
        ctype = (file.content_type or "").split(";")[0]
        if ctype not in EVIDENCE_TYPES:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                                detail={"code": "FILE_TYPE", "message": "Send a JPEG, PNG or WebP photo, or a PDF"})
        data = await file.read(EVIDENCE_MAX + 1)
        if not data or len(data) > EVIDENCE_MAX:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail={"code": "FILE_SIZE", "message": "Files can be up to 5 MB"})
        key = f"dispute_evidence/{d.id}/{uuid.uuid4()}.{EVIDENCE_TYPES[ctype]}"
        await get_storage().put(key, data, ctype)
        entry.update({"key": key, "name": (file.filename or f"evidence.{EVIDENCE_TYPES[ctype]}")[:120], "content_type": ctype,
                      "size": len(data)})
    d.evidence = [*(d.evidence or []), entry]
    await db.flush()
    return dispute_out(d)


@router.get("/disputes/{dispute_id}/evidence/{number}", response_class=Response)
async def view_dispute_evidence(dispute_id: uuid.UUID, number: int,
                                admin: Annotated[AdminContext, Depends(require_permission("finance.view"))], db: DB) -> Response:
    from shared.providers.storage import get_storage

    d = await _dispute(db, admin, dispute_id, "finance.view")
    e = next((e for e in d.evidence or [] if e.get("n") == number and e.get("key")), None)
    got = await get_storage().get(e["key"]) if e else None
    if got is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found")
    return Response(content=got[0], media_type=got[1], headers={"Cache-Control": "private, no-store"})


@router.post("/disputes/{dispute_id}/submit")
async def submit_dispute_evidence(dispute_id: uuid.UUID, admin: Annotated[AdminContext, Depends(require_permission("finance.edit"))],
                                  db: DB) -> dict:
    """Send the evidence to the payment provider (once). Stripe decides; its charge.dispute.closed event
    then releases the hold or records the loss. The local fake provider decides at once, as Stripe test
    mode does: a note "winning_evidence" wins, "losing_evidence" loses."""
    from datetime import UTC, datetime

    from core_api.modules.payments.service import disputes as DS
    from core_api.modules.payments.service import stripe_svc
    from shared.providers.storage import get_storage

    d = await _dispute(db, admin, dispute_id, "finance.edit", lock=True)
    if d.outcome is not None or d.evidence_submitted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"code": "DISPUTE_CLOSED", "message": "Evidence was already sent for this dispute"})
    if not d.evidence:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "EVIDENCE_EMPTY", "message": "Add evidence first"})
    text = "\n\n".join(e["note"] for e in d.evidence if e.get("note"))
    if d.provider == "stripe":
        files = []
        for e in d.evidence:
            if e.get("key") and (got := await get_storage().get(e["key"])):
                files.append((e.get("name") or "evidence", got[0], got[1]))
        try:
            await stripe_svc.submit_dispute_evidence(d.provider_dispute_id, text, files)
        except Exception as e:  # noqa: BLE001 - the provider refused: say so, keep it unsent
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail={"code": "PROVIDER_ERROR", "message": str(e)[:300]})
    d.evidence_submitted_at = datetime.now(UTC)
    d.status = "under_review"
    await audit.record(db, actor_id=admin.user.id, action="dispute.evidence_submitted", entity_type="payment_dispute",
                       entity_id=d.id, scope=d.market_city or d.country or "*", after={"items": len(d.evidence)})
    if d.provider == "fake" and ("winning_evidence" in text or "losing_evidence" in text):
        await DS.apply_dispute_event(db, "fake", {"dispute": {
            "id": d.provider_dispute_id, "status": "won" if "winning_evidence" in text else "lost"}})
    await db.flush()
    return DS.dispute_out(d)
