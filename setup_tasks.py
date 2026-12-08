"""
Install or update the monitor and daily report schedules.

Run after creating data/config.json:
    python setup_tasks.py
"""

from __future__ import annotations

from modules.config import get_config, reload_config
from modules.cron import ensure_report_job, update_monitor_frequency
from modules.log import logger


def main() -> None:
    reload_config()
    frequency = get_config()["frequency"]
    update_monitor_frequency(frequency)
    ensure_report_job()
    logger.info("Deal Alert schedules installed.")


if __name__ == "__main__":
    main()
