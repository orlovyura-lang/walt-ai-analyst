import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from .config import CONFIG
from .security import fetch
from .indicators import indicators

FRAMES = {"5m":300,"15m":900,"1H":3600,"4H":14400,"1Dutc":86400}


def bars(symbol, frame):
    url = f"https://www.okx.com/api/v5/market/candles?instId={symbol}-USDT-SWAP&bar={frame}&limit=220"
    payload = json.loads(fetch(url))
    rows = sorted((int(r[0])//1000,tuple(map(float,r[1:6]))) for r in payload["data"] if r[8]=="1")
    step = FRAMES[frame]
    end = rows[-1][0]+step
    if not 0 <= time.time()-end < step+60 or any(b[0]-a[0]!=step for a,b in zip(rows,rows[1:])):
        raise ValueError("Пропуск или задержка")
    for _,(o,h,l,c,v) in rows:
        if not all(map(math.isfinite,(o,h,l,c,v))) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0:
            raise ValueError("Некорректная свеча")
    return rows


def candles(symbol,frame):
    rows = bars(symbol,frame)
    return rows[-1][0]+FRAMES[frame], indicators([r for _,r in rows])


def overview():
    def summary(pair):
        symbol,frame = pair
        try:
            end,i = candles(symbol,frame)
            trend = "↑" if i["close"]>i["ema50"]>i["ema200"] else "↓" if i["close"]<i["ema50"]<i["ema200"] else "↔"
            stamp = time.strftime("%d.%m %H:%M",time.gmtime(end))
            extra = ""
            if frame=="15m":
                try:
                    d = derivative_data(symbol)
                    extra = (f" · OI {d['oi']:.0f} контр. · funding {d['rate']:.4%} · спред {d['spread']:.3%}"
                             f" · ATR {i['atr']/i['close']:.2%} · объём ×{i['volume_ratio']:.2f}")
                except (RuntimeError, ValueError, KeyError, TypeError, IndexError):
                    extra = " · деривативы: недостаточно данных"
            return f"{symbol} {frame} {trend} {i['close']:g} · RSI {i['rsi']:.0f} · {stamp}{extra}"
        except (RuntimeError, ValueError, KeyError, TypeError, IndexError):
            if symbol=="TON":
                try:
                    end,i=binance_ton(frame)
                    trend="↑" if i["close"]>i["ema50"]>i["ema200"] else "↓" if i["close"]<i["ema50"]<i["ema200"] else "↔"
                    stamp=time.strftime("%d.%m %H:%M",time.gmtime(end))
                    return f"TON {frame} {trend} {i['close']:g} · RSI {i['rsi']:.0f} · {stamp} · Binance USDⓈ-M"
                except (RuntimeError, ValueError, KeyError, TypeError, IndexError):
                    pass
            return f"{symbol} {frame} · Недостаточно данных"
    with ThreadPoolExecutor(5) as pool:
        lines = list(pool.map(summary,((s,f) for s in CONFIG["symbols"] for f in FRAMES)))
    return "Фьючерсы USDT · закрытие UTC · OKX, кроме строк с пометкой Binance\n"+"\n".join(lines)


def derivative_data(symbol):
    inst = symbol+"-USDT-SWAP"
    endpoints = ("public/funding-rate","public/open-interest","market/ticker")
    rows = [json.loads(fetch("https://www.okx.com/api/v5/"+ep+"?instId="+inst))["data"][0] for ep in endpoints]
    if any(r["instId"]!=inst or not 0<=time.time()-int(r["ts"])/1000<180 for r in rows):
        raise ValueError("Устаревшие данные")
    rate,interest,ticker = rows
    bid,ask = float(ticker["bidPx"]),float(ticker["askPx"])
    values = (bid,ask,float(interest["oi"]),float(rate["fundingRate"]),float(ticker["vol24h"]))
    if not all(map(math.isfinite,values)) or not 0<bid<=ask or min(values[2],values[4])<=0:
        raise ValueError("Некорректный рынок")
    return dict(bid=bid,ask=ask,oi=values[2],rate=values[3],spread=ask/bid-1,volume=values[4],ts=int(ticker["ts"])/1000)


def payments(symbol, start, end):
    rows = json.loads(fetch("https://www.okx.com/api/v5/public/funding-rate-history?instId="+symbol+f"-USDT-SWAP&after={int(end*1000)+1}&limit=100"))["data"]
    if not rows or min(int(r["fundingTime"])/1000 for r in rows)>start:
        raise ValueError("Нет истории funding")
    return [(int(r["fundingTime"])/1000,float(r["realizedRate"])) for r in rows
            if start<int(r["fundingTime"])/1000<=end]


def position_bars(symbol,cursor):
    """Fetch the earliest missing window first, so a delayed job can catch up."""
    recent=bars(symbol,"15m")
    if recent[0][0]<=cursor:
        return recent
    start=int(cursor//900)*900
    end=start+100*900
    url=(f"https://www.okx.com/api/v5/market/history-candles?instId={symbol}-USDT-SWAP"
         f"&bar=15m&after={end*1000}&limit=100")
    raw=json.loads(fetch(url))["data"]
    rows=sorted((int(r[0])//1000,tuple(map(float,r[1:6]))) for r in raw if r[8]=="1")
    if not rows or rows[0][0]!=start or any(b[0]-a[0]!=900 for a,b in zip(rows,rows[1:])):
        raise ValueError("Разрыв истории")
    for _,(o,h,l,c,v) in rows:
        if not all(map(math.isfinite,(o,h,l,c,v))) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0:
            raise ValueError("Некорректная историческая свеча")
    return rows

def binance_ton(frame):
    interval={"1H":"1h","4H":"4h","1Dutc":"1d"}.get(frame,frame)
    data=json.loads(fetch(f"https://fapi.binance.com/fapi/v1/klines?symbol=TONUSDT&interval={interval}&limit=220"))
    now=time.time()
    step=FRAMES[frame]
    rows=[(int(r[0])/1000,tuple(map(float,r[1:6]))) for r in data if int(r[6])/1000<now]
    end=rows[-1][0]+step
    if not 0<=now-end<step+60 or any(b[0]-a[0]!=step for a,b in zip(rows,rows[1:])):
        raise ValueError("Пропуск или задержка Binance")
    for _,(o,h,l,c,v) in rows:
        if not all(map(math.isfinite,(o,h,l,c,v))) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0:
            raise ValueError("Некорректная свеча Binance")
    return end,indicators([r for _,r in rows])
