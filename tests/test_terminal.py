import copy
from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from src.terminal import calendar, category, gold, papers, projection


class TerminalTests(unittest.TestCase):
    def test_projection_is_read_only_and_excludes_manual_and_experiments(self):
        now = datetime(2026, 1, 7, 12, tzinfo=timezone.utc)
        event = dict(
            id="one",
            time=now.timestamp(),
            gross=4,
            fee=0.5,
            funding=0.25,
            slippage=0.25,
        )
        state = {
            "events": [event, event],
            "research_v4": {"books": {"rsi": {"trades": 3, "cash": 80}}},
            "manual_summary": {"values": {"USD": {"net": 500}}},
        }
        original = copy.deepcopy(state)
        p = projection(state, now)
        self.assertEqual(p["balance"], 33)
        self.assertEqual([p["day"], p["week"], p["month"], p["experiments"]], [3] * 4)
        self.assertEqual(state, original)

    def test_calendar_eastern_dst_and_filter(self):
        raw = "BEGIN:VEVENT\nDTSTART;TZID=US-Eastern:20260702T083000\nSUMMARY:CPI\nEND:VEVENT"
        self.assertEqual(
            calendar(raw, datetime(2026, 7, 1, tzinfo=timezone.utc)),
            [("2026-07-02T12:30:00+00:00", "CPI")],
        )
        self.assertEqual(calendar(raw, datetime(2026, 7, 3, tzinfo=timezone.utc)), [])

    def test_gold_identity(self):
        with self.assertRaises(ValueError):
            gold(
                '{"symbol":"PAXG","price":3,"currency":"USD","updatedAt":"2026-01-03T00:00:00Z"}'
            )

    def test_paper_source_and_alerts(self):
        self.assertEqual(
            papers("<feed><entry><id>https://unrelated.example</id></entry></feed>"), []
        )
        self.assertIsNone(category("Выберите раздел"))
        self.assertEqual(category("CLOSED · BTCUSDT"), "positions")

    def test_polling_launch_uses_inline_button_with_signed_user_context(self):
        import os
        from src.main import command_markup, TERMINAL_BUTTON

        with patch.dict(os.environ, {"MINI_APP_ENABLED": "1"}):
            markup = command_markup(TERMINAL_BUTTON, "", "https://example.test", [])
            self.assertEqual(
                markup["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"],
                "https://example.test/app/",
            )
            self.assertEqual(
                command_markup(TERMINAL_BUTTON, "active", "https://example.test", []),
                {},
            )
