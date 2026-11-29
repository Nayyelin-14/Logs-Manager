"""Require a stored password for every user.

Revision ID: require_user_password
Revises: add_rule_creator_email
"""

import sqlalchemy as sa
from alembic import op

revision = "require_user_password"
down_revision = "add_rule_creator_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing accounts keep their roles and tenant, but require a password
    # reset. The demo seeder also recognizes this marker.
    op.execute(
        """UPDATE "User" SET password = '!password-reset-required'
        WHERE password IS NULL OR password = ''"""
    )
    op.alter_column("User", "password", existing_type=sa.String(255), nullable=False)


def downgrade() -> None:
    op.alter_column("User", "password", existing_type=sa.String(255), nullable=True)
    # Older login code accepts missing credentials. Keep migrated accounts
    # locked using a bcrypt hash of an undisclosed random password.
    from secrets import token_urlsafe

    import bcrypt

    locked_hash = bcrypt.hashpw(token_urlsafe(32).encode(), bcrypt.gensalt()).decode()
    users = sa.table("User", sa.column("password", sa.String(255)))
    op.execute(
        users.update()
        .where(users.c.password == op.inline_literal("!password-reset-required"))
        .values(password=op.inline_literal(locked_hash))
    )
