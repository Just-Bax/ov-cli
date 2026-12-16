from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

MAX_MEMORY_CHARS = 400


def upgrade() -> None:
    op.create_table(
        "memory",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("instance", sa.Text()),
        sa.Column("skill", sa.Text()),
        sa.Column("thread_id", sa.Text()),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.CheckConstraint(f"length(text) BETWEEN 1 AND {MAX_MEMORY_CHARS}", name="text_valid"),
    )
    op.create_index("memory_by_created", "memory", ["created_at"])


def downgrade() -> None:
    raise NotImplementedError("This schema cannot be downgraded; restore agent.0025.bak.db instead.")
