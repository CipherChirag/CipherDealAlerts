from __future__ import annotations

import base64
import json
import unittest
from unittest.mock import Mock, patch

from modules import api
from modules.exceptions import ApiError
from modules.formatter import format_deal_message, format_top_deals_messages


def _encode_shoppingenie_payload(payload: dict) -> str:
    json_bytes = json.dumps(payload).encode("utf-8")
    base64_json = base64.b64encode(json_bytes)
    key = b"SHOPPINGENIE_SECRET"
    xor_bytes = bytes(
        value ^ key[index % len(key)]
        for index, value in enumerate(base64_json)
    )
    return base64.b64encode(xor_bytes).decode("ascii")


class FetchDealsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.response = Mock(status_code=200)

    def _fetch(self, payload: dict) -> list[dict]:
        self.response.json.return_value = payload
        with (
            patch(
                "modules.api.get_config",
                return_value={"api": {"url": "https://api.example.test/deals"}},
            ),
            patch.object(api._session, "get", return_value=self.response),
        ):
            return api.fetch_deals()

    def _fetch_top(self, payload: dict) -> list[dict]:
        self.response.json.return_value = payload
        with patch.object(api._session, "get", return_value=self.response):
            return api.fetch_top_deals()

    def test_decodes_and_normalizes_shoppingenie_deals(self) -> None:
        payload = {
            "deals": [
                {
                    "title": "Active product",
                    "productLink": "https://shop.example/item",
                    "currentPrice": 300,
                    "regularPrice": 500,
                    "dropPercentage": 40,
                },
                {
                    "title": "Expired product",
                    "productLink": "https://shop.example/old-item",
                    "dealStatus": "DEAL_OVER",
                },
                {
                    "title": "Out of stock product",
                    "productLink": "https://shop.example/empty-item",
                    "dealStatus": "OUT_OF_STOCK",
                },
            ]
        }

        deals = self._fetch(
            {
                "success": True,
                "data": _encode_shoppingenie_payload(payload),
            }
        )

        self.assertEqual(len(deals), 1)
        self.assertEqual(deals[0]["currentPrice"], 300)
        self.assertEqual(deals[0]["mrp"], 500)
        self.assertEqual(deals[0]["discountPercentage"], 40)

    def test_keeps_support_for_plain_deals_json(self) -> None:
        deal = {"title": "Plain JSON product", "link": "https://shop.example/item"}

        self.assertEqual(self._fetch({"deals": [deal]}), [deal])

    def test_request_uses_shoppingenie_browser_headers(self) -> None:
        payload = {"deals": [{"title": "Product", "link": "https://shop.example/item"}]}
        self.response.json.return_value = payload

        with (
            patch(
                "modules.api.get_config",
                return_value={"api": {"url": "https://api.shoppingenie.in/deals"}},
            ),
            patch.object(api._session, "get", return_value=self.response) as get,
        ):
            api.fetch_deals()

        headers = get.call_args.kwargs["headers"]
        self.assertEqual(headers["Referer"], "https://shoppingenie.in/")
        self.assertEqual(headers["Origin"], "https://shoppingenie.in")
        self.assertIn("application/json", headers["Accept"])

    def test_rejects_malformed_encrypted_payload(self) -> None:
        with self.assertRaisesRegex(ApiError, "Unable to decode"):
            self._fetch({"success": True, "data": "not-base64"})

    def test_rejects_unsuccessful_api_wrapper(self) -> None:
        with self.assertRaisesRegex(ApiError, "unsuccessful"):
            self._fetch({"success": False})

    def test_fetches_and_deduplicates_top_deals(self) -> None:
        payload = {
            "deals": [
                {
                    "id": 12,
                    "title": "Deal of the day",
                    "price": 250,
                    "mrp": 500,
                    "discount": 50,
                    "link": "https://shop.example/deal",
                },
                {
                    "id": 12,
                    "title": "Duplicate deal",
                    "link": "https://shop.example/deal",
                },
            ]
        }

        with patch.object(api._session, "get", return_value=self.response) as get:
            self.response.json.return_value = {
                "success": True,
                "data": _encode_shoppingenie_payload(payload),
            }
            deals = api.fetch_top_deals()

        self.assertEqual(len(deals), 1)
        self.assertEqual(deals[0]["currentPrice"], 250)
        self.assertEqual(deals[0]["discountPercentage"], 50)
        self.assertEqual(deals[0]["productLink"], "https://shop.example/deal")
        self.assertEqual(
            get.call_args.args[0],
            "https://api.shoppingenie.in/top-deals",
        )

    def test_top_deals_skip_entries_without_a_product_url(self) -> None:
        deals = self._fetch_top(
            {
                "deals": [
                    {
                        "id": 1,
                        "title": "Image-only deal",
                        "slug": "image-only",
                        "image": "https://images.example/item.jpg",
                    },
                    {
                        "id": 2,
                        "title": "Linked deal",
                        "resultLink": " https://shop.example/item ",
                    },
                ]
            }
        )

        self.assertEqual(len(deals), 1)
        self.assertEqual(deals[0]["title"], "Linked deal")
        self.assertEqual(deals[0]["productLink"], "https://shop.example/item")
        self.assertIn(
            'href="https://shop.example/item"',
            format_deal_message(deals[0], None),
        )
        self.assertIn(
            'href="https://shop.example/item"',
            format_top_deals_messages(deals)[0],
        )


if __name__ == "__main__":
    unittest.main()
