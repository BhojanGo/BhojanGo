import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.modules.payments.models.payment import PaymentIntent, Wallet, WalletTransaction

_CENTS = Decimal("0.01")


def _money(value: object) -> Decimal:
    """Coerce a numeric input to an exact 2-decimal money Decimal (major units)."""
    return Decimal(str(value)).quantize(_CENTS, rounding=ROUND_HALF_UP)


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_intent(self, **kwargs) -> PaymentIntent:  # type: ignore[no-untyped-def]
        intent = PaymentIntent(**kwargs)
        self.session.add(intent)
        await self.session.flush()
        await self.session.refresh(intent)
        return intent

    async def get_by_id(self, intent_id: uuid.UUID, *, for_update: bool = False) -> PaymentIntent | None:
        stmt = select(PaymentIntent).where(PaymentIntent.id == intent_id)
        result = await self.session.execute(stmt.with_for_update() if for_update else stmt)
        return result.scalar_one_or_none()

    async def get_by_order_id(self, order_id: uuid.UUID) -> PaymentIntent | None:
        result = await self.session.execute(
            select(PaymentIntent).where(PaymentIntent.order_id == order_id).order_by(PaymentIntent.created_at.desc())
        )
        return result.scalars().first()

    async def list_by_order_id(self, order_id: uuid.UUID) -> list[PaymentIntent]:
        result = await self.session.execute(
            select(PaymentIntent).where(PaymentIntent.order_id == order_id).order_by(PaymentIntent.created_at)
        )
        return list(result.scalars().all())

    async def other_succeeded(self, order_id: uuid.UUID, intent_id: uuid.UUID) -> PaymentIntent | None:
        """R54: another payment of this order that was captured (refunded since or not)."""
        result = await self.session.execute(select(PaymentIntent).where(
            PaymentIntent.order_id == order_id, PaymentIntent.id != intent_id,
            PaymentIntent.status.in_(("succeeded", "partially_refunded", "refunded"))).order_by(PaymentIntent.created_at))
        return result.scalars().first()

    async def get_by_idempotency_key(self, key: str) -> PaymentIntent | None:
        result = await self.session.execute(select(PaymentIntent).where(PaymentIntent.idempotency_key == key))
        return result.scalar_one_or_none()

    async def get_by_provider_id(self, provider_id: str, *, for_update: bool = False) -> PaymentIntent | None:
        stmt = select(PaymentIntent).where(PaymentIntent.provider_payment_id == provider_id)
        if for_update:  # webhooks: serialise concurrent deliveries of the same event
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_status(self, intent_id: uuid.UUID, status: str) -> PaymentIntent | None:
        await self.session.execute(update(PaymentIntent).where(PaymentIntent.id == intent_id).values(status=status))
        return await self.get_by_id(intent_id)


class WalletRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create(self, user_id: uuid.UUID, currency: str = "USD", *, for_update: bool = False) -> Wallet:
        stmt = select(Wallet).where(Wallet.user_id == user_id)
        if for_update:
            # Lock the wallet row so concurrent credit/debit serialize and cannot race
            # on the read-modify-write of the balance (no-op on backends without FOR UPDATE).
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        wallet = result.scalar_one_or_none()
        if not wallet:
            wallet = Wallet(user_id=user_id, currency=currency, balance=Decimal("0"))
            self.session.add(wallet)
            await self.session.flush()
            await self.session.refresh(wallet)
        return wallet

    async def credit(self, user_id: uuid.UUID, amount: float | Decimal, description: str, reference_id: str | None = None, reference_type: str | None = None) -> tuple[Wallet, WalletTransaction]:
        amount = _money(amount)
        wallet = await self.get_or_create(user_id, for_update=True)
        wallet.balance = _money(wallet.balance + amount)
        tx = WalletTransaction(
            user_id=user_id,
            type="credit",
            amount=amount,
            currency=wallet.currency,
            balance_after=wallet.balance,
            description=description,
            reference_id=reference_id,
            reference_type=reference_type,
        )
        self.session.add(tx)
        await self.session.flush()
        await self.session.refresh(tx)
        return wallet, tx

    async def debit(self, user_id: uuid.UUID, amount: float | Decimal, description: str, reference_id: str | None = None, reference_type: str | None = None) -> tuple[Wallet, WalletTransaction]:
        amount = _money(amount)
        # Lock the row first: the balance check and decrement must be atomic, otherwise two
        # concurrent debits can both pass the check and overdraw the wallet.
        wallet = await self.get_or_create(user_id, for_update=True)
        if wallet.balance < amount:
            from fastapi import HTTPException, status as http_status
            raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail={"code": "INSUFFICIENT_WALLET_BALANCE", "message": "Insufficient wallet balance"})
        wallet.balance = _money(wallet.balance - amount)
        tx = WalletTransaction(
            user_id=user_id,
            type="debit",
            amount=amount,
            currency=wallet.currency,
            balance_after=wallet.balance,
            description=description,
            reference_id=reference_id,
            reference_type=reference_type,
        )
        self.session.add(tx)
        await self.session.flush()
        await self.session.refresh(tx)
        return wallet, tx

    async def list_transactions(self, user_id: uuid.UUID, page: int = 1, limit: int = 20) -> tuple[list[WalletTransaction], int]:
        where = WalletTransaction.user_id == user_id
        total = (await self.session.execute(select(func.count(WalletTransaction.id)).where(where))).scalar_one()
        result = await self.session.execute(
            select(WalletTransaction).where(where).order_by(WalletTransaction.created_at.desc()).offset((page - 1) * limit).limit(limit)
        )
        return result.scalars().all(), total  # type: ignore[return-value]
