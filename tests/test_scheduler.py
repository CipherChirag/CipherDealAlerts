from __future__ import annotations

import asyncio
import threading
import unittest

from modules.scheduler import MonitorScheduler


class MonitorSchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def test_runs_monitor_immediately_on_start(self) -> None:
        started = threading.Event()
        scheduler = MonitorScheduler(5, job=started.set)

        scheduler.start()
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 1))
        finally:
            await scheduler.stop()

    def test_rejects_frequency_outside_supported_range(self) -> None:
        with self.assertRaisesRegex(ValueError, "1 and 59"):
            MonitorScheduler(60)


if __name__ == "__main__":
    unittest.main()
