"""Read-only projections and bounded public-source collection for the terminal."""

import csv
import json
import math
import re
from .reading import reading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from .config import CONFIG
from .live import net
from .security import fetch

CALENDAR = "https://www.bls.gov/schedule/news_release/bls.ics"
PAPERS = "https://export.arxiv.org/api/query?search_query=cat:q-fin.TR&sortBy=submittedDate&sortOrder=descending&max_results=3"


def calendar(raw, now):
    found = set()
    for block in raw.replace("\r\n ", "").split("BEGIN:VEVENT")[1:]:
        stamp = re.search(
            r"^DTSTART;TZID=(?:US-Eastern|America/New_York):(\d{8}T\d{6})", block, re.M
        )
        title = re.search(r"^SUMMARY:(.+)", block, re.M)
        if stamp and title:
            dt = datetime.strptime(stamp[1], "%Y%m%dT%H%M%S").replace(
                tzinfo=ZoneInfo("America/New_York")
            )
            if now <= dt <= now + timedelta(days=30):
                found.add(
                    (dt.astimezone(timezone.utc).isoformat(), title[1].strip()[:180])
                )
    return sorted(found)[:20]


def papers(raw):
    root = ElementTree.fromstring(raw)
    out = []
    for item in root.findall("{*}entry"):
        link = item.findtext("{*}id", "").replace("http://", "https://")
        if not re.fullmatch(r"https://arxiv.org/abs/[\w./-]+", link):
            continue

        def content(key):
            return " ".join((item.findtext("{*}" + key) or "").split())

        out.append(
            dict(
                link=link,
                title=content("title")[:250],
                published=content("published"),
                author=", ".join(
                    e.text or "" for e in item.findall("{*}author/{*}name")
                )[:200],
                abstract=content("summary")[:1800],
            )
        )
    return out


def gold(raw):
    q = json.loads(raw)
    stamp = datetime.fromisoformat(q["updatedAt"].replace("Z", "+00:00"))
    if (
        q["symbol"] != "XAU"
        or q["currency"] != "USD"
        or not math.isfinite(q["price"])
        or q["price"] <= 0
        or not stamp.utcoffset() == timedelta()
    ):
        raise ValueError("Invalid XAU observation")
    return dict(price=q["price"], time=stamp.isoformat(), source="Gold API · XAU/USD")


def refresh(state, now):
    cache = state.setdefault("terminal_v5", {})
    if cache.get("day") != now.date().isoformat():
        cache["day"] = now.date().isoformat()
        cache["reading"] = reading(cache.get("reading", []), now)

        def macro():
            rows = {}
            for key in ("DGS10", "DTWEXBGS", "DFF", "CPIAUCSL"):
                try:
                    raw = fetch(
                        "https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + key,
                        retry=False,
                    )
                    data = [
                        r
                        for r in csv.DictReader(raw.decode().splitlines())
                        if r.get(key) not in ("", ".")
                    ]
                    r = data[-1]
                    rows[key] = [next(iter(r.values())), float(r[key])]
                except (RuntimeError, ValueError, IndexError, KeyError):
                    continue
            return rows

        for key, reader in (
            ("calendar", lambda: calendar(fetch(CALENDAR, retry=False).decode(), now)),
            ("papers", lambda: papers(fetch(PAPERS, retry=False))),
            ("macro", macro),
        ):
            try:
                value = reader()
                if key == "papers":
                    keep = {r["link"]: r for r in cache.get("papers", [])}
                    keep.update({r["link"]: r for r in value})
                    value = sorted(
                        keep.values(), key=lambda r: r["published"], reverse=True
                    )[:30]
                cache[key] = value
                cache[key + "_checked"] = now.isoformat()
            except (RuntimeError, ValueError, ElementTree.ParseError):
                pass
    try:
        observation = gold(fetch("https://api.gold-api.com/price/XAU", retry=False))
        if datetime.fromisoformat(observation["time"]) <= now:
            cache["gold"] = observation
            daily = dict(cache.get("gold_days", []))
            daily[observation["time"][:10]] = observation["price"]
            cache["gold_days"] = sorted(daily.items())[-365:]
    except (RuntimeError, KeyError, ValueError, TypeError):
        pass


def projection(state, now):
    zone = ZoneInfo(CONFIG["timezone"])
    cash = start = CONFIG["simulation"]["balance"]
    seen = set()
    daily = defaultdict(float)
    for e in sorted(state.get("events", []), key=lambda e: e["time"]):
        if e["id"] in seen or e["time"] > now.timestamp():
            continue
        seen.add(e["id"])
        value = net(e)
        cash += value
        daily[datetime.fromtimestamp(e["time"], zone).date().isoformat()] += value
    today = now.astimezone(zone).date()

    def since(d):
        return sum(v for k, v in daily.items() if k >= d.isoformat())

    history = list(daily.items())[-365:]
    cache = state.get("terminal_v5", {})
    position = state.get("position")
    from .model_registry import public
    from .research_views import LABELS

    rankings = public("strategy_ranking.json")
    strategies = sorted(
        ((LABELS.get(n, n), s["pnl"]) for n, s in rankings.items()),
        key=lambda pair: -pair[1],
    )
    return dict(
        strategies=strategies,
        start=start,
        balance=cash,
        timezone=CONFIG["timezone"],
        daily=history,
        opening=cash - sum(v for _, v in history),
        day=since(today),
        week=since(today - timedelta(days=today.weekday())),
        month=since(today.replace(day=1)),
        position=position,
        experiments=sum(
            x["trades"] for x in state.get("research_v4", {}).get("books", {}).values()
        ),
        news=state.get("translation_cache", {}).get("news_observations", [])[:8],
        **{k: v for k, v in cache.items() if k != "papers"},
        papers=cache.get("papers", [])[:5],
    )


def category(message):
    """Classify scheduled events only. Direct replies are always delivered."""
    for name, prefixes in (
        ("reports", ("Обзор ·", "День ·", "Неделя ·", "Месяц ·")),
        ("news", ("Важные новости\n",)),
        ("calendar", ("Календарь BLS ·",)),
        ("signals", ("WAIT ·", "INVALIDATED ·")),
        ("positions", ("CLOSED ·", "Закрыта ", "Открыта ")),
        ("strategy", ("Champion ·",)),
        ("model", ("Модель ·",)),
        ("sources", ("Источник ·", "Сопровождение позиции отложено")),
    ):
        if message.startswith(prefixes):
            return name
    return None
