"""add viettel gateway session table

Revision ID: b9d4f1a7c3e2
Revises: a8c3e5f2d917
Create Date: 2026-12-21 09:00:00

Encrypted gateway access and refresh tokens, one row per user.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b9d4f1a7c3e2'
down_revision: str | None = 'a8c3e5f2d917'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if 'viettel_gateway_session' not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            'viettel_gateway_session',
            sa.Column('user_id', sa.Text(), primary_key=True, nullable=False),
            sa.Column('phone', sa.Text(), nullable=False),
            sa.Column('token', sa.Text(), nullable=False),
            sa.Column('expires_at', sa.BigInteger(), nullable=False),
            sa.Column('updated_at', sa.BigInteger(), nullable=False),
        )
        op.create_index('ix_viettel_gateway_session_phone', 'viettel_gateway_session', ['phone'])


def downgrade() -> None:
    op.drop_index('ix_viettel_gateway_session_phone', table_name='viettel_gateway_session')
    op.drop_table('viettel_gateway_session')
