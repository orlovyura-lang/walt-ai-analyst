"""Run only from the serialized manual Actions workflow."""
import os
import re
import sys
from .panel import exchange
from .telegram_bot import api


def main():
    token=os.environ["TELEGRAM_BOT_TOKEN"]
    if sys.argv[1]=="polling":
        api(token,"deleteWebhook",{"drop_pending_updates":False})
        if api(token,"getWebhookInfo",{})["url"]:
            raise RuntimeError
        return
    if sys.argv[1]!="webhook":
        raise ValueError
    secret=os.environ["WEBHOOK_SECRET"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,256}",secret):
        raise ValueError
    url=os.environ["WORKER_URL"].rstrip("/")+"/telegram"
    if not exchange("/ready",{"secret":secret,"owner":os.environ["TELEGRAM_CHAT_ID"],"bot":api(token,"getMe",{})["id"]}).get("ready"):
        raise ValueError
    api(token,"setWebhook",dict(url=url,secret_token=secret,max_connections=1,allowed_updates=["message","callback_query"],drop_pending_updates=False))
    if api(token,"getWebhookInfo",{})["url"]!=url:
        raise RuntimeError


if __name__=="__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Переключение не подтверждено. Проверьте конфигурацию Worker и заполнение панели.") from None
