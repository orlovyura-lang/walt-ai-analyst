"""Descriptive stress windows with boundaries selected ex post, never trading inputs."""

import json, sys
from pathlib import Path
import numpy as np
from .run import load


def review(cache):
    frame, *_ = load(cache, "BTC", 60)
    daily = frame.resample("1D").agg(
        {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}
    )
    results = {}
    horizon = 30
    change = daily.c / daily.o.shift(horizon - 1) - 1
    days = daily.c.pct_change()
    windows = {
        "rise": change.idxmax(),
        "fall": change.idxmin(),
        "range": change.abs().idxmin(),
        "volatile": days.rolling(horizon).std().idxmax(),
        "quiet": days.rolling(horizon).std().idxmin(),
        "low_turnover_proxy": (daily.c * daily.v).rolling(horizon).sum().idxmin(),
    }
    for name, end in windows.items():
        subset = daily.loc[:end].tail(horizon)
        results[name] = dict(
            first=str(subset.index[0].date()),
            last=str(end.date()),
            price_return=float(change.loc[end]),
            realized_daily_vol=float(days.reindex(subset.index).std()),
            quote_turnover_proxy=float((subset.c * subset.v).sum()),
        )
    crash = days.idxmin()
    results["crash"] = dict(date=str(crash.date()), price_return=float(days.loc[crash]))
    horizon = daily.loc[crash:].head(31)
    results["post_crash"] = dict(
        start=str(crash.date()),
        end=str(horizon.index[-1].date()),
        price_return=float(horizon.c.iloc[-1] / horizon.c.iloc[0] - 1),
    )
    # Thresholds for forward monitoring use the training interval only.
    from src.strategies import Features

    engine = Features()
    ratios = []
    for stamp, bar in frame.loc[:"2022"].iterrows():
        f = engine.add(int(stamp.timestamp()), tuple(bar), 3600)
        if f:
            ratios.append([f["atr"] / f["close"], f["volume_ratio"]])
    return dict(
        descriptive=results,
        train_band=np.quantile(ratios, [0.005, 0.995], axis=0).tolist(),
    )


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(review(Path(sys.argv[1])), indent=2))
