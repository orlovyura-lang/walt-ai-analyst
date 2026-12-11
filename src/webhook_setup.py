"""Run only from the serialized manual Actions workflow."""
import os
import re
import sys
from .http_diagnostics import RemoteError, request_json
from .panel import exchange, worker_health


def api(token,method,payload):
    result=request_json("Telegram",method,f"https://api.telegram.org/bot{token}/{method}",payload)
    if result.get("ok") is not True or "result" not in result:
        raise RemoteError(f"Telegram · {method} · неожиданный ответ")
    return result["result"]


def main():
    mode=sys.argv[1]
    token=os.environ.get("TELEGRAM_BOT_TOKEN","")
    if not token:
        raise RemoteError("Telegram · конфигурация · TELEGRAM_BOT_TOKEN отсутствует")
    if mode=="polling":
        api(token,"deleteWebhook",{"drop_pending_updates":False})
        if api(token,"getWebhookInfo",{})["url"]:
            raise RemoteError("Telegram · getWebhookInfo · webhook всё ещё зарегистрирован")
        return
    if mode not in ("webhook","diagnostics"):
        raise RemoteError("Неизвестный режим")
    worker_health()
    checks=exchange("/checks")
    if checks.get("db") is not True:
        raise RemoteError("Worker · /checks · привязка DB и схема не подтверждены")
    print("Cloudflare Worker · /checks · WORKER_SYNC_SECRET, DB и схема подтверждены")
    secret=os.environ.get("WEBHOOK_SECRET","")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,256}",secret):
        raise RemoteError("Worker · конфигурация · проверьте формат WEBHOOK_SECRET")
    if exchange("/telegram",{"diagnostic":"webhook_auth"}).get("authorized") is not True:
        raise RemoteError("Worker · /telegram · авторизация заголовка не подтверждена")
    owner=os.environ.get("TELEGRAM_CHAT_ID","")
    if not owner:
        raise RemoteError("Telegram · конфигурация · TELEGRAM_CHAT_ID отсутствует")
    bot=api(token,"getMe",{})["id"]
    if exchange("/ready",{"secret":secret,"owner":owner,"bot":bot}).get("ready") is not True:
        raise RemoteError("Worker · /ready · готовность панели не подтверждена")
    if mode=="diagnostics":
        actual=api(token,"getWebhookInfo",{}).get("url")
        expected=os.environ["WORKER_URL"].strip().rstrip("/")+"/telegram"
        if actual and actual!=expected:
            raise RemoteError("Telegram · getWebhookInfo · зарегистрирован другой адрес")
        print("Диагностика завершена. "+("Зарегистрирован адрес рабочего Worker." if actual else "Активен polling."))
        return
    url=os.environ["WORKER_URL"].strip().rstrip("/")+"/telegram"
    api(token,"setWebhook",dict(url=url,secret_token=secret,max_connections=1,allowed_updates=["message","callback_query"],drop_pending_updates=False))
    if api(token,"getWebhookInfo",{})["url"]!=url:
        raise RemoteError("Telegram · getWebhookInfo · адрес webhook не подтверждён")


if __name__=="__main__":
    try:
        main()
    except RemoteError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit("Переключение не подтверждено: неожиданный формат ответа или конфигурации.") from None
