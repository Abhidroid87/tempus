"""App settings you choose on the PC and the phone follows (the accent colour, where the sky dome is seen
from), and "why" nudges: Tempus asks what happened when a planned task passed without being started.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-11
"""
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app_settings (
          key text PRIMARY KEY,
          value jsonb NOT NULL DEFAULT '{}'::jsonb,
          updated_at timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE nudges DROP CONSTRAINT nudges_kind_check;
        ALTER TABLE nudges ADD CONSTRAINT nudges_kind_check
          CHECK (kind IN ('avoidance','drift','experiment','freetime','coach','checkin','why'));
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM nudges WHERE kind = 'why';
        ALTER TABLE nudges DROP CONSTRAINT nudges_kind_check;
        ALTER TABLE nudges ADD CONSTRAINT nudges_kind_check
          CHECK (kind IN ('avoidance','drift','experiment','freetime','coach','checkin'));
        DROP TABLE app_settings;
    """)
