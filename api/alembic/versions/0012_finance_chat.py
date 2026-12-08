"""A conversation about money: spending, advice, savings goals (propose-then-Apply like everything else).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-09
"""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE finance_messages (
          id         bigserial PRIMARY KEY,
          role       text NOT NULL CHECK (role IN ('user','assistant')),
          body       text NOT NULL,
          change_set jsonb,
          advice     jsonb,
          source     text NOT NULL DEFAULT 'pc' CHECK (source IN ('pc','mobile')),
          created_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE finance_messages;")
