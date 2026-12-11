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

    def test_positions(self):
        self.assertIn("позиций нет",reply("positions",{},Snapshot()))

    @patch("src.market.fetch",return_value=b'{"data":[]}')
    def test_empty(self,_):
        with self.assertRaises((IndexError,ValueError)):
            candles("BTC","15m")

    @patch("src.news.fetch",side_effect=RuntimeError)
    def test_news_offline(self,_):
        self.assertIn("недоступны",headlines())

    def test_authenticated_checkpoint(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from cryptography.exceptions import InvalidTag
        from src.storage import Store
        with TemporaryDirectory() as root, patch("src.storage.subprocess.run"):
            path=Path(root)/"state"
            store=Store(path,"A"*43+"=")
            store.data["offset"]=44
            store.save()
            self.assertEqual(Store(path,"A"*43+"=").data,{"offset":44})
            with self.assertRaises(InvalidTag):
                Store(path,"B"*43+"=")

    def test_duplicate_delivery(self):
        import time
        from src.main import main
        state={"paused":True}
        update={"update_id":4,"message":{"chat":{"type":"private","id":9},"from":{"id":9},
                "text":"/status","date":int(time.time())}}
        sent=[]
        def telegram(token,method,payload):
            if method=="getWebhookInfo":
                return {"url":""}
            if method=="getUpdates":
                return [update] if payload["offset"]<=4 else []
            sent.append(payload)
        with patch.dict("os.environ",{"STATE_ENCRYPTION_KEY":"A"*43+"=","TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"9"}), patch("src.main.Store") as store, patch("src.main.api",side_effect=telegram):
            store.return_value.data=state
            main()
            main()
        self.assertEqual(len(sent),1)
