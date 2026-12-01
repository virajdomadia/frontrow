"""v4 contracts: the signed scan list and the offline scan sync (M5b), and the demo door."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas import ApiModel

SyncStatus = Literal["confirmed", "duplicate_flagged", "rejected"]


class SignedScanList(ApiModel):
    payload: str = Field(
        description="JSON, kept as sent: {v, show, issued_at, valid_until, sold, tickets[{id, h, "
        "seat, name, in_at}]}. `h` = base64url(sha512(QR token))[:16 bytes], never the token."
    )
    signature: str = Field(description="Ed25519 over the payload's UTF-8 bytes, base64.")
    key_id: str = Field(description="Which key signed it (first 16 hex of sha256(public key)).")


class ScanKey(ApiModel):
    key: str = Field(description="Ed25519 public key, base64 (32 bytes).")
    key_id: str


class OfflineScan(ApiModel):
    client_scan_id: UUID = Field(description="Made on the phone per scan; a resend is a no-op.")
    show_id: UUID
    ticket_id: UUID
    scanned_at: datetime = Field(description="The phone's clock when the door let them in.")


class SyncIn(ApiModel):
    device: str = Field(min_length=1, max_length=64, description="Which phone (flagged list).")
    scans: list[OfflineScan] = Field(min_length=1, max_length=500)


class SyncResult(ApiModel):
    client_scan_id: UUID
    status: SyncStatus = Field(
        description="`confirmed`: the first scan of the ticket the server saw. "
        "`duplicate_flagged`: the ticket was already in. `rejected`: no such ticket for the show "
        "(refunded after the list was made), or a show this account can't scan (each scan is "
        "decided alone, so one never blocks the rest)."
    )
    seat: str | None = None
    first_in_at: datetime | None = Field(default=None, description="When the ticket was admitted.")


class ShowCount(ApiModel):
    show_id: UUID
    admitted: int
    sold: int


class SyncOut(ApiModel):
    results: list[SyncResult]
    shows: list[ShowCount]


class FlaggedScan(ApiModel):
    client_scan_id: UUID
    status: Literal["duplicate_flagged", "rejected"]
    seat: str | None
    name: str | None
    device: str
    scanned_at: datetime
    first_in_at: datetime | None


class Flagged(ApiModel):
    show_id: UUID
    admitted: int
    sold: int
    flagged: list[FlaggedScan]


class DemoDoorShow(ApiModel):
    id: UUID
    film: str
    starts_at: datetime
    screen: str


class DemoDoorTicket(ApiModel):
    seat: str
    qr_token: str = Field(description="A demo ticket's QR, for the demo door only.")


class DemoDoor(ApiModel):
    show: DemoDoorShow
    tickets: list[DemoDoorTicket]
    scanned: int = Field(description="Demo tickets already let in (reset after 15 idle minutes).")
