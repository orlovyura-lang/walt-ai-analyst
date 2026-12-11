import time
from .model_registry import public
from .strategies import BASE, VERSION

COMMANDS = (
    "strategies",
    "best",
    "active",
    "learning",
    "research",
    "ranking",
    "backtest",
    "performance",
    "errors",
    "regime",
)
LABELS = dict(
    trend="по тренду",
    ema_cross="пересечение EMA",
    rsi="разворот RSI",
    macd="моментум MACD",
    bollinger="полосы Боллинджера",
    support="поддержка/сопротивление",
    breakout="пробой",
    false_break="ложный пробой",
    volume="импульс объёма",
    vwap="возврат к VWAP",
    atr="импульс ATR",
    adx="фильтр ADX",
    multi_tf="подтверждение 4h",
    structure="структура рынка",
    sweep="снятие уровня",
    wyckoff_proxy="spring/upthrust (прокси)",
    funding="ставка funding",
    oi="открытый интерес",
    news_filter="новостной фильтр",
    adaptive="адаптивное правило",
    long="постоянный LONG",
    cash="без торговли",
)


def view(cmd, root):
    r = root.get("research_v4", {})
    books = r.get("books", {})
    ranking = public("strategy_ranking.json")
    fresh = 0 <= time.time() - r.get("observed", 0) < 7200 and not r.get("error")
    champion = r.get("champion") if fresh else None
    if cmd == "best":
        return (
            "Champion: " + LABELS[champion]
            if champion
            else "NO TRADE · нет свежего кандидата со всеми допусками: независимая история, 50 новых закрытий, текущий режим и риск."
        )
    if cmd == "research":
        return (
            "MIT OCW: транскрипт лекции П. Кемпторна о временных рядах. Lo et al.: формализация графических правил. "
            "Bailey et al.: риск выбора победителя среди множества тестов.\n"
            "https://github.com/orlovyura-lang/walt-ai-analyst/blob/main/docs/research.md"
        )
    if cmd == "strategies":
        return (
            "Версия "
            + VERSION
            + " · часовые кандидаты\n"
            + ", ".join(LABELS[n] for n in BASE + ("oi", "news_filter", "adaptive"))
        )
    if cmd in ("ranking", "backtest"):
        ordered = sorted(ranking.items(), key=lambda row: -row[1]["pnl"])
        return (
            "Независимый период 2025 · 1h · сумма USDT по отдельным портфелям\n"
            + "\n".join(
                f"{LABELS[n]}: {v['pnl']:+.2f}, DD до {v['worst_dd']:.1%}"
                for n, v in ordered
            )
            + "\nOI: отдельный тест BTC. Для исторических новостей недостаточно наблюдений."
        )
    if cmd == "performance":
        if not books:
            return "Эксперименты ещё не запущены."
        return "Экспериментальные портфели BTCUSDT · по 30 USDT\n" + "\n".join(
            f"{LABELS[n]}: {b['cash'] - 30:+.3f} USDT, {b['trades']} закрытий, DD {b['dd']:.1%}"
            for n, b in books.items()
        )
    if cmd == "errors":
        exits = {}
        for b in books.values():
            for k, n in b["reasons"].items():
                exits[k] = exits.get(k, 0) + n
        return (
            f"Закрытия по стопу: {exits.get('stop', 0)}, по цели: {exits.get('target', 0)}, "
            f"по времени: {exits.get('timeout', 0)}. Отменено окон: {r.get('invalidated', 0)}. "
            f"Движение против направления: {r.get('attribution', {}).get('wrong_direction', 0)}, "
            f"движение не покрыло расходы: {r.get('attribution', {}).get('costs_exceeded_move', 0)}. "
            f"Состояние источника: {r.get('error', 'ошибок не зарегистрировано')}."
        )
    if cmd == "regime":
        return f"BTCUSDT 1h · Binance · {r.get('regime', 'uncertain') if fresh else 'нет свежих данных'} · экстремальные признаки: {bool(r.get('drift'))}."
    if cmd == "active":
        now = time.time()
        rows = []
        for key, p in r.get("pending", {}).items():
            start = int(key)
            if start + 3600 <= now:
                continue
            directions = ", ".join(
                f"{LABELS[n]} {'LONG' if s == 1 else 'SHORT'}"
                for n, s in p["sides"].items()
            )
            rows.append(
                f"{'WAIT' if now < start else 'Активное окно'} · BTCUSDT 1h Binance · {p['regime']} · v{p['version']}\n"
                f"Открытие {time.strftime('%d.%m %H:%M', time.gmtime(start))} UTC, стоп 1 ATR ({p['features']['atr']:.4g}), "
                f"цель ≥2 ATR с поправкой на издержки, риск ≤1%. Ориентир {p['features']['close']:g} USDT, RSI {p['features']['rsi']:.1f}, объём ×{p['features']['volume_ratio']:.2f}. Качество: эксперимент; допуск в /best. Отмена при потере покрытия. Новости {p['news']['status']}.\n{directions}"
            )
        return (
            "\n".join(rows)
            if fresh and rows
            else "NO SIGNAL · свежих запланированных учебных сигналов нет."
        )
    models = r.get("models", [])
    return (
        f"Часовых наблюдений {r.get('observations', 0)}, закрытий {sum(b['trades'] for b in books.values())}. "
        f"Модель {models[-1]['version'] if models else 'ожидает данных'}. "
        "Плановая проверка раз в неделю при ≥50 новых закрытий. " + view("best", root)
    )


def digest(state, date, weekly=False):
    from datetime import timedelta

    r = state.get("research_v4", {})
    start = date - timedelta(days=6) if weekly else date
    dates = [
        (start + timedelta(days=i)).isoformat() for i in range((date - start).days + 1)
    ]
    totals = {n: [0, 0.0] for n in LABELS if n not in ("long", "cash")}
    for d in dates:
        for name, (count, pnl, _) in r.get("daily", {}).get(d, {}).items():
            totals[name][0] += count
            totals[name][1] += pnl
    tested = [n for n in totals if totals[n][0] >= 10]
    extremes = "Недостаточно наблюдений для сравнения."
    if tested:
        order = sorted(tested, key=lambda n: totals[n][1] / totals[n][0])
        extremes = f"Средний чистый результат (≥10 закрытий): лучший {LABELS[order[-1]]}, худший {LABELS[order[0]]}."
    samples = sum(r.get("daily_observations", {}).get(d, 0) for d in dates)
    lines = [
        f"Новых часовых наблюдений {samples}. Эксперименты · закрытия / PnL USDT:",
        *[f"{LABELS[n]}: {count} / {pnl:+.3f}" for n, (count, pnl) in totals.items()],
        extremes,
        view("regime", state),
        view("learning", state),
        view("errors", state),
    ]
    return "\n".join(lines)
