"""python -m src.backtest candles.zip funding.zip"""
import csv
import json
import sys
from io import TextIOWrapper
from zipfile import ZipFile

from .config import CONFIG
from .indicators import indicators
from .strategy import decisions
from .risk import quantity
from .paper_trading import settlement


def records(path):
    with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as data:
        return list(csv.DictReader(TextIOWrapper(data)))


def simulate(bars, rates, name, start, end, features, samples=None):
    cfg = CONFIG["simulation"]
    cash = peak = cfg["balance"]
    dd = fees = funding = 0
    day = position = None
    outcomes = []
    for j in range(start, end):
        result = None
        t, (op, high, low, close, _) = bars[j]
        if day != t//86400000:
            day, opening = t//86400000, cash
        direction, distance = features[j-1][name], features[j-1]["atr"]
        if not position and direction and distance > 0:
            qty = quantity(cash, op, distance, cash-opening*(1-cfg["daily_loss"]), cfg)
            if qty > 0:
                target_distance = (cfg["reward"]*distance +
                                   (cfg["reward"]+1)*(2*op+distance)*(cfg["fee"]+cfg["slippage"])) / (1-cfg["fee"]-cfg["slippage"])
                position = direction, op, qty, op-direction*distance, op+direction*target_distance
                carrying = 0
        if position:
            side, entry, qty, stop, target = position
            carrying += side*qty*op*rates.get(t,0)
            hit_stop = low <= stop if side==1 else high >= stop
            hit_target = high >= target if side==1 else low <= target
            if hit_stop or hit_target or j == end-1:
                price = (min(op,stop) if side==1 else max(op,stop)) if hit_stop else target if hit_target else close
                pnl, fee, _ = settlement(side,entry,price,qty,carrying,cfg)
                result = pnl
                outcomes.append(pnl)
                cash += pnl
                fees += fee
                funding += carrying
                position = None
        equity = cash
        if position:
            equity += settlement(side,entry,close,qty,carrying,cfg)[0]
        peak = max(peak,equity)
        dd = max(dd,1-equity/peak)
        if samples is not None:
            samples.append((t,equity,1-equity/peak,result))
    wins = [x for x in outcomes if x>0]
    losses = [x for x in outcomes if x<0]
    return dict(pnl=cash-cfg["balance"], trades=len(outcomes), win_rate=len(wins)/len(outcomes) if outcomes else None,
                factor=-sum(wins)/sum(losses) if losses else None, drawdown=dd,
                avg_win=sum(wins)/len(wins) if wins else None, avg_loss=sum(losses)/len(losses) if losses else None,
                fees=fees,funding=funding)


def run(candles, funding, chart_path=None):
    bars = [(int(r["open_time"]),tuple(float(r[k]) for k in ("open","high","low","close","volume"))) for r in records(candles)]
    if any(b[0]-a[0]!=900000 for a,b in zip(bars,bars[1:])):
        raise ValueError("Пропуск свечей")
    rates = {int(r["calc_time"])//900000*900000:float(r["last_funding_rate"]) for r in records(funding)}
    features = {}
    previous = 0
    for j in range(200,len(bars)):
        i = indicators([row for _,row in bars[j-200:j+1]])
        features[j] = dict(decisions(i,previous),atr=i["atr"])
        previous = i["ema20"]-i["ema50"]
    split = int(len(bars)*0.7)
    if chart_path:
        from .charts import render
        samples = []
        simulate(bars,rates,"combined",split,len(bars),features,samples)
        render(samples,chart_path)
    return {period:{name:simulate(bars,rates,name,start,end,features) for name in features[200] if name!="atr"}
            for period,start,end in (("train",202,split),("holdout",split,len(bars)))}


if __name__ == "__main__":
    print(json.dumps(run(*sys.argv[1:]),indent=2,allow_nan=False))
