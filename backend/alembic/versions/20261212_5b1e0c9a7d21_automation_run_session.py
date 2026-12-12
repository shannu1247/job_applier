"""automation run session fields

Revision ID: 5b1e0c9a7d21
Revises: 76ceed3deec4
Create Date: 2026-12-12 02:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5b1e0c9a7d21"
down_revision: str | Sequence[str] | None = "76ceed3deec4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("automation_runs", sa.Column("worker_session_id", sa.String(64)))
    op.add_column("automation_runs", sa.Column("message", sa.Text()))
    op.add_column("automation_runs", sa.Column("page_title", sa.String(500)))
    op.add_column("automation_runs", sa.Column("evidence", sa.Text()))
    op.add_column(
        "automation_runs", sa.Column("submit_pressed_at", sa.DateTime(timezone=True))
    )


def downgrade() -> None:
    for col in ("submit_pressed_at", "evidence", "page_title", "message", "worker_session_id"):
        op.drop_column("automation_runs", col)
