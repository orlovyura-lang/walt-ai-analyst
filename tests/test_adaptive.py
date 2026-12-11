import base64
import copy
from datetime import datetime, timezone
from pathlib import Path
import json
import math
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from src.learning_engine import fit
from src.market_regime import regime
from src.model_registry import update, public
from src.news_intelligence import context
from src.research_views import COMMANDS, digest, view
from src.signal_engine import empty_book, tick
from src.storage import Store
from src.strategies import BASE, Features
from src.strategy_evaluator import execute
from src.strategy_selector import historical_gate, select


def tape(n):
    rows = []
    for j in range(n):
        base = 100 + j * 0.1 + 2 * math.sin(j)
        rows.append((j * 3600, (base, base + 2, base - 1, base + 1, 1000)))
    return rows


class AdaptiveTests(unittest.TestCase):
    def test_features_warmup_and_stable_prefix(self):
        rows = tape(230)

        def run(rows):
            stream = Features()
            return [stream.add(t, v, 3600, 0.0004) for t, v in rows]

        snapshots = run(rows)
        self.assertEqual(snapshots[:100], [None] * 100)
        self.assertEqual(run(rows[:210]), snapshots[:210])
        for frame in snapshots[100:]:
            self.assertTrue(set(BASE) <= frame["decisions"].keys())
            self.assertTrue(set(frame["decisions"].values()) <= {-1, 0, 1})
            self.assertEqual(frame["decisions"]["funding"], -1)
        self.assertEqual(regime(100, 100, 100, 0, 0, 0), "uncertain")

    def test_fees_risk_gap_and_zero_volume(self):
        f = {"atr": 1.0, "quote": 100000.0}
        self.assertIsNone(execute(30, 30, 1, f, (100, 110, 80, 100, 0), 0))
        self.assertIsNone(execute(29.39, 30, 1, f, (100, 110, 80, 100, 20), 0))
        self.assertIsNone(execute(30, 30, 1, f, (100, 110, 80, 100, 20), None))
        for side in (-1, 1):
            e = execute(30, 30, side, f, (110, 120, 100, 110, 100), 0, net_target=True)
            self.assertEqual((e["entry"], e["reason"]), (110, "stop"))
            self.assertGreaterEqual(e["pnl"], -0.3000001)
            reward = abs(e["target"] - 110) - (e["target"] + 110) * 0.0009
            risk = abs(e["stop"] - 110) + (e["stop"] + 110) * 0.0009
            self.assertGreaterEqual(reward / risk, 2)
            funded = execute(30, 30, side, f, (110, 120, 100, 110, 100), 0.0001)
            self.assertAlmostEqual(
                funded["funding"], side * 0.0001 * 110 * funded["qty"]
            )

    def test_regime_learning_and_degradation(self):
        self.assertFalse(fit({"up": {"trend": [30, 2.0]}}))
        self.assertEqual(
            fit({"up": {"trend": [120, 2.0], "macd": [500, -1.0]}}), {"up": "trend"}
        )
        candidate = {"trend": {"admitted": True, "lower": 0.01}}
        b = dict(trades=50, cash=31, dd=0.05, cells={"up": [10, 0.2]}, last=[1.0])
        self.assertEqual(select(candidate, {"trend": b}, "up"), "trend")
        for field, value in (("dd", 0.2), ("last", [-1]), ("cash", 29), ("trades", 49)):
            self.assertIsNone(
                select(candidate, {"trend": {**b, field: value}}, "up", current="trend")
            )
        self.assertIsNone(select(candidate, {"trend": b}, "up", blocked=True))
        good = dict(trades=120, pnl=3.0, positive=8, instruments=11, worst_dd=0.05)
        self.assertTrue(historical_gate([good] * 3, 1, 0.1, 1))
        self.assertFalse(
            historical_gate([good, {**good, "positive": 3}, good], 1, 0.1, 1)
        )

    def test_model_history_immutable(self):
        state = {"books": {"trend": empty_book()}, "observations": 1}
        first = copy.deepcopy(update(state, 0))
        state["books"]["trend"].update(trades=110, cells={"up": [110, 2.0]})
        self.assertEqual(update(state, 8 * 86400), first)
        state["observations"] = 51
        second = update(state, 8 * 86400)
        self.assertEqual(second["mapping"], {"up": "trend"})
        self.assertEqual(state["models"][0], first)
        self.assertEqual(len(state["models"]), 2)

    def test_future_news_excluded(self):
        item = dict(
            published=100,
            observed=120,
            source="ФРС",
            category="Ставки",
            assets=[],
            link="source",
        )
        self.assertEqual(context([item], 119)["status"], "unknown")
        self.assertEqual(context([item], 121)["status"], "news_stress")

    def test_shadow_resume_keeps_main_history(self):
        rows = tape(205)
        root = {
            "events": [
                {
                    "id": "legacy",
                    "time": 10,
                    "gross": 1,
                    "fee": 0,
                    "funding": 0,
                    "slippage": 0,
                }
            ]
        }
        rates = {j * 3600: 0.0001 for j in range(0, 240, 8)}
        old = copy.deepcopy(root["events"])

        def at(n):
            tick(
                root,
                rows[:n],
                rates,
                datetime.fromtimestamp(n * 3600 + 10, timezone.utc),
                False,
            )

        at(201)
        first = copy.deepcopy(root)
        at(201)
        self.assertEqual(root, first)
        root = json.loads(json.dumps(root))
        at(202)
        at(203)
        self.assertEqual(root["events"], old)
        self.assertTrue(root.get("_experiment_log"))
        self.assertTrue(
            all(
                e["formed"] < e["entry_time"] < e["time"]
                for e in root["_experiment_log"]
            )
        )
        self.assertIsNone(root["research_v4"]["champion"])
        for cmd in COMMANDS:
            self.assertTrue(view(cmd, root))
        self.assertIn(
            "закрытия",
            digest(root, datetime.fromtimestamp(203 * 3600, timezone.utc).date()),
        )

    def test_private_shard_and_state(self):
        with TemporaryDirectory() as tmp, patch("src.storage.subprocess.run") as git:
            path = Path(tmp) / "checkpoint.bin"
            key = base64.b64encode(b"z" * 32).decode()
            store = Store(path, key)
            event = {"time": 10, "strategy": "SECRET_EXPERIMENT"}
            store.data = {"events": [{"id": "legacy"}], "_experiment_log": [event]}
            store.save()
            shard = path.parent / "experiments-1970-01.enc"
            data = base64.b64decode(shard.read_bytes())
            self.assertNotIn(b"SECRET_EXPERIMENT", data)
            self.assertEqual(
                json.loads(
                    store.cipher.decrypt(data[:12], data[12:], shard.name.encode())
                ),
                event,
            )
            self.assertEqual(Store(path, key).data, {"events": [{"id": "legacy"}]})
            self.assertIn(shard.name, git.call_args_list[0].args[0])
            store.save()
            self.assertEqual(len(shard.read_bytes().splitlines()), 1)

    def test_no_admitted_candidate_in_frozen_release(self):
        self.assertFalse(
            any(v["admitted"] for v in public("strategy_ranking.json").values())
        )

    def test_partial_research_failure_does_not_consume_ticket(self):
        from src.signal_engine import poll

        root = {
            "events": [{"id": "keep"}],
            "research_v4": {"pending": {"100": {"sides": {}}}},
        }

        def fail(staged, *args):
            staged["events"].append({"id": "partial"})
            staged["research_v4"]["pending"].clear()
            raise ValueError("invalid auxiliary data")

        with (
            patch("src.signal_engine.tape", return_value=([], {})),
            patch("src.signal_engine.fetch", side_effect=RuntimeError),
            patch("src.signal_engine.tick", side_effect=fail),
        ):
            poll(root, datetime.now(timezone.utc), True)
        self.assertEqual(root["events"], [{"id": "keep"}])
        self.assertIn("100", root["research_v4"]["pending"])
        self.assertEqual(root["research_v4"]["last_status"], "NO SIGNAL")

    def test_main_fill_uses_its_own_risk_budget(self):
        from src.signal_engine import settle

        ticket = dict(
            main="trend",
            sides={"trend": 1},
            features={"atr": 1.0, "quote": 1e6},
            regime="up",
            version="v",
            formed=1,
            news={},
            capital=25.0,
            opening=25.0,
            limits=dict(risk=0.003, aggregate_risk=0.005, remaining=0.075),
        )
        state = {"pending": {"3600": ticket}, "books": {"trend": empty_book()}}
        root = {"events": [{"id": "legacy"}]}
        settle(
            root,
            state,
            3600,
            [100, 102, 98, 100, 1000],
            0.0,
            datetime.now(timezone.utc),
        )
        shadow = root["_experiment_log"][0]
        self.assertEqual(shadow["assessment"], "wrong_direction")
        self.assertEqual(root["events"][0]["id"], "legacy")
        self.assertLess(root["events"][1]["qty"], shadow["qty"])
        self.assertLessEqual(-root["events"][1]["pnl"], 0.075)
