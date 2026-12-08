"""Dramatiq broker. Phase 2 adds statement_tasks (extraction, OCR, categorization)
as actors in this package; the worker container runs ``dramatiq app.workers``."""

import dramatiq
from dramatiq.brokers.redis import RedisBroker

from app.core.config import get_settings

broker = RedisBroker(url=get_settings().redis_url)
dramatiq.set_broker(broker)


@dramatiq.actor(queue_name="maintenance")
def ping() -> str:
    return "pong"
