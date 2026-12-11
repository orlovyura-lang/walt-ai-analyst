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
    "bot_auth": "Worker не подтвердил токен через Telegram getMe",
}


def request_json(service, stage, url, payload=None, headers=None):
    data = json.dumps(payload,ensure_ascii=False).encode() if payload is not None else None
    req = Request(url, data=data, headers={"User-Agent":"WaltAIAnalyst/1.0",
                  "Content-Type":"application/json","Accept":"application/json", **(headers or {})})
    label = f"{service} · {stage}"
    try:
        try:
            response = build_opener(NoRedirect()).open(req, timeout=10)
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
