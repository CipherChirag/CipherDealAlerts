"""
webhook.py

FastAPI application that receives Telegram webhook updates.
"""

from __future__ import annotations

import asyncio
import hmac
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi import Header
from fastapi import HTTPException
from fastapi import Request

from modules.commands import dispatch
from modules.config import get_config, reload_config
from modules.log import logger
from modules.matcher import reload_keywords
from modules.scheduler import start_monitor_scheduler, stop_monitor_scheduler

from monitor import main as run_monitor
from report import main as run_daily_report

reload_config()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    reload_config()
    reload_keywords()
    if os.environ.get("VERCEL"):
        yield
        return

    scheduler = start_monitor_scheduler(get_config()["frequency"])
    try:
        yield
    finally:
        await stop_monitor_scheduler(scheduler)


app = FastAPI(
    title="Deal Alert Webhook",
    version="1.0.0",
    lifespan=lifespan,
)


def _authorize_internal_job(
    authorization: str | None,
    job_name: str,
) -> None:
    trigger_secret = os.environ.get("MONITOR_TRIGGER_SECRET")
    if not trigger_secret:
        raise HTTPException(
            status_code=503,
            detail=f"{job_name} trigger is not configured.",
        )

    expected_authorization = f"Bearer {trigger_secret}"
    if authorization is None or not hmac.compare_digest(
        authorization,
        expected_authorization,
    ):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
        )


@app.get("/")
async def root():
    """
    Health check endpoint.
    """

    return {
        "status": "ok",
        "service": "Deal Alert Webhook",
    }


@app.post("/internal/monitor")
async def scheduled_monitor(
    authorization: str | None = Header(default=None),
):
    """
    Run one monitor cycle when called by an external scheduler.
    """

    _authorize_internal_job(authorization, "Monitor")

    if not await asyncio.to_thread(run_monitor):
        raise HTTPException(
            status_code=502,
            detail="Monitor run failed. Check application logs.",
        )

    return {"ok": True}


@app.post("/internal/report")
async def scheduled_report(
    authorization: str | None = Header(default=None),
):
    """
    Send the daily statistics report when called by an external scheduler.
    """

    _authorize_internal_job(authorization, "Daily report")

    if not await asyncio.to_thread(run_daily_report):
        raise HTTPException(
            status_code=502,
            detail="Daily report failed. Check application logs.",
        )

    return {"ok": True}


@app.post("/webhook")
async def webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    """
    Telegram webhook endpoint.
    """

    config = get_config()

    expected_secret = config["telegram"]["webhook_secret"]

    if x_telegram_bot_api_secret_token != expected_secret:

        logger.warning(
            "Invalid webhook secret received."
        )

        raise HTTPException(
            status_code=403,
            detail="Forbidden",
        )

    update = await request.json()

    try:

        await asyncio.to_thread(dispatch, update)

    except Exception:

        logger.exception(
            "Unhandled exception while processing update."
        )

    return {
        "ok": True,
    }
