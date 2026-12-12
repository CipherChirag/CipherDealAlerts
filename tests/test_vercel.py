from __future__ import annotations

import asyncio
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from modules import config
from webhook import app, lifespan, scheduled_monitor, scheduled_report


class DeploymentConfigTests(unittest.TestCase):
    def test_loads_configuration_from_environment(self) -> None:
        previous_config = config._config
        environment = {
            "DEAL_API_URL": "https://api.example.test/deals",
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHANNEL_ID": "@test-channel",
            "TELEGRAM_WEBHOOK_SECRET": "test-webhook-secret",
            "DEAL_FREQUENCY_MINUTES": "5",
            "DEAL_SEARCH_KEYS": "Laptop, Headphones",
        }

        with (
            patch.dict(os.environ, environment, clear=True),
            patch.object(config, "_CONFIG_FILE", Path("missing-config.json")),
        ):
            try:
                config.reload_config()
                loaded = config.get_config()
            finally:
                config._config = previous_config

        self.assertEqual(loaded["frequency"], 5)
        self.assertEqual(loaded["search_keys"], ["Laptop", "Headphones"])
        self.assertEqual(
            loaded["api"]["url"],
            "https://api.example.test/deals",
        )

    def test_vercel_config_uses_environment_secrets_and_saved_keywords(self) -> None:
        previous_config = config._config
        environment = {
            "VERCEL": "1",
            "DEAL_API_URL": "https://api.example.test/deals",
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHANNEL_ID": "@test-channel",
            "TELEGRAM_WEBHOOK_SECRET": "test-webhook-secret",
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_SECRET_KEY": "test-key",
        }

        with (
            patch.dict(os.environ, environment, clear=True),
            patch.object(
                config,
                "load_json",
                return_value={"search_keys": ["Saved keyword"]},
            ),
        ):
            try:
                config.reload_config()
                loaded = config.get_config()
            finally:
                config._config = previous_config

        self.assertEqual(loaded["search_keys"], ["Saved keyword"])
        self.assertEqual(loaded["telegram"]["bot_token"], "test-token")

    def test_vercel_config_saves_only_mutable_search_keywords(self) -> None:
        previous_config = config._config
        new_config = {
            "api": {"url": "https://api.example.test/deals"},
            "telegram": {
                "bot_token": "test-token",
                "channel_id": "@test-channel",
                "webhook_secret": "test-webhook-secret",
            },
            "frequency": 5,
            "search_keys": ["Laptop"],
        }

        with (
            patch.dict(os.environ, {"VERCEL": "1"}),
            patch.object(config, "save_json") as save_json,
        ):
            try:
                config.save_config(new_config)
            finally:
                config._config = previous_config

        self.assertEqual(
            save_json.call_args.args[1],
            {"search_keys": ["Laptop"]},
        )


class VercelEndpointTests(unittest.TestCase):
    def test_monitor_endpoint_rejects_an_invalid_secret(self) -> None:
        with (
            patch.dict(os.environ, {"MONITOR_TRIGGER_SECRET": "test-secret"}),
            self.assertRaises(HTTPException) as error,
        ):
            asyncio.run(scheduled_monitor("Bearer wrong-secret"))

        self.assertEqual(error.exception.status_code, 401)

    def test_monitor_endpoint_runs_with_the_expected_secret(self) -> None:
        with (
            patch.dict(os.environ, {"MONITOR_TRIGGER_SECRET": "test-secret"}),
            patch("webhook.run_monitor", return_value=True) as run_monitor,
        ):
            result = asyncio.run(
                scheduled_monitor("Bearer test-secret")
            )

        self.assertEqual(result, {"ok": True})
        run_monitor.assert_called_once_with()

    def test_report_endpoint_rejects_an_invalid_secret(self) -> None:
        with (
            patch.dict(os.environ, {"MONITOR_TRIGGER_SECRET": "test-secret"}),
            self.assertRaises(HTTPException) as error,
        ):
            asyncio.run(scheduled_report("Bearer wrong-secret"))

        self.assertEqual(error.exception.status_code, 401)

    def test_report_endpoint_runs_with_the_expected_secret(self) -> None:
        with (
            patch.dict(os.environ, {"MONITOR_TRIGGER_SECRET": "test-secret"}),
            patch("webhook.run_daily_report", return_value=True) as run_report,
        ):
            result = asyncio.run(
                scheduled_report("Bearer test-secret")
            )

        self.assertEqual(result, {"ok": True})
        run_report.assert_called_once_with()

    def test_report_endpoint_returns_502_when_report_fails(self) -> None:
        with (
            patch.dict(os.environ, {"MONITOR_TRIGGER_SECRET": "test-secret"}),
            patch("webhook.run_daily_report", return_value=False),
            self.assertRaises(HTTPException) as error,
        ):
            asyncio.run(
                scheduled_report("Bearer test-secret")
            )

        self.assertEqual(error.exception.status_code, 502)

    def test_lifespan_does_not_start_a_scheduler_on_vercel(self) -> None:
        async def run_lifespan() -> None:
            async with lifespan(app):
                pass

        with (
            patch.dict(os.environ, {"VERCEL": "1"}),
            patch("webhook.reload_config"),
            patch("webhook.reload_keywords"),
            patch("webhook.start_monitor_scheduler") as start_scheduler,
        ):
            asyncio.run(run_lifespan())

        start_scheduler.assert_not_called()


if __name__ == "__main__":
    unittest.main()
