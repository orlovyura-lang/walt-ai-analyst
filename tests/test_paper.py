import base64
import hashlib
import json
import os
import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.config import CONFIG
from src.live import advance,capacity,cycle,net
from src.main import main
from src.news import classify
from src.storage import Store


class Paper(unittest.TestCase):
    def position(self,side=1):
        return {"position":dict(id="BTC:1",symbol="BTC",side=side,entry=100,qty=.2,
            opened=800,cursor=900,stop=100-side,target=100+2*side,mark=100,funding=0.)}

    def test_long_short_and_funding(self):
        for side in (-1,1):
            state=self.position(side)
            advance(state,[(900,(100,103,97,102,1))],[(1200,.001)])
            e=state["events"][0]
            self.assertNotIn("position",state)
            self.assertEqual(e["exit"],100-side)
            self.assertAlmostEqual(e["funding"],side*.02)
            self.assertLess(net(e),0)

    def test_no_preentry_touch(self):
        state=self.position()
        state["position"].update(cursor=1000,opened=1000)
        advance(state,[(900,(100,110,80,100,1))],[])
        self.assertIn("position",state)
        advance(state,[(1800,(100,104,100,102,1))],[])
        self.assertEqual(state["events"][0]["exit"],102)

    def test_risk_day(self):
        now=datetime.now(timezone.utc)
        event=dict(time=now.timestamp(),gross=-.7,fee=0,funding=0,slippage=0)
        state={"events":[event]}
        self.assertLess(capacity(state,now)[1],0)
        self.assertEqual(len(cycle(state,now)),1)
        self.assertEqual(cycle(state,now),[])

    def test_off(self):
        self.assertEqual(CONFIG["paper"]["strategy"],"off")
        self.assertEqual(cycle({},datetime.now(timezone.utc)),[])

    def test_migration(self):
        key=base64.b64encode(os.urandom(32)).decode()
        old=hashlib.sha256(b"Walt paper state v1\0old").digest()
        with TemporaryDirectory() as root, patch("src.storage.subprocess.run"):
            path=Path(root)/"state"
            nonce=os.urandom(12)
            path.write_bytes(nonce+AESGCM(old).encrypt(nonce,b'{"offset":17}',b"state-v1"))
            store=Store(path,key,"old")
            self.assertTrue(store.migrated)
            store.save()
            self.assertEqual(Store(path,key,"changed").data,{"offset":17})

    def test_queue_recovers(self):
        state={"paused":True,"outbox":["сохранённое уведомление"]}
        env={"STATE_ENCRYPTION_KEY":"x","TELEGRAM_CHAT_ID":"1","TELEGRAM_BOT_TOKEN":"test"}
        with patch.dict(os.environ,env),patch("src.main.Store") as store:
            store.return_value.data=state
            with patch("src.main.api",side_effect=[{"url":""},[],RuntimeError()]),self.assertRaises(RuntimeError):
                main()
            self.assertEqual(len(state["outbox"]),1)
            with patch("src.main.api",side_effect=[{"url":""},[],{}]):
                main()
            self.assertEqual(state["outbox"],[])

    def test_news(self):
        self.assertEqual(classify("Protocol exploit drains funds","CoinDesk"),("Инцидент безопасности","негативный"))

    def test_experiment(self):
        results=json.loads(Path("walk-forward-2025.json").read_text())
        self.assertEqual(len(results),4)
        for folds in results.values():
            self.assertEqual([f["first_month"] for f in folds],[4,7,10])
            for f in folds:
                self.assertEqual(len(f["test"]),5)
                self.assertEqual(f["passive_pnl"],0)

    def test_virtual_entry(self):
        rows=[(900*j,(100+j,101+j,99+j,100+j,10)) for j in range(220)]
        ts=rows[-1][0]+950
        quote=dict(ts=ts,bid=319,ask=319.01,spread=.0001)
        state={}
        with patch.dict(CONFIG["paper"],strategy="trend"),patch("src.live.bars",return_value=rows),patch(
                "src.live.candles",return_value=(ts,{"ema20":2,"ema50":1})),patch("src.live.derivative_data",return_value=quote):
            messages=cycle(state,datetime.now(timezone.utc))
        self.assertIn("LONG",messages[0])
        p=state["position"]
        self.assertLess(p["stop"],p["entry"])
        self.assertGreater(p["target"],p["entry"])
        self.assertLessEqual(p["qty"]*p["entry"],30)

    def test_delayed_reports_once(self):
        from datetime import date
        stamp=datetime(2026,6,1,0,10,tzinfo=timezone.utc)
        state={label:"2026-01-01" for label in ("Обзор","День","Неделя","Месяц")}
        env={"STATE_ENCRYPTION_KEY":"x","TELEGRAM_CHAT_ID":"1","TELEGRAM_BOT_TOKEN":"test"}
        sent=[]
        def telegram(token,method,payload):
            if method=="getWebhookInfo":
                return {"url":""}
            if method=="getUpdates":
                return []
            sent.append(payload["text"])
        with patch.dict(os.environ,env),patch("src.main.Store") as store,patch("src.main.Snapshot") as snap,patch("src.main.datetime") as clock,patch("src.main.api",side_effect=telegram):
            store.return_value.data=state
            clock.now.return_value=stamp
            snap.return_value.market="Обзор";snap.return_value.news=""
            main()
            main()
        self.assertEqual(len(sent),4)
        self.assertTrue(any("Месяц · 2026-05-31" in m for m in sent))
