"""Small deterministic tests for archive parsing and temporal evaluation."""

import csv
from io import StringIO
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from .run import Book, load, read_checked
from .summarize import bootstrap
import pandas as pd


def archive(root, name, rows):
    data = StringIO()
    csv.writer(data).writerows(rows)
    p = root / name
    with ZipFile(p, "w") as z:
        z.writestr("data.csv", data.getvalue())
    p.with_suffix(".sha256").write_text(hashlib.sha256(p.read_bytes()).hexdigest())
    return p


class ReplayTests(unittest.TestCase):
    def test_incomplete_bar_excluded_and_funding_separate(self):
        with TemporaryDirectory() as temp:
            start = 1609459200000
            root = Path(temp)
            rows = [
                [start + i * 300000, 100, 102, 98, 101, 2] for i in range(72) if i != 20
            ]
            archive(root, "BTCUSDT-5m-2021-01.zip", rows)
            archive(
                root,
                "BTCUSDT-fundingRate-2021-01.zip",
                [[start + j * 3600000, 1, 0.0001 * j] for j in range(7)],
            )
            with patch("research.run.MONTHS", ["2021-01"]):
                bars, t, paid, past, valid, info = load(root, "BTC", 60)
            self.assertEqual(len(bars), 5)
            self.assertEqual(info["gaps"], 1)
            self.assertFalse(valid[0])
            self.assertTrue(valid[1])
            self.assertAlmostEqual(paid[1], 0.0002)
            self.assertAlmostEqual(past[1], 0.0001)
            self.assertEqual(bars.iloc[0].v, 24)

    def test_tampered_checkpoint_and_duplicate(self):
        with TemporaryDirectory() as temp:
            d = Path(temp)
            row = [1609459200000, 100, 101, 99, 100, 1]
            p = archive(d, "BTCUSDT-5m-2021-01.zip", [row, row])
            archive(d, "BTCUSDT-fundingRate-2021-01.zip", [[row[0], 8, 0.0001]])
            with (
                patch("research.run.MONTHS", ["2021-01"]),
                self.assertRaises(ValueError),
            ):
                load(d, "BTC", 60)
            p.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "Checksum"):
                read_checked(p, ["open"])

    def test_metrics_and_bootstrap(self):
        book = Book()
        e = book.tick(
            "2025-01-01",
            1,
            dict(atr=1, quote=1e6, regime="up"),
            [100, 105, 98, 102, 200],
            0.0001,
        )
        self.assertEqual(e["reason"], "stop")
        s = book.summary()
        self.assertEqual(s["trades"], 1)
        self.assertAlmostEqual(s["pnl"], e["pnl"])
        self.assertGreater(s["drawdown"], 0)
        self.assertIsNone(bootstrap(pd.Series([0.0])))
        self.assertEqual(round(bootstrap(pd.Series([-0.1] * 95)), 6), -0.1)
