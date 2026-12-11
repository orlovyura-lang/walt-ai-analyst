import json
import time
from .security import fetch


def sentiment():
    try:
        row = json.loads(fetch("https://api.alternative.me/fng/?limit=1"))["data"][0]
        n = int(row["value"])
        if not 0<=time.time()-int(row["timestamp"])<36*3600 or not 0<=n<=100:
            raise ValueError
        labels = ["Сильный страх","Страх","Нейтральное состояние","Жадность","Сильная жадность"]
        return f"Alternative.me · {n}/100 · {labels[sum(n>=x for x in (25,45,56,75))]}"
    except (ValueError,KeyError,IndexError,TypeError,RuntimeError):
        return "Недостаточно данных"
