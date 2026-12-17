"""Add operational incident history only."""

import sqlalchemy as sa

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_incidents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("first_seen", sa.Float(), nullable=False),
        sa.Column("last_seen", sa.Float(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("recovered_at", sa.Float(), nullable=True),
    )
    op.create_index("ix_system_incidents_last_seen", "system_incidents", ["last_seen"])


def downgrade() -> None:
    op.drop_index("ix_system_incidents_last_seen", table_name="system_incidents")
    op.drop_table("system_incidents")
