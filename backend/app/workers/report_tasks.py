import uuid

import dramatiq

from app.services import report_service
from app.workers.broker import broker  # noqa: F401


@dramatiq.actor(queue_name="reports", max_retries=0, time_limit=10 * 60 * 1000)
def generate_report(report_id: str) -> None:
    report_service.run(uuid.UUID(report_id))
