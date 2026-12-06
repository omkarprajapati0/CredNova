import logging
import os

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger("crednova.realtime")
CHANNEL = "crednova:refresh"
redis_client: Redis | None = None


async def configure_redis() -> Redis | None:
    global redis_client
    redis_client = None
    url = os.environ.get("REDIS_URL", "").strip()
    if not url:
        logger.warning("REDIS_URL is unset; WebSocket live updates are unavailable")
        return None
    client = Redis.from_url(url, decode_responses=True)
    try:
        await client.ping()
    except RedisError:
        await client.aclose()
        raise
    redis_client = client
    return client


async def publish_refresh() -> None:
    if redis_client is None:
        return
    try:
        await redis_client.publish(CHANNEL, '{"type":"refresh"}')
    except RedisError:
        logger.exception("Could not publish a live-update event")
