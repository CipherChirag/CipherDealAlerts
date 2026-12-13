"""
monitor.py

Deal monitoring entry point.
Executed by cron.
"""

from __future__ import annotations

import time

from modules.api import fetch_deals, fetch_top_deals, top_deal_identifier
from modules.config import get_config, reload_config
from modules.exceptions import ApiError
from modules.formatter import format_deal_message
from modules.log import logger
from modules.matcher import match_deal
from modules.runtime import update_runtime
from modules.stats import increment_matches, increment_run
from modules.storage import (
    get_group_seen_deals,
    get_user_keywords,
    get_user_seen_deals,
    list_active_subscribers,
    load_seen,
    record_group_deal_sent,
    record_user_deal_sent,
)
from modules.telegram import send_message


def main() -> bool:

    logger.info("========== Monitor Started ==========")
    reload_config()

    start = time.perf_counter()

    try:
        deals = fetch_deals()
    except ApiError as exc:
        logger.exception("API request failed.")

        update_runtime(
            status="API_ERROR",
            api_response_ms=None,
            deals_received=0,
            keyword_matches=0,
            notifications_sent=0,
        )

        return False

    top_feed_failed = False
    try:
        top_deals = fetch_top_deals()
    except ApiError:
        logger.exception(
            "Top-deals API request failed; continuing with regular deal alerts."
        )
        top_deals = []
        top_feed_failed = True

    elapsed_ms = int((time.perf_counter() - start) * 1000)

    matches = 0
    notifications = 0

    subscribers = list_active_subscribers()
    group_seen = get_group_seen_deals()
    legacy_seen = load_seen()
    if not group_seen and legacy_seen:
        for product_id in legacy_seen:
            record_group_deal_sent(product_id)
        group_seen.update(legacy_seen)

    group_matches: dict[str, dict] = {}
    channel_id = get_config()["telegram"]["channel_id"]

    for subscriber in subscribers:
        user_id = subscriber["telegram_user_id"]
        keywords = get_user_keywords(user_id)
        if not keywords:
            continue

        user_seen = get_user_seen_deals(user_id)
        attempted_for_user: set[str] = set()

        for deal in deals:
            product_id = deal.get("productLink") or deal.get("link")
            if not product_id:
                continue
            product_id = str(product_id)

            matched_keyword = match_deal(deal, keywords)
            if matched_keyword is None:
                continue

            matches += 1
            group_matches.setdefault(product_id, deal)

            if product_id in user_seen or product_id in attempted_for_user:
                continue

            attempted_for_user.add(product_id)
            message = format_deal_message(deal, matched_keyword)
            if send_message(subscriber["chat_id"], message):
                record_user_deal_sent(user_id, product_id)
                notifications += 1

    attempted_group: set[str] = set()
    for product_id, match in group_matches.items():
        if product_id in group_seen or product_id in attempted_group:
            continue
        attempted_group.add(product_id)
        message = format_deal_message(match, "Subscriber alert")
        if send_message(channel_id, message):
            record_group_deal_sent(product_id)
            group_seen.add(product_id)
            notifications += 1

    attempted_top_deals: set[str] = set()
    for deal in top_deals:
        product_id = f"shoppingenie-top:{top_deal_identifier(deal)}"
        if product_id in group_seen or product_id in attempted_top_deals:
            continue
        attempted_top_deals.add(product_id)

        source_link = deal.get("productLink") or deal.get("link")
        if source_link and str(source_link) in group_seen:
            continue

        message = format_deal_message(deal, None)
        if send_message(channel_id, message):
            record_group_deal_sent(product_id)
            group_seen.add(product_id)
            notifications += 1

    increment_run()
    increment_matches(matches)

    update_runtime(
        status="PARTIAL_SUCCESS" if top_feed_failed else "SUCCESS",
        api_response_ms=elapsed_ms,
        deals_received=len(deals) + len(top_deals),
        keyword_matches=matches,
        notifications_sent=notifications,
    )

    logger.info("========== Monitor Finished ==========")
    return True


if __name__ == "__main__":
    main()
