from __future__ import annotations

import json
import os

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
    Reload configuration from the configured storage source.
    """

    global _config

    if os.environ.get("VERCEL"):
        config = _load_environment_config()
        if config is None:
            raise ConfigError(
                "Vercel requires DEAL_API_URL and Telegram configuration "
                "environment variables."
            )
        try:
            stored_config = load_json(_CONFIG_FILE)
        except FileNotFoundError:
            pass
        else:
            if not isinstance(stored_config, dict):
                raise ConfigError("Stored Vercel configuration must be an object.")
            if "search_keys" in stored_config:
                config["search_keys"] = stored_config["search_keys"]
    else:
        try:
            config = load_json(_CONFIG_FILE)
        except FileNotFoundError as exc:
            config = _load_environment_config()
            if config is None:
                raise ConfigError(
                    f"Missing {_CONFIG_FILE}. Copy config.example.json to "
                    f"{_CONFIG_FILE}, or configure the deployment environment variables."
                ) from exc
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid JSON in {_CONFIG_FILE}: {exc}") from exc

    _validate_config(config)
    _config = config


def _load_environment_config() -> dict | None:
    required_variables = {
        "api_url": "DEAL_API_URL",
        "bot_token": "TELEGRAM_BOT_TOKEN",
        "channel_id": "TELEGRAM_CHANNEL_ID",
        "webhook_secret": "TELEGRAM_WEBHOOK_SECRET",
    }

    provided = {
        key: os.environ.get(variable, "").strip()
        for key, variable in required_variables.items()
    }
    if not any(provided.values()):
        return None

    missing = [
        variable
        for key, variable in required_variables.items()
        if not provided[key]
    ]
    if missing:
        raise ConfigError(
            "Missing deployment environment variables: " + ", ".join(missing)
        )

    frequency_value = os.environ.get("DEAL_FREQUENCY_MINUTES", "5").strip()
    try:
        frequency = int(frequency_value)
    except ValueError as exc:
        raise ConfigError("DEAL_FREQUENCY_MINUTES must be an integer.") from exc

    search_keys = [
        keyword.strip()
        for keyword in os.environ.get("DEAL_SEARCH_KEYS", "").split(",")
        if keyword.strip()
    ]

    return {
        "api": {"url": provided["api_url"]},
        "telegram": {
            "bot_token": provided["bot_token"],
            "channel_id": provided["channel_id"],
            "webhook_secret": provided["webhook_secret"],
        },
        "frequency": frequency,
        "search_keys": search_keys,
    }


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
    if os.environ.get("VERCEL"):
        save_json(_CONFIG_FILE, {"search_keys": config["search_keys"]})
    else:
        save_json(_CONFIG_FILE, config)

    _config = config