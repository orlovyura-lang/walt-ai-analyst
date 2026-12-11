import json
import time
from urllib.request import Request, urlopen
from urllib.error import URLError


def fetch(url, payload=None, *, retry=True):
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(url, data, headers={"Content-Type":"application/json","User-Agent":"WaltPaper/1.0"})
    for attempt in range(2 if retry else 1):
        try:
            with urlopen(request,timeout=6) as response:
                raw = response.read(2_000_001)
            if len(raw)>2_000_000:
                raise ValueError("Слишком большой ответ")
            return raw
        except (URLError, TimeoutError):
            if attempt or not retry:
                raise RuntimeError("Источник недоступен") from None
            time.sleep(0.3)


def owner(message, owner_id):
    return (message.get("chat",{}).get("type")=="private"
            and message["chat"].get("id")==owner_id==message.get("from",{}).get("id"))
