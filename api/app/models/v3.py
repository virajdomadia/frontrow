"""v3 (06 §A): reviews after scan-in (A1, A6), the waitlist for sold-out shows (A2) and the
payout ledger (A4)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, UuidMixin


class Review(UuidMixin, CreatedMixin, Base):
    """One rating (1–5) and optional words per customer per film, only with a ticket for it that
    was scanned in at the door. Staff remove abusive ones with a reason (kept, never shown)."""

    __tablename__ = "reviews"
    __table_args__ = (
        Index("uq_reviews_film_id_user_id", "film_id", "user_id", unique=True),
        Index("ix_reviews_created_at", "created_at"),
        CheckConstraint("rating between 1 and 5", name="rating"),
    )

    film_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("films.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    removed_reason: Mapped[str | None] = mapped_column(Text)
    removed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WaitlistEntry(UuidMixin, CreatedMixin, Base):
    """A customer in line for a sold-out show. `waiting` → `offered` (an exclusive 10-minute
    hold on `offered_seats` under the holder `wl:{id}`) → `claimed` (the hold moved to the
    customer's own) or `lapsed`; `left` when they step out; `cancelled` when the cinema cancels the
    show. One live entry per customer per show. An offer's clock starts when its customer first
    sees it (`offer_seen_at`); until then the seats wait for them, up to `OFFER_WAIT`."""

    __tablename__ = "waitlist"
    __table_args__ = (
        Index("ix_waitlist_show_id_status", "show_id", "status"),
        Index("ix_waitlist_user_id", "user_id"),
        Index(
            "uq_waitlist_live",
            "show_id",
            "user_id",
            unique=True,
            postgresql_where=text("status in ('waiting', 'offered')"),
        ),
        CheckConstraint("seats between 1 and 10", name="seats"),
        CheckConstraint(
            "status in ('waiting', 'offered', 'claimed', 'lapsed', 'left', 'cancelled')",
            name="status",
        ),
    )

    show_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shows.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    seats: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="waiting")
    offered_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    offered_seats: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    offer_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Payout(UuidMixin, CreatedMixin, Base):
    """A closed week's statement for one business, frozen when Frontrow staff marked it paid
    (A4). Ledger only: no money moves. `owed = sales − fee − clawback`, to the paisa, where
    `clawback` is refunds of already-paid weeks (and any shortfall carried in) taken off it."""

    __tablename__ = "payouts"
    __table_args__ = (
        UniqueConstraint("business_id", "week_start"),
        CheckConstraint("owed_paise = sales_paise - fee_paise - clawback_paise", name="owed"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    week_start: Mapped[date] = mapped_column(Date, nullable=False)  # a Monday, IST
    sales_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fee_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    clawback_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    owed_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paid_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
