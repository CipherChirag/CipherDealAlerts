"""
modules/formatter.py

Telegram message formatter.

Responsibilities:
- Format deal notifications.
- No Telegram API calls.
- No business logic.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape


def _format_price(price: int | float | None) -> str:
    """
    Format price with Indian currency symbol.
    """

    if price is None:
        return "N/A"

    return f"₹{price:,}"


def format_deal_message(
    deal: dict,
    matched_keyword: str | Sequence[str] | None,
) -> str:
    """
    Build Telegram notification message.
    """

    title = deal.get("title", "Unknown Product")
    image = deal.get("image", "")

   # product_url = deal.get("productUrl", "#")

    product_url = deal.get("productLink") or deal.get("link")
    current_price = _format_price(deal.get("currentPrice"))
    mrp = _format_price(deal.get("mrp"))

    discount = deal.get("discountPercentage")

    if discount is None:
        discount = "N/A"
    else:
        discount = f"{discount}%"

    if matched_keyword is None:
        match_label = "Top Deal"
        keyword_text = "Top Deal"
    else:
        match_label = "Keyword Match"
        keywords = (
            [matched_keyword]
            if isinstance(matched_keyword, str)
            else list(matched_keyword)
        )
        keyword_text = ", ".join(escape(keyword) for keyword in keywords)

    if isinstance(product_url, str) and product_url.lower().startswith(
        ("http://", "https://")
    ):
        product_link = (
            f"\n🔗 <a href=\"{escape(product_url, quote=True)}\">Buy Now</a>"
        )
    else:
        product_link = ""

    if isinstance(image, str) and image.lower().startswith(("http://", "https://")):
        image_link = f"\n<a href=\"{escape(image, quote=True)}\">&#8203;</a>"
    else:
        image_link = ""

    return (
        f"🔥 <b>{match_label}:</b> {keyword_text}\n\n"
        f"<b>{escape(str(title))}</b>\n\n"
        f"💰 <b>Current Price:</b> {current_price}\n"
        f"🏷 <b>MRP:</b> {mrp}\n"
        f"📉 <b>Discount:</b> {discount}\n\n"
        f"{product_link}"
        f"{image_link}"
    )


def format_top_deals_messages(deals: Sequence[dict]) -> list[str]:
    """Format all top deals into Telegram-safe digest messages."""

    header = "🔥 <b>ShoppinGenie Top Deals</b>"
    max_length = 3500
    messages: list[str] = []
    current = header

    for deal in deals:
        item = _format_top_deal_entry(deal)
        candidate = f"{current}\n\n{item}"
        if len(candidate) > max_length and current != header:
            messages.append(current)
            current = f"{header}\n\n{item}"
        else:
            current = candidate

    if current != header:
        messages.append(current)
    return messages


def _format_top_deal_entry(deal: dict) -> str:
    title = escape(str(deal.get("title") or "Unknown deal")[:300])
    price = _format_price(deal.get("currentPrice"))
    mrp = _format_price(deal.get("mrp"))
    discount = deal.get("discountPercentage")
    discount_text = "N/A" if discount is None else f"{discount}%"
    product_url = deal.get("productLink") or deal.get("link")
    if isinstance(product_url, str) and product_url.lower().startswith(
        ("http://", "https://")
    ):
        link_line = (
            f'\n<a href="{escape(product_url, quote=True)}">View deal</a>'
        )
    else:
        link_line = ""

    return (
        f"<b>{title}</b>\n"
        f"💰 Price: {price} | 🏷 MRP: {mrp} | 📉 Discount: {discount_text}"
        f"{link_line}"
    )
