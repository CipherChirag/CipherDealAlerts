from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from modules import storage
from modules.exceptions import StorageError


class SupabaseStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "https://project.supabase.co",
                "SUPABASE_SECRET_KEY": "test-key",
            },
            clear=True,
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_loads_state_from_supabase(self) -> None:
        response = Mock()
        response.json.return_value = [{"value": ["https://shop.example/item"]}]

        with patch.object(storage.requests, "get", return_value=response) as get:
            data = storage.load_json(Path("data/seen.json"))

        self.assertEqual(data, ["https://shop.example/item"])
        self.assertEqual(
            get.call_args.kwargs["params"],
            {"key": "eq.seen", "select": "value"},
        )
        self.assertEqual(
            get.call_args.kwargs["headers"]["apikey"],
            "test-key",
        )
        self.assertNotIn("Authorization", get.call_args.kwargs["headers"])

    def test_saves_state_with_supabase_upsert(self) -> None:
        response = Mock()

        with patch.object(storage.requests, "post", return_value=response) as post:
            storage.save_json(Path("data/seen.json"), ["product-1"])

        self.assertEqual(
            post.call_args.kwargs["json"],
            {"key": "seen", "value": ["product-1"]},
        )
        self.assertEqual(
            post.call_args.kwargs["params"],
            {"on_conflict": "key"},
        )

    def test_vercel_requires_supabase_credentials(self) -> None:
        with patch.dict(os.environ, {"VERCEL": "1"}, clear=True):
            with self.assertRaisesRegex(StorageError, "require Supabase"):
                storage.load_json(Path("data/seen.json"))

    def test_lists_active_subscribers_from_the_personal_alert_table(self) -> None:
        response = Mock(status_code=200)
        response.json.return_value = [
            {"telegram_user_id": 101, "chat_id": 101},
        ]

        with patch.object(storage.requests, "get", return_value=response) as get:
            subscribers = storage.list_active_subscribers()

        self.assertEqual(
            subscribers,
            [{"telegram_user_id": 101, "chat_id": 101}],
        )
        self.assertTrue(
            get.call_args.args[0].endswith(
                "/rest/v1/deal_alert_subscribers"
            )
        )
        self.assertEqual(
            get.call_args.kwargs["params"]["is_active"],
            "eq.true",
        )
        self.assertEqual(get.call_args.kwargs["headers"]["apikey"], "test-key")

    def test_registers_subscriber_with_upsert_without_replacing_keywords(self) -> None:
        response = Mock(status_code=204)

        with patch.object(storage.requests, "post", return_value=response) as post:
            storage.register_subscriber(101, 101)

        self.assertTrue(
            post.call_args.args[0].endswith(
                "/rest/v1/deal_alert_subscribers"
            )
        )
        self.assertEqual(
            post.call_args.kwargs["params"],
            {"on_conflict": "telegram_user_id"},
        )
        self.assertEqual(
            post.call_args.kwargs["json"],
            {
                "telegram_user_id": 101,
                "chat_id": 101,
                "is_active": True,
            },
        )

    def test_registers_subscriber_when_minimal_success_response_is_empty(self) -> None:
        response = Mock(status_code=200, content=b"")
        response.json.side_effect = ValueError("empty response")

        with patch.object(storage.requests, "post", return_value=response):
            storage.register_subscriber(101, 101)

        response.json.assert_not_called()

    def test_adds_keyword_with_per_user_normalized_conflict_key(self) -> None:
        response = Mock(status_code=201)
        response.json.return_value = [
            {"telegram_user_id": 101, "keyword": "Laptop"}
        ]

        with patch.object(storage.requests, "post", return_value=response) as post:
            self.assertTrue(storage.add_user_keyword(101, " Laptop "))

        self.assertEqual(
            post.call_args.kwargs["params"]["on_conflict"],
            "telegram_user_id,normalized_keyword",
        )
        self.assertEqual(
            post.call_args.kwargs["json"],
            {
                "telegram_user_id": 101,
                "keyword": "Laptop",
                "normalized_keyword": "laptop",
            },
        )

    def test_supabase_table_errors_are_reported_as_storage_errors(self) -> None:
        with patch.object(
            storage.requests,
            "get",
            side_effect=storage.requests.RequestException("unavailable"),
        ):
            with self.assertRaisesRegex(StorageError, "deal_alert_keywords"):
                storage.get_user_keywords(101)


if __name__ == "__main__":
    unittest.main()
