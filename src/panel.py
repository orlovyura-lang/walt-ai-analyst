"""Private read model built by the sole portfolio writer."""
import base64
import io
import json
import os
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
from .config import CONFIG
from .live import net


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def exchange(path, payload=None):
    origin=os.environ["WORKER_URL"].rstrip("/")
    secret=os.environ["WORKER_SYNC_SECRET"]
    if not re.fullmatch(r"https://[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev",origin) or len(secret)<32:
        raise ValueError("Проверьте параметры Worker")
    data=json.dumps(payload,ensure_ascii=False).encode() if payload is not None else None
    req=Request(origin+path,data=data,headers={"Authorization":"Bearer "+secret,"Content-Type":"application/json"})
    with build_opener(NoRedirect()).open(req,timeout=10) as response:
        return json.load(response)


def chart(events):
    from PIL import Image,ImageDraw
    canvas=Image.new("RGB",(680,360),"white")
    draw=ImageDraw.Draw(canvas)
    balance=CONFIG["simulation"]["balance"]
    curve=[balance]
    profits=[0.]
    seen=set()
    for e in sorted(events,key=lambda e:e["time"]):
        if e["id"] not in seen:
            seen.add(e["id"])
            profits.append(net(e))
            curve.append(curve[-1]+profits[-1])
    for top,values,label in ((8,curve,"Balance (USDT)"),(184,profits,"PnL per closed position (USDT)")):
        low,high=min(values),max(values)
        draw.text((10,top),f"{label}     min {low:.3f}     max {high:.3f}",fill="black")
        draw.text((10,top+145),f"Closed positions: {len(seen)}",fill="black")
        points=[(20+int(640*i/max(len(values)-1,1)),top+130-int(95*(v-low)/(high-low or 1))) for i,v in enumerate(values)]
        draw.line(points if len(points)>1 else [points[0],(660,points[0][1])],fill="#167359",width=3)
    buf=io.BytesIO()
    canvas.save(buf,format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def panel(state,snap,now,reply):
    views={k:reply(k,state,snap) for k in ("signals","balance","daily","weekly","monthly","stats","positions","history","settings","news","sentiment")}
    views["balance"]="Начальный баланс 30 USDT\n"+views["balance"]
    views["detail"]=snap.market
    cards=[]
    for symbol in CONFIG["symbols"]:
        lines=[l for l in snap.market.splitlines() if l.startswith(symbol+" ")]
        primary=next((l for l in lines if " 15m " in l),"Недостаточно данных")
        explanation=next((v for k,v in ((" ↑ ","Цена выше средних EMA 50 и 200."),(" ↓ ","Цена ниже средних EMA 50 и 200."),(" ↔ ","Средние не подтверждают одно направление.")) if k in primary),"Свежих проверенных свечей нет.")
        source="Binance USDⓈ-M" if "Binance" in primary else "OKX"
        cards.append(primary.split(" · OI")[0].removesuffix(" · Binance USDⓈ-M")+" · "+source+"\n"+explanation)
        views[symbol]="Закрытие UTC · OKX, кроме строк с пометкой Binance\n"+"\n".join(lines)+"\n"+explanation+"\n"+snap.mood
    views["market"]="Закрытие свечей UTC\n"+"\n\n".join(cards)+"\n"+snap.mood
    return dict(views=views,updated=now.isoformat(),symbols=CONFIG["symbols"],png=chart(state.get("events",[])))
