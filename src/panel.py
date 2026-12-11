"""Private read model built by the sole portfolio writer."""
import base64
import io
import os
import re
from .http_diagnostics import RemoteError, request_json
from .terminal import projection
from .config import CONFIG
from .research_views import COMMANDS
from .live import net


def exchange(path, payload=None):
    origin=os.environ.get("WORKER_URL","").strip().rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev",origin):
        raise RemoteError("Worker · конфигурация · проверьте WORKER_URL")
    headers={}
    if path!="/health":
        name="WEBHOOK_SECRET" if path=="/telegram" else "WORKER_SYNC_SECRET"
        secret=os.environ.get(name,"")
        if len(secret)<32 or not secret.isascii() or not secret.isprintable() or secret!=secret.strip():
            raise RemoteError(f"Worker · {path} · {name} отсутствует или имеет неверный формат")
        if path=="/telegram":
            headers["X-Telegram-Bot-Api-Secret-Token"]=secret
        else:
            headers["Authorization"]="Bearer "+secret
    return request_json("Cloudflare Worker",path,origin+path,payload,headers)


def worker_health():
    if exchange("/health").get("service")!="walt-panel-v2":
        raise RemoteError("Worker · /health · обновите код Worker из этой версии проекта")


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
    views.update({cmd:reply(cmd,state,snap) for cmd in COMMANDS})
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
    return dict(views=views,terminal=projection(state,now),updated=now.isoformat(),symbols=CONFIG["symbols"],png=chart(state.get("events",[])))
