"""Pure, chronological features. Each call consumes one closed OHLCV bar."""

from collections import deque
from math import sqrt
from ..market_regime import regime

VERSION = "4.0.0"
BASE = (
    "trend",
    "ema_cross",
    "rsi",
    "macd",
    "bollinger",
    "support",
    "breakout",
    "false_break",
    "volume",
    "vwap",
    "atr",
    "adx",
    "multi_tf",
    "structure",
    "sweep",
    "wyckoff_proxy",
    "funding",
)
NAMES = BASE + ("adaptive", "long", "cash")


def sign(x):
    return int(x > 0) - int(x < 0)


class Features:
    def __init__(self):
        self.rows = deque(maxlen=100)
        self.ranges = deque(maxlen=100)
        self.ema = {}
        self.macd_signal = 0.0
        self.tr = self.plus = self.minus = self.adx = 0.0
        self.group = None
        self.higher = deque(maxlen=6)
        self.count = 0

    def add(self, t, bar, step, rate=None):
        o, h, l, c, v = bar
        prev = self.rows[-1] if self.rows else bar
        tr = max(h - l, abs(h - prev[3]), abs(l - prev[3]))
        up, down = h - prev[1], prev[2] - l
        self.tr += (tr - self.tr) / 14
        self.plus += ((up if up > max(down, 0) else 0) - self.plus) / 14
        self.minus += ((down if down > max(up, 0) else 0) - self.minus) / 14
        self.adx += (
            100 * abs(self.plus - self.minus) / (self.plus + self.minus or 1) - self.adx
        ) / 14
        old = self.ema.get(20, c) - self.ema.get(50, c)
        for n in (12, 20, 26, 50):
            self.ema[n] = self.ema.get(n, c) + (c - self.ema.get(n, c)) * 2 / (n + 1)
        macd = self.ema[12] - self.ema[26]
        self.macd_signal += (macd - self.macd_signal) * 0.2
        if t // (4 * step) != self.group and self.group is not None:
            self.higher.append(prev[3])
        self.group = t // (4 * step)
        hist = list(self.rows)[-20:]
        self.rows.append(bar)
        self.ranges.append(tr / c)
        self.count += 1
        if self.count < 101:
            return None
        closes = [r[3] for r in hist[1:]] + [c]
        avg = sum(closes) / 20
        sd = sqrt(sum((p - avg) ** 2 for p in closes) / 20)
        delta = [b - a for a, b in zip(closes[-15:], closes[-14:])]
        rsi = (
            50
            if not any(delta)
            else 100 * sum(max(0, d) for d in delta) / sum(map(abs, delta))
        )
        hi = max(r[1] for r in hist)
        lo = min(r[2] for r in hist)
        atr = self.tr
        fast, slow = self.ema[20], self.ema[50]
        trend = int(c > fast > slow) - int(c < fast < slow)
        vol_avg = sum(r[4] for r in hist) / 20
        vr = v / vol_avg if vol_avg else 0
        vol = sum(r[4] for r in hist)
        vwap = sum((r[1] + r[2] + r[3]) / 3 * r[4] for r in hist) / vol if vol else c
        rg = regime(
            c,
            fast,
            slow,
            atr,
            sum(list(self.ranges)[-10:]) / 10,
            sum(self.ranges) / 100,
        )
        br = int(c > hi) - int(c < lo)
        sweep = int(l < lo < c) - int(h > hi > c)
        decisions = dict(
            trend=trend,
            ema_cross=int(fast > slow and old <= 0) - int(fast < slow and old >= 0),
            rsi=int(rsi < 30) - int(rsi > 70),
            macd=sign(macd - self.macd_signal),
            bollinger=int(c < avg - 2 * sd) - int(c > avg + 2 * sd),
            support=int(lo <= c < lo + 0.25 * atr and c > o)
            - int(hi - 0.25 * atr < c <= hi and c < o),
            breakout=br,
            false_break=sweep,
            volume=sign(c - prev[3]) if vr > 1.5 else 0,
            vwap=int(c < vwap - atr) - int(c > vwap + atr),
            atr=sign(c - o) if tr > 1.5 * atr else 0,
            adx=trend if self.adx > 25 else 0,
            multi_tf=trend if trend == sign(self.higher[-1] - self.higher[0]) else 0,
            structure=int(
                c > max(r[1] for r in hist[-5:]) and lo < min(r[2] for r in hist[-5:])
            )
            - int(
                c < min(r[2] for r in hist[-5:]) and hi > max(r[1] for r in hist[-5:])
            ),
            sweep=sweep if abs(c - o) < 0.5 * (h - l) else 0,
            wyckoff_proxy=sweep if vr > 1.5 else 0,
            funding=-sign(rate) if rate is not None and abs(rate) > 0.0003 else 0,
            long=1,
            cash=0,
        )
        return dict(
            regime=rg,
            atr=atr,
            close=c,
            rsi=rsi,
            volume_ratio=vr,
            quote=v * c,
            adx=self.adx,
            funding=rate,
            decisions=decisions,
        )
