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
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

    if bool(url) != bool(service_key):
        raise StorageError(
            "Set both SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
        )

    if os.environ.get("VERCEL") and not url:
        raise StorageError(
            "Vercel deployments require Supabase state storage. "
            "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
        )

    return url or None, service_key or None


def _supabase_headers(service_key: str) -> dict[str, str]:
    return {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
    }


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