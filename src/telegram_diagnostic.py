"""Owner-only delivery check. Log only local labels, known errors and numeric status."""
import http.client
import json
import os
import re
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


KNOWN_ERRORS = {
    "unauthorized": "Telegram отклонил токен. Проверьте токен в BotFather.",
    "not found": "Метод или токен не распознан Telegram.",
    "bad request: chat not found": "Чат не найден. Отправьте /start боту и проверьте ID личного чата.",
    "forbidden: bot was blocked by the user": "Бот заблокирован. Разблокируйте его в личном чате.",
    "forbidden: user is deactivated": "Аккаунт получателя деактивирован.",
    "forbidden: bot can't initiate conversation with a user": "Откройте личный чат и отправьте /start.",
}


def check(method, token, payload, opener):
    request = Request(f"https://api.telegram.org/bot{token}/{method}",
                      data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        try:
            response = opener.open(request, timeout=10)
        except HTTPError as exc:
            response = exc
        with response:
            status = response.code
            raw = response.read(65537)
    except (OSError, URLError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        kind = ("тайм-аут" if isinstance(reason, TimeoutError) else
                "ошибка DNS" if isinstance(reason, socket.gaierror) else
                "ошибка TLS" if isinstance(reason, ssl.SSLError) else "соединение прервано")
        print(f"{method} — {kind}. Подтверждение Telegram не получено.")
        return None
    try:
        body = json.loads(raw) if len(raw)<=65536 else None
    except (ValueError, RecursionError):
        body = None
    if isinstance(body, dict) and 200<=status<300 and body.get("ok") is True and isinstance(body.get("result"), dict):
        print(f"{method} — HTTP {status}, успешно.")
        return body["result"]
    code = body.get("error_code") if isinstance(body,dict) else None
    description = body.get("description") if isinstance(body,dict) else None
    hint = KNOWN_ERRORS.get(description.lower()) if isinstance(description,str) else None
    if not hint:
        hint = ("Лимит запросов. Повторите запуск позже." if status==429 or code==429 else
                "Сервис временно недоступен." if status>=500 else
                "Получена неизвестная ошибка или неожиданный формат ответа.")
    safe_code = code if type(code) is int and 100<=code<=599 else "недоступен"
    print(f"{method} — HTTP {status}, error_code {safe_code}. {hint}")
    return None


def run(env, opener):
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = env.get("TELEGRAM_CHAT_ID", "").strip()
    for name,value in (("TELEGRAM_BOT_TOKEN",token),("TELEGRAM_CHAT_ID",chat)):
        print(f"{name} — "+("задан" if value else "пуст. Проверьте Repository secrets."))
    if not token or not chat:
        return 1
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token):
        print("Некорректный формат TELEGRAM_BOT_TOKEN.")
        return 1
    if not re.fullmatch(r"[1-9][0-9]{0,15}",chat):
        print("TELEGRAM_CHAT_ID должен содержать положительный числовой ID личного чата.")
        return 1
    me = check("getMe", token, {}, opener)
    if me is None:
        return 1
    if me.get("is_bot") is not True:
        print("getMe — неожиданный тип аккаунта.")
        return 1
    recipient = {"chat_id": int(chat)}
    target = check("getChat", token, recipient, opener)
    if target is None:
        return 1
    if target.get("type")!="private" or target.get("id")!=int(chat):
        print("getChat — ответ не соответствует личному чату владельца.")
        return 1
    result = check("sendMessage", token, {**recipient,"text":"Walt AI Analyst · тест доставки учебного бота."}, opener)
    return int(result is None)


if __name__=="__main__":
    raise SystemExit(run(os.environ, build_opener(NoRedirect())))
