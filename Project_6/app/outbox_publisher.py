import asyncio
import json
import logging
import os

from aiokafka import AIOKafkaProducer
from sqlalchemy import text

from app.database import async_session_factory

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class OutboxPublisher:

    def __init__(self, bootstrap_servers: str, poll_interval: float = 0.5):
        self.bootstrap_servers = bootstrap_servers
        self.poll_interval = poll_interval
        self.producer = None

    async def start(self):
        self.producer = AIOKafkaProducer(
            bootstrap_servers=self.bootstrap_servers,
            acks="all",
            enable_idempotence=True,
        )
        await self.producer.start()
        logger.info("Outbox publisher started")

    async def stop(self):
        if self.producer is not None:
            await self.producer.stop()

    async def run(self):
        while True:
            try:
                await self.publish_batch()
            except Exception:
                logger.exception("Outbox publish error")

            await asyncio.sleep(self.poll_interval)

    async def publish_batch(self):
        async with async_session_factory() as db:
            async with db.begin():
                result = await db.execute(text("""
                    SELECT id, event_id, topic, payload
                    FROM outbox
                    WHERE published = FALSE
                    ORDER BY id
                    LIMIT 100
                    FOR UPDATE SKIP LOCKED
                """))

                rows = result.mappings().all()

                for row in rows:
                    key = row["event_id"].encode()
                    value = json.dumps(
                        row["payload"],
                        ensure_ascii=False,
                        default=str
                    ).encode()

                    await self.producer.send_and_wait(
                        row["topic"],
                        value=value,
                        key=key
                    )

                    await db.execute(
                        text("""
                            UPDATE outbox
                            SET published = TRUE,
                                published_at = NOW()
                            WHERE id = :id
                        """),
                        {"id": row["id"]}
                    )

                if rows:
                    logger.info(
                        "Published %s outbox events",
                        len(rows)
                    )


async def main():
    publisher = OutboxPublisher(
        bootstrap_servers=os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS",
            "kafka:9092"
        )
    )

    await publisher.start()

    try:
        await publisher.run()
    finally:
        await publisher.stop()


if __name__ == "__main__":
    asyncio.run(main())