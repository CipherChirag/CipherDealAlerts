"""
modules/matcher.py

Keyword matching.

Responsibilities:
- Match a deal against a caller-provided keyword list.
- Match all keyword words case-insensitively, regardless of word order.
- Return matched keyword.
"""

from __future__ import annotations

import re


# ---------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------


def match_deal(deal: dict, keywords: list[str]) -> str | None:
    """
    Match a deal when all words in a personal keyword appear in its title.
    Word order does not matter.

    Parameters
    ----------
    deal : dict
    keywords : list[str]

    Returns
    -------
    str | None

    Returns the matched keyword if found,
    otherwise None.
    """

    title = deal.get("title", "")

    if not title:
        return None

    title_words = set(re.findall(r"\w+", title.casefold()))

    for keyword in keywords:
        keyword_words = set(re.findall(r"\w+", keyword.casefold()))
        if keyword_words and keyword_words.issubset(title_words):
            return keyword

    return None