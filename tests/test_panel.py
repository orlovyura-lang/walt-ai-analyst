import base64
import unittest
from unittest.mock import patch
from src.panel import chart
from src.news import translate
from src.market import binance_ton
import json


class PanelTests(unittest.TestCase):
    def test_empty_png(self):
        self.assertTrue(base64.b64decode(chart([])).startswith(b"\x89PNG\r\n\x1a\n"))

    def test_translation_fallback(self):
        with patch("src.news.fetch",side_effect=RuntimeError):
            self.assertEqual(translate("Bitcoin news",{},"2026-01-01"),"Bitcoin news")

    def test_ton_uses_closed_bars(self):
        rows=[[i*900000,"10","12","9","11","2",((i+1)*900000)-1] for i in range(220)]
        with patch("src.market.fetch",return_value=json.dumps(rows)),patch("src.market.time.time",return_value=219*900+3):
            end,data=binance_ton("15m")
        self.assertEqual(end,219*900)
        self.assertEqual(data["close"],11)

    def test_registered_webhook_skips_polling(self):
        import os
        from src.main import main
        env={"TELEGRAM_CHAT_ID":"1","TELEGRAM_BOT_TOKEN":"test","STATE_ENCRYPTION_KEY":"test","WORKER_URL":"https://walt.test.workers.dev"}
        with patch.dict(os.environ,env),patch("src.main.Store") as store,patch("src.main.api",return_value={"url":env["WORKER_URL"]+"/telegram"}) as tg,patch("src.main.exchange",return_value={"revision":1,"command":"pause"}),patch("src.main.panel"):
            store.return_value.data={}
            main()
            self.assertTrue(store.return_value.data["paused"])
            self.assertEqual([call.args[1] for call in tg.call_args_list],["getWebhookInfo"])

    def test_rollback_preserves_pending_updates(self):
        import sys,os
        from src.webhook_setup import main
        with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"test"}),patch.object(sys,"argv",["mode","polling"]),patch("src.webhook_setup.api",side_effect=[True,{"url":""}]) as tg:
            main()
            self.assertEqual(tg.call_args_list[0].args[2],{"drop_pending_updates":False})
