"""Descriptive BTC reaction by Fear & Greed bucket; delayed by a full UTC day."""

import json
from pathlib import Path
import sys
from urllib.request import urlopen
import pandas as pd
from .run import load

URL = "https://api.alternative.me/fng/?limit=0&format=json"


def run(cache):
    with urlopen(URL, timeout=20) as r:
        raw = json.load(r)["data"]
    series = pd.Series(
        {
            pd.Timestamp(int(row["timestamp"]), unit="s", tz="UTC").floor("D")
            + pd.Timedelta(days=1): int(row["value"])
            for row in raw
            if 0 <= int(row["value"]) <= 100
        }
    )
    bars, *_ = load(cache, "BTC", 1440)
    frame = pd.DataFrame({"index": series, "return": bars.c / bars.o - 1}).dropna()
    frame["bucket"] = pd.cut(
        frame["index"],
        [-1, 24, 44, 55, 74, 100],
        labels=["extreme_fear", "fear", "neutral", "greed", "extreme_greed"],
    )
    results = {}
    for period, group in frame.groupby(frame.index.year):
        results[str(period)] = {
            str(k): {"days": len(v), "mean_next_return": v["return"].mean()}
            for k, v in group.groupby("bucket", observed=True)
        }
    return dict(
        source=URL,
        attribution="Alternative.me Crypto Fear & Greed Index",
        delay="one UTC day",
        years=results,
        scope="descriptive; not an audited publication-vintage archive",
    )


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(
        json.dumps(run(Path(sys.argv[1])), indent=2, allow_nan=False)
    )
