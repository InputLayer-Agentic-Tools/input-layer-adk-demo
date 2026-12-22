"""Remembers which paused session waits for which interview.

It has to outlive the process: the person may answer days later.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

# A claim older than this belongs to a process that died, so it can be taken again.
CLAIM_SECONDS = 15 * 60

metadata = sa.MetaData()
pending_interviews = sa.Table(
    "pending_interviews",
    metadata,
    sa.Column("interview_id", sa.BigInteger, primary_key=True, autoincrement=False),
    sa.Column("user_id", sa.String(128), nullable=False),
    sa.Column("session_id", sa.String(128), nullable=False),
    sa.Column("call_id", sa.String(256), nullable=False),
    sa.Column("call_name", sa.String(128), nullable=False),
    sa.Column("status", sa.String(16), nullable=False),  # waiting, resuming, done
    sa.Column("claimed_at", sa.Float, nullable=False, default=0),
)


@dataclass(frozen=True)
class Pending:
    interview_id: int
    user_id: str
    session_id: str
    call_id: str
    call_name: str


class PendingStore:
    def __init__(self, database_url: str):
        self.engine = create_async_engine(database_url)
        self._ready = False

    async def save(self, pending: Pending) -> None:
        """Saving the same interview again changes nothing."""
        with suppress(IntegrityError):
            async with self._begin() as db:
                await db.execute(
                    pending_interviews.insert().values(
                        **pending.__dict__, status="waiting", claimed_at=0
                    )
                )

    async def waiting(self) -> list[int]:
        """Ids of the interviews whose agent is still paused."""
        async with self._begin() as db:
            rows = await db.execute(
                sa.select(pending_interviews.c.interview_id)
                .where(self._claimable())
                .order_by(pending_interviews.c.interview_id)
            )
            return list(rows.scalars())

    async def claim(self, interview_id: int) -> Pending | None:
        """Reserves the session. Only one caller gets it, so a repeated notice is harmless."""
        table = pending_interviews
        async with self._begin() as db:
            claimed = await db.execute(
                table.update()
                .where(table.c.interview_id == interview_id, self._claimable())
                .values(status="resuming", claimed_at=time.time())
            )
            if claimed.rowcount != 1:
                return None
            row = (
                await db.execute(
                    sa.select(table).where(table.c.interview_id == interview_id)
                )
            ).one()
        return Pending(
            row.interview_id, row.user_id, row.session_id, row.call_id, row.call_name
        )

    async def finish(self, interview_id: int) -> None:
        await self._set_status(interview_id, "done")

    async def release(self, interview_id: int) -> None:
        await self._set_status(interview_id, "waiting")

    async def close(self) -> None:
        await self.engine.dispose()

    async def _set_status(self, interview_id: int, status: str) -> None:
        async with self._begin() as db:
            await db.execute(
                pending_interviews.update()
                .where(pending_interviews.c.interview_id == interview_id)
                .values(status=status)
            )

    @asynccontextmanager
    async def _begin(self) -> AsyncIterator[AsyncConnection]:
        if not self._ready:
            async with self.engine.begin() as db:
                await db.run_sync(metadata.create_all)
            self._ready = True
        async with self.engine.begin() as db:
            yield db

    @staticmethod
    def _claimable():
        table = pending_interviews
        abandoned = sa.and_(
            table.c.status == "resuming",
            table.c.claimed_at < time.time() - CLAIM_SECONDS,
        )
        return sa.or_(table.c.status == "waiting", abandoned)
