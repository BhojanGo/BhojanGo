"""Spec 03 section 6: one country's totals, the only thing that crosses between the deployments.

Numbers only: no ids, names, phone numbers, emails, addresses, cities or kitchens. Money in the country's own
currency as integer minor units (cents, paise). ``CountryTotals`` is closed (extra="forbid"): a test fails when any
other field appears.

For the days ``first`` to ``last`` (both included) on the country's own clock (countries.timezone):
    orders_placed / _delivered / _cancelled   orders placed in the period, and of those how many were delivered
                                              or cancelled (by now)
    order_value_minor                         what the delivered ones cost the customers (order totals)
    refunds_minor                             refunds made in the period
    kitchen_payouts_minor                     kitchen payout statements paid in the period
    active_kitchens / _delivery_partners      kitchens and delivery partners with a delivered order in the period
    new_customers                             customer accounts made in the period
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

MAX_DAYS = 366


class CountryTotals(BaseModel):
    """GET /internal/v1/totals: exactly these numbers, nothing else."""

    model_config = ConfigDict(extra="forbid")

    orders_placed: int = Field(ge=0)
    orders_delivered: int = Field(ge=0)
    orders_cancelled: int = Field(ge=0)
    order_value_minor: int = Field(ge=0)
    refunds_minor: int = Field(ge=0)
    kitchen_payouts_minor: int = Field(ge=0)
    active_kitchens: int = Field(ge=0)
    active_delivery_partners: int = Field(ge=0)
    new_customers: int = Field(ge=0)


class PeriodError(ValueError):
    pass


def check_period(first: date, last: date) -> None:
    if last < first:
        raise PeriodError("`to` is before `from`")
    if (last - first).days + 1 > MAX_DAYS:
        raise PeriodError(f"at most {MAX_DAYS} days at a time")


def _minor(amount: Decimal | int | None) -> int:
    return int((Decimal(amount or 0) * 100).to_integral_value())


async def country_totals(db: AsyncSession, code: str, first: date, last: date) -> CountryTotals:
    """``code``'s totals (a country in the countries table: its currency and clock)."""
    from core_api.modules.finance.models import PayoutStatement
    from core_api.modules.identity.models.user import User
    from core_api.modules.markets.models import Country
    from core_api.modules.orders.models.order import Order
    from core_api.modules.payments.models.payment import Refund
    from core_api.modules.payments.service.lookup import NOT_REFUNDED

    check_period(first, last)
    country = (await db.execute(select(Country).where(Country.code == code))).scalar_one_or_none()
    if country is None:
        return CountryTotals(**{k: 0 for k in CountryTotals.model_fields})
    tz = ZoneInfo(country.timezone)
    start = datetime.combine(first, time(0), tz)
    end = datetime.combine(last + timedelta(days=1), time(0), tz)
    currency = country.currency

    placed = (Order.currency == currency, Order.placed_at >= start, Order.placed_at < end)
    delivered = (*placed, Order.status == "delivered")
    row = (await db.execute(select(
        func.count(Order.id),
        func.count(Order.id).filter(Order.status == "delivered"),
        func.count(Order.id).filter(Order.status == "cancelled"),
    ).where(*placed))).one()
    value, kitchens, partners = (await db.execute(select(
        func.coalesce(func.sum(Order.total), 0),
        func.count(func.distinct(Order.restaurant_id)),
        func.count(func.distinct(Order.driver_id)),
    ).where(*delivered))).one()
    refunds = (await db.execute(select(func.coalesce(func.sum(Refund.amount), 0)).where(
        Refund.currency == currency, Refund.status.not_in(NOT_REFUNDED),
        Refund.created_at >= start, Refund.created_at < end))).scalar_one()
    payouts = (await db.execute(select(func.coalesce(func.sum(PayoutStatement.amount), 0)).where(
        PayoutStatement.payee_type == "restaurant", PayoutStatement.status == "paid",
        PayoutStatement.currency == currency,
        PayoutStatement.transferred_at >= start, PayoutStatement.transferred_at < end))).scalar_one()
    customers = (await db.execute(select(func.count(User.id)).where(
        User.role == "customer", User.country == code, User.created_at >= start, User.created_at < end))).scalar_one()
    return CountryTotals(
        orders_placed=row[0], orders_delivered=row[1], orders_cancelled=row[2], order_value_minor=_minor(value),
        refunds_minor=int(refunds), kitchen_payouts_minor=max(int(payouts), 0), active_kitchens=kitchens,
        active_delivery_partners=partners, new_customers=customers)
