"""
In-process scheduler for backend deployments.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from modules import cron
from modules.log import logger
from monitor import main as run_monitor


class MonitorScheduler:
    def __init__(
        self,
        frequency_minutes: int,
        job: Callable[[], bool | None] = run_monitor,
    ) -> None:
        self._validate_frequency(frequency_minutes)
        self._frequency_minutes = frequency_minutes
        self._job = job
        self._frequency_changed = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    @staticmethod
    def _validate_frequency(minutes: int) -> None:
        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int)
            or not 1 <= minutes <= 59
        ):
            raise ValueError("Frequency must be between 1 and 59 minutes.")

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            raise RuntimeError("Monitor scheduler is already running.")

        self._loop = asyncio.get_running_loop()
        self._task = asyncio.create_task(self._run())
        logger.info(
            "Backend monitor scheduler started. Frequency=%s minute(s).",
            self._frequency_minutes,
        )

    def update_frequency(self, minutes: int) -> None:
        self._validate_frequency(minutes)
        if self._loop is None or self._loop.is_closed():
            self._frequency_minutes = minutes
            return

        self._loop.call_soon_threadsafe(self._apply_frequency, minutes)

    def _apply_frequency(self, minutes: int) -> None:
        self._frequency_minutes = minutes
        self._frequency_changed.set()

    async def stop(self) -> None:
        if self._task is None:
            return

        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        finally:
            self._task = None

        logger.info("Backend monitor scheduler stopped.")

    async def _run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self._job)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Scheduled monitor run failed.")

            while True:
                self._frequency_changed.clear()
                timeout = self._frequency_minutes * 60
                try:
                    await asyncio.wait_for(
                        self._frequency_changed.wait(),
                        timeout=timeout,
                    )
                except asyncio.TimeoutError:
                    break


_active_scheduler: MonitorScheduler | None = None


def start_monitor_scheduler(frequency_minutes: int) -> MonitorScheduler:
    global _active_scheduler

    if _active_scheduler is not None:
        raise RuntimeError("Monitor scheduler is already active in this process.")

    scheduler = MonitorScheduler(frequency_minutes)
    scheduler.start()
    _active_scheduler = scheduler
    return scheduler


async def stop_monitor_scheduler(scheduler: MonitorScheduler) -> None:
    global _active_scheduler

    await scheduler.stop()
    if _active_scheduler is scheduler:
        _active_scheduler = None


def update_monitor_frequency(minutes: int) -> None:
    if _active_scheduler is not None:
        _active_scheduler.update_frequency(minutes)
        return

    cron.update_monitor_frequency(minutes)


def refresh_monitor_frequency(minutes: int) -> None:
    if _active_scheduler is not None:
        _active_scheduler.update_frequency(minutes)
