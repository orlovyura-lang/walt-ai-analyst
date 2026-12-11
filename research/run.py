"""python -m research.run CACHE CHECKPOINT_DIR [--symbols BTC ETH] [--minutes 60]"""

import argparse
import hashlib
import json
from collections import defaultdict, deque
from pathlib import Path
import numpy as np
import pandas as pd
from .data import MONTHS, SYMBOLS
from src.strategies import BASE, NAMES, Features
from src.learning_engine import fit
from src.strategy_evaluator import execute


def read_checked(path, columns):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != path.with_suffix(".sha256").read_text()
    ):
        raise ValueError(f"Checksum {path.name}")
    frame = pd.read_csv(
        path, header=None, usecols=list(range(len(columns))), names=None
    )
    if str(frame.iloc[0, 0]) in ("open_time", "calc_time"):
        frame = frame.iloc[1:]
    frame.columns = columns
    return frame.astype(float)


def load(root, symbol, minutes):
    rows = []
    funding = []
    months = []
    rejected = []
    for month in MONTHS:
        prefix = f"{symbol}USDT-"
        klines = root / (prefix + "5m-" + month + ".zip")
        pay = root / (prefix + "fundingRate-" + month + ".zip")
        if not (klines.exists() and pay.exists()):
            continue
        frame = read_checked(klines, ["t", "o", "h", "l", "c", "v"])
        rates = read_checked(pay, ["t", "hours", "rate"])
        if (
            not np.isfinite(frame.values).all()
            or not np.isfinite(rates.values).all()
            or frame.t.duplicated().any()
            or rates.t.duplicated().any()
            or not frame.t.is_monotonic_increasing
            or not rates.t.is_monotonic_increasing
            or (frame.t % 300000 != 0).any()
            or (frame.l <= 0).any()
            or (frame.v < 0).any()
            or (frame.l > frame[["c", "o"]].min(axis=1)).any()
            or (frame.h < frame[["c", "o"]].max(axis=1)).any()
        ):
            rejected.append(month)
            continue
        # Reject malformed dates, including files with an unexpected timestamp unit.
        month_index = pd.to_datetime(frame.t, unit="ms", utc=True)
        if any(
            d.strftime("%Y-%m") != month
            for d in (month_index.iloc[0], month_index.iloc[-1])
        ):
            raise ValueError(f"Archive dates {klines.name}")
        frame.index = pd.DatetimeIndex(month_index)
        groups = frame.resample(f"{minutes}min")
        candles = groups.agg(
            {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}
        )
        rows.append(candles.loc[groups.c.count() == minutes // 5])
        funding.append(rates)
        months.append(month)
    if not rows:
        raise ValueError("No matching archives " + symbol)
    bars = pd.concat(rows).sort_index()
    rates = pd.concat(funding)
    # Archive calc_time can be a few milliseconds past the hourly cash-flow boundary.
    stamps = (rates.t.to_numpy() / 1000).round().astype("int64")
    stamps = stamps // 60 * 60
    times = bars.index.asi8 // 10**9
    step = minutes * 60
    lo = np.searchsorted(stamps, times)
    hi = np.searchsorted(stamps, times + step)
    cumulative = np.r_[0.0, np.cumsum(rates.rate.to_numpy())]
    paid = cumulative[hi] - cumulative[lo]
    prev = lo - 1
    recent = rates.rate.to_numpy()[np.maximum(prev, 0)]
    known = (prev >= 0) & (lo < len(stamps))
    gap = stamps[np.minimum(lo, len(stamps) - 1)] - stamps[np.maximum(prev, 0)]
    known &= gap <= 8 * 3600 + 60
    # If the bar spans more than one payment, require internal coverage too.
    holes = np.r_[0, np.cumsum(np.diff(stamps) > 8 * 3600 + 60)]
    known &= holes[np.minimum(hi, len(stamps) - 1)] == holes[np.maximum(prev, 0)]
    return (
        bars,
        times,
        paid,
        recent,
        known,
        dict(
            months=months,
            rejected=rejected,
            complete_bars=len(bars),
            last_nonzero=str(bars.index[bars.v > 0][-1]),
            zero_volume_bars=int(sum(bars.v == 0)),
            gaps=int(np.sum(np.diff(times) != step)),
            missing_funding_bars=int(sum(~known)),
            first=str(bars.index[0]),
            last=str(bars.index[-1]),
        ),
    )


class Book:
    def __init__(self):
        self.cash = self.peak = self.opening = 30.0
        self.dd = self.dd_cash = self.fee = self.funding = self.slip = self.gains = (
            self.losses
        ) = 0.0
        self.wins = self.trades = 0
        self.day = None
        self.daily = {}
        self.exits = defaultdict(int)
        self.cells = defaultdict(lambda: [0, 0.0])

    def tick(self, day, side, f, bar, rate, cost=1.0, atr=1.0, net_target=False):
        if self.day != day:
            self.opening = self.cash
            self.day = day
            self.daily[day] = 0.0
        event = execute(
            self.cash, self.opening, side, f, bar, rate, cost, atr, net_target
        )
        if event:
            pnl = event["pnl"]
            self.trades += 1
            self.wins += pnl > 0
            self.gains += max(0, pnl)
            self.losses += min(0, pnl)
            self.fee += event["fee"]
            self.funding += event["funding"]
            self.slip += event["slippage"]
            self.cash += pnl
            self.peak = max(self.peak, self.cash)
            self.dd = max(self.dd, 1 - self.cash / self.peak)
            self.dd_cash = max(self.dd_cash, self.peak - self.cash)
            self.daily[day] += pnl
            self.exits[event["reason"]] += 1
            cell = self.cells[f["regime"]]
            cell[0] += 1
            cell[1] += pnl
        return event

    def summary(self):
        daily = np.array(list(self.daily.values()))
        prior = 30 + np.r_[0.0, np.cumsum(daily)[:-1]] if len(daily) else np.array([])
        ret = daily / prior

        def ratio(n, d):
            return float(n / d) if d else None

        pnl = self.cash - 30
        return dict(
            pnl=pnl,
            return_pct=100 * pnl / 30,
            trades=self.trades,
            wins=self.wins,
            win_rate=ratio(self.wins, self.trades),
            factor=ratio(self.gains, -self.losses),
            sharpe=ratio(ret.mean() * np.sqrt(365), ret.std())
            if len(ret) > 1
            else None,
            sortino=ratio(
                ret.mean() * np.sqrt(365), np.sqrt(np.mean(np.minimum(ret, 0) ** 2))
            )
            if len(ret) > 1
            else None,
            drawdown=self.dd,
            recovery=ratio(pnl, self.dd_cash),
            expectancy=ratio(pnl, self.trades),
            avg_win=ratio(self.gains, self.wins),
            avg_loss=ratio(self.losses, self.trades - self.wins),
            fees=self.fee,
            funding=self.funding,
            slippage_spread=self.slip,
            regimes=dict(self.cells),
            exits=dict(self.exits),
            daily=self.daily,
        )


def evaluate(root, symbol, minutes, net_target=False):
    bars, times, paid, last, valid, coverage = load(root, symbol, minutes)
    step = minutes * 60
    prev = None
    year = None
    models = {}
    years = {}
    stresses = {}
    accuracy = defaultdict(lambda: [0, 0])
    history = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    engine = Features()
    queue = deque(maxlen=2)
    raw = bars.to_numpy().tolist()
    dates = bars.index.strftime("%Y-%m-%d").tolist()
    for j, (timestamp, bar) in enumerate(zip(times, raw)):
        t = int(timestamp)
        day = dates[j]
        if year != day[:4]:
            year = day[:4]
            model = fit(history)
            models[year] = model
            books = years[year] = {k: Book() for k in NAMES}
            if year == "2025":
                stresses = {
                    v: {k: Book() for k in NAMES} for v in ("double_cost", "wide_stop")
                }
        if prev is None or t - prev != step:
            engine = Features()
            queue.clear()
        if len(queue) == 2 and queue[0] and valid[j] and bar[4] > 0:
            f = queue[0]
            decisions = f["decisions"].copy()
            for name in NAMES:
                e = books[name].tick(
                    day, decisions[name], f, bar, float(paid[j]), net_target=net_target
                )
                if e and name in BASE:
                    cell = history[f["regime"]][name]
                    cell[0] += 1
                    cell[1] += e["pnl"]
                if year == "2025":
                    stresses["double_cost"][name].tick(
                        day,
                        decisions[name],
                        f,
                        bar,
                        float(paid[j]),
                        cost=2.0,
                        net_target=net_target,
                    )
                    stresses["wide_stop"][name].tick(
                        day,
                        decisions[name],
                        f,
                        bar,
                        float(paid[j]),
                        atr=1.25,
                        net_target=net_target,
                    )
            if year == "2025" and f["regime"] in ("up", "down", "range"):
                label = (
                    "up"
                    if bar[3] > f["close"] + f["atr"]
                    else "down"
                    if bar[3] < f["close"] - f["atr"]
                    else "range"
                )
                cell = accuracy[f["regime"]]
                cell[0] += 1
                cell[1] += label == f["regime"]
        formed = engine.add(t, bar, step, float(last[j]) if valid[j] else None)
        if formed:
            votes = formed["decisions"]
            votes["adaptive"] = votes.get(model.get(formed["regime"]), 0)
        queue.append(formed)
        prev = t
    events = {}
    for name, date in (
        ("FOMC_75bp", "2022-06-15"),
        ("FTX_bankruptcy", "2022-11-11"),
        ("SEC_spot_BTC_ETP", "2024-01-10"),
    ):
        d = pd.Timestamp(date, tz="UTC")
        daily = bars.resample("1D").agg(
            {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}
        )
        events[name] = {}
        for phase, offset in (("before", -1), ("during", 0), ("after", 1)):
            stamp = d + pd.Timedelta(days=offset)
            if (
                stamp in daily.index
                and daily.loc[stamp, "v"] > 0
                and pd.notna(daily.loc[stamp, "c"])
            ):
                r = daily.loc[stamp]
                events[name][phase] = dict(
                    price_return=float(r.c / r.o - 1),
                    range_pct=float(r.h / r.l - 1),
                    pnl={
                        k: b.daily.get(str(stamp.date()))
                        for k, b in years[date[:4]].items()
                    },
                )
    return dict(
        symbol=symbol,
        minutes=minutes,
        coverage=coverage,
        model_versions=models,
        years={
            year: {k: b.summary() for k, b in books.items()}
            for year, books in years.items()
        },
        stresses={
            v: {k: b.cash - 30 for k, b in group.items()}
            for v, group in stresses.items()
        },
        regime_accuracy=dict(accuracy),
        events=events,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cache", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--symbols", nargs="+", default=SYMBOLS, choices=SYMBOLS)
    p.add_argument("--net-target", action="store_true")
    p.add_argument(
        "--minutes", default=60, type=int, choices=[5, 15, 30, 60, 240, 1440]
    )
    a = p.parse_args()
    a.out.mkdir(exist_ok=True, parents=True)
    code = hashlib.sha256()
    for module in (
        Path(__file__),
        Path("src/strategies/__init__.py"),
        Path("src/market_regime.py"),
        Path("src/strategy_evaluator.py"),
        Path("src/learning_engine.py"),
        Path("src/risk.py"),
    ):
        code.update(module.read_bytes())
    for symbol in a.symbols:
        target = a.out / f"{symbol}-{a.minutes}.json"
        fingerprint = code.copy()
        fingerprint.update(str(a.net_target).encode())
        for archive in sorted(a.cache.glob(symbol + "USDT-*.sha256")):
            fingerprint.update(archive.name.encode() + archive.read_bytes())
        key = fingerprint.hexdigest()
        if target.exists() and json.loads(target.read_text()).get("fingerprint") == key:
            print("Resume", symbol, a.minutes, flush=True)
            continue
        result = evaluate(a.cache, symbol, a.minutes, a.net_target)
        result["fingerprint"] = key
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, allow_nan=False))
        tmp.replace(target)
        print(symbol, a.minutes, result["coverage"]["complete_bars"], flush=True)
