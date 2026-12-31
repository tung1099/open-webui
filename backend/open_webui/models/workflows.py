"""Agent Workspace workflows, their background runs, and the keys their HTTP steps sign in with."""

import hashlib
import logging
import secrets
import time
from typing import Any, Literal, Optional
from uuid import uuid4

from cryptography.fernet import InvalidToken
from open_webui.internal.db import Base, get_async_db_context
from open_webui.models.users import User
from open_webui.models.viettel_gateway_sessions import _fernet
from open_webui.utils.json_codec import JSONCodec
from pydantic import BaseModel, ConfigDict
from sqlalchemy import JSON, BigInteger, Boolean, Column, Index, Text, delete, func, select, update
from sqlalchemy.orm import defer

log = logging.getLogger(__name__)

RUNS_KEPT = 100  # per workflow


class Workflow(Base):
    __tablename__ = 'agent_workflow'

    id = Column(Text, primary_key=True)
    user_id = Column(Text, nullable=False)
    name = Column(Text, nullable=False)
    data = Column(JSON, nullable=False)  # {nodes, edges, template, settings}
    # Whether its schedule, webhook and MCP calls start runs.
    is_active = Column(Boolean, nullable=False, default=False)
    webhook_token = Column(Text, nullable=True)
    next_run_at = Column(BigInteger, nullable=True)  # nanoseconds
    created_at = Column(BigInteger, nullable=False)
    updated_at = Column(BigInteger, nullable=False)

    __table_args__ = (
        Index('ix_agent_workflow_user_id', 'user_id'),
        Index('ix_agent_workflow_next_run_at', 'next_run_at'),
    )


class WorkflowRun(Base):
    __tablename__ = 'agent_workflow_run'

    id = Column(Text, primary_key=True)
    workflow_id = Column(Text, nullable=False)
    user_id = Column(Text, nullable=False)
    trigger = Column(Text, nullable=False)  # schedule | webhook | mcp | error
    status = Column(Text, nullable=False)  # running | success | error
    input = Column(JSON, nullable=True)
    answer = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    trace = Column(JSON, nullable=True)
    started_at = Column(BigInteger, nullable=False)  # milliseconds, like the browser's traces
    finished_at = Column(BigInteger, nullable=True)

    __table_args__ = (Index('ix_agent_workflow_run_workflow_started', 'workflow_id', 'started_at'),)


class WorkflowCredential(Base):
    __tablename__ = 'agent_workflow_credential'

    id = Column(Text, primary_key=True)
    user_id = Column(Text, nullable=False)
    name = Column(Text, nullable=False)
    type = Column(Text, nullable=False)  # bearer | header | basic | query | gmail
    domain = Column(Text, nullable=False)  # the only host, with its subdomains, that receives it
    secret = Column(Text, nullable=False)  # Fernet(JSON {name, value})
    created_at = Column(BigInteger, nullable=False)
    updated_at = Column(BigInteger, nullable=False)

    __table_args__ = (Index('ix_agent_workflow_credential_user_id', 'user_id'),)


class WorkflowKey(Base):
    """What an AI app signs in with to call its owner's workflows over MCP, and to do nothing else."""

    __tablename__ = 'agent_workflow_key'

    id = Column(Text, primary_key=True)
    user_id = Column(Text, nullable=False)
    name = Column(Text, nullable=False)
    hash = Column(Text, nullable=False)  # SHA-256 of the key, which is random and shown only once
    created_at = Column(BigInteger, nullable=False)
    last_used_at = Column(BigInteger, nullable=True)

    __table_args__ = (
        Index('ix_agent_workflow_key_user_id', 'user_id'),
        Index('ix_agent_workflow_key_hash', 'hash', unique=True),
    )


class WorkflowModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    name: str
    data: dict
    is_active: bool
    webhook_token: Optional[str] = None
    next_run_at: Optional[int] = None
    created_at: int
    updated_at: int


class WorkflowRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    trigger: str
    status: str
    error: Optional[str] = None
    started_at: int
    finished_at: Optional[int] = None


class WorkflowRunModel(WorkflowRunSummary):
    user_id: str
    input: Any = None
    answer: Optional[str] = None
    trace: Optional[list] = None


class CredentialModel(BaseModel):
    """What the browser sees of a credential. Its secret stays on the server."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    type: Literal['bearer', 'header', 'basic', 'query', 'gmail']
    domain: str
    updated_at: int


class WorkflowKeyModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    created_at: int
    last_used_at: Optional[int] = None


class WorkflowsTable:
    async def get(self, id: str) -> Optional[WorkflowModel]:
        async with get_async_db_context() as db:
            row = await db.get(Workflow, id)
            return WorkflowModel.model_validate(row) if row else None

    async def list_by_user(self, user_id: str) -> list[WorkflowModel]:
        async with get_async_db_context() as db:
            rows = await db.scalars(
                select(Workflow).where(Workflow.user_id == user_id).order_by(Workflow.created_at, Workflow.id)
            )
            return [WorkflowModel.model_validate(row) for row in rows]

    async def count_active(self, user_id: str) -> int:
        async with get_async_db_context() as db:
            return await db.scalar(
                select(func.count()).select_from(Workflow).where(Workflow.user_id == user_id, Workflow.is_active)
            )

    async def save(self, id: str, user_id: str, name: str, data: dict, next_run_at: Optional[int]) -> WorkflowModel:
        now = int(time.time())
        async with get_async_db_context() as db:
            row = await db.get(Workflow, id)
            if row:
                row.name, row.data, row.next_run_at, row.updated_at = name, data, next_run_at, now
            else:
                row = Workflow(id=id, user_id=user_id, name=name, data=data, created_at=now, updated_at=now)
                row.is_active = False
                db.add(row)
            await db.commit()
            return WorkflowModel.model_validate(row)

    async def set_active(self, id: str, active: bool, next_run_at: Optional[int], webhook_token: Optional[str]) -> None:
        async with get_async_db_context() as db:
            await db.execute(
                update(Workflow)
                .where(Workflow.id == id)
                .values(is_active=active, next_run_at=next_run_at, webhook_token=webhook_token)
            )
            await db.commit()

    async def delete(self, id: str) -> None:
        async with get_async_db_context() as db:
            await db.execute(delete(WorkflowRun).where(WorkflowRun.workflow_id == id))
            await db.execute(delete(Workflow).where(Workflow.id == id))
            await db.commit()

    async def claim_due(self, now_ns: int, limit: int = 10) -> list[WorkflowModel]:
        """Take the workflows whose time has come. Moving next_run_at on first keeps two servers from both running one."""
        from open_webui.utils.auth import VERIFIED_USER_ROLES
        from open_webui.utils.recurrence import RecurrenceEvaluationTimeout
        from open_webui.utils.workflows import next_run

        async with get_async_db_context() as db:
            due = (
                select(Workflow, User.timezone)
                .join(User, User.id == Workflow.user_id)
                .where(
                    Workflow.is_active,
                    Workflow.next_run_at <= now_ns,
                    User.archived_at.is_(None),
                    User.role.in_(VERIFIED_USER_ROLES),
                )
                .order_by(Workflow.next_run_at)
                .limit(limit)
            )
            if db.bind.dialect.name == 'postgresql':
                due = due.with_for_update(of=Workflow, skip_locked=True)
            claimed = []
            for row, timezone in (await db.execute(due)).all():
                try:
                    row.next_run_at = await next_run(row.data, timezone)
                except RecurrenceEvaluationTimeout:
                    # A busy server, not a bad schedule. It stays due, so the next poll tries again.
                    log.warning('Skipping workflow %s for now: recurrence evaluation timed out', row.id)
                    continue
                except Exception:
                    log.exception('Workflow %s has a schedule that cannot be read; its schedule stops', row.id)
                    row.next_run_at = None
                claimed.append(row)
            await db.commit()
            return [WorkflowModel.model_validate(row) for row in claimed]


class WorkflowRunsTable:
    async def start(self, workflow: WorkflowModel, trigger: str, input: Any) -> str:
        id = str(uuid4())
        async with get_async_db_context() as db:
            db.add(
                WorkflowRun(
                    id=id,
                    workflow_id=workflow.id,
                    user_id=workflow.user_id,
                    trigger=trigger,
                    status='running',
                    input=input,
                    started_at=int(time.time() * 1000),
                )
            )
            await db.flush()
            kept = (
                select(WorkflowRun.id)
                .where(WorkflowRun.workflow_id == workflow.id)
                .order_by(WorkflowRun.started_at.desc())
                .limit(RUNS_KEPT)
            )
            old = (
                await db.scalars(
                    select(WorkflowRun.id).where(WorkflowRun.workflow_id == workflow.id, WorkflowRun.id.not_in(kept))
                )
            ).all()
            if old:
                await db.execute(delete(WorkflowRun).where(WorkflowRun.id.in_(old)))
            await db.commit()
        return id

    async def finish(self, id: str, trace: list, answer: Optional[str], error: Optional[str]) -> None:
        async with get_async_db_context() as db:
            await db.execute(
                update(WorkflowRun)
                .where(WorkflowRun.id == id)
                .values(
                    status='error' if error else 'success',
                    trace=trace,
                    answer=answer,
                    error=error,
                    finished_at=int(time.time() * 1000),
                )
            )
            await db.commit()

    async def list_by_workflow(self, workflow_id: str) -> list[WorkflowRunSummary]:
        async with get_async_db_context() as db:
            rows = await db.scalars(
                select(WorkflowRun)
                .options(defer(WorkflowRun.trace), defer(WorkflowRun.input), defer(WorkflowRun.answer))
                .where(WorkflowRun.workflow_id == workflow_id)
                .order_by(WorkflowRun.started_at.desc())
            )
            return [WorkflowRunSummary.model_validate(row) for row in rows]

    async def get(self, id: str) -> Optional[WorkflowRunModel]:
        async with get_async_db_context() as db:
            row = await db.get(WorkflowRun, id)
            return WorkflowRunModel.model_validate(row) if row else None

    async def delete_by_workflow(self, workflow_id: str) -> None:
        async with get_async_db_context() as db:
            await db.execute(delete(WorkflowRun).where(WorkflowRun.workflow_id == workflow_id))
            await db.commit()


class WorkflowCredentialsTable:
    async def list_by_user(self, user_id: str) -> list[CredentialModel]:
        async with get_async_db_context() as db:
            rows = await db.scalars(
                select(WorkflowCredential)
                .where(WorkflowCredential.user_id == user_id)
                .order_by(func.lower(WorkflowCredential.name))
            )
            return [CredentialModel.model_validate(row) for row in rows]

    async def save(self, id: Optional[str], user_id: str, name: str, type: str, domain: str, secret: dict | None):
        """Returns None when there is no such credential of this user. Without `secret` the stored one stays."""
        now = int(time.time())
        encrypted = _fernet().encrypt(JSONCodec.dumps(secret).encode()).decode() if secret else None
        async with get_async_db_context() as db:
            if id:
                row = await db.get(WorkflowCredential, id)
                if not row or row.user_id != user_id:
                    return None
                row.name, row.type, row.domain, row.updated_at = name, type, domain, now
                row.secret = encrypted or row.secret
            else:
                row = WorkflowCredential(
                    id=str(uuid4()),
                    user_id=user_id,
                    name=name,
                    type=type,
                    domain=domain,
                    secret=encrypted,
                    created_at=now,
                    updated_at=now,
                )
                db.add(row)
            await db.commit()
            return CredentialModel.model_validate(row)

    async def get_secret(self, id: str, user_id: str) -> Optional[dict]:
        """{type, domain, name, value}, for the server's own request only."""
        async with get_async_db_context() as db:
            row = await db.get(WorkflowCredential, id)
            if not row or row.user_id != user_id:
                return None
            try:
                secret = JSONCodec.loads(_fernet().decrypt(row.secret.encode()).decode())
            except (InvalidToken, ValueError):
                log.warning('Workflow credential %s cannot be decrypted with the current key', id)
                return None
            return {**secret, 'type': row.type, 'domain': row.domain}

    async def delete(self, id: str, user_id: str) -> None:
        async with get_async_db_context() as db:
            await db.execute(
                delete(WorkflowCredential).where(WorkflowCredential.id == id, WorkflowCredential.user_id == user_id)
            )
            await db.commit()


class WorkflowKeysTable:
    async def list_by_user(self, user_id: str) -> list[WorkflowKeyModel]:
        async with get_async_db_context() as db:
            rows = await db.scalars(
                select(WorkflowKey)
                .where(WorkflowKey.user_id == user_id)
                .order_by(WorkflowKey.created_at, WorkflowKey.id)
            )
            return [WorkflowKeyModel.model_validate(row) for row in rows]

    async def create(self, user_id: str, name: str) -> tuple[WorkflowKeyModel, str]:
        """Returns the key itself too. It cannot be read again."""
        key = 'agent_' + secrets.token_urlsafe(32)
        async with get_async_db_context() as db:
            row = WorkflowKey(
                id=str(uuid4()), user_id=user_id, name=name, hash=self._hash(key), created_at=int(time.time())
            )
            db.add(row)
            await db.commit()
            return WorkflowKeyModel.model_validate(row), key

    async def use(self, key: str) -> Optional[str]:
        """The id of the user the key belongs to."""
        now = int(time.time())
        async with get_async_db_context() as db:
            row = await db.scalar(select(WorkflowKey).where(WorkflowKey.hash == self._hash(key)))
            if not row:
                return None
            user_id = row.user_id
            if now - (row.last_used_at or 0) >= 60:
                row.last_used_at = now
                await db.commit()
            return user_id

    async def delete(self, id: str, user_id: str) -> None:
        async with get_async_db_context() as db:
            await db.execute(delete(WorkflowKey).where(WorkflowKey.id == id, WorkflowKey.user_id == user_id))
            await db.commit()

    @staticmethod
    def _hash(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()


Workflows = WorkflowsTable()
WorkflowRuns = WorkflowRunsTable()
WorkflowKeys = WorkflowKeysTable()
WorkflowCredentials = WorkflowCredentialsTable()
