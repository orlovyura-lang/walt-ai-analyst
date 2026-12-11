"""Cross-section, event-window attribution and independent sub-studies."""

from pathlib import Path
import json
import sys
from .data import SYMBOLS


def enrich(cache, out):
    def read(name):
        return json.loads((out / name).read_text())

    checkpoints = {s: json.loads((cache / f"{s}-60.json").read_text()) for s in SYMBOLS}
    stress = read("regime_stress.json")["descriptive"]
    windows = {}
    for condition, bounds in stress.items():
        first = bounds.get("first", bounds.get("start", bounds.get("date")))
        last = bounds.get("last", bounds.get("end", first))
        pnl = {}
        for d in checkpoints.values():
            for books in d["years"].values():
                for name, b in books.items():
                    value = sum(
                        net for day, net in b["daily"].items() if first <= day <= last
                    )
                    pnl[name] = pnl.get(name, 0) + value
        windows[condition] = {"first": first, "last": last, "pnl": pnl}
    (out / "stress_portfolios.json").write_text(json.dumps(windows, indent=2))
    names = read("strategy_ranking.json")
    details = read("backtest_summary.json")
    oi = read("open_interest.json")["metrics"]
    fomc = read("fomc_subset.json")
    text = [
        "",
        "## Дополнительные выборки",
        "",
        "|Правило / модель|Рынок 2025|Закрытия|PnL, USDT|",
        "|---|---|---:|---:|",
        f"|Рост OI + trend|BTC 1h|{oi['trades']}|{oi['pnl']:.3f}|",
        f"|Trend с паузой после FOMC|BTC 1h|{fomc['metrics']['2025']['trades']}|{fomc['metrics']['2025']['pnl']:.3f}|",
    ]
    for n, r in read("ml_benchmark.json").items():
        b = r["2025"]["metrics"]
        text.append(f"|{n}|BTC 1h|{b['trades']}|{b['pnl']:.3f}|")
    text += [
        "",
        "Широкий новостной фильтр имеет только проспективный журнал. FOMC — узкая историческая проверка. Предупреждения о ликвидациях и сделки из новостных заголовков в архив не добавлялись.",
        "",
        "## Наблюдаемые причины результата",
        "",
    ]
    for n in ("trend", "adaptive", "funding"):
        books = details["metrics"][n]["independent"].values()
        fees = sum(b["fees"] for b in books)
        slip = sum(b["slippage_spread"] for b in books)
        fund = sum(b["funding"] for b in books)
        net = names[n]["pnl"]
        text.append(
            f"- {n}: до издержек {net + fees + slip + fund:+.2f}; комиссии {fees:.2f}, спред и проскальзывание {slip:.2f}, чистый funding {fund:+.2f}; итог {net:+.2f} USDT."
        )
    text += [
        "",
        "## Режимы на независимых данных",
        "",
        "Прибыль/закрытие по наблюдавшемуся режиму, 1h, только кандидаты с ≥100 сделками в режиме. Крайние ранги описательные и не являются допуском.",
        "",
        "|Режим|Лучший средний PnL|Худший средний PnL|",
        "|---|---|---|",
    ]
    for regime in ("up", "down", "range", "low_vol", "high_vol"):
        scores = {}
        for n, r in details["metrics"].items():
            if n in ("cash", "long"):
                continue
            entries = [
                b["regimes"].get(regime, [0, 0]) for b in r["independent"].values()
            ]
            count = sum(v[0] for v in entries)
            if count >= 100:
                scores[n] = sum(v[1] for v in entries) / count
        if scores:
            best = max(scores, key=scores.get)
            worst = min(scores, key=scores.get)
            text.append(
                f"|{regime}|{best}: {scores[best]:+.4f}|{worst}: {scores[worst]:+.4f}|"
            )
    accuracy = details["regime_direction_proxy"]["BTC"]
    text += [
        "",
        "BTC: совпадение исходной метки с ретроспективной категорией изменения цены к закрытию бара исполнения (порог один ATR): "
        + ", ".join(
            f"{rg} {hit}/{total} ({hit / total:.1%})"
            for rg, (total, hit) in accuracy.items()
        )
        + ". Это прокси будущего направления. Для волатильности и новостного стресса независимой истинной разметки нет.",
        "",
        "[Событийные стресс-PnL](stress_portfolios.json) · [Модели ML](ml_benchmark.json) · [OI](open_interest.json) · [40 заявлений ФРС](fomc_subset.json) · [Модель исполнения с чистым 2:1](net_target_ranking.json)",
    ]
    p = out / "research_summary.md"
    base = p.read_text().split("\n## Дополнительные выборки")[0]
    p.write_text(base.rstrip() + "\n" + "\n".join(text) + "\n")


if __name__ == "__main__":
    enrich(Path(sys.argv[1]), Path(sys.argv[2]))
