"""Public point-in-time event subset. Only explicit dated release times qualify."""

import json, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import unescape
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from .run import Book, load
from src.strategies import Features

CALENDAR = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"


def read(url):
    with urlopen(
        Request(url, headers={"User-Agent": "WaltResearch/1.0"}), timeout=20
    ) as r:
        return r.read().decode()


def extract(path):
    url = "https://www.federalreserve.gov" + path
    body = " ".join(unescape(re.sub("<[^>]+>", " ", read(url))).split())
    when = re.search(
        r"For release at (\d{1,2}):(\d\d) ([ap])\.m\. (EDT|EST)", body, re.I
    )
    if not when or "Federal Reserve issues FOMC statement" not in body:
        return None
    d = datetime.strptime(path[-13:-5], "%Y%m%d")
    t = d.replace(
        hour=int(when[1]) % 12 + 12 * (when[3].lower() == "p"),
        minute=int(when[2]),
        tzinfo=ZoneInfo("America/New_York"),
    )
    return dict(
        published=int(t.timestamp()),
        local=t.isoformat(),
        url=url,
        source="Federal Reserve",
        category="FOMC",
    )


def evaluate(cache, events):
    bars, times, paid, last, valid, _ = load(cache, "BTC", 60)
    timestamps = [r["published"] for r in events]
    engine = Features()
    books = {}
    pending = []
    for j, (t, bar) in enumerate(zip(times, bars.to_numpy().tolist())):
        date = bars.index[j].strftime("%Y-%m-%d")
        book = (
            books.setdefault(date[:4], Book())
            if date[:4] not in books
            else books[date[:4]]
        )
        if len(pending) == 2:
            f, side = pending.pop(0)
            if f and valid[j]:
                book.tick(date, side, f, bar, float(paid[j]))
        f = engine.add(int(t), bar, 3600, float(last[j]) if valid[j] else None)
        stress = any(0 <= t + 3600 - s < 86400 for s in timestamps)
        pending.append((f, f["decisions"]["trend"] if f and not stress else 0))
    return {
        y: {k: v for k, v in b.summary().items() if k != "daily"}
        for y, b in books.items()
    }


if __name__ == "__main__":
    calendar = read(CALENDAR)
    paths = sorted(
        set(
            re.findall(
                r"/newsevents/pressreleases/monetary202[1-5]\d{4}a\.htm", calendar
            )
        )
    )
    with ThreadPoolExecutor(4) as pool:
        events = [r for r in pool.map(extract, paths) if r]
    if not events:
        raise RuntimeError("No verifiable FOMC timestamps")
    result = dict(
        events=events,
        metrics=evaluate(Path(sys.argv[1]), events),
        historical_gate=False,
        limitation="Только опубликованные заявления FOMC. Охват зависит от дат в доступной версии календаря.",
    )
    Path(sys.argv[2]).write_text(json.dumps(result, indent=2, ensure_ascii=False))
