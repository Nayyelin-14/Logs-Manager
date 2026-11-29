"""Track which operator created an alert rule.

The email delivery fallback chain ends at the rule creator, so the row needs
to remember the creator's address. ``created_by`` is nullable because seed and
pre-existing rules have no known creator.

Revision ID: add_rule_creator_email
Revises: add_event_description
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "add_rule_creator_email"
down_revision: Union[str, Sequence[str], None] = "add_event_description"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "alert_rules", sa.Column("created_by", sa.String(length=255), nullable=True)
    )
    # Existing rules were authored by the tenant's admins; there is no reliable
    # mapping from an old rule to a person, so leave historical rows NULL and
    # let delivery fall through to the tenant recipients.
    op.create_index(
        "ix_alert_rules_created_by", "alert_rules", ["created_by"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_alert_rules_created_by", table_name="alert_rules")
    op.drop_column("alert_rules", "created_by")
