"""v4: door scans synced from phones that were offline (M5b) and the phones push goes to (M4).
The ticket's `checked_in_at` stays the one truth for "admitted"; a checkin row records each
offline scan and what the server decided."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, UuidMixin


class Checkin(UuidMixin, CreatedMixin, Base):
    """One scan from a phone's offline queue. `client_scan_id` (made on the phone) makes a resent
    batch a no-op; `created_at` is when the server received it."""

    __tablename__ = "checkins"
    __table_args__ = (
        Index("ix_checkins_show_id_status", "show_id", "status"),
        CheckConstraint("status in ('confirmed', 'duplicate_flagged', 'rejected')", name="status"),
    )

    client_scan_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, nullable=False)
    show_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shows.id", ondelete="CASCADE"), nullable=False
    )
    # No foreign key: a refund deletes the ticket, and the scan of it stays on the record.
    ticket_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    scanned_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    device: Mapped[str] = mapped_column(Text, nullable=False)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)


class DeviceToken(UuidMixin, CreatedMixin, Base):
    """A phone's Expo push token (M4). One row per phone: registering it again moves it to the
    account signed in now. `sid` is the app session that registered it, so a shared demo
    account's pushes reach only the phone whose session caused them."""

    __tablename__ = "device_tokens"
    __table_args__ = (CheckConstraint("platform in ('android', 'ios')", name="platform"),)

    token: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sid: Mapped[str | None] = mapped_column(Text)
    platform: Mapped[str] = mapped_column(Text, nullable=False)
