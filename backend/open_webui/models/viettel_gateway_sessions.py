"""Gateway session of a signed-in user: the access and refresh tokens, encrypted at rest.

The tokens never reach the browser. Only the backend reads them, to call the model gateway on the user's behalf.
"""

import base64
import hashlib
import logging
import time

from cryptography.fernet import Fernet, InvalidToken
from open_webui.env import OAUTH_SESSION_TOKEN_ENCRYPTION_KEY
from open_webui.internal.db import Base, get_async_db_context
from open_webui.utils.json_codec import JSONCodec
from sqlalchemy import BigInteger, Column, Index, Text, delete, select

log = logging.getLogger(__name__)


class ViettelGatewaySession(Base):
    __tablename__ = 'viettel_gateway_session'

    user_id = Column(Text, primary_key=True)
    phone = Column(Text, nullable=False)
    token = Column(Text, nullable=False)  # Fernet(JSON {access_token, refresh_token, access_expires_at})
    expires_at = Column(BigInteger, nullable=False)  # when the refresh token lapses
    updated_at = Column(BigInteger, nullable=False)

    __table_args__ = (Index('ix_viettel_gateway_session_phone', 'phone'),)


def _fernet() -> Fernet:
    key = (OAUTH_SESSION_TOKEN_ENCRYPTION_KEY or '').encode()
    if len(key) != 44:
        key = base64.urlsafe_b64encode(hashlib.sha256(key).digest())
    return Fernet(key)


class ViettelGatewaySessionsTable:
    async def get(self, user_id: str) -> dict | None:
        """The stored session as {phone, access_token, refresh_token, access_expires_at, expires_at}."""
        async with get_async_db_context() as db:
            row = (
                (await db.execute(select(ViettelGatewaySession).where(ViettelGatewaySession.user_id == user_id)))
                .scalars()
                .first()
            )
            if not row:
                return None
            try:
                tokens = JSONCodec.loads(_fernet().decrypt(row.token.encode()).decode())
            except (InvalidToken, ValueError):
                log.warning('Dropping an unreadable gateway session of user %s', user_id)
                await db.execute(delete(ViettelGatewaySession).where(ViettelGatewaySession.user_id == user_id))
                await db.commit()
                return None
            return {**tokens, 'phone': row.phone, 'expires_at': row.expires_at}

    async def save(
        self,
        user_id: str,
        phone: str,
        access_token: str,
        refresh_token: str,
        access_expires_at: int,
        expires_at: int,
    ) -> None:
        payload = JSONCodec.dumps(
            {
                'access_token': access_token,
                'refresh_token': refresh_token,
                'access_expires_at': access_expires_at,
            }
        )
        encrypted = _fernet().encrypt(payload.encode()).decode()
        async with get_async_db_context() as db:
            row = (
                (await db.execute(select(ViettelGatewaySession).where(ViettelGatewaySession.user_id == user_id)))
                .scalars()
                .first()
            )
            if row:
                row.phone = phone
                row.token = encrypted
                row.expires_at = expires_at
                row.updated_at = int(time.time())
            else:
                db.add(
                    ViettelGatewaySession(
                        user_id=user_id,
                        phone=phone,
                        token=encrypted,
                        expires_at=expires_at,
                        updated_at=int(time.time()),
                    )
                )
            await db.commit()

    async def delete(self, user_id: str) -> None:
        async with get_async_db_context() as db:
            await db.execute(delete(ViettelGatewaySession).where(ViettelGatewaySession.user_id == user_id))
            await db.commit()


ViettelGatewaySessions = ViettelGatewaySessionsTable()
