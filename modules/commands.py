"""
modules/commands.py

Telegram command dispatcher.
"""

from __future__ import annotations

import os
from html import escape
from typing import Callable

from modules.auth import is_admin
from modules.api import fetch_top_deals
from modules.config import (
    get_config,
    reload_config,
    save_config,
)
from modules.exceptions import ApiError
from modules.formatter import format_top_deals_messages
from modules.runtime import get_runtime
from modules.scheduler import (
    refresh_monitor_frequency,
    update_monitor_frequency,
)
from modules.storage import (
    add_user_keyword,
    deactivate_subscriber,
    get_user_keywords,
    is_subscribed,
    list_active_subscribers,
    register_subscriber,
    remove_user_keyword,
)
from modules.log import logger
from modules.telegram import reply, send_message


# ----------------------------------------------------------------------
# Command Handlers
# ----------------------------------------------------------------------


def help_command(update: dict, args: list[str]) -> None:

    message = (
        "🤖 <b>Deal Alert Bot</b>\n\n"
        "<b>Personal alerts</b>\n"
        "/start - subscribe in this private chat\n"
        "/stop - pause your alerts\n"
        "/show - show your keywords\n"
        "/add keyword - add a keyword\n"
        "/remove keyword - remove a keyword\n"
        "/topdeals - browse current top deals\n\n"
        "<b>Admin commands</b>\n"
        "/status\n"
        "/reload\n"
        "/freq minutes"
    )

    reply(update, message)


def status_command(update: dict, args: list[str]) -> None:

    runtime = get_runtime()

    message = (
        "📊 <b>Deal Alert Status</b>\n\n"
        f"Frequency : {get_config()['frequency']} min\n"
        f"Active subscribers : {len(list_active_subscribers())}\n\n"
        f"Last Run : {runtime['last_run']}\n"
        f"Last Status : {runtime['last_status']}\n"
        f"API Response : {runtime['api_response_ms']} ms\n"
        f"Deals Received : {runtime['deals_received']}\n"
        f"Keyword Matches : {runtime['keyword_matches']}\n"
        f"Notifications Sent : {runtime['notifications_sent']}"
    )

    reply(update, message)


def reload_command(update: dict, args: list[str]) -> None:

    reload_config()
    refresh_monitor_frequency(get_config()["frequency"])

    reply(update, "Configuration reloaded.")


def start_command(update: dict, args: list[str]) -> None:
    message = update["message"]
    user_id = int(message["from"]["id"])
    chat_id = int(message["chat"]["id"])

    register_subscriber(user_id, chat_id)
    reply(
        update,
        "You're subscribed to personal deal alerts. Your personal keywords "
        "are unchanged (new lists start empty). Add a keyword with /add Laptop, "
        "or use /help for commands.",
    )


def stop_command(update: dict, args: list[str]) -> None:
    user_id = int(update["message"]["from"]["id"])
    if not deactivate_subscriber(user_id):
        reply(update, "You don't have an active alert subscription.")
        return

    reply(update, "Your alerts are paused. Your keywords are saved.")


def show_command(update: dict, args: list[str]) -> None:

    user_id = int(update["message"]["from"]["id"])
    keywords = get_user_keywords(user_id)

    if not keywords:
        reply(update, "Your keyword list is empty. Add one with /add keyword.")
        return

    message = "🔍 <b>Your Search Keywords</b>\n\n"

    for index, keyword in enumerate(keywords, start=1):
        message += f"{index}. {escape(keyword)}\n"

    reply(update, message)


def add_command(update: dict, args: list[str]) -> None:

    if not args:
        reply(update, "Usage:\n/add keyword")
        return

    keyword = " ".join(args).strip()
    if not keyword or len(keyword) > 100:
        reply(update, "A keyword must be between 1 and 100 characters.")
        return

    user_id = int(update["message"]["from"]["id"])
    if not add_user_keyword(user_id, keyword):
        reply(update, "That keyword is already in your list.")
        return

    reply(update, f"Added '{escape(keyword)}' to your personal list.")


def remove_command(update: dict, args: list[str]) -> None:

    if not args:
        reply(update, "Usage:\n/remove keyword")
        return

    keyword = " ".join(args).strip()
    user_id = int(update["message"]["from"]["id"])
    if not remove_user_keyword(user_id, keyword):
        reply(update, "Keyword not found.")
        return

    reply(update, f"Removed '{escape(keyword)}' from your personal list.")


def topdeals_command(update: dict, args: list[str]) -> None:
    if args:
        reply(update, "Usage:\n/topdeals")
        return

    try:
        deals = fetch_top_deals()
    except ApiError:
        logger.exception("Top-deals API request failed.")
        reply(update, "Top deals are temporarily unavailable. Please try again.")
        return

    messages = format_top_deals_messages(deals)
    if not messages:
        reply(update, "There are no top deals available right now.")
        return

    chat_id = update["message"]["chat"]["id"]
    for message in messages:
        send_message(chat_id, message, disable_preview=True)


def freq_command(update: dict, args: list[str]) -> None:

    if len(args) != 1:
        reply(update, "Usage:\n/freq minutes")
        return

    try:
        minutes = int(args[0])

    except ValueError:
        reply(update, "Frequency must be an integer.")
        return

    if minutes < 1 or minutes > 59:
        reply(update, "Frequency must be between 1 and 59 minutes.")
        return

    if os.environ.get("VERCEL"):
        reply(
            update,
            "On Vercel, change the polling interval in your external scheduler.",
        )
        return

    config = get_config()
    config["frequency"] = minutes
    save_config(config)
    update_monitor_frequency(minutes)

    reply(
        update,
        f"Frequency updated to {minutes} minute(s).",
    )


# ----------------------------------------------------------------------
# Registry
# ----------------------------------------------------------------------

COMMANDS: dict[str, Callable[[dict, list[str]], None]] = {
    "help": help_command,
    "status": status_command,
    "reload": reload_command,
    "start": start_command,
    "stop": stop_command,
    "show": show_command,
    "add": add_command,
    "remove": remove_command,
    "topdeals": topdeals_command,
    "freq": freq_command,
}

PERSONAL_COMMANDS = {"start", "stop", "show", "add", "remove"}
PRIVATE_COMMANDS = PERSONAL_COMMANDS | {"topdeals"}
ADMIN_COMMANDS = {"status", "reload", "freq"}


# ----------------------------------------------------------------------
# Dispatcher
# ----------------------------------------------------------------------


def dispatch(update: dict) -> None:

    message = update.get("message")

    if message is None:
        return

    text = message.get("text", "")

    if not text.startswith("/"):
        return

    parts = text.split()

    command = parts[0][1:].split("@")[0].lower()

    args = parts[1:]

    handler = COMMANDS.get(command)

    if handler is None:
        if message.get("chat", {}).get("type") == "private":
            reply(update, "Unknown command.\nUse /help")
        return

    user_id = message.get("from", {}).get("id")
    if not isinstance(user_id, int):
        logger.warning("Ignoring Telegram command without a valid user ID.")
        return

    chat_type = message.get("chat", {}).get("type")
    if command in PRIVATE_COMMANDS:
        if chat_type != "private":
            reply(update, "Please use this command in a private chat with me.")
            return
        if (
            command in PERSONAL_COMMANDS
            and command not in {"start", "stop"}
            and not is_subscribed(user_id)
        ):
            reply(update, "Send /start in this private chat to subscribe first.")
            return
    elif command in ADMIN_COMMANDS and not is_admin(user_id):
        logger.warning(
            "Unauthorized access by user_id=%s command=%s",
            user_id,
            command,
        )
        return

    logger.info(
        "Executing command '%s'",
        command,
    )

    try:
        handler(update, args)

    except Exception:
        logger.exception(
            "Command '%s' failed.",
            command,
        )

        reply(
            update,
            "Internal server error.",
        )
