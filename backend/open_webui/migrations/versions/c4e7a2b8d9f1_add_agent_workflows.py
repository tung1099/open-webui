"""add agent workflow tables

Revision ID: c4e7a2b8d9f1
Revises: b9d4f1a7c3e2
Create Date: 2026-12-29 09:00:00

Agent Workspace workflows, the runs their schedules and webhooks start, and encrypted keys for HTTP steps.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c4e7a2b8d9f1'
down_revision: str | None = 'b9d4f1a7c3e2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    tables = sa.inspect(op.get_bind()).get_table_names()
    if 'agent_workflow' not in tables:
        op.create_table(
            'agent_workflow',
            sa.Column('id', sa.Text(), primary_key=True, nullable=False),
            sa.Column('user_id', sa.Text(), nullable=False),
            sa.Column('name', sa.Text(), nullable=False),
            sa.Column('data', sa.JSON(), nullable=False),
            sa.Column('is_active', sa.Boolean(), nullable=False),
            sa.Column('webhook_token', sa.Text(), nullable=True),
            sa.Column('next_run_at', sa.BigInteger(), nullable=True),
            sa.Column('created_at', sa.BigInteger(), nullable=False),
            sa.Column('updated_at', sa.BigInteger(), nullable=False),
        )
        op.create_index('ix_agent_workflow_user_id', 'agent_workflow', ['user_id'])
        op.create_index('ix_agent_workflow_next_run_at', 'agent_workflow', ['next_run_at'])
    if 'agent_workflow_run' not in tables:
        op.create_table(
            'agent_workflow_run',
            sa.Column('id', sa.Text(), primary_key=True, nullable=False),
            sa.Column('workflow_id', sa.Text(), nullable=False),
            sa.Column('user_id', sa.Text(), nullable=False),
            sa.Column('trigger', sa.Text(), nullable=False),
            sa.Column('status', sa.Text(), nullable=False),
            sa.Column('input', sa.JSON(), nullable=True),
            sa.Column('answer', sa.Text(), nullable=True),
            sa.Column('error', sa.Text(), nullable=True),
            sa.Column('trace', sa.JSON(), nullable=True),
            sa.Column('started_at', sa.BigInteger(), nullable=False),
            sa.Column('finished_at', sa.BigInteger(), nullable=True),
        )
        op.create_index('ix_agent_workflow_run_workflow_started', 'agent_workflow_run', ['workflow_id', 'started_at'])
    if 'agent_workflow_credential' not in tables:
        op.create_table(
            'agent_workflow_credential',
            sa.Column('id', sa.Text(), primary_key=True, nullable=False),
            sa.Column('user_id', sa.Text(), nullable=False),
            sa.Column('name', sa.Text(), nullable=False),
            sa.Column('type', sa.Text(), nullable=False),
            sa.Column('domain', sa.Text(), nullable=False),
            sa.Column('secret', sa.Text(), nullable=False),
            sa.Column('created_at', sa.BigInteger(), nullable=False),
            sa.Column('updated_at', sa.BigInteger(), nullable=False),
        )
        op.create_index('ix_agent_workflow_credential_user_id', 'agent_workflow_credential', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_agent_workflow_credential_user_id', table_name='agent_workflow_credential')
    op.drop_table('agent_workflow_credential')
    op.drop_index('ix_agent_workflow_run_workflow_started', table_name='agent_workflow_run')
    op.drop_table('agent_workflow_run')
    op.drop_index('ix_agent_workflow_next_run_at', table_name='agent_workflow')
    op.drop_index('ix_agent_workflow_user_id', table_name='agent_workflow')
    op.drop_table('agent_workflow')
