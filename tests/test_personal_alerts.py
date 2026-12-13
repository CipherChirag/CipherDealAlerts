from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules import commands, storage
from modules.exceptions import ApiError
from modules.formatter import format_deal_message, format_top_deals_messages
from modules.matcher import match_deal
from monitor import main as run_monitor


def _update(text: str, user_id: int = 101, chat_type: str = "private") -> dict:
    return {
        "message": {
            "text": text,
            "from": {"id": user_id},
            "chat": {"id": user_id, "type": chat_type},
        }
    }


class PersonalAlertStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_path = Path(self.temp_dir.name) / "personal_state.json"
        self.environment = patch.dict(os.environ, {}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.state_file_patch = patch.object(
            storage,
            "_PERSONAL_STATE_FILE",
            self.state_path,
        )
        self.state_file_patch.start()
        self.addCleanup(self.state_file_patch.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def test_users_start_with_independent_empty_keyword_lists(self) -> None:
        storage.register_subscriber(101, 101)
        storage.register_subscriber(202, 202)

        self.assertEqual(storage.get_user_keywords(101), [])
        self.assertEqual(storage.get_user_keywords(202), [])
        self.assertTrue(storage.add_user_keyword(101, "Laptop"))
        self.assertEqual(storage.get_user_keywords(101), ["Laptop"])
        self.assertEqual(storage.get_user_keywords(202), [])

    def test_keyword_updates_are_case_insensitive_and_isolated(self) -> None:
        storage.register_subscriber(101, 101)
        storage.register_subscriber(202, 202)
        self.assertTrue(storage.add_user_keyword(101, "Headphones"))

        self.assertFalse(storage.add_user_keyword(101, "headphones"))
        self.assertFalse(storage.remove_user_keyword(202, "Headphones"))
        self.assertTrue(storage.remove_user_keyword(101, "HEADPHONES"))
        self.assertEqual(storage.get_user_keywords(101), [])

    def test_stop_preserves_keywords_and_start_reactivates_subscription(self) -> None:
        storage.register_subscriber(101, 101)
        storage.add_user_keyword(101, "Laptop")

        self.assertTrue(storage.deactivate_subscriber(101))
        self.assertFalse(storage.is_subscribed(101))
        storage.register_subscriber(101, 101)

        self.assertTrue(storage.is_subscribed(101))
        self.assertEqual(storage.get_user_keywords(101), ["Laptop"])

    def test_delivery_deduplication_is_per_user_and_shared_post(self) -> None:
        self.assertEqual(storage.get_user_seen_deals(101), set())
        self.assertEqual(storage.get_group_seen_deals(), set())

        storage.record_user_deal_sent(101, "product-1")
        storage.record_group_deal_sent("product-1")

        self.assertEqual(storage.get_user_seen_deals(101), {"product-1"})
        self.assertEqual(storage.get_user_seen_deals(202), set())
        self.assertEqual(storage.get_group_seen_deals(), {"product-1"})


class PersonalCommandTests(unittest.TestCase):
    def test_start_is_public_and_registers_only_private_chat(self) -> None:
        with (
            patch("modules.commands.register_subscriber") as register,
            patch("modules.commands.is_admin") as is_admin,
            patch("modules.commands.reply") as reply,
        ):
            commands.dispatch(_update("/start"))

        register.assert_called_once_with(101, 101)
        is_admin.assert_not_called()
        self.assertIn("new lists start empty", reply.call_args.args[1])

    def test_keyword_commands_require_private_chat(self) -> None:
        with (
            patch("modules.commands.is_subscribed", return_value=True),
            patch("modules.commands.add_user_keyword") as add_keyword,
            patch("modules.commands.reply") as reply,
        ):
            commands.dispatch(_update("/add Laptop", chat_type="group"))

        add_keyword.assert_not_called()
        self.assertIn("private chat", reply.call_args.args[1])

    def test_user_commands_do_not_require_admin_membership(self) -> None:
        with (
            patch("modules.commands.is_subscribed", return_value=True),
            patch("modules.commands.get_user_keywords", return_value=["Laptop"]),
            patch("modules.commands.is_admin") as is_admin,
            patch("modules.commands.reply") as reply,
        ):
            commands.dispatch(_update("/show"))

        is_admin.assert_not_called()
        self.assertIn("Laptop", reply.call_args.args[1])

    def test_admin_commands_remain_restricted(self) -> None:
        with (
            patch("modules.commands.is_admin", return_value=False) as is_admin,
            patch("modules.commands.reply") as reply,
            patch("modules.commands.get_runtime") as get_runtime,
        ):
            commands.dispatch(_update("/status"))

        is_admin.assert_called_once_with(101)
        get_runtime.assert_not_called()
        reply.assert_not_called()

    def test_topdeals_is_private_and_does_not_require_subscription(self) -> None:
        top_deals = [
            {
                "title": "Daily Deal",
                "currentPrice": 100,
                "mrp": 200,
                "discountPercentage": 50,
            }
        ]
        with (
            patch("modules.commands.fetch_top_deals", return_value=top_deals),
            patch(
                "modules.commands.format_top_deals_messages",
                return_value=["Top deals message"],
            ),
            patch("modules.commands.send_message") as send_message,
            patch("modules.commands.is_subscribed") as is_subscribed,
        ):
            commands.dispatch(_update("/topdeals"))

        is_subscribed.assert_not_called()
        send_message.assert_called_once_with(101, "Top deals message", disable_preview=True)

    def test_topdeals_cannot_be_requested_from_a_group(self) -> None:
        with (
            patch("modules.commands.fetch_top_deals") as fetch_top_deals,
            patch("modules.commands.reply") as reply,
        ):
            commands.dispatch(_update("/topdeals", chat_type="group"))

        fetch_top_deals.assert_not_called()
        self.assertIn("private chat", reply.call_args.args[1])

    def test_topdeals_reports_api_errors_to_the_user(self) -> None:
        with (
            patch(
                "modules.commands.fetch_top_deals",
                side_effect=ApiError("unavailable"),
            ),
            patch("modules.commands.reply") as reply,
        ):
            commands.dispatch(_update("/topdeals"))

        self.assertIn("temporarily unavailable", reply.call_args.args[1])


class PersonalMatcherAndMonitorTests(unittest.TestCase):
    def test_matcher_uses_only_the_supplied_personal_keywords(self) -> None:
        deal = {"title": "New LAPTOP offer"}

        self.assertEqual(match_deal(deal, ["phone", "laptop"]), "laptop")
        self.assertIsNone(match_deal(deal, ["phone"]))

    def test_matcher_matches_all_keyword_words_in_any_order_and_case(self) -> None:
        deal = {"title": "A wooden sturdy TABLE"}

        self.assertEqual(match_deal(deal, ["Wooden table"]), "Wooden table")
        self.assertEqual(match_deal(deal, ["table wooden"]), "table wooden")

    def test_matcher_requires_every_keyword_word_as_a_whole_word(self) -> None:
        self.assertIsNone(
            match_deal({"title": "Wooden sturdy chair"}, ["wooden table"])
        )
        self.assertIsNone(match_deal({"title": "Tablet stand"}, ["table"]))

    def test_monitor_sends_dms_and_one_shared_copy_per_matched_deal(self) -> None:
        subscribers = [
            {"telegram_user_id": 101, "chat_id": 101},
            {"telegram_user_id": 202, "chat_id": 202},
            {"telegram_user_id": 303, "chat_id": 303},
        ]
        deals = [
            {
                "title": "Laptop Pro",
                "productLink": "product-1",
                "currentPrice": 500,
            },
            {
                "title": "Phone Max",
                "productLink": "product-2",
                "currentPrice": 300,
            },
            {
                "title": "Unmatched item",
                "productLink": "product-3",
            },
        ]
        sent_messages: list[tuple[int | str, str]] = []

        def send_message(chat_id: int | str, text: str) -> bool:
            sent_messages.append((chat_id, text))
            return True

        with (
            patch("monitor.reload_config"),
            patch(
                "monitor.get_config",
                return_value={"telegram": {"channel_id": "@configured-channel"}},
            ),
            patch("monitor.fetch_deals", return_value=deals),
            patch("monitor.fetch_top_deals", return_value=[]),
            patch("monitor.list_active_subscribers", return_value=subscribers),
            patch("monitor.get_group_seen_deals", return_value=set()),
            patch("monitor.load_seen", return_value=set()),
            patch(
                "monitor.get_user_keywords",
                side_effect={
                    101: ["Laptop"],
                    202: ["Laptop", "Phone"],
                    303: [],
                }.__getitem__,
            ),
            patch("monitor.get_user_seen_deals", return_value=set()),
            patch("monitor.send_message", side_effect=send_message),
            patch("monitor.record_user_deal_sent") as record_user,
            patch("monitor.record_group_deal_sent") as record_group,
            patch("monitor.increment_run"),
            patch("monitor.increment_matches") as increment_matches,
            patch("monitor.update_runtime") as update_runtime,
        ):
            self.assertTrue(run_monitor())

        recipients = [chat_id for chat_id, _ in sent_messages]
        self.assertCountEqual(recipients, [101, 202, 202, "@configured-channel", "@configured-channel"])
        private_messages = [
            text for chat_id, text in sent_messages if chat_id in {101, 202}
        ]
        shared_messages = [
            text
            for chat_id, text in sent_messages
            if chat_id == "@configured-channel"
        ]
        self.assertTrue(any("Laptop" in message for message in private_messages))
        self.assertTrue(shared_messages)
        self.assertTrue(
            all(
                "Keyword Match:</b> Subscriber alert" in message
                for message in shared_messages
            )
        )
        self.assertEqual(record_user.call_count, 3)
        self.assertCountEqual(
            [call.args for call in record_group.call_args_list],
            [("product-1",), ("product-2",)],
        )
        increment_matches.assert_called_once_with(3)
        update_runtime.assert_called_once()

    def test_failed_dm_does_not_prevent_other_dms_or_shared_post(self) -> None:
        subscribers = [
            {"telegram_user_id": 101, "chat_id": 101},
            {"telegram_user_id": 202, "chat_id": 202},
        ]
        attempts: list[int | str] = []

        def send_message(chat_id: int | str, _text: str) -> bool:
            attempts.append(chat_id)
            return chat_id != 101

        with (
            patch("monitor.reload_config"),
            patch(
                "monitor.get_config",
                return_value={"telegram": {"channel_id": "@configured-channel"}},
            ),
            patch(
                "monitor.fetch_deals",
                return_value=[
                    {"title": "Laptop Pro", "productLink": "product-1"}
                ],
            ),
            patch("monitor.fetch_top_deals", return_value=[]),
            patch("monitor.list_active_subscribers", return_value=subscribers),
            patch("monitor.get_group_seen_deals", return_value=set()),
            patch("monitor.load_seen", return_value=set()),
            patch("monitor.get_user_keywords", return_value=["Laptop"]),
            patch("monitor.get_user_seen_deals", return_value=set()),
            patch("monitor.send_message", side_effect=send_message),
            patch("monitor.record_user_deal_sent") as record_user,
            patch("monitor.record_group_deal_sent") as record_group,
            patch("monitor.increment_run"),
            patch("monitor.increment_matches"),
            patch("monitor.update_runtime"),
        ):
            self.assertTrue(run_monitor())

        self.assertEqual(attempts, [101, 202, "@configured-channel"])
        record_user.assert_called_once_with(202, "product-1")
        record_group.assert_called_once_with("product-1")

    def test_failed_shared_post_is_not_marked_as_delivered(self) -> None:
        with (
            patch("monitor.reload_config"),
            patch(
                "monitor.get_config",
                return_value={"telegram": {"channel_id": "@configured-channel"}},
            ),
            patch(
                "monitor.fetch_deals",
                return_value=[
                    {"title": "Laptop Pro", "productLink": "product-1"}
                ],
            ),
            patch("monitor.fetch_top_deals", return_value=[]),
            patch(
                "monitor.list_active_subscribers",
                return_value=[{"telegram_user_id": 101, "chat_id": 101}],
            ),
            patch("monitor.get_group_seen_deals", return_value=set()),
            patch("monitor.load_seen", return_value=set()),
            patch("monitor.get_user_keywords", return_value=["Laptop"]),
            patch("monitor.get_user_seen_deals", return_value=set()),
            patch(
                "monitor.send_message",
                side_effect=lambda chat_id, _text: chat_id != "@configured-channel",
            ),
            patch("monitor.record_user_deal_sent"),
            patch("monitor.record_group_deal_sent") as record_group,
            patch("monitor.increment_run"),
            patch("monitor.increment_matches"),
            patch("monitor.update_runtime"),
        ):
            self.assertTrue(run_monitor())

        record_group.assert_not_called()

    def test_legacy_seen_deals_seed_the_shared_delivery_deduplication(self) -> None:
        with (
            patch("monitor.reload_config"),
            patch(
                "monitor.get_config",
                return_value={"telegram": {"channel_id": "@configured-channel"}},
            ),
            patch(
                "monitor.fetch_deals",
                return_value=[
                    {"title": "Laptop Pro", "productLink": "product-1"}
                ],
            ),
            patch("monitor.fetch_top_deals", return_value=[]),
            patch(
                "monitor.list_active_subscribers",
                return_value=[{"telegram_user_id": 101, "chat_id": 101}],
            ),
            patch("monitor.get_group_seen_deals", return_value=set()),
            patch("monitor.load_seen", return_value={"product-1"}),
            patch("monitor.get_user_keywords", return_value=["Laptop"]),
            patch("monitor.get_user_seen_deals", return_value=set()),
            patch("monitor.send_message") as send_message,
            patch("monitor.record_user_deal_sent"),
            patch("monitor.record_group_deal_sent") as record_group,
            patch("monitor.increment_run"),
            patch("monitor.increment_matches"),
            patch("monitor.update_runtime"),
        ):
            self.assertTrue(run_monitor())

        self.assertEqual(send_message.call_count, 1)
        send_message.assert_called_once()
        self.assertEqual(record_group.call_args.args, ("product-1",))

    def test_formatter_escapes_user_keyword_and_deal_html(self) -> None:
        message = format_deal_message(
            {
                "title": "<script>product</script>",
                "productLink": "https://shop.example/item?a=1&b=2",
            },
            ["<b>Laptop</b>", "Phone"],
        )

        self.assertIn("&lt;script&gt;product&lt;/script&gt;", message)
        self.assertIn("&lt;b&gt;Laptop&lt;/b&gt;, Phone", message)
        self.assertIn("a=1&amp;b=2", message)

    def test_top_deal_digest_formats_all_entries_without_inventing_links(self) -> None:
        messages = format_top_deals_messages(
            [
                {
                    "title": "<Deal One>",
                    "currentPrice": 100,
                    "mrp": 200,
                    "discountPercentage": 50,
                    "link": "https://shop.example/deal",
                },
                {
                    "title": "Deal Two",
                    "currentPrice": 90,
                    "mrp": None,
                    "discountPercentage": 40,
                    "slug": "deal-two",
                },
            ]
        )

        self.assertEqual(len(messages), 1)
        self.assertIn("&lt;Deal One&gt;", messages[0])
        self.assertIn("Deal Two", messages[0])
        self.assertIn("https://shop.example/deal", messages[0])
        self.assertNotIn("deal-two", messages[0])

    def test_monitor_posts_unique_top_deals_without_keyword_matches(self) -> None:
        top_deals = [
            {
                "id": 12,
                "title": "Curated Deal",
                "price": 200,
                "mrp": 500,
                "discount": 60,
                "link": "https://shop.example/deal",
            },
            {
                "id": 12,
                "title": "Duplicate Curated Deal",
                "price": 200,
                "mrp": 500,
                "discount": 60,
                "link": "https://shop.example/deal",
            },
        ]

        with (
            patch("monitor.reload_config"),
            patch(
                "monitor.get_config",
                return_value={"telegram": {"channel_id": "@configured-channel"}},
            ),
            patch("monitor.fetch_deals", return_value=[]),
            patch("monitor.fetch_top_deals", return_value=top_deals),
            patch("monitor.list_active_subscribers", return_value=[]),
            patch("monitor.get_group_seen_deals", return_value=set()),
            patch("monitor.load_seen", return_value=set()),
            patch("monitor.send_message") as send_message,
            patch("monitor.record_group_deal_sent") as record_group,
            patch("monitor.increment_run"),
            patch("monitor.increment_matches") as increment_matches,
            patch("monitor.update_runtime") as update_runtime,
        ):
            self.assertTrue(run_monitor())

        send_message.assert_called_once()
        self.assertEqual(send_message.call_args.args[0], "@configured-channel")
        record_group.assert_called_once_with("shoppingenie-top:id:12")
        increment_matches.assert_called_once_with(0)
        self.assertEqual(update_runtime.call_args.kwargs["deals_received"], 2)

    def test_top_feed_failure_does_not_stop_regular_alerts(self) -> None:
        with (
            patch("monitor.reload_config"),
            patch(
                "monitor.get_config",
                return_value={"telegram": {"channel_id": "@configured-channel"}},
            ),
            patch(
                "monitor.fetch_deals",
                return_value=[
                    {"title": "Laptop Pro", "productLink": "product-1"}
                ],
            ),
            patch(
                "monitor.fetch_top_deals",
                side_effect=ApiError("top feed unavailable"),
            ),
            patch(
                "monitor.list_active_subscribers",
                return_value=[{"telegram_user_id": 101, "chat_id": 101}],
            ),
            patch("monitor.get_group_seen_deals", return_value=set()),
            patch("monitor.load_seen", return_value=set()),
            patch("monitor.get_user_keywords", return_value=["Laptop"]),
            patch("monitor.get_user_seen_deals", return_value=set()),
            patch("monitor.send_message", return_value=True) as send_message,
            patch("monitor.record_user_deal_sent"),
            patch("monitor.record_group_deal_sent"),
            patch("monitor.increment_run"),
            patch("monitor.increment_matches"),
            patch("monitor.update_runtime") as update_runtime,
        ):
            self.assertTrue(run_monitor())

        self.assertEqual(send_message.call_count, 2)
        self.assertEqual(
            update_runtime.call_args.kwargs["status"],
            "PARTIAL_SUCCESS",
        )


if __name__ == "__main__":
    unittest.main()
