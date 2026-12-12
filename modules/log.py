"""
modules/log.py

Central logger configuration.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler

from modules.constants import LOG_DIR

logger = logging.getLogger("deal-alert")

logger.setLevel(logging.INFO)

formatter = logging.Formatter(
    "%(asctime)s | %(levelname)s | %(message)s"
)

if os.environ.get("VERCEL"):
    handler = logging.StreamHandler()
else:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        LOG_DIR / "dealalert.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )

handler.setFormatter(formatter)

logger.addHandler(handler)

# Prevent duplicate logs if imported multiple times
logger.propagate = False