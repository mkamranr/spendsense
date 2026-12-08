"""Run housekeeping once: `python -m app.maintenance` (for cron when the in-API
schedule is turned off with SPENDSENSE_MAINTENANCE_INTERVAL_MINUTES=0)."""

import json

from app.core.config import get_settings
from app.core.database import system_session
from app.core.logging import configure_logging
from app.services.retention_service import run_maintenance

if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    with system_session() as db:
        print(json.dumps(run_maintenance(db)))
