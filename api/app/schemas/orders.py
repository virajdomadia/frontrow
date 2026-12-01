"""Orders and tickets contract (06 §C): `Order`, `TicketBundle`, `MyTickets`."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas import ApiModel
from app.schemas.catalog import Cert, ReviewOut

OrderStatus = Literal["pending", "paid", "expired", "refunded", "failed"]
GatewayMode = Literal["razorpay", "demo"]


class CreateOrder(ApiModel):
    show_id: UUID
    seat_ids: list[str] = Field(min_length=1, max_length=10)


class VerifyPayment(ApiModel):
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=256)


class OrderFilm(ApiModel):
    slug: str
    title: str
    cert: Cert | None
    poster_url: str
    runtime_min: int | None


class OrderCinema(ApiModel):
    id: UUID
    name: str
    area: str
    address: str


class OrderShow(ApiModel):
    id: UUID
    starts_at: datetime
    ends_at: datetime
    language: str
    format: str
    screen_name: str
    film: OrderFilm
    cinema: OrderCinema


class OrderSeatOut(ApiModel):
    seat_id: str
    label: str = Field(description='"G9"; "Balcony · C7" when a screen has a balcony.')
    tier_key: str
    tier_label: str
    price_paise: int


class Customer(ApiModel):
    name: str
    email: str


class Order(ApiModel):
    id: UUID
    status: OrderStatus
    show: OrderShow
    seats: list[OrderSeatOut]
    subtotal_paise: int
    fee_paise: int
    total_paise: int
    created_at: datetime
    paid_at: datetime | None
    payment_method: str | None = Field(description="Receipt line once paid.")
    pay_by: datetime = Field(description="A pending order expires 15 minutes after creation.")
    hold_expires_at: datetime | None = Field(
        description="While pending: when the seat holds lapse (the checkout countdown)."
    )
    refund_reason: str | None = Field(
        description="Paid after the hold lapsed: `seat_sold` (someone bought it) or "
        "`seat_unavailable` (the cinema took it off sale)."
    )
    refund_pending: bool = Field(description="Refunded, but the gateway hasn't taken it yet.")
    voided: bool = Field(
        default=False,
        description="Never captured (the seats couldn't sell when it arrived): the bank releases "
        "the hold itself, so there is no refund to wait for.",
    )
    gateway: GatewayMode = Field(
        description="`razorpay` → open Razorpay Checkout with `key_id`; `demo` → no keys are "
        "configured, pay with `POST /orders/{id}/demo-pay` (test mode, no money moves)."
    )
    razorpay_order_id: str | None
    key_id: str | None
    customer: Customer
    app_pay_token: str | None = Field(
        default=None,
        description="v4, pending Razorpay orders: for `/app-pay?order={id}&token=` (the website "
        "checkout the app opens in Expo Go), which reads `GET /orders/{id}/app-pay`.",
    )


class AppPay(ApiModel):
    """What `/app-pay` needs to open Razorpay for an app order, from the api, never the link."""

    key_id: str
    razorpay_order_id: str
    amount_paise: int
    film: str


class TicketOut(ApiModel):
    id: UUID
    seat_id: str
    label: str
    tier_label: str
    qr_token: str = Field(description="Signed token the QR encodes; the door verifies it.")
    checked_in_at: datetime | None


class MyReview(ApiModel):
    can_review: bool = Field(description="A ticket on this order was scanned in, not reviewed yet.")
    mine: ReviewOut | None = Field(description="The customer's review of this film, if any.")
    removed_reason: str | None = Field(
        default=None, description="Why staff removed it (only the author sees this)."
    )


class TicketBundle(ApiModel):
    order: Order
    tickets: list[TicketOut]
    emailed: bool = Field(
        default=False,
        description="The ticket link was emailed to the customer: false while this site has no "
        "SMTP, and for demo accounts, so the page never claims an email that didn't go.",
    )
    review: MyReview | None = Field(default=None, description="The customer's review (A1).")


class TicketGroup(ApiModel):
    order_id: UUID
    show: OrderShow
    seats: list[str]
    tier_labels: list[str]
    total_paise: int
    paid_at: datetime | None
    checked_in: int = Field(description="How many of these tickets were scanned at the door.")


class MyTickets(ApiModel):
    upcoming: list[TicketGroup]
    past: list[TicketGroup]
