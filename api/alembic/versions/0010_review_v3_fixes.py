"""v3 review fixes: refunds after a paid week are clawed back on the next statement
(`orders.refunded_at`, `payouts.clawback_paise`); a waitlist offer's clock starts when its
customer sees it (`waitlist.offer_seen_at`); a cancelled show closes its waitlist
(`waitlist.status = 'cancelled'`). Additive: old code keeps running during the rollout.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUS = "status in ('waiting', 'offered', 'claimed', 'lapsed', 'left')"
NEW_STATUS = "status in ('waiting', 'offered', 'claimed', 'lapsed', 'left', 'cancelled')"


def upgrade() -> None:
    op.add_column("orders", sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "payouts",
        sa.Column("clawback_paise", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.drop_constraint(op.f("ck_payouts_owed"), "payouts", type_="check")
    op.create_check_constraint(
        op.f("ck_payouts_owed"), "payouts", "owed_paise = sales_paise - fee_paise - clawback_paise"
    )
    op.add_column("waitlist", sa.Column("offer_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("ck_waitlist_status"), "waitlist", type_="check")
    op.create_check_constraint(op.f("ck_waitlist_status"), "waitlist", NEW_STATUS)


def downgrade() -> None:
    op.execute("update waitlist set status = 'left' where status = 'cancelled'")
    op.drop_constraint(op.f("ck_waitlist_status"), "waitlist", type_="check")
    op.create_check_constraint(op.f("ck_waitlist_status"), "waitlist", OLD_STATUS)
    op.drop_column("waitlist", "offer_seen_at")
    op.drop_constraint(op.f("ck_payouts_owed"), "payouts", type_="check")
    op.execute("update payouts set owed_paise = sales_paise - fee_paise")
    op.create_check_constraint(
        op.f("ck_payouts_owed"), "payouts", "owed_paise = sales_paise - fee_paise"
    )
    op.drop_column("payouts", "clawback_paise")
    op.drop_column("orders", "refunded_at")
