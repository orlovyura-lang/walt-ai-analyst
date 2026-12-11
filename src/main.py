from datetime import datetime,timedelta
from functools import cached_property
import os
import time
from zoneinfo import ZoneInfo
from .config import CONFIG
from .profit import period, report
from .panel import panel,exchange
from .http_diagnostics import RemoteError
from .market import overview
from .news import headlines
from .sentiment import sentiment
from .security import owner
from .storage import Store
from .telegram_bot import MENU,api
from .live import cycle,net
from .paper_trading import settlement
from . import research_views
from .signal_engine import poll


class Snapshot:
    def __init__(self,cache=None):
        self.cache=cache

    market = cached_property(lambda self:overview())
    news = cached_property(lambda self:headlines(self.cache))
    mood = cached_property(lambda self:sentiment())


def reply(cmd,state,snapshot,date=None):
    if cmd in research_views.COMMANDS:
        return research_views.view(cmd,state)
    if cmd in ("pause","resume"):
        state["paused"] = cmd=="pause"
    if cmd in ("status","pause","resume","settings"):
        return f"Сканирование: {'пауза' if state.get('paused') else 'включено'}. Часовой пояс {CONFIG['timezone']}. Стратегия {CONFIG['paper']['strategy']}."
    if cmd in ("scan","market"):
        return snapshot.market
    if cmd=="news":
        return snapshot.news
    if cmd=="sentiment":
        rows = [r for r in snapshot.market.splitlines() if " 1H " in r and "Недостаточно" not in r]
        up=sum(" ↑ " in r for r in rows)
        down=sum(" ↓ " in r for r in rows)
        return (snapshot.mood+f"\nТренд 1ч по доступным инструментам: вверх {up}, вниз {down}, "
                f"боковой {len(rows)-up-down}. Индекс отражает настроение рынка.")
    if cmd=="positions":
        p=state.get("position")
        if not p:
            return "Открытых виртуальных позиций нет."
        pnl=settlement(p["side"],p["entry"],p["mark"],p["qty"],p["funding"],CONFIG["simulation"])[0]
        stamp=datetime.fromtimestamp(p["cursor"],ZoneInfo(CONFIG["timezone"]))
        return (f"{p['symbol']} {'LONG' if p['side']==1 else 'SHORT'} · {p['qty']:.7g} по {p['entry']:g} · "
                f"SL {p['stop']:g} · TP {p['target']:g} · нереализованный PnL ≈ {pnl:+.4f} USDT ({stamp:%d.%m %H:%M %Z})")
    if cmd=="history":
        return "\n".join(f"{e['id']} · {net(e):+.4f} USDT" for e in state.get("events",[])[-20:]) or "Закрытых виртуальных сделок нет."
    if cmd=="signals":
        reason = ("Стратегия выключена: ни один кандидат не прошёл исторический отбор." if CONFIG["paper"]["strategy"]=="off"
                  else "Включена пауза." if state.get("paused") else "Уже открыта позиция." if state.get("position")
                  else "Для входа требуются свежие свечи, подтверждение тренда, ликвидность и свободный лимит риска.")
        if state.get("research_v4"):
            reason+="\n"+research_views.view("best",state)+"\n"+research_views.view("active",state)
        return reason+("\nПоследний сигнал: "+state["signal_text"] if state.get("signal_text") and 0<=time.time()-state.get("signal_timestamp",0)<900 else "")
    if cmd in ("balance","daily","profit","weekly","monthly","stats"):
        zone = ZoneInfo(CONFIG["timezone"])
        bounds = period(cmd,date or datetime.now(zone).date(),zone)
        return report(state.get("events",[]),*bounds)+("\n"+reply("positions",state,snapshot) if cmd in ("balance","stats") else "")
    return "Выберите действие. Команды проверяются при запусках Actions, обычно каждые 15 минут. /status — состояние системы."


def main():
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat = int(os.environ["TELEGRAM_CHAT_ID"])
    store = Store("state/checkpoint.bin",os.environ["STATE_ENCRYPTION_KEY"],token)
    state = store.data
    snap = Snapshot(state.setdefault("translation_cache",{}))
    messages = []
    hook=None
    try:
        hook = api(token,"getWebhookInfo",{})["url"]
        updates = [] if hook else api(token,"getUpdates",dict(offset=state.get("offset",0),limit=100,allowed_updates=["message"]))
    except RuntimeError:
        updates = []
    worker=os.environ.get("WORKER_URL","").rstrip("/")
    sync_failed=bool((worker and hook is None) or (hook and hook!=worker+"/telegram"))
    control_changed=False
    if hook and worker and hook==worker+"/telegram":
        try:
            control=exchange("/control")
            revision=control.get("revision")
            if type(revision) is not int or revision<0 or (revision and control.get("command") not in ("pause","resume")):
                raise RemoteError("Worker · /control · некорректный ответ")
            if control.get("revision",0)>state.get("worker_revision",0):
                state["paused"]=control["command"]=="pause"
                state["worker_revision"]=control["revision"]
                control_changed=True
        except RemoteError as exc:
            print(f"::warning::{exc}")
            sync_failed=True
        except (ValueError, TypeError, KeyError):
            print("::warning::Worker · /control · некорректный ответ")
            sync_failed=True
    commands=[]
    for update in updates:
        state["offset"] = update["update_id"]+1
        msg = update.get("message",{})
        if owner(msg,chat) and 0<=time.time()-msg.get("date",0)<86400:
            value = msg.get("text","")
            cmd=MENU.get(value,value.removeprefix("/"))
            if cmd in ("pause","resume"):
                messages.append(reply(cmd,state,snap))
            else:
                commands.append(cmd)
    now = datetime.now(ZoneInfo(CONFIG["timezone"]))
    # If a pending pause cannot be read, continue managing existing positions only.
    research_enabled=os.environ.get("WALT_FORWARD")=="1"
    if research_enabled:
        previous=set(state.get("research_v4",{}).get("pending",{}))
        closed=len(state.get("events",[]))
        poll(state,now,not sync_failed and not state.get("paused"))
        for key,p in state.get("research_v4",{}).get("pending",{}).items():
            if key not in previous and p.get("main") and int(key)>now.timestamp():
                name=p["main"]
                messages.append(f"WAIT · {name} · BTCUSDT 1h · Binance · {p['regime']} · "
                                f"{'LONG' if p['sides'][name]>0 else 'SHORT'} · плановое окно "
                                f"{time.strftime('%d.%m %H:%M UTC',time.gmtime(int(key)))}. Риск ≤1%.")
        for event in state.get("events",[])[closed:]:
            messages.append(f"CLOSED · {event['strategy']} · BTCUSDT · {event['reason']} · виртуальный PnL {net(event):+.4f} USDT.")
    main_reserved=any(p.get("main") for p in state.get("research_v4",{}).get("pending",{}).values())
    if (not sync_failed and not main_reserved) or state.get("position"):
        paused=state.get("paused",False)
        if sync_failed:
            state["paused"]=True
        messages.extend(cycle(state,now))
        if sync_failed:
            state["paused"]=paused
    messages.extend(reply(cmd,state,snap) for cmd in commands)
    if not state.get("paused"):
        state["last_analysis"] = now.isoformat()
        state["market"] = snap.market
        news = snap.news.splitlines()
        important = [n for n in news if any(tag in n for tag in ("Ставки (","Инфляция (","Инцидент безопасности (","Регулирование (","Листинг ("))]
        seen = state.get("seen_news",[])
        def news_key(line):
            # A translation can become available on a later scan of the same article.
            return line.rpartition(" ")[2] if " https://" in line else line
        prior={news_key(item) for item in seen}
        fresh = [n for n in important if news_key(n) not in prior]
        if fresh:
            messages.append("Важные новости\n"+"\n".join(fresh))
            state["seen_news"]=(seen+[news_key(n) for n in fresh])[-200:]
        morning = now.date() if now.hour>=9 else now.date()-timedelta(days=1)
        day = now.date() if (now.hour,now.minute)==(23,59) else now.date()-timedelta(days=1)
        sunday = day-timedelta(days=(day.weekday()+1)%7)
        month = day if (day+timedelta(days=1)).month!=day.month else day.replace(day=1)-timedelta(days=1)
        for label,date,cmd in (("Обзор",morning,"scan"),("День",day,"daily"),("Неделя",sunday,"weekly"),("Месяц",month,"monthly")):
            key = date.isoformat()
            if state.get(label)!=key:
                if label in state or (date==now.date()):
                    message=f"{label} · {key}\n"+reply(cmd,state,snap,date)
                    if research_enabled and cmd in ("daily","weekly"):
                        message+="\n"+research_views.digest(state,date,cmd=="weekly")
                        if cmd=="daily":
                            message+="\n"+snap.news.splitlines()[0][:300]
                    messages.append(message)
                state[label] = key
    queue=state.setdefault("outbox",[])
    queue.extend(messages)
    if research_enabled or control_changed or updates or messages or store.migrated or not state.get("paused") or state.get("position"):
        store.save()
    keys = list(MENU)
    for _ in range(min(20,len(queue))):
        message=queue[0]
        api(token,"sendMessage",dict(chat_id=chat,text="PAPER TRADING — учебная симуляция\n"+message[:3900],
            **({} if hook else {"reply_markup":{"keyboard":[keys[i:i+2] for i in range(0,len(keys),2)],"resize_keyboard":True}})))
        queue.pop(0)
        store.save()
    if worker:
        try:
            result=exchange("/snapshot",panel(state,snap,now,reply))
            if result.get("saved") is not True:
                raise RemoteError("Worker · /snapshot · запись D1 не подтверждена")
            print("Cloudflare Worker · /snapshot · запись подтверждена")
        except RemoteError as exc:
            print(f"::warning::{exc}")
        except Exception:
            print("::warning::Worker · публикация панели · не удалось подготовить или передать снимок")
    if sync_failed:
        print("::warning::Worker · команды недоступны; новые виртуальные входы пропущены")


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка запуска: "+type(exc).__name__) from None
