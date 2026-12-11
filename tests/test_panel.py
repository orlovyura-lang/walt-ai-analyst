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

    def test_worker_failure_is_optional(self):
        import os
        from src.main import main
        from src.http_diagnostics import RemoteError
        env={"TELEGRAM_CHAT_ID":"1","TELEGRAM_BOT_TOKEN":"test","STATE_ENCRYPTION_KEY":"test","WORKER_URL":"https://walt.test.workers.dev"}
        with patch.dict(os.environ,env),patch("src.main.Store") as store,patch("src.main.api",return_value={"url":env["WORKER_URL"]+"/telegram"}),patch("src.main.exchange",side_effect=RemoteError("HTTP 403")),patch("src.main.Snapshot") as snap,patch("src.main.panel"),patch("builtins.print") as log:
            store.return_value.data={}
            snap.return_value.market="market"
            snap.return_value.news=""
            main()
            self.assertIn("last_analysis",store.return_value.data)
            store.return_value.save.assert_called()
            self.assertIn("warning",str(log.call_args_list))

    def test_http_failure_does_not_log_external_text(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from src.http_diagnostics import request_json,RemoteError
        error=HTTPError("https://example.test/SECRET",403,"SECRET",{},BytesIO(b'{"reason":"SECRET"}'))
        with patch("src.http_diagnostics.build_opener") as factory:
            factory.return_value.open.side_effect=error
            with self.assertRaises(RemoteError) as result:
                request_json("Worker","/snapshot","https://example.test/SECRET")
            self.assertIn("HTTP 403",str(result.exception))
            self.assertNotIn("SECRET",str(result.exception))
            req=factory.return_value.open.call_args.args[0]
            self.assertEqual(req.get_header("User-agent"),"WaltAIAnalyst/1.0")

    def test_worker_probe_log_allowlist(self):
        from io import StringIO
        from contextlib import redirect_stdout
        from src.http_diagnostics import print_probes
        out=StringIO()
        with redirect_stdout(out):
            print_probes({"probes":[{"verb":"POST","attempt":1,"reason":"tg_credentials",
                                    "status":401,"code":401,"description":"PRIVATE"},
                                   {"verb":"PRIVATE","attempt":2,"reason":"tg_timeout"}]})
        self.assertIn("getMe POST",out.getvalue())
        self.assertIn("error_code 401",out.getvalue())
        self.assertNotIn("PRIVATE",out.getvalue())
