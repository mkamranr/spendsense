"""Hand a statement to the background worker, or run it in-process when
SPENDSENSE_PROCESS_INLINE is set (development without Redis, and tests)."""

import uuid

from fastapi import BackgroundTasks

from app.core.config import get_settings
from app.services import statement_processing


def enqueue(statement_id: uuid.UUID, background: BackgroundTasks) -> None:
    if get_settings().process_inline:
        background.add_task(statement_processing.run, statement_id)
        return
    from app.workers.statement_tasks import process_statement

    process_statement.send(str(statement_id))
