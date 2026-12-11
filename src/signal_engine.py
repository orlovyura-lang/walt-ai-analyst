"""Precommit intents before the execution hour. Resolve each closed hour at most once."""

from datetime import datetime, timezone
import copy
import http.client
import json
import math
from .config import CONFIG
from .model_registry import public, update
from .news_intelligence import context
from .security import fetch
from .strategies import BASE, Features, VERSION
from .strategy_selector import select
from .strategy_evaluator import CFG, execute
from .live import capacity

STEP = 3600
SOURCE = "Binance USD-M BTCUSDT 1h"


def tape(now):
    endpoint = "https://fapi.binance.com/fapi/v1/"
    raw = json.loads(fetch(endpoint + "klines?symbol=BTCUSDT&interval=1h&limit=220"))
    rows = [
        (int(r[0]) // 1000, tuple(map(float, r[1:6])))
        for r in raw
        if int(r[6]) / 1000 < now
    ]
    if (
        len(rows) < 101
        or not 0 <= now - rows[-1][0] - STEP < STEP
        or any(b[0] - a[0] != STEP for a, b in zip(rows, rows[1:]))
    ):
        raise ValueError("Разрыв или задержка свечей")
    for t, (o, h, l, c, v) in rows:
        if (
            t % STEP
            or not all(map(math.isfinite, (o, h, l, c, v)))
            or not 0 < l <= min(o, c) <= max(o, c) <= h
            or v < 0
        ):
            raise ValueError("Невалидная свеча")
    rates = json.loads(fetch(endpoint + "fundingRate?symbol=BTCUSDT&limit=100"))
    rates = {
        int(r["fundingTime"]) // 60000 * 60: float(r["fundingRate"])
        for r in rates
        if r["symbol"] == "BTCUSDT"
    }
    if (
        not rates
        or not all(map(math.isfinite, rates.values()))
        or not 0 <= now - max(rates) < 9 * STEP
    ):
        raise ValueError("Funding недоступен")
    return rows, rates


def empty_book():
    return dict(
        cash=30.0,
        opening=30.0,
        day="",
        peak=30.0,
        dd=0.0,
        trades=0,
        wins=0,
        fees=0.0,
        funding=0.0,
        cells={},
        last=[],
        reasons={},
    )


def settle(root, r, t, bar, rate, now):
    ticket = r["pending"].pop(str(t))
    date = datetime.fromtimestamp(t, timezone.utc).date().isoformat()
    attribution = r.setdefault("adaptive_versions", {})
    for name, side in ticket["sides"].items():
        b = r["books"].setdefault(name, empty_book())
        if b["day"] != date:
            b.update(day=date, opening=b["cash"])
        event = execute(
            b["cash"],
            b["opening"],
            side,
            ticket["features"],
            bar,
            rate,
            net_target=True,
        )
        if not event:
            continue
        pnl = event["pnl"]
        b["cash"] += pnl
        b["peak"] = max(b["peak"], b["cash"])
        b["dd"] = max(b["dd"], 1 - b["cash"] / b["peak"])
        b["trades"] += 1
        b["wins"] += pnl > 0
        b["fees"] += event["fee"]
        b["funding"] += event["funding"]
        if name == "adaptive":
            v = attribution.setdefault(ticket["version"], empty_book())
            v["trades"] += 1
            v["cash"] += pnl
            v["peak"] = max(v["cash"], v["peak"])
            v["dd"] = max(v["dd"], 1 - v["cash"] / v["peak"])
            v["last"] = (v["last"] + [pnl])[-30:]
            pair = v["cells"].setdefault(ticket["regime"], [0, 0.0])
            pair[0] += 1
            pair[1] += pnl
        cell = b["cells"].setdefault(ticket["regime"], [0, 0.0])
        cell[0] += 1
        cell[1] += pnl
        b["last"] = (b["last"] + [pnl])[-30:]
        reason = event["reason"]
        b["reasons"][reason] = b["reasons"].get(reason, 0) + 1
        local_day = datetime.fromtimestamp(t + STEP, now.tzinfo).date().isoformat()
        daily = r.setdefault("daily", {}).setdefault(local_day, {})
        stats = daily.setdefault(name, [0, 0.0, 0])
        stats[0] += 1
        stats[1] += pnl
        stats[2] += pnl > 0
        gross = event["qty"] * side * (event["exit"] - event["entry"])
        assessment = (
            "wrong_direction"
            if gross < 0
            else "costs_exceeded_move"
            if pnl <= 0
            else "funding_only"
            if gross == 0
            else "positive_net_move"
        )
        attribution_counts = r.setdefault("attribution", {})
        attribution_counts[assessment] = attribution_counts.get(assessment, 0) + 1
        record = dict(
            gross=gross,
            assessment=assessment,
            **event,
            symbol="BTCUSDT",
            source=SOURCE,
            status="CLOSED",
            strategy=name,
            version=ticket["version"] if name == "adaptive" else VERSION,
            regime=ticket["regime"],
            formed=ticket["formed"],
            entry_time=t,
            time=t + STEP,
            features=ticket["features"],
            news=ticket["news"],
            balance=b["cash"],
            drawdown=b["dd"],
        )
        root.setdefault("_experiment_log", []).append(record)
    # Independent capital and independent settlement for a previously approved main intent.
    champion = ticket.get("main")
    if champion:
        trade = execute(
            ticket["capital"],
            ticket["opening"],
            ticket["sides"][champion],
            ticket["features"],
            bar,
            rate,
            net_target=True,
            limits=ticket["limits"],
        )
        if trade:
            cost = CFG["fee"] + CFG["slippage"]
            entry = trade["entry"]
            reward = abs(trade["target"] - entry) - (entry + trade["target"]) * cost
            risk = abs(trade["stop"] - entry) + (entry + trade["stop"]) * cost
            if reward / risk < CONFIG["simulation"]["reward"]:
                r["last_status"] = "INVALIDATED"
                return
            key = f"adaptive-BTC-{t}"
            e = dict(
                id=key,
                position=key,
                symbol="BTC",
                time=t + STEP,
                strategy=champion,
                gross=trade["qty"] * trade["side"] * (trade["exit"] - trade["entry"]),
                **trade,
            )
            if not any(row["id"] == key for row in root.get("events", [])):
                root.setdefault("events", []).append(e)
    r["last_status"] = "CLOSED"


def tick(root, rows, rates, now, allow_main):
    t = rows[-1][0]
    r = root.setdefault("research_v4", {})
    r.setdefault(
        "books", {n: empty_book() for n in BASE + ("adaptive", "oi", "news_filter")}
    )
    pending = r.setdefault("pending", {})
    if r.get("timestamp") == t:
        return
    by_time = dict(rows)
    for key in sorted(list(pending), key=int):
        start = int(key)
        if start > t:
            continue
        before = [ts for ts in rates if ts < start]
        if start not in by_time or not before or start - max(before) > 8 * STEP:
            r["last_status"] = "INVALIDATED"
            r["invalidated"] = r.get("invalidated", 0) + 1
            root.setdefault("_experiment_log", []).append(
                dict(
                    status="INVALIDATED",
                    time=int(now.timestamp()),
                    planned_start=start,
                    reason="missing_candle_or_funding",
                    ticket=pending[key],
                )
            )
            del pending[key]
            continue
        rate = sum(v for ts, v in rates.items() if start <= ts < start + STEP)
        settle(root, r, start, by_time[start], rate, now)
    daily = r.setdefault("daily", {})
    for day in sorted(daily)[:-40]:
        del daily[day]
    today = now.date().isoformat()
    obs = r.setdefault("daily_observations", {})
    obs[today] = obs.get(today, 0) + 1
    for day in sorted(obs)[:-40]:
        del obs[day]
    model = update(r, t)
    eng = Features()
    for ts, bar in rows:
        old = [k for k in rates if k < ts]
        f = eng.add(ts, bar, STEP, rates[max(old)] if old else None)
    if not f:
        return
    sides = f.pop("decisions")
    sides = {n: sides[n] for n in BASE}
    sides["adaptive"] = sides.get(model["mapping"].get(f["regime"]), 0)
    news = context(
        root.get("translation_cache", {}).get("news_observations", []), now.timestamp()
    )
    sides["news_filter"] = sides["trend"] if news["status"] == "observed" else 0
    oi = r.get("oi")
    sides["oi"] = 0
    if oi and 0 <= now.timestamp() - oi["time"] < STEP and oi.get("growth", 0) > 0.02:
        sides["oi"] = sides["trend"]
    low, high = public("regime_stress.json")["train_band"]
    drift = not (
        low[0] <= f["atr"] / f["close"] <= high[0]
        and low[1] <= f["volume_ratio"] <= high[1]
    )
    regime = "news_stress" if news["status"] == "news_stress" else f["regime"]
    ranking = {
        n: v
        for n, v in public("net_target_ranking.json").items()
        if public("strategy_ranking.json").get(n, {}).get("admitted")
    }
    comparable = {
        **r["books"],
        "adaptive": r.get("adaptive_versions", {}).get(model["version"], {}),
    }
    champion = select(ranking, comparable, regime, r.get("champion"), blocked=drift)
    r.update(
        timestamp=t,
        observed=int(now.timestamp()),
        regime=regime,
        drift=drift,
        champion=champion,
        last_status="WAIT",
        observations=r.get("observations", 0) + 1,
    )
    target = t + 2 * STEP
    if target <= now.timestamp() or not any(sides.values()):
        r["last_status"] = "NO SIGNAL"
        return
    ticket = dict(
        formed=int(now.timestamp()),
        features=f,
        sides={n: s for n, s in sides.items() if s},
        version=model["version"],
        regime=regime,
        news=news,
    )
    # Main admission is stricter than shadow admission. Never exceed a tighter user risk cap.
    cfg = CONFIG["simulation"]
    if (
        allow_main
        and champion in ticket["sides"]
        and not root.get("position")
        and not root.get("paused")
        and CONFIG["paper"]["strategy"] == "off"
        and CONFIG.get("research", {}).get("auto_select", False)
        and min(cfg["risk"], cfg["aggregate_risk"], cfg["daily_loss"]) > 0
        and cfg["reward"] <= 2
        and cfg["fee"] <= 0.0005
        and cfg["slippage"] <= 0.0003
        and root.get("limit_day") != now.date().isoformat()
    ):
        cash, remaining = capacity(root, now)
        # Lock only one main intent; reset opening on local calendar rollover.
        if remaining > 0 and not any(p.get("main") for p in pending.values()):
            ticket.update(
                main=champion,
                capital=cash,
                opening=(cash - remaining) / 0.98,
                limits=dict(
                    remaining=remaining,
                    risk=cfg["risk"],
                    aggregate_risk=cfg["aggregate_risk"],
                ),
            )
    pending[str(target)] = ticket


def poll(root, now, allow_main):
    r = root.setdefault("research_v4", {})
    for key, p in r.get("pending", {}).items():
        if now.timestamp() < int(key) and (
            not allow_main or CONFIG["paper"]["strategy"] != "off"
        ):
            p.pop("main", None)
    if r.get("timestamp") == int(now.timestamp()) // STEP * STEP - STEP:
        return
    try:
        rows, rates = tape(now.timestamp())
        # Publish one complete research transition. A failed data/model read must
        # not consume outstanding tickets or partially settle a strategy book.
        staged = {
            **root,
            "research_v4": copy.deepcopy(r),
            "events": list(root.get("events", [])),
            "_experiment_log": list(root.get("_experiment_log", [])),
        }
        work = staged["research_v4"]
        try:
            oi = json.loads(
                fetch("https://fapi.binance.com/fapi/v1/openInterest?symbol=BTCUSDT")
            )
            value = float(oi["openInterest"])
            stamp = int(oi["time"]) / 1000
            if (
                math.isfinite(value)
                and value > 0
                and 0 <= now.timestamp() - stamp < 180
            ):
                old = work.get("oi", {})
                growth = (
                    value / old["value"] - 1
                    if old and 0.75 * STEP <= stamp - old["time"] <= 1.25 * STEP
                    else 0
                )
                work["oi"] = dict(value=value, time=stamp, growth=growth)
        except (RuntimeError, ValueError, TypeError, KeyError):
            pass
        tick(staged, rows, rates, now, allow_main)
        work.pop("error", None)
        root.update(
            {key: staged[key] for key in ("research_v4", "events", "_experiment_log")}
        )
    except (
        RuntimeError,
        ValueError,
        IndexError,
        TypeError,
        KeyError,
        OSError,
        http.client.HTTPException,
    ):
        r.update(error="Недостаточно данных Binance", last_status="NO SIGNAL")
