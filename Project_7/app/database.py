import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://shop:shop@localhost:5433/shop"
)

engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def init_db():
    from app.models import Base

    async with engine.begin() as connection:
        await connection.execute(text("SELECT pg_advisory_lock(710007)"))
        try:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(text("ALTER TABLE outbox ADD COLUMN IF NOT EXISTS event_id VARCHAR(64)"))
            await connection.execute(text("ALTER TABLE outbox ADD COLUMN IF NOT EXISTS partition_key VARCHAR(128)"))
            await connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_outbox_event_id ON outbox (event_id)"))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS sagas (
                    id UUID PRIMARY KEY,
                    type VARCHAR(64) NOT NULL,
                    status VARCHAR(32) NOT NULL,
                    context JSONB NOT NULL,
                    completed_steps TEXT[] NOT NULL DEFAULT '{}',
                    current_step TEXT,
                    error TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """))
        finally:
            await connection.execute(text("SELECT pg_advisory_unlock(710007)"))


async def close_db():
    await engine.dispose()
