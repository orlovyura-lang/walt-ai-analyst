"""One unlevered simulated position, processed chronologically on closed bars."""
from datetime import datetime
import math
from zoneinfo import ZoneInfo
from .config import CONFIG
from .indicators import indicators
from .market import bars,candles,derivative_data,payments,position_bars
from .paper_trading import settlement
from .risk import quantity
from .strategy import decisions

DATA_ERRORS = (KeyError,IndexError,TypeError,ValueError,RuntimeError,TimeoutError)


def net(e):
    return e["gross"]-e["fee"]-e["slippage"]-e["funding"]


def capacity(state,now):
    cfg = CONFIG["simulation"]
    zone = ZoneInfo(CONFIG["timezone"])
    midnight = now.astimezone(zone).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
    events = state.get("events",[])
    cash = cfg["balance"]+sum(map(net,events))
    opening = cfg["balance"]+sum(net(e) for e in events if e["time"]<midnight)
    today = [net(e) for e in events if e["time"]>=midnight]
    remaining = opening*min(.02,cfg["daily_loss"])+min(0,sum(today))
    return cash,remaining


def advance(state, rows, funding):
    p = state["position"]
    side,entry,qty = p["side"],p["entry"],p["qty"]
    for t,(op,high,low,close,_) in rows:
        if t+900<=p["cursor"]:
            continue
        if t>p["cursor"]:
            raise ValueError("Разрыв истории позиции")
        # Entry is a timestamped quote inside the bar: pre-entry extremes are unknown.
        partial = t<p["opened"]
        p["funding"] += sum(side*qty*op*r for ts,r in funding if p["cursor"]<ts<=t+900)
        p["cursor"] = t+900
        stop,target = p["stop"],p["target"]
        if partial:
            low=high=op=close
        if (side==1 and low<=stop) or (side==-1 and high>=stop):
            price=min(op,stop) if side==1 else max(op,stop)
        elif (side==1 and high>=target) or (side==-1 and low<=target):
            price=target
        else:
            p["mark"]=close
            continue
        pnl,fee,slip=settlement(side,entry,price,qty,p["funding"],CONFIG["simulation"])
        event = dict(id=p["id"],position=p["id"],symbol=p["symbol"],side=side,time=t+900,
                     entry=entry,exit=price,qty=qty,gross=side*(price-entry)*qty,fee=fee,
                     funding=p["funding"],slippage=slip)
        state.setdefault("events",[]).append(event)
        del state["position"]
        return f"Закрыта {p['symbol']} · {price:g} · PnL {pnl:+.4f} USDT"


def cycle(state,now):
    messages=[]
    try:
        if p:=state.get("position"):
            symbol=p["symbol"]
            rows=position_bars(symbol,p["cursor"])
            end=rows[-1][0]+900
            if end>p["cursor"]:
                message=advance(state,rows,payments(symbol,p["cursor"],end))
                if message:
                    messages.append(message)
    except DATA_ERRORS:
        return ["Сопровождение позиции отложено: нет непрерывных свечей или funding."]
    cash,remaining=capacity(state,now)
    if remaining<=1e-8:
        day=now.date().isoformat()
        if state.get("limit_day")!=day:
            state["limit_day"]=day
            messages.append("Достигнут дневной лимит потерь.")
        return messages
    strategy=CONFIG["paper"]["strategy"]
    if state.get("paused") or state.get("position") or strategy=="off" or state.get("limit_day")==now.date().isoformat():
        return messages
    for symbol in CONFIG["symbols"]:
        try:
            rows=bars(symbol,"15m")
            data=[r for _,r in rows]
            i,prev=indicators(data),indicators(data[:-1])
            side=decisions(i,prev["ema20"]-prev["ema50"])[strategy]
            if not side or i["atr"]<=0:
                continue
            frames=[candles(symbol,f)[1] for f in ("5m","1H","4H","1Dutc")]
            if any(side*(f["ema20"]-f["ema50"])<=0 for f in frames):
                continue
            quote=derivative_data(symbol)
            if quote["spread"]>CONFIG["paper"]["max_spread"] or quote["ts"]<rows[-1][0]+900:
                continue
            price=quote["ask" if side==1 else "bid"]
            cfg=CONFIG["simulation"]
            qty=quantity(cash,price,i["atr"],remaining,{**cfg,"risk":min(.01,cfg["risk"])})
            cost=(2*price+i["atr"])*(cfg["fee"]+cfg["slippage"])
            distance=(cfg["reward"]*i["atr"]+(1+cfg["reward"])*cost)/(1-cfg["fee"]-cfg["slippage"])
            stop,target=price-side*i["atr"],price+side*distance
            ident=f"{symbol}:{rows[-1][0]}"
            if qty<=0 or min(stop,target)<=0 or state.get("last_signal")==ident:
                continue
            state["position"]=dict(id=ident,symbol=symbol,side=side,entry=price,qty=qty,
                opened=quote["ts"],cursor=quote["ts"],stop=stop,target=target,mark=price,funding=0.)
            state["last_signal"]=ident
            signal=(f"{symbol} {'LONG' if side==1 else 'SHORT'} · {strategy} · OKX 15m\n"
                    f"Вход {price:g}, SL {stop:g}, TP {target:g}, объём {qty:.7g}. "
                    f"Риск {qty*(i['atr']+cost):.4f} USDT. {now:%d.%m %H:%M %Z}")
            state["signal_text"]=signal
            state["signal_timestamp"]=now.timestamp()
            messages.append(signal)
            break
        except DATA_ERRORS:
            continue
    return messages
