from __future__ import annotations

import json

from modules.constants import DATA_DIR
from modules.exceptions import ConfigError
from modules.storage import load_json, save_json

_CONFIG_FILE = DATA_DIR / "config.json"

_config: dict = {}


def get_config() -> dict:
    """
    Return cached configuration.
    """
    return _config


def reload_config() -> None:
    """
    Reload configuration from disk.
    """

    global _config

    try:
        config = load_json(_CONFIG_FILE)
    except FileNotFoundError as exc:
        raise ConfigError(
            f"Missing {_CONFIG_FILE}. Copy config.example.json to "
            f"{_CONFIG_FILE} and fill in the required values."
        ) from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {_CONFIG_FILE}: {exc}") from exc

    _validate_config(config)
    _config = config


def _validate_config(config: dict) -> None:
    if not isinstance(config, dict):
        raise ConfigError("Configuration must be a JSON object.")

    api = config.get("api")
    if (
        not isinstance(api, dict)
        or not isinstance(api.get("url"), str)
        or not api["url"].strip()
    ):
        raise ConfigError("Configuration requires a non-empty api.url.")

    telegram = config.get("telegram")
    if not isinstance(telegram, dict):
        raise ConfigError("Configuration requires a telegram object.")

    for key in ("bot_token", "channel_id", "webhook_secret"):
        value = telegram.get(key)
        if key == "channel_id":
            valid_value = isinstance(value, (str, int)) and bool(str(value).strip())
        else:
            valid_value = isinstance(value, str) and bool(value.strip())

        if not valid_value:
            raise ConfigError(f"Configuration requires a non-empty telegram.{key}.")

    frequency = config.get("frequency")
    if (
        isinstance(frequency, bool)
        or not isinstance(frequency, int)
        or not 1 <= frequency <= 59
    ):
        raise ConfigError("Configuration frequency must be an integer from 1 to 59.")

    search_keys = config.get("search_keys")
    if not isinstance(search_keys, list) or not all(
        isinstance(keyword, str) for keyword in search_keys
    ):
        raise ConfigError("Configuration search_keys must be a list of strings.")


def save_config(config: dict) -> None:
    """
    Save configuration to disk and update cache.

    Parameters
    ----------
    config : dict
        New configuration.
    """

    global _config

    _validate_config(config)
    save_json(_CONFIG_FILE, config)

    _config = config