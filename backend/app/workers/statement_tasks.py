import uuid

import dramatiq

from app.services import statement_processing
from app.workers.broker import broker  # noqa: F401 - ensures the broker is configured


@dramatiq.actor(queue_name="statements", max_retries=0, time_limit=10 * 60 * 1000)
def process_statement(statement_id: str) -> None:
    statement_processing.run(uuid.UUID(statement_id))
