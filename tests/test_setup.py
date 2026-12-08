from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules import config, cron, runtime, stats
from modules.exceptions import ConfigError


class ConfigValidationTests(unittest.TestCase):
    def test_example_config_has_valid_structure(self) -> None:
        example_path = Path(__file__).resolve().parents[1] / "config.example.json"
        with example_path.open(encoding="utf-8") as file:
            config._validate_config(json.load(file))

    def test_invalid_frequency_is_rejected(self) -> None:
        invalid_config = {
            "api": {"url": "https://example.invalid/deals"},
            "telegram": {
                "bot_token": "token",
                "channel_id": "@channel",
                "webhook_secret": "secret",
            },
            "frequency": 60,
            "search_keys": [],
        }

        with self.assertRaisesRegex(ConfigError, "1 to 59"):
            config._validate_config(invalid_config)

    def test_missing_config_explains_how_to_create_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            missing_path = Path(temp_dir) / "data" / "config.json"
            with patch("modules.config._CONFIG_FILE", missing_path):
                with self.assertRaisesRegex(ConfigError, "config.example.json"):
                    config.reload_config()


class RuntimeDefaultsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.runtime_path = runtime._RUNTIME_FILE
        self.stats_path = stats._STATS_FILE
        runtime._RUNTIME_FILE = Path(self.temp_dir.name) / "runtime.json"
        stats._STATS_FILE = Path(self.temp_dir.name) / "stats.json"

    def tearDown(self) -> None:
        runtime._RUNTIME_FILE = self.runtime_path
        stats._STATS_FILE = self.stats_path
        self.temp_dir.cleanup()

    def test_runtime_state_is_created_with_defaults(self) -> None:
        self.assertEqual(
            runtime.get_runtime(),
            {
                "last_run": None,
                "last_status": "NOT_RUN",
                "api_response_ms": None,
                "deals_received": 0,
                "keyword_matches": 0,
                "notifications_sent": 0,
            },
        )

    def test_daily_stats_are_created_with_defaults(self) -> None:
        self.assertEqual(stats.get_stats(), {"runs": 0, "matches": 0})


class WindowsSchedulerTests(unittest.TestCase):
    @patch("modules.cron._is_windows", return_value=True)
    @patch("modules.cron._create_windows_task")
    def test_monitor_frequency_updates_windows_task(self, create_task, _is_windows) -> None:
        cron.update_monitor_frequency(5)

        create_task.assert_called_once_with(
            task_name=cron.WINDOWS_MONITOR_TASK,
            script=cron.MONITOR_SCRIPT,
            schedule="MINUTE",
            modifier=5,
        )

    @patch("modules.cron._is_windows", return_value=True)
    @patch("modules.cron._create_windows_task")
    def test_report_job_uses_two_pm_local_time(self, create_task, _is_windows) -> None:
        cron.ensure_report_job()

        create_task.assert_called_once_with(
            task_name=cron.WINDOWS_REPORT_TASK,
            script=cron.REPORT_SCRIPT,
            schedule="DAILY",
            start_time="14:00",
        )

    @patch("modules.cron._run")
    def test_creates_a_windows_task_with_repeating_schedule(self, run) -> None:
        run.return_value = subprocess.CompletedProcess([], 0, "", "")

        cron._create_windows_task(
            task_name="Deal Alert Monitor",
            script=Path("C:/Deal Alert/monitor.py"),
            schedule="MINUTE",
            modifier=5,
        )

        command = run.call_args.args[0]
        self.assertEqual(command[0], "schtasks.exe")
        self.assertEqual(command[command.index("/SC") + 1], "MINUTE")
        self.assertEqual(command[command.index("/MO") + 1], "5")
        self.assertIn(' "C:\\Deal Alert\\monitor.py"', command[command.index("/TR") + 1])

    @patch("modules.cron._run")
    def test_reports_windows_task_creation_failure(self, run) -> None:
        run.return_value = subprocess.CompletedProcess([], 1, "", "Access is denied.")

        with self.assertRaisesRegex(RuntimeError, "Access is denied"):
            cron._create_windows_task(
                task_name="Deal Alert Monitor",
                script=Path("monitor.py"),
                schedule="MINUTE",
                modifier=5,
            )


if __name__ == "__main__":
    unittest.main()
