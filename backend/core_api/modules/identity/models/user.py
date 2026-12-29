import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from shared.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Optional: phone-OTP sign-ups have no email until they add one.
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # R54: the customer chose Skip on "What should we call you?" (asked once)
    name_prompt_skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Role & Status
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="customer", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Loyalty
    loyalty_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Preferences
    preferred_currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    preferred_locale: Mapped[str] = mapped_column(String(10), default="en-US", nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False, index=True)

    # Social login
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    apple_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)

    # Passwords and two-step sign-in (Round 8, D5; service/passwords.py, service/totp.py).
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Admins: the authenticator secret, Fernet-encrypted; set once enrolment is confirmed.
    totp_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The last accepted 30-second step: a code is never accepted twice (RFC 6238 5.2).
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # R75: a QA account whose password sign-in needs no second step (sessions.mfa_waived; ignored in production).
    mfa_exempt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    # Push notifications
    fcm_token: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Dispatch pool (riders): NULL for real riders; "demo_sim" for the demo rider
    # simulator's riders (demo seed only). Realtime offers an order only within its pool.
    dispatch_pool: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email} role={self.role}>"
