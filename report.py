"""
report.py

Daily report entry point.
Executed by cron every day at 2:00 PM IST.
"""

from __future__ import annotations

from modules.config import get_config, reload_config
from modules.log import logger
from modules.stats import get_stats, reset_stats
from modules.telegram import send_message


def main() -> bool:

    logger.info("========== Daily Report Started ==========")

    reload_config()

    stats = get_stats()

    channel_id = get_config()["telegram"]["channel_id"]

    message = (
        "📊 <b>Deal Alert Daily Report</b>\n\n"
        f"Total Runs : {stats['runs']}\n"
        f"Total Keyword Matches : {stats['matches']}"
    )

    if not send_message(channel_id, message):
        logger.error("Failed to send daily report.")
        return False

    reset_stats()
    logger.info("Daily report sent successfully.")

    logger.info("========== Daily Report Finished ==========")
    return True


if __name__ == "__main__":
    main()