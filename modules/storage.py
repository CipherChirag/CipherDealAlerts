"""
modules/storage.py

JSON storage utilities.

Responsibilities:
- Atomic JSON writes
- JSON reads
- Ensure files exist
- Seen database helpers
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests

from modules.constants import DATA_DIR
from modules.exceptions import StorageError

# ---------------------------------------------------------------------
# Seen database
# ---------------------------------------------------------------------

_SEEN_FILE = DATA_DIR / "seen.json"
_PERSONAL_STATE_FILE = DATA_DIR / "personal_state.json"


# ---------------------------------------------------------------------
# Generic JSON Helpers
# ---------------------------------------------------------------------


def ensure_file(path: Path, default_data: Any) -> None:
    """
    Create storage with default data if it does not exist.
    """

    supabase_url, _ = _supabase_credentials()
    if supabase_url:
        try:
            load_json(path)
        except FileNotFoundError:
            save_json(path, default_data)
        return

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        return

    save_json(path, default_data)


def load_json(path: Path) -> Any:
    """
    Load JSON from Supabase on Vercel or from the local data directory.
    """

    supabase_url, service_key = _supabase_credentials()
    if supabase_url and service_key:
        try:
            response = requests.get(
                f"{supabase_url}/rest/v1/app_state",
                params={
                    "key": f"eq.{path.stem}",
                    "select": "value",
                },
                headers=_supabase_headers(service_key),
                timeout=15,
            )
            response.raise_for_status()
            rows = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise StorageError(
                "Unable to read application state from Supabase."
            ) from exc

        if not isinstance(rows, list):
            raise StorageError("Supabase returned an invalid application state response.")
        if rows:
            if not isinstance(rows[0], dict) or "value" not in rows[0]:
                raise StorageError("Supabase returned an invalid application state row.")
            return rows[0]["value"]

        if not path.exists():
            raise FileNotFoundError(path)

    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path: Path, data: Any) -> None:
    """
    Save JSON to Supabase on Vercel or atomically to local storage.
    """

    supabase_url, service_key = _supabase_credentials()
    if supabase_url and service_key:
        try:
            response = requests.post(
                f"{supabase_url}/rest/v1/app_state",
                params={"on_conflict": "key"},
                headers={
                    **_supabase_headers(service_key),
                    "Prefer": "resolution=merge-duplicates,return=minimal",
                },
                json={"key": path.stem, "value": data},
                timeout=15,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise StorageError(
                "Unable to save application state to Supabase."
            ) from exc
        return

    path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = path.with_suffix(path.suffix + ".tmp")

    with open(temp_path, "w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            indent=4,
            ensure_ascii=False,
        )

        file.flush()

        os.fsync(file.fileno())

    os.replace(temp_path, path)


def _supabase_credentials() -> tuple[str | None, str | None]:
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    secret_key = os.environ.get("SUPABASE_SECRET_KEY", "")

    if bool(url) != bool(secret_key):
        raise StorageError(
            "Set both SUPABASE_URL and SUPABASE_SECRET_KEY."
        )

    if os.environ.get("VERCEL") and not url:
        raise StorageError(
            "Vercel deployments require Supabase state storage. "
            "Set SUPABASE_URL and SUPABASE_SECRET_KEY."
        )

    return url or None, secret_key or None


def _supabase_headers(secret_key: str) -> dict[str, str]:
    return {
        "apikey": secret_key,
        "Content-Type": "application/json",
    }


def _personal_state() -> dict[str, Any]:
    ensure_file(
        _PERSONAL_STATE_FILE,
        {
            "subscribers": {},
            "keywords": {},
            "user_deliveries": {},
            "group_deliveries": [],
        },
    )
    state = load_json(_PERSONAL_STATE_FILE)
    if not isinstance(state, dict):
        raise StorageError("Personal alert state must be a JSON object.")
    return state


def _table_request(
    method: str,
    table: str,
    *,
    params: dict[str, str] | None = None,
    data: Any = None,
    prefer: str | None = None,
) -> Any:
    supabase_url, secret_key = _supabase_credentials()
    if not supabase_url or not secret_key:
        raise StorageError("Supabase credentials are required for this request.")

    headers = _supabase_headers(secret_key)
    if prefer:
        headers["Prefer"] = prefer

    try:
        response = getattr(requests, method)(
            f"{supabase_url}/rest/v1/{table}",
            params=params,
            headers=headers,
            json=data,
            timeout=15,
        )
        response.raise_for_status()
        if response.status_code == 204 or (
            response.status_code == 201
            and prefer is not None
            and "return=minimal" in prefer
        ):
            return []
        try:
            return response.json()
        except ValueError as exc:
            raise StorageError(
                f"Supabase returned an invalid response for table {table}."
            ) from exc
    except requests.RequestException as exc:
        raise StorageError(
            f"Unable to access Supabase table {table}."
        ) from exc


def _table_rows(response: Any, table: str) -> list[dict[str, Any]]:
    if not isinstance(response, list) or not all(
        isinstance(row, dict) for row in response
    ):
        raise StorageError(
            f"Supabase returned an invalid response for table {table}."
        )
    return response


def list_active_subscribers() -> list[dict[str, int]]:
    """Return active subscriber Telegram IDs and private chat IDs."""

    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "get",
                "deal_alert_subscribers",
                params={
                    "select": "telegram_user_id,chat_id",
                    "is_active": "eq.true",
                    "order": "telegram_user_id",
                },
            ),
            "deal_alert_subscribers",
        )
        try:
            return [
                {
                    "telegram_user_id": int(row["telegram_user_id"]),
                    "chat_id": int(row["chat_id"]),
                }
                for row in rows
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise StorageError(
                "Supabase returned an invalid subscriber record."
            ) from exc

    state = _personal_state()
    subscribers = state.get("subscribers", {})
    if not isinstance(subscribers, dict):
        raise StorageError("Stored subscriber data is invalid.")
    try:
        return [
            {
                "telegram_user_id": int(user_id),
                "chat_id": int(record["chat_id"]),
            }
            for user_id, record in subscribers.items()
            if isinstance(record, dict) and record.get("is_active") is True
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise StorageError("Stored subscriber data is invalid.") from exc


def is_subscribed(telegram_user_id: int) -> bool:
    """Check whether a Telegram user has an active alert subscription."""

    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "get",
                "deal_alert_subscribers",
                params={
                    "select": "telegram_user_id",
                    "telegram_user_id": f"eq.{telegram_user_id}",
                    "is_active": "eq.true",
                    "limit": "1",
                },
            ),
            "deal_alert_subscribers",
        )
        return bool(rows)

    subscribers = _personal_state().get("subscribers", {})
    if not isinstance(subscribers, dict):
        raise StorageError("Stored subscriber data is invalid.")
    record = subscribers.get(str(telegram_user_id))
    if record is not None and not isinstance(record, dict):
        raise StorageError("Stored subscriber record is invalid.")
    return isinstance(record, dict) and record.get("is_active") is True


def register_subscriber(telegram_user_id: int, chat_id: int) -> None:
    """Activate a subscriber without altering their personal keywords."""

    if _supabase_credentials()[0]:
        _table_request(
            "post",
            "deal_alert_subscribers",
            params={"on_conflict": "telegram_user_id"},
            data={
                "telegram_user_id": telegram_user_id,
                "chat_id": chat_id,
                "is_active": True,
            },
            prefer="resolution=merge-duplicates,return=minimal",
        )
        return

    state = _personal_state()
    subscribers = state.setdefault("subscribers", {})
    if not isinstance(subscribers, dict):
        raise StorageError("Stored subscriber data is invalid.")
    record = subscribers.setdefault(str(telegram_user_id), {})
    if not isinstance(record, dict):
        raise StorageError("Stored subscriber record is invalid.")
    record.update({"chat_id": chat_id, "is_active": True})
    save_json(_PERSONAL_STATE_FILE, state)


def deactivate_subscriber(telegram_user_id: int) -> bool:
    """Deactivate an existing subscription, preserving its keywords."""

    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "patch",
                "deal_alert_subscribers",
                params={"telegram_user_id": f"eq.{telegram_user_id}"},
                data={"is_active": False},
                prefer="return=representation",
            ),
            "deal_alert_subscribers",
        )
        return bool(rows)

    state = _personal_state()
    subscribers = state.get("subscribers", {})
    if not isinstance(subscribers, dict):
        raise StorageError("Stored subscriber data is invalid.")
    record = subscribers.get(str(telegram_user_id))
    if record is None:
        return False
    if not isinstance(record, dict):
        raise StorageError("Stored subscriber record is invalid.")
    if record.get("is_active") is not True:
        return False
    record["is_active"] = False
    save_json(_PERSONAL_STATE_FILE, state)
    return True


def get_user_keywords(telegram_user_id: int) -> list[str]:
    """Return a user's independent keyword list."""

    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "get",
                "deal_alert_keywords",
                params={
                    "select": "keyword",
                    "telegram_user_id": f"eq.{telegram_user_id}",
                    "order": "keyword",
                },
            ),
            "deal_alert_keywords",
        )
        if not all(isinstance(row.get("keyword"), str) for row in rows):
            raise StorageError(
                "Supabase returned an invalid personal keyword record."
            )
        return [row["keyword"] for row in rows]

    keywords_by_user = _personal_state().get("keywords", {})
    if not isinstance(keywords_by_user, dict):
        raise StorageError("Stored personal keywords are invalid.")
    keywords = keywords_by_user.get(str(telegram_user_id), [])
    if not isinstance(keywords, list) or not all(
        isinstance(keyword, str) for keyword in keywords
    ):
        raise StorageError("Stored personal keywords are invalid.")
    return keywords.copy()


def add_user_keyword(telegram_user_id: int, keyword: str) -> bool:
    """Add a keyword, returning False when it already exists."""

    clean_keyword = keyword.strip()
    normalized_keyword = clean_keyword.casefold()
    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "post",
                "deal_alert_keywords",
                params={
                    "on_conflict": "telegram_user_id,normalized_keyword",
                },
                data={
                    "telegram_user_id": telegram_user_id,
                    "keyword": clean_keyword,
                    "normalized_keyword": normalized_keyword,
                },
                prefer="resolution=ignore-duplicates,return=representation",
            ),
            "deal_alert_keywords",
        )
        return bool(rows)

    state = _personal_state()
    keywords_by_user = state.setdefault("keywords", {})
    if not isinstance(keywords_by_user, dict):
        raise StorageError("Stored personal keywords are invalid.")
    keywords = keywords_by_user.setdefault(str(telegram_user_id), [])
    if not isinstance(keywords, list) or not all(
        isinstance(item, str) for item in keywords
    ):
        raise StorageError("Stored personal keywords are invalid.")
    if normalized_keyword in {item.casefold() for item in keywords}:
        return False
    keywords.append(clean_keyword)
    save_json(_PERSONAL_STATE_FILE, state)
    return True


def remove_user_keyword(telegram_user_id: int, keyword: str) -> bool:
    """Remove a user's keyword without affecting other subscribers."""

    normalized_keyword = keyword.strip().casefold()
    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "delete",
                "deal_alert_keywords",
                params={
                    "telegram_user_id": f"eq.{telegram_user_id}",
                    "normalized_keyword": f"eq.{normalized_keyword}",
                },
                prefer="return=representation",
            ),
            "deal_alert_keywords",
        )
        return bool(rows)

    state = _personal_state()
    keywords_by_user = state.get("keywords", {})
    if not isinstance(keywords_by_user, dict):
        raise StorageError("Stored personal keywords are invalid.")
    keywords = keywords_by_user.get(str(telegram_user_id))
    if not isinstance(keywords, list):
        return False
    if not all(isinstance(item, str) for item in keywords):
        raise StorageError("Stored personal keywords are invalid.")
    retained = [
        item
        for item in keywords
        if item.casefold() != normalized_keyword
    ]
    if len(retained) == len(keywords):
        return False
    keywords_by_user[str(telegram_user_id)] = retained
    save_json(_PERSONAL_STATE_FILE, state)
    return True


def get_user_seen_deals(telegram_user_id: int) -> set[str]:
    """Return deal IDs already delivered to a user."""

    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "get",
                "deal_alert_user_deliveries",
                params={
                    "select": "product_id",
                    "telegram_user_id": f"eq.{telegram_user_id}",
                },
            ),
            "deal_alert_user_deliveries",
        )
        if not all(isinstance(row.get("product_id"), str) for row in rows):
            raise StorageError(
                "Supabase returned an invalid user delivery record."
            )
        return {row["product_id"] for row in rows}

    deliveries = _personal_state().get("user_deliveries", {})
    if not isinstance(deliveries, dict):
        raise StorageError("Stored user delivery data is invalid.")
    user_deals = deliveries.get(str(telegram_user_id), [])
    if not isinstance(user_deals, list) or not all(
        isinstance(product_id, str) for product_id in user_deals
    ):
        raise StorageError("Stored user delivery data is invalid.")
    return set(user_deals)


def record_user_deal_sent(telegram_user_id: int, product_id: str) -> None:
    """Record a successfully delivered deal for one subscriber."""

    if _supabase_credentials()[0]:
        _table_request(
            "post",
            "deal_alert_user_deliveries",
            params={
                "on_conflict": "telegram_user_id,product_id",
            },
            data={
                "telegram_user_id": telegram_user_id,
                "product_id": product_id,
            },
            prefer="resolution=ignore-duplicates,return=minimal",
        )
        return

    state = _personal_state()
    deliveries = state.setdefault("user_deliveries", {})
    if not isinstance(deliveries, dict):
        raise StorageError("Stored user delivery data is invalid.")
    user_deals = deliveries.setdefault(str(telegram_user_id), [])
    if not isinstance(user_deals, list) or not all(
        isinstance(item, str) for item in user_deals
    ):
        raise StorageError("Stored user delivery data is invalid.")
    if product_id not in user_deals:
        user_deals.append(product_id)
        save_json(_PERSONAL_STATE_FILE, state)


def get_group_seen_deals() -> set[str]:
    """Return deal IDs already posted to the shared destination."""

    if _supabase_credentials()[0]:
        rows = _table_rows(
            _table_request(
                "get",
                "deal_alert_group_deliveries",
                params={"select": "product_id"},
            ),
            "deal_alert_group_deliveries",
        )
        if not all(isinstance(row.get("product_id"), str) for row in rows):
            raise StorageError(
                "Supabase returned an invalid shared delivery record."
            )
        return {row["product_id"] for row in rows}

    deals = _personal_state().get("group_deliveries", [])
    if not isinstance(deals, list) or not all(
        isinstance(product_id, str) for product_id in deals
    ):
        raise StorageError("Stored shared delivery data is invalid.")
    return set(deals)


def record_group_deal_sent(product_id: str) -> None:
    """Record a successfully posted deal for the shared destination."""

    if _supabase_credentials()[0]:
        _table_request(
            "post",
            "deal_alert_group_deliveries",
            params={"on_conflict": "product_id"},
            data={"product_id": product_id},
            prefer="resolution=ignore-duplicates,return=minimal",
        )
        return

    state = _personal_state()
    deals = state.setdefault("group_deliveries", [])
    if not isinstance(deals, list) or not all(
        isinstance(item, str) for item in deals
    ):
        raise StorageError("Stored shared delivery data is invalid.")
    if product_id not in deals:
        deals.append(product_id)
        save_json(_PERSONAL_STATE_FILE, state)


# ---------------------------------------------------------------------
# Seen Helpers
# ---------------------------------------------------------------------


def load_seen() -> set[str]:
    """
    Load seen PID database.
    """

    ensure_file(_SEEN_FILE, [])

    data = load_json(_SEEN_FILE)

    return set(data)


def save_seen(pids: set[str]) -> None:
    """
    Save current seen PID database.
    """

    save_json(
        _SEEN_FILE,
        sorted(pids),
    )