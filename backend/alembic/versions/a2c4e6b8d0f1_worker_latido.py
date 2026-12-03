"""propiedad (worker_id) y latido (heartbeat_at) de trabajos y evaluaciones del Playground

Revision ID: a2c4e6b8d0f1
Revises: f3b5d7e9a1c4
"""
import sqlalchemy as sa
from alembic import op

revision = 'a2c4e6b8d0f1'
down_revision = 'f3b5d7e9a1c4'
branch_labels = None
depends_on = None

TABLES = ("jobs", "playground_runs")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("worker_id", sa.Text(), nullable=True))
        op.add_column(table, sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_column(table, "heartbeat_at")
        op.drop_column(table, "worker_id")
