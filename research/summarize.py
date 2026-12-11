"""Aggregate completed public checkpoints; private state is never an input."""

import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .data import SYMBOLS
from src.strategies import NAMES, VERSION
from src.strategy_selector import historical_gate


def write(root, name, obj):
    (root / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


def daily_portfolio(items):
    return (
        pd.concat([pd.Series(b["daily"], dtype=float) for b in items], axis=1)
        .fillna(0)
        .sort_index()
        .sum(axis=1)
    )


def bootstrap(series):
    a = series.to_numpy()
    if len(a) < 90:
        return None
    rng = np.random.default_rng(413)
    groups = int(np.ceil(len(a) / 7))
    indexes = rng.integers(0, len(a), size=(8192, groups, 1))
    blocks = a[(indexes + np.arange(7)) % len(a)].reshape(8192, -1)[:, : len(a)]
    return float(np.quantile(blocks.mean(axis=1), 0.05 / len(NAMES)))


def main(cache, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out.mkdir(exist_ok=True)
    data = {s: json.loads((cache / f"{s}-60.json").read_text()) for s in SYMBOLS}
    coverage = {s: d["coverage"] for s, d in data.items()}
    detailed = {}
    ranking = {}
    stress = {s: d["events"] for s, d in data.items()}
    for name in NAMES:
        yearly = {}
        for year in ("2021", "2022", "2023", "2024", "2025"):
            rec = {
                s: d["years"][year][name]
                for s, d in data.items()
                if year in d["years"] and d["years"][year][name]["daily"]
            }
            books = list(rec.values())
            yearly[year] = dict(
                trades=sum(b["trades"] for b in books),
                pnl=sum(b["pnl"] for b in books),
                positive=sum(b["pnl"] > 0 for b in books),
                instruments=len(books),
                worst_dd=max(b["drawdown"] for b in books),
            )
            if year == "2025":
                daily = daily_portfolio(books)
                lower = bootstrap(daily)
                quarters = daily.groupby(
                    pd.to_datetime(daily.index).to_period("Q")
                ).sum()
                doubled = sum(
                    d["stresses"]["double_cost"][name]
                    for d in data.values()
                    if d["stresses"]
                )
                wide = sum(
                    d["stresses"]["wide_stop"][name]
                    for d in data.values()
                    if d["stresses"]
                )
                for b in rec.values():
                    b.pop("daily", None)
        gate = historical_gate(
            [yearly[y] for y in ("2023", "2024", "2025")],
            rec["BTC"]["pnl"],
            lower,
            doubled,
        )
        ranking[name] = dict(
            **yearly["2025"],
            lower=lower,
            admitted=bool(gate and name not in ("long", "cash")),
            double_cost=doubled,
            wide_stop=wide,
            quarters={str(k): v for k, v in quarters.items()},
        )
        detailed[name] = dict(years=yearly, independent=rec)
        if name in ("trend", "adaptive", "long", "cash"):
            initial = 30 * len(books)
            equity = initial + daily.cumsum()
            peak = equity.cummax().clip(lower=initial)
            plt.figure(1)
            plt.plot(
                pd.to_datetime(daily.index), 100 * (equity / initial - 1), label=name
            )
            plt.figure(2)
            plt.plot(pd.to_datetime(daily.index), 100 * (equity / peak - 1), label=name)
    for i, filename, title in (
        (1, "return.png", "Net return (%)"),
        (2, "drawdown.png", "Drawdown (%)"),
    ):
        plt.figure(i)
        plt.title(f"USD-M 1h | 2025 | {title}")
        plt.legend()
        plt.grid(alpha=0.2)
        plt.gcf().autofmt_xdate()
        plt.tight_layout()
        plt.savefig(out / filename, dpi=130)
        plt.close()
    write(out, "strategy_ranking.json", ranking)
    write(
        out,
        "backtest_summary.json",
        dict(
            version=VERSION,
            venue="Binance USD-M USDT linear perpetual",
            quote="USDT",
            timestamp="bar open, UTC",
            coverage=coverage,
            metrics=detailed,
            regime_direction_proxy={s: d["regime_accuracy"] for s, d in data.items()},
        ),
    )
    write(out, "stress_tests.json", stress)
    write(out, "model_registry.json", {s: d["model_versions"] for s, d in data.items()})
    frames = {}
    for x in sorted(cache.glob("BTC-*.json")):
        r = json.loads(x.read_text())
        frames[r["minutes"]] = {
            k: round(v["pnl"], 6) for k, v in r["years"]["2025"].items()
        }
    write(out, "timeframes.json", frames)
    text = [
        "# Независимый тест 2025",
        "",
        f"Binance USD-M. Основное сравнение по 1h; PnL — сумма USDT по отдельным портфелям по 30. Инструментов с данными в финале: {ranking['cash']['instruments']}. Пополнений нет. FTT учитывается только в доступный период.",
        "",
        "|Правило|Сделок|PnL, USDT|Прибыльных инструментов|Худшая просадка|PnL ×2 издержки|Допуск истории|",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for k, v in sorted(ranking.items(), key=lambda x: -x[1]["pnl"]):
        text.append(
            f"|{k}|{v['trades']}|{v['pnl']:.2f}|{v['positive']}|{v['worst_dd']:.1%}|{v['double_cost']:.2f}|{'да' if v['admitted'] else 'нет'}|"
        )
    text += [
        "",
        "![Доходность](return.png)",
        "![Просадка](drawdown.png)",
        "",
        "Поля fees, slippage_spread и funding позволяют разложить результат на валовое движение цены и издержки. exits показывает частоту срабатывания стопа, цели и выхода по времени. Слабый чистый результат при большом обороте — наблюдение; отдельная причинная роль каждой гипотезы не доказана.",
        "",
        "[Подробные метрики и режимы](backtest_summary.json) · [Недели для bootstrap, кварталы и чувствительность](strategy_ranking.json) · [Окна событий](stress_tests.json) · [BTC на шести частотах](timeframes.json)",
    ]
    (out / "research_summary.md").write_text("\n".join(text) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cache", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    main(a.cache, a.out)
