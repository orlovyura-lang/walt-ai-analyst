import unittest
from unittest.mock import patch
from datetime import date, timezone
from src.config import CONFIG
from src.indicators import indicators
from src.paper_trading import settlement
from src.risk import quantity
from src.scoring import score
from src.profit import report,period
from src.security import owner
from src.main import reply,Snapshot
from src.market import candles
from src.news import headlines


class Core(unittest.TestCase):
    def test_flat(self):
        i=indicators([(10,10,10,10,2)]*210)
        self.assertEqual((i["rsi"],i["atr"],i["ema200"],i["vwap"]),(50,0,10,10))

    def test_risk(self):
        cfg=CONFIG["simulation"]
        self.assertEqual(quantity(30,10,1,0,cfg),0)
        self.assertLessEqual(quantity(30,10,1,1,cfg),0.3)

    def test_parts(self):
        cfg=CONFIG["simulation"]
        net,fee,_=settlement(-1,20,19,2,.1,cfg)
        self.assertAlmostEqual(net,2*settlement(-1,20,19,1,.05,cfg)[0])
        self.assertAlmostEqual(fee,78*cfg["fee"])

    def test_score(self):
        evidence=dict.fromkeys(CONFIG["weights"],1)
        self.assertEqual(score(evidence,fresh=True,consistent=True),100)
        self.assertIsNone(score(evidence,fresh=False,consistent=True))

    def test_owner(self):
        msg={"chat":{"type":"private","id":9},"from":{"id":9}}
        self.assertTrue(owner(msg,9))
        msg["from"]["id"]=1
        self.assertFalse(owner(msg,9))

    def test_period(self):
        bounds=period("weekly",date(2025,1,1),timezone.utc)
        self.assertEqual(bounds[1]-bounds[0],7*86400)

    def test_duplicate(self):
        event=dict(id="a",position="p",time=2,gross=1,fee=.1,funding=.1,slippage=.1)
        self.assertIn("+0.700",report([event,event],0,3))

    def test_walt(self):
        self.assertIn("отключён",reply("connect",{},Snapshot()))

    @patch("src.market.fetch",return_value=b'{"data":[]}')
    def test_empty(self,_):
        with self.assertRaises((IndexError,ValueError)):
            candles("BTC","15m")

    @patch("src.news.fetch",side_effect=RuntimeError)
    def test_news_offline(self,_):
        self.assertIn("недоступны",headlines())
