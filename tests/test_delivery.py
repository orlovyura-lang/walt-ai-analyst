from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

from src.telegram_diagnostic import run


class Delivery(unittest.TestCase):
    env = {"TELEGRAM_BOT_TOKEN":"123:dummy_secret", "TELEGRAM_CHAT_ID":"654321"}

    def response(self, result):
        buf = BytesIO(json.dumps({"ok":True,"result":result}).encode())
        buf.code = 200
        return buf

    def execute(self, replies, **overrides):
        opener = Mock()
        opener.open.side_effect = replies
        log = StringIO()
        with redirect_stdout(log):
            rc = run({**self.env,**overrides}, opener)
        for secret in self.env.values():
            self.assertNotIn(secret,log.getvalue())
        self.assertNotIn("https://",log.getvalue())
        return rc,log.getvalue(),opener.open.call_count

    def test_missing(self):
        rc,log,count = self.execute([],TELEGRAM_BOT_TOKEN="",TELEGRAM_CHAT_ID="")
        self.assertEqual((rc,count),(1,0))
        self.assertEqual(log.count("пуст"),2)

    def test_delivery(self):
        rc,log,count = self.execute([self.response({"is_bot":True}),self.response({"type":"private","id":654321}),self.response({"message_id":42})])
        self.assertEqual((rc,count),(0,3))
        self.assertIn("sendMessage — HTTP 200",log)

    def test_missing_chat(self):
        error = HTTPError("https://example.test/123:dummy_secret",400,"unsafe",{},BytesIO(b'{"error_code":400,"description":"Bad Request: chat not found"}'))
        rc,log,count = self.execute([self.response({"is_bot":True}),error])
        self.assertEqual((rc,count),(1,2))
        self.assertIn("HTTP 400, error_code 400. Чат не найден",log)

    def test_unknown_description(self):
        error = HTTPError("hidden",401,"unsafe",{},BytesIO(b'{"error_code":401,"description":"https://example.test/123:dummy_secret"}'))
        rc,log,_ = self.execute([error])
        self.assertEqual(rc,1)
        self.assertIn("error_code 401",log)

    def test_network_failure(self):
        rc,log,count = self.execute([URLError("https://example.test/123:dummy_secret")])
        self.assertEqual((rc,count),(1,1))
        self.assertIn("соединение прервано",log)
