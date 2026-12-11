"""Reproduce the 2025 experiment: python -m src.walk_forward /tmp/binance-cache"""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import urlopen

from .backtest import records, simulate
from .indicators import indicators
from .strategy import decisions

SYMBOLS = ("BTCUSDT","ETHUSDT","TONUSDT","SOLUSDT")
NAMES = ("trend","ema","mean","breakout","combined")


def archive(root, symbol, month, funding):
    kind = "fundingRate" if funding else "klines"
    unit = "fundingRate" if funding else "15m"
    folder = symbol if funding else symbol+"/15m"
    name = f"{symbol}-{unit}-2025-{month:02}.zip"
    url = f"https://data.binance.vision/data/futures/um/monthly/{kind}/{folder}/{name}"
    path = root/name
    if not path.exists():
        with urlopen(url, timeout=30) as response:
            data = response.read()
        with urlopen(url+".CHECKSUM", timeout=30) as response:
            expected = response.read().decode().split()[0]
        if hashlib.sha256(data).hexdigest()!=expected:
            raise ValueError("Неверная контрольная сумма")
        path.write_bytes(data)
    return records(path)


def evaluate(root,symbol):
    bars, rates, bounds = [], {}, [0]
    for month in range(1,13):
        for r in archive(root,symbol,month,False):
            bars.append((int(r["open_time"]),tuple(float(r[k]) for k in ("open","high","low","close","volume"))))
        funding = archive(root,symbol,month,True)
        if not funding:
            raise ValueError("Пустая история funding")
        rates.update({int(r["calc_time"])//900000*900000:float(r["last_funding_rate"]) for r in funding})
        bounds.append(len(bars))
    if any(b[0]-a[0]!=900000 for a,b in zip(bars,bars[1:])):
        raise ValueError("Пропуск свечей "+symbol)
    features = {}
    previous = 0
    for j in range(200,len(bars)):
        i = indicators([row for _,row in bars[j-200:j+1]])
        features[j] = dict(decisions(i,previous),atr=i["atr"])
        previous = i["ema20"]-i["ema50"]
    folds = []
    for month in (3,6,9):
        start,end = bounds[month],bounds[month+3]
        train = {n:simulate(bars,rates,n,202,start,features) for n in NAMES}
        eligible = [n for n in NAMES if train[n]["trades"]>=30 and train[n]["pnl"]>0 and train[n]["drawdown"]<=0.10]
        choice = max(eligible,key=lambda n:train[n]["factor"] or 0,default="cash")
        test = {n:simulate(bars,rates,n,start,end,features) for n in NAMES}
        folds.append(dict(first_month=month+1,training=train,test=test,selected=choice,
                          passive_pnl=0,selected_pnl=test[choice]["pnl"] if choice!="cash" else 0,
                          underlying_return=bars[end-1][1][3]/bars[start][1][0]-1))
    return symbol,folds


if __name__=="__main__":
    root=Path(sys.argv[1])
    root.mkdir(exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        results=dict(pool.map(lambda s:evaluate(root,s),SYMBOLS))
    print(json.dumps(results,indent=2,allow_nan=False))
