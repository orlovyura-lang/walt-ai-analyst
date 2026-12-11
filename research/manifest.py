"""Portable checksum manifest of the public archives used."""

import json
from pathlib import Path
import sys
from .data import ROOT


def manifest(cache):
    items = []
    for f in sorted(cache.glob("*.sha256")):
        name = f.with_suffix(".zip").name
        symbol, kind = name.split("-")[:2]
        prefix = (
            ROOT + f"/klines/{symbol}/5m"
            if kind == "5m"
            else ROOT + f"/fundingRate/{symbol}"
            if kind == "fundingRate"
            else f"https://data.binance.vision/data/futures/um/daily/metrics/{symbol}"
        )
        items.append({"url": prefix + "/" + name, "sha256": f.read_text()})
    return {
        "exchange": "Binance USD-M",
        "product": "linear perpetual",
        "quote": "USDT",
        "time": "UTC",
        "margin_spec": "Historical tick/step/min-notional snapshots unavailable; 5 USDT minimum is a simulation assumption.",
        "archives": items,
    }


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(manifest(Path(sys.argv[1])), indent=1))
