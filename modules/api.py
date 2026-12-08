"""
modules/api.py

Deals API client.

Responsibilities:
- Fetch latest deals
- Validate API response
- Return deal list

This module contains NO business logic.
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any

import requests

from modules.config import get_config
from modules.exceptions import ApiError
from modules.log import logger

# ---------------------------------------------------------------------
# Persistent HTTP session
# ---------------------------------------------------------------------

_session = requests.Session()

DEFAULT_TIMEOUT = 20
_SHOPPINGENIE_XOR_KEY = b"SHOPPINGENIE_SECRET"
_SHOPPINGENIE_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Referer": "https://shoppingenie.in/",
    "Origin": "https://shoppingenie.in",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
_INACTIVE_DEAL_STATUSES = {
    "DEAL_OVER",
    "OUT_OF_STOCK",
}


# ---------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------


def fetch_deals() -> list[dict[str, Any]]:
    """
    Fetch latest deals from the configured API.

    Returns
    -------
    list[dict]

    Raises
    ------
    ApiError
        If request fails or response is invalid.
    """

    url = get_config()["api"]["url"]

    logger.info("Fetching deals from API.")

    try:
        response = _session.get(
            url,
            headers=_SHOPPINGENIE_REQUEST_HEADERS,
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ApiError(
            f"Unable to reach Deals API: {exc}"
        ) from exc

    if response.status_code != 200:

        raise ApiError(
            f"Unexpected HTTP status: {response.status_code}"
        )

    try:

        payload = response.json()

    except ValueError as exc:

        raise ApiError(
            "API returned invalid JSON."
        ) from exc

    if not isinstance(payload, dict):
        raise ApiError(
            "Expected JSON object."
        )

    if "deals" not in payload:
        if payload.get("success") is not True:
            raise ApiError("Deals API reported an unsuccessful response.")

        encrypted_data = payload.get("data")
        if not isinstance(encrypted_data, str):
            raise ApiError("Deals API response is missing encrypted data.")

        payload = _decode_shoppingenie_payload(encrypted_data)

    deals = payload.get("deals")

    if not isinstance(deals, list):
        raise ApiError(
            "API response does not contain a deals list."
        )

    normalized_deals: list[dict[str, Any]] = []
    for deal in deals:
        if not isinstance(deal, dict):
            raise ApiError("API returned a deal that is not an object.")

        status = deal.get("dealStatus")
        if isinstance(status, str) and status.upper() in _INACTIVE_DEAL_STATUSES:
            continue

        normalized = deal.copy()
        if normalized.get("currentPrice") is None:
            for key in ("priceAfterCoupon", "finalPrice", "displayPrice", "price"):
                if normalized.get(key) is not None:
                    normalized["currentPrice"] = normalized[key]
                    break

        if normalized.get("mrp") is None:
            for key in ("regularPrice", "displayRegularPrice"):
                if normalized.get(key) is not None:
                    normalized["mrp"] = normalized[key]
                    break

        if normalized.get("discountPercentage") is None:
            for key in ("dropPercentage", "discount"):
                if normalized.get(key) is not None:
                    normalized["discountPercentage"] = normalized[key]
                    break

        normalized_deals.append(normalized)

    logger.info(
        "Received %s deals.",
        len(normalized_deals),
    )

    return normalized_deals


def _decode_shoppingenie_payload(encrypted_blob: str) -> dict[str, Any]:
    """
    Decode the double-base64/XOR wrapper used by the supplied ShoppinGenie feed.
    """

    try:
        encoded_bytes = base64.b64decode(encrypted_blob)
        xor_bytes = bytes(
            value ^ _SHOPPINGENIE_XOR_KEY[index % len(_SHOPPINGENIE_XOR_KEY)]
            for index, value in enumerate(encoded_bytes)
        )
        json_bytes = base64.b64decode(xor_bytes)
        payload = json.loads(json_bytes.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ApiError("Unable to decode Deals API payload.") from exc

    if not isinstance(payload, dict):
        raise ApiError("Decoded Deals API payload is not a JSON object.")

    return payload