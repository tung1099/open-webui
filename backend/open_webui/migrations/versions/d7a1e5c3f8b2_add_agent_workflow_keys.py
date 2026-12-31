"""add agent workflow key table

Revision ID: d7a1e5c3f8b2
Revises: c4e7a2b8d9f1
Create Date: 2026-12-30 09:00:00

Keys that AI apps use to call a user's workflows over MCP. Only a hash of each is kept.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd7a1e5c3f8b2'
down_revision: str | None = 'c4e7a2b8d9f1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if 'agent_workflow_key' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'agent_workflow_key',
        sa.Column('id', sa.Text(), primary_key=True, nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('hash', sa.Text(), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=False),
        sa.Column('last_used_at', sa.BigInteger(), nullable=True),
    )
    op.create_index('ix_agent_workflow_key_user_id', 'agent_workflow_key', ['user_id'])
    op.create_index('ix_agent_workflow_key_hash', 'agent_workflow_key', ['hash'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_agent_workflow_key_hash', table_name='agent_workflow_key')
    op.drop_index('ix_agent_workflow_key_user_id', table_name='agent_workflow_key')
    op.drop_table('agent_workflow_key')
