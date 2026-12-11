import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from .config import CONFIG
from .security import fetch
from .indicators import indicators

FRAMES = {"5m":300,"15m":900,"1H":3600,"4H":14400,"1Dutc":86400}


def candles(symbol, frame):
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
    return end, indicators([r for _,r in rows])


def overview():
    def summary(pair):
        symbol,frame = pair
        try:
            end,i = candles(symbol,frame)
            trend = "↑" if i["close"]>i["ema50"]>i["ema200"] else "↓" if i["close"]<i["ema50"]<i["ema200"] else "↔"
            stamp = time.strftime("%d.%m %H:%M",time.gmtime(end))
            return f"{symbol} {frame} {trend} {i['close']:g} · RSI {i['rsi']:.0f} · {stamp}"
        except (RuntimeError, ValueError, KeyError, TypeError, IndexError):
            return f"{symbol} {frame} · Недостаточно данных"
    with ThreadPoolExecutor(5) as pool:
        lines = list(pool.map(summary,((s,f) for s in CONFIG["symbols"] for f in FRAMES)))
    return "OKX · бессрочные фьючерсы USDT · закрытие UTC\n"+"\n".join(lines)+"\nСоответствие контрактам и разница цен с Walt не подтверждены."
