"""The countries we operate in come from Markets (the countries table), not
from lists in the code: sign-up, phone sign-in and new kitchens are checked
against it, so launching a third country is a row an admin adds, not a deploy.

    country exists and isn't draft        -> sign up / open a kitchen there
    a kitchen's currency                  == its country's currency
    a phone number for a country          starts with its phone_code
"""
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class CountryInfo:
    code: str
    currency: str
    phone_code: str
    locales: tuple[str, ...]
    status: str

    @property
    def default_locale(self) -> str:
        """English for the country when it has it (en-IN, en-US), else its first language."""
        english = f"en-{self.code}"
        return english if english in self.locales else (self.locales[0] if self.locales else "en-US")


async def lookup(db: AsyncSession, code: str) -> CountryInfo | None:
    from core_api.modules.markets.models import Country

    c = (await db.execute(select(Country).where(Country.code == code.upper()))).scalar_one_or_none()
    if c is None:
        return None
    return CountryInfo(code=c.code, currency=c.currency, phone_code=c.phone_code, locales=tuple(c.locales or ()),
                       status=c.status)


async def open_currencies(db: AsyncSession) -> set[str]:
    """The currencies of every country that isn't a draft."""
    from core_api.modules.markets.models import Country

    return set((await db.execute(select(Country.currency).where(Country.status != "draft"))).scalars())


def _bad(code: str, message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": code, "message": message})


class WrongCountry(HTTPException):
    """Spec 03 section 2: this deployment serves another country. 409, rendered by core_api/errors.py as
    {"code": "wrong_country", "country": <the other>, "site": <its markets.json entry>} so a client can send
    the person to the right place."""

    def __init__(self, country: str) -> None:
        from shared import markets
        from shared.config import get_settings

        s = get_settings()
        self.country = country.upper()
        self.site = markets.site(self.country, markets.environment(s.APP_ENV, s.production_named))
        name = self.site["name"] if self.site else self.country
        super().__init__(status.HTTP_409_CONFLICT, detail={
            "code": "wrong_country", "country": self.country, "message": f"BhojanGo in {name} is a separate site"})


def own_country() -> str | None:
    """The country this deployment serves (DEPLOYMENT_COUNTRY), or None: every country (local stacks, tests)."""
    from shared.config import get_settings

    return get_settings().deployment_country


def ensure_own_country(code: str | None) -> None:
    """Every write that brings a country's data in (sign-up, a kitchen, a market, an order) calls this first:
    another country's -> 409 wrong_country. ``code`` may be a market code (IN-TG-HYD: its first two letters).
    Nothing to check without DEPLOYMENT_COUNTRY or a code."""
    own = own_country()
    if own and code and code.strip()[:2].upper() != own:
        raise WrongCountry(code.strip()[:2])


def ensure_own_phone(phone: str | None) -> None:
    """A phone number of another of our countries (its country code: +91 on the US deployment) -> 409
    wrong_country. A number of a country we don't serve (a Canadian +1, a UK +44) is the traveller's own:
    allowed, as before."""
    own = own_country()
    if not own or not phone:
        return
    from shared import markets
    from shared.config import get_settings
    from shared.phone import normalize

    s = get_settings()
    e164 = normalize(phone) if phone.startswith("+") else normalize(phone, own)
    other = markets.country_of_phone(e164, markets.environment(s.APP_ENV, s.production_named)) if e164 else None
    if other and other != own:
        raise WrongCountry(other)


async def foreign_open_countries(db: AsyncSession) -> list[str]:
    """Countries in the table that aren't drafts and aren't the deployment's own: core-api refuses to start
    with any (spec 03 section 1). Empty without DEPLOYMENT_COUNTRY."""
    from core_api.modules.markets.models import Country

    own = own_country()
    if own is None:
        return []
    rows = await db.execute(select(Country.code).where(Country.status != "draft", Country.code != own))
    return sorted(rows.scalars())


async def require_open(db: AsyncSession, code: str) -> CountryInfo:
    """The country, if it exists and isn't a draft; else 422 COUNTRY_NOT_AVAILABLE.
    Another deployment's country: 409 wrong_country (spec 03), checked first."""
    ensure_own_country(code)
    c = await lookup(db, code)
    if c is None or c.status == "draft":
        raise _bad("COUNTRY_NOT_AVAILABLE", f"We don't operate in {code} yet")
    return c


def require_phone_in(country: CountryInfo, phone: str | None) -> str | None:
    """R38: a real phone number, as E.164 (shared/phone.py). Typed without a "+", it is read as this
    country's (98765 43210 in India, (208) 555-0123 in the US); with one, any country's number is
    fine (a US number for an India address). Only a number that isn't valid at all is refused
    (422 PHONE_INVALID); clients show that in the person's language."""
    if phone is None:
        return None
    from shared.phone import normalize

    e164 = normalize(phone, country.code) or (None if phone.startswith("+") else normalize(f"+{phone}"))
    if e164 is None:
        raise _bad("PHONE_INVALID", "That isn't a valid phone number")
    return e164


def require_currency_of(country: CountryInfo, currency: str) -> None:
    if currency != country.currency:
        raise _bad("CURRENCY_MISMATCH", f"Restaurants in {country.code} charge in {country.currency}")


async def require_known_currency(db: AsyncSession, currency: str) -> None:
    if currency not in await open_currencies(db):
        raise _bad("CURRENCY_NOT_AVAILABLE", f"We don't charge in {currency}")
