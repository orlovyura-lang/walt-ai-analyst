from datetime import datetime, timedelta
from .config import CONFIG


def report(events, start, end):
    balance = CONFIG["simulation"]["balance"]
    seen = set()
    trades = {}
    curve = []
    returns = []
    fees = funding = gains = losses = dd = 0
    peak = opening = balance
    for event in sorted(events,key=lambda e:e["time"]):
        if event["id"] in seen or event["time"]>=end:
            continue
        seen.add(event["id"])
        net = event["gross"]-event["fee"]-event["funding"]-event["slippage"]
        balance += net
        if event["time"]<start:
            opening = peak = balance
            continue
        curve.append(balance)
        returns.append(net)
        fees += event["fee"]
        funding += event["funding"]
        gains += max(net,0)
        losses += min(net,0)
        trades[event["position"]] = trades.get(event["position"],0)+net
        peak = max(peak,balance)
        dd = max(dd,1-balance/peak)
    wins = sum(n>0 for n in trades.values())
    rate = f"{100*wins/len(trades):.1f}%" if trades else "—"
    factor = f"{gains/-losses:.2f}" if losses else "—"
    return (f"Баланс: {opening:.2f} → {balance:.2f} USDT\nПрибыль {gains:.3f}, убыток {losses:.3f}, "
            f"PnL {balance-opening:+.3f} USDT ({100*(balance/opening-1):+.2f}%)\n"
            f"Позиции с исполнениями: {len(trades)}, прибыльных {wins}, убыточных {sum(n<0 for n in trades.values())}. "
            f"Win Rate {rate}. Просадка {dd:.2%}.\nКомиссии {fees:.4f}, funding {funding:.4f}. "
            f"Profit Factor {factor}. Баланс {graph(curve)}, PnL сделок {graph(returns)}.\n"
            f"С начала {balance-CONFIG['simulation']['balance']:+.3f} USDT.")


def period(cmd, date, zone):
    start = end = date
    if cmd=="weekly":
        start -= timedelta(days=start.weekday())
        end = start+timedelta(days=6)
    if cmd=="monthly":
        start = start.replace(day=1)
        end = (start.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)
    if cmd in ("stats","history","balance"):
        start = date.replace(year=1970,month=1,day=1)
    def midnight(d):
        return datetime.combine(d,datetime.min.time(),zone).timestamp()
    return midnight(start),midnight(end+timedelta(days=1))


def graph(values):
    if not values:
        return "—"
    if len(values)>48:
        values=[values[round(j*(len(values)-1)/47)] for j in range(48)]
    low,high=min(values),max(values)
    return "".join("▁▂▃▄▅▆▇█"[round(7*(n-low)/(high-low or 1))] for n in values)
