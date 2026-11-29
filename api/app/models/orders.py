"""orders + order_seats + tickets + webhook_events (06 §A).

`tickets` carries the one constraint the whole engine leans on: UNIQUE (show_id, seat_id) —
the final guard on confirm, so even a Redis mishap cannot double-sell.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedMixin, UuidMixin, pg_enum
from app.models.enums import OrderChannel, OrderStatus


class Order(UuidMixin, CreatedMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_user_id_created_at", "user_id", "created_at"),
        Index("ix_orders_show_id_status", "show_id", "status"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sid: Mapped[str] = mapped_column(Text, nullable=False)
    show_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shows.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[OrderChannel] = mapped_column(
        pg_enum(OrderChannel, "order_channel"),
        nullable=False,
        server_default=OrderChannel.ONLINE.value,
    )
    status: Mapped[OrderStatus] = mapped_column(
        pg_enum(OrderStatus, "order_status"), nullable=False
    )
    subtotal_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    razorpay_order_id: Mapped[str | None] = mapped_column(Text, unique=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(Text)
    refund_id: Mapped[str | None] = mapped_column(Text)
    refund_reason: Mapped[str | None] = mapped_column(Text)
    payment_method: Mapped[str | None] = mapped_column(Text)  # receipt line
    # A counter sale's key from the till (L4): a retry or double tap is the same sale.
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a paid order was refunded: a refund after its week was paid out is clawed back (A4).
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    seats: Mapped[list["OrderSeat"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    tickets: Mapped[list["Ticket"]] = relationship(back_populates="order")


class OrderSeat(Base):
    """Freezes the price at order time (v3 dynamic pricing needs this)."""

    __tablename__ = "order_seats"

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    seat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("seats.id", ondelete="RESTRICT"), primary_key=True
    )
    tier_key: Mapped[str] = mapped_column(Text, nullable=False)
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped[Order] = relationship(back_populates="seats")


class Ticket(UuidMixin, CreatedMixin, Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("show_id", "seat_id"),
        Index("ix_tickets_user_id", "user_id"),
        Index("ix_tickets_order_id", "order_id"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    show_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shows.id", ondelete="CASCADE"), nullable=False
    )
    seat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("seats.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    order: Mapped[Order] = relationship(back_populates="tickets")


class WebhookEvent(Base):
    """Razorpay event id; a duplicate insert = replay, so the handler does nothing."""

    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EmailOutbox(UuidMixin, CreatedMixin, Base):
    """Customer emails about money (L5), recorded with the change they report and sent after it
    commits: a send can fail or be off without touching the refund (`services/outbox.py`)."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        Index("ix_email_outbox_created_at", "created_at"),
        Index("ix_email_outbox_status", "status"),
        Index(
            "uq_email_outbox_cancelled_order",
            "order_id",
            unique=True,
            postgresql_where=text("kind = 'show_cancelled'"),
        ),  # fmt: skip
        Index(
            "uq_email_outbox_refunded_order",
            "order_id",
            unique=True,
            postgresql_where=text("kind = 'refunded'"),
        ),  # fmt: skip
        CheckConstraint(
            "status in ('queued', 'sent', 'failed', 'not_sent', 'logged', 'skipped')",
            name="status",
        ),
    )

    to_email: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # show_cancelled · refunded · resend
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StaffAction(UuidMixin, CreatedMixin, Base):
    """The staff audit log (L7): who refunded an order, resent a ticket or decided a business,
    and why. Written in the same transaction as the change it records."""

    __tablename__ = "staff_actions"
    __table_args__ = (
        Index("ix_staff_actions_order_id", "order_id"),
        Index("ix_staff_actions_business_id", "business_id"),
    )

    staff_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    business_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE")
    )
    note: Mapped[str | None] = mapped_column(Text)
