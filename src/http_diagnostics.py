"""Log fixed stage labels and allowlisted reasons only. Never log request objects."""
import http.client
import json
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class RemoteError(RuntimeError):
    """Contains only diagnostics safe for workflow logs."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


REASONS = {
    "sync_denied": "авторизация синхронизации отклонена; проверьте WORKER_SYNC_SECRET в обеих системах",
    "db_binding": "отсутствует привязка D1 с именем DB",
    "db_schema": "проверьте таблицы и столбцы panel и inbox в привязанной базе",
    "db_operation": "операция D1 не завершена; проверьте базу, доступность и квоты",
    "snapshot_missing": "в привязанной базе нет снимка; запустите Walt market scan",
    "snapshot_stale": "снимок устарел или имеет неверную дату",
    "snapshot_invalid": "формат снимка не принят",
    "snapshot_large": "снимок превышает лимит размера",
    "snapshot_verify": "запись снимка не подтверждена чтением D1",
    "webhook_denied": "проверка WEBHOOK_SECRET не прошла",
    "owner_mismatch": "настройки владельца в GitHub и Worker различаются",
    "bot_mismatch": "в GitHub и Worker настроены разные боты",
    "token_missing": "в production Worker отсутствует TELEGRAM_BOT_TOKEN",
    "token_format": "неверный формат TELEGRAM_BOT_TOKEN в Worker",
    "tg_credentials": "Telegram отклонил учётные данные бота",
    "tg_rate_limit": "лимит Telegram; повторите диагностику позже",
    "tg_unavailable": "сбой сервера или шлюза на пути к Telegram",
    "tg_cf_block": "получена страница блокировки Cloudflare",
    "tg_network": "сетевой отказ без подтверждённого ответа Bot API",
    "tg_timeout": "истекло время ожидания Bot API",
    "tg_redirect": "Bot API вернул перенаправление",
    "tg_api": "отказ Telegram API",
    "tg_non_json": "получен ответ вне формата JSON",
    "tg_protocol": "ответ JSON не соответствует getMe",
    "bot_auth": "Worker не подтвердил токен через Telegram getMe",
}


def print_probes(result):
    probes = result.get("probes")
    if not isinstance(probes,list):
        return
    for item in probes[:4]:
        if not isinstance(item,dict):
            continue
        verb,attempt,reason = item.get("verb"),item.get("attempt"),item.get("reason")
        if verb not in ("GET","POST") or type(attempt) is not int or attempt not in (1,2):
            continue
        hint = "бот подтверждён" if reason=="verified" else REASONS.get(reason) if isinstance(reason,str) else None
        if not hint:
            continue
        parts=[f"Worker → Telegram · getMe {verb} · попытка {attempt}",hint]
        for field,label in (("status","HTTP"),("code","error_code")):
            value=item.get(field)
            if type(value) is int and 100<=value<=599:
                parts.append(f"{label} {value}")
        print(" · ".join(parts))


def request_json(service, stage, url, payload=None, headers=None):
    data = json.dumps(payload,ensure_ascii=False).encode() if payload is not None else None
    req = Request(url, data=data, headers={"User-Agent":"WaltAIAnalyst/1.0",
                  "Content-Type":"application/json","Accept":"application/json", **(headers or {})})
    label = f"{service} · {stage}"
    try:
        try:
            response = build_opener(NoRedirect()).open(req, timeout=30 if stage=="/ready" else 10)
        except HTTPError as exc:
            response = exc
        with response:
            status = response.code
            raw = response.read(65537)
    except (OSError,URLError,http.client.HTTPException) as exc:
        reason = getattr(exc,"reason",exc)
        detail = ("тайм-аут" if isinstance(reason,TimeoutError) else "ошибка DNS" if isinstance(reason,socket.gaierror)
                  else "ошибка TLS" if isinstance(reason,ssl.SSLError) else "ошибка соединения")
        raise RemoteError(f"{label} · {detail}") from None
    try:
        result = json.loads(raw) if len(raw)<=65536 else None
    except (ValueError, RecursionError):
        result = None
    if stage=="/ready" and isinstance(result,dict):
        print_probes(result)
    if not 200<=status<300 or not isinstance(result,dict) or result.get("ok") is False:
        code = result.get("reason") if isinstance(result,dict) else None
        hint = REASONS.get(code) if isinstance(code,str) else None
        if status==403 and b"1010" in raw and not result:
            hint = "Cloudflare отклонил HTTP-клиент (1010)"
        if not hint:
            hint = {401:"проверьте авторизацию",403:"доступ отклонён",404:"маршрут не найден; проверьте версию сервиса",
                    429:"лимит запросов"}.get(status,"неожиданный ответ сервиса")
        raise RemoteError(f"{label} · HTTP {status} · {hint}")
    print(f"{label} · HTTP {status}")
    return result
