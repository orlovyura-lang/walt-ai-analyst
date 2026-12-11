"""Monthly, immutable local checkpoints. Public USD-M perpetuals, UTC."""

import argparse
import hashlib
import itertools
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

SYMBOLS = "BTC ETH SOL TON BNB XRP DOGE ADA AVAX LINK LTC FTT".split()
MONTHS = [f"{year}-{month:02}" for year in range(2021, 2026) for month in range(1, 13)]
ROOT = "https://data.binance.vision/data/futures/um/monthly"


def download(root, symbol, month, kind):
    pair = symbol + "USDT"
    unit = "5m" if kind == "klines" else kind
    name = f"{pair}-{unit}-{month}.zip"
    url = f"{ROOT}/{kind}/{pair}/" + ("5m/" if kind == "klines" else "") + name
    path = root / name
    checksum = path.with_suffix(".sha256")
    if (
        checksum.exists()
        and path.exists()
        and hashlib.sha256(path.read_bytes()).hexdigest() == checksum.read_text()
    ):
        return
    for attempt in range(3):
        try:
            with urlopen(url + ".CHECKSUM", timeout=30) as resp:
                digest = resp.read(1024).decode().split()[0]
            with urlopen(url, timeout=30) as resp:
                data = resp.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Checksum {name}")
            temp = path.with_suffix(".part")
            temp.write_bytes(data)
            os.replace(temp, path)
            checksum.write_text(digest)
            return
        except HTTPError as exc:
            if exc.code == 404:
                return
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2**attempt)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cache", type=Path)
    p.add_argument("--symbols", nargs="+", default=SYMBOLS, choices=SYMBOLS)
    args = p.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    jobs = itertools.product(args.symbols, MONTHS, ("klines", "fundingRate"))
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda job: download(args.cache, *job), jobs))
    print("Verified archives:", len(list(args.cache.glob("*.zip"))))
