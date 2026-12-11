"""Partial independent OI experiment: BTC 2025 public 5-minute daily metrics."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
import hashlib
import json
import sys
import pandas as pd
from .run import Book, load
from src.strategies import Features


def one(args):
    cache, d = args
    name = f"BTCUSDT-metrics-{d}.zip"
    base = f"https://data.binance.vision/data/futures/um/daily/metrics/BTCUSDT/{name}"
    path = cache / name
    try:
        if not path.exists():
            with urlopen(base + ".CHECKSUM", timeout=30) as resp:
                digest = resp.read().decode().split()[0]
            with urlopen(base, timeout=30) as resp:
                data = resp.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("Bad metrics checksum")
            path.write_bytes(data)
            path.with_suffix(".sha256").write_text(digest)
        if (
            hashlib.sha256(path.read_bytes()).hexdigest()
            != path.with_suffix(".sha256").read_text()
        ):
            raise ValueError("Bad cached metrics")
        return pd.read_csv(path, usecols=["create_time", "sum_open_interest"])
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def run(cache):
    dates = [date(2025, 1, 1) + timedelta(days=n) for n in range(365)]
    with ThreadPoolExecutor(5) as pool:
        parts = list(pool.map(one, [(cache, d) for d in dates]))
    oi = pd.concat([p for p in parts if p is not None]).dropna()
    dt = pd.to_datetime(oi.create_time, utc=True)
    bytime = dict(zip(dt.astype("int64") // 10**9, oi.sum_open_interest))
    bars, times, paid, last, valid, _ = load(cache, "BTC", 60)
    engine = Features()
    book = Book()
    queue = []
    for j in range(len(bars)):
        if times[j] < 1735084800:
            continue
        t = int(times[j])
        bar = tuple(bars.iloc[j])
        f = engine.add(t, bar, 3600, float(last[j]) if valid[j] else None)
        if len(queue) == 2:
            prev, side = queue.pop(0)
            if prev and valid[j] and t >= 1735689600:
                book.tick(str(bars.index[j].date()), side, prev, bar, float(paid[j]))
        # Last 5m observation precedes close by 5 min, allowing publication latency.
        earlier = bytime.get(t - 300, 0)
        current = bytime.get(t + 3300, 0)
        side = (
            f["decisions"]["trend"]
            if earlier > 0 and current / earlier > 1.02 and f
            else 0
        )
        queue.append((f, side))
    summary = book.summary()
    summary.pop("daily")
    return dict(
        symbol="BTCUSDT",
        year=2025,
        files=sum(p is not None for p in parts),
        metrics=summary,
        historical_gate=False,
        reason="Один инструмент и один год, неполное покрытие для допуска.",
    )


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(
        json.dumps(run(Path(sys.argv[1])), indent=2, ensure_ascii=False)
    )
