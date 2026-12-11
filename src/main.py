from datetime import datetime,timedelta
from functools import cached_property
import os
import time
from zoneinfo import ZoneInfo
from .config import CONFIG
from .profit import period, report
from .market import overview
from .news import headlines
from .sentiment import sentiment
from .security import owner
from .storage import Store
from .telegram_bot import MENU,api
from .walt_client import STATUS


class Snapshot:
    market = cached_property(lambda self:overview())
    news = cached_property(lambda self:headlines())
    mood = cached_property(lambda self:sentiment())


def reply(cmd,state,snapshot,date=None):
    if cmd in ("pause","resume"):
        state["paused"] = cmd=="pause"
    if cmd in ("status","pause","resume","settings"):
        return f"Сканирование: {'пауза' if state.get('paused') else 'включено'}. Часовой пояс {CONFIG['timezone']}."
    if cmd in ("scan","market"):
        return snapshot.market
    if cmd=="news":
        return snapshot.news
    if cmd=="sentiment":
        return snapshot.mood
    if cmd in ("connect","disconnect","positions"):
        return STATUS
    if cmd=="signals":
        return "Недостаточно данных. Привязка инструментов к Walt не проверена."
    if cmd in ("balance","daily","profit","weekly","monthly","stats","history"):
        zone = ZoneInfo(CONFIG["timezone"])
        bounds = period(cmd,date or datetime.now(zone).date(),zone)
        return report(state.get("events",[]),*bounds)+"\n"+STATUS
    return "Выберите действие. Команды проверяются при запусках Actions, обычно каждые 15 минут. /status — состояние системы."


def main():
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat = int(os.environ["TELEGRAM_CHAT_ID"])
    store = Store("state/checkpoint.bin",token)
    state = store.data
    snap = Snapshot()
    messages = []
    updates = api(token,"getUpdates",dict(offset=state.get("offset",0),limit=100,allowed_updates=["message"]))
    for update in updates:
        state["offset"] = update["update_id"]+1
        msg = update.get("message",{})
        if owner(msg,chat) and 0<=time.time()-msg.get("date",0)<86400:
            value = msg.get("text","")
            messages.append(reply(MENU.get(value,value.removeprefix("/")),state,snap))
    now = datetime.now(ZoneInfo(CONFIG["timezone"]))
    if not state.get("paused"):
        state["last_analysis"] = now.isoformat()
        state["market"] = snap.market
        morning = now.date() if now.hour>=9 else now.date()-timedelta(days=1)
        day = now.date() if (now.hour,now.minute)==(23,59) else now.date()-timedelta(days=1)
        sunday = day-timedelta(days=(day.weekday()+1)%7)
        month = day if (day+timedelta(days=1)).month!=day.month else day.replace(day=1)-timedelta(days=1)
        for label,date,cmd in (("Обзор",morning,"scan"),("День",day,"daily"),("Неделя",sunday,"weekly"),("Месяц",month,"monthly")):
            key = date.isoformat()
            if state.get(label)!=key:
                if label in state or (date==now.date()):
                    messages.append(f"{label} · {key}\n"+reply(cmd,state,snap,date))
                state[label] = key
    if updates or not state.get("paused"):
        store.save()
    keys = list(MENU)
    for message in messages:
        api(token,"sendMessage",dict(chat_id=chat,text="PAPER TRADING — учебная симуляция\n"+message[:3900],
            reply_markup={"keyboard":[keys[i:i+2] for i in range(0,len(keys),2)],"resize_keyboard":True}))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка запуска: "+type(exc).__name__) from None
