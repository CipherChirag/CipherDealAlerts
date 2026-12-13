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

    return _fetch_deals(get_config()["api"]["url"], "Deals API")


def fetch_top_deals() -> list[dict[str, Any]]:
    """Fetch unique curated deals from the ShoppinGenie top-deals endpoint."""

    return _fetch_deals(
        "https://api.shoppingenie.in/top-deals",
        "ShoppinGenie top-deals API",
        deduplicate_top_deals=True,
    )


def _fetch_deals(
    url: str,
    source: str,
    *,
    deduplicate_top_deals: bool = False,
) -> list[dict[str, Any]]:
    """Fetch, decode, validate, and normalize a deals endpoint response."""

    logger.info("Fetching deals from %s.", source)

    try:
        response = _session.get(
            url,
            headers=_SHOPPINGENIE_REQUEST_HEADERS,
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ApiError(
            f"Unable to reach {source}: {exc}"
        ) from exc

    if response.status_code != 200:

        raise ApiError(
            f"{source} returned HTTP status {response.status_code}."
        )

    try:

        payload = response.json()

    except ValueError as exc:

        raise ApiError(
            f"{source} returned invalid JSON."
        ) from exc

    if not isinstance(payload, dict):
        raise ApiError(
            f"{source} response must be a JSON object."
        )

    if "deals" not in payload:
        if payload.get("success") is not True:
            raise ApiError(f"{source} reported an unsuccessful response.")

        encrypted_data = payload.get("data")
        if not isinstance(encrypted_data, str):
            raise ApiError(f"{source} response is missing encrypted data.")

        payload = _decode_shoppingenie_payload(encrypted_data)

    deals = payload.get("deals")

    if not isinstance(deals, list):
        raise ApiError(
            f"{source} response does not contain a deals list."
        )

    normalized_deals: list[dict[str, Any]] = []
    seen_top_deals: set[str] = set()
    skipped_top_deals_without_link = 0
    for deal in deals:
        if not isinstance(deal, dict):
            raise ApiError(f"{source} returned a deal that is not an object.")

        status = deal.get("dealStatus")
        if isinstance(status, str) and status.upper() in _INACTIVE_DEAL_STATUSES:
            continue

        product_link = None
        if deduplicate_top_deals:
            product_link = _top_deal_product_link(deal)
            if product_link is None:
                skipped_top_deals_without_link += 1
                continue

            identity = top_deal_identifier(deal)
            if identity in seen_top_deals:
                continue
            seen_top_deals.add(identity)

        normalized = deal.copy()
        if product_link is not None:
            normalized["productLink"] = product_link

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

    if skipped_top_deals_without_link:
        logger.warning(
            "Skipped %s %s entries without a usable product URL.",
            skipped_top_deals_without_link,
            source,
        )

    logger.info(
        "Received %s deals from %s.",
        len(normalized_deals),
        source,
    )

    return normalized_deals


def top_deal_identifier(deal: dict[str, Any]) -> str:
    """Return a stable identity for a ShoppinGenie top-deal entry."""

    for field in (
        "id",
        "slug",
        "productLink",
        "link",
        "resultLink",
        "productUrl",
        "url",
        "title",
    ):
        value = deal.get(field)
        if value is not None and str(value).strip():
            return f"{field}:{str(value).strip().casefold()}"
    raise ApiError("ShoppinGenie top-deal entry has no stable identifier.")


def _top_deal_product_link(deal: dict[str, Any]) -> str | None:
    for field in ("productLink", "link", "resultLink", "productUrl", "url"):
        value = deal.get(field)
        if isinstance(value, str):
            candidate = value.strip()
            if candidate.lower().startswith(("http://", "https://")):
                return candidate
    return None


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