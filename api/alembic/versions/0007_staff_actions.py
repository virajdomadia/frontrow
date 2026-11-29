"""Staff audit log (L7): every staff change to a customer's order (refund, resent ticket) or a
business (approve, reject, suspend, reinstate) is recorded with who did it and why. Also one
`refunded` email per order, however many refund calls overlap.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "staff_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("staff_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("business_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["staff_id"], ["users.id"], name=op.f("fk_staff_actions_staff_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_staff_actions_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["business_id"], ["businesses.id"],
            name=op.f("fk_staff_actions_business_id_businesses"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_staff_actions")),
    )  # fmt: skip
    op.create_index("ix_staff_actions_order_id", "staff_actions", ["order_id"])
    op.create_index("ix_staff_actions_business_id", "staff_actions", ["business_id"])
    # One "refunded" email per order (as 0006 does for show_cancelled).
    op.create_index(
        "uq_email_outbox_refunded_order", "email_outbox", ["order_id"], unique=True,
        postgresql_where=sa.text("kind = 'refunded'"),
    )  # fmt: skip


def downgrade() -> None:
    op.drop_index("uq_email_outbox_refunded_order", table_name="email_outbox")
    op.drop_index("ix_staff_actions_business_id", table_name="staff_actions")
    op.drop_index("ix_staff_actions_order_id", table_name="staff_actions")
    op.drop_table("staff_actions")
