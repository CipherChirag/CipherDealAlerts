from __future__ import annotations

import unittest
from unittest.mock import patch

from report import main


class DailyReportTests(unittest.TestCase):
    def test_report_resets_stats_after_successful_send(self) -> None:
        with (
            patch("report.reload_config"),
            patch("report.get_stats", return_value={"runs": 1, "matches": 2}),
            patch(
                "report.get_config",
                return_value={"telegram": {"channel_id": "@test-channel"}},
            ),
            patch("report.send_message", return_value=True),
            patch("report.reset_stats") as reset_stats,
        ):
            self.assertTrue(main())

        reset_stats.assert_called_once_with()

    def test_report_preserves_stats_when_send_fails(self) -> None:
        with (
            patch("report.reload_config"),
            patch("report.get_stats", return_value={"runs": 1, "matches": 2}),
            patch(
                "report.get_config",
                return_value={"telegram": {"channel_id": "@test-channel"}},
            ),
            patch("report.send_message", return_value=False),
            patch("report.reset_stats") as reset_stats,
        ):
            self.assertFalse(main())

        reset_stats.assert_not_called()


if __name__ == "__main__":
    unittest.main()
