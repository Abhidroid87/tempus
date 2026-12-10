"""A chat started on the phone carries a client key until the PC has created its session, so the
phone can show the conversation before the session id exists.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-10
"""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE chat_sessions ADD COLUMN client_key text UNIQUE")


def downgrade() -> None:
    op.execute("ALTER TABLE chat_sessions DROP COLUMN client_key")
