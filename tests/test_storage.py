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


if __name__ == "__main__":
    unittest.main()
