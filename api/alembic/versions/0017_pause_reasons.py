"""Pause reasons: add "break" (paused from the phone's notification) and "other" (anything else the phone
sends), so a pause can never be refused by the database.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-11
"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE pause_logs DROP CONSTRAINT pause_logs_reason_check;
        ALTER TABLE pause_logs ADD CONSTRAINT pause_logs_reason_check
          CHECK (reason IN ('sleepy','urgent_work','blocked','lost_focus','break','other'));
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE pause_logs SET reason = 'lost_focus' WHERE reason IN ('break','other');
        ALTER TABLE pause_logs DROP CONSTRAINT pause_logs_reason_check;
        ALTER TABLE pause_logs ADD CONSTRAINT pause_logs_reason_check CHECK (reason IN ('sleepy','urgent_work','blocked','lost_focus'));
    """)
