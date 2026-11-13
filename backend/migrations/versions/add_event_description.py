"""Add events.description as a first-class column.

Revision ID: add_event_description
Revises: xxxx_remove_unused_tables
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "add_event_description"
down_revision: Union[str, Sequence[str], None] = "xxxx_remove_unused_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ``description`` used to live only inside the JSONB ``raw`` payload, which
    # made the Event Stream show "No description supplied" for API events that
    # did include one. Persist it like every other normalized field.
    op.add_column("events", sa.Column("description", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("events", "description")
