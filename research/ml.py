"""Exploratory BTC comparison. Feature generation shares chronological research rules."""

import json
import sys
from pathlib import Path
import numpy as np
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from .run import Book, load
from src.strategies import Features


def compare(cache):
    bars, times, paid, last, valid, _ = load(cache, "BTC", 60)
    values = bars.to_numpy().tolist()
    dates = bars.index.strftime("%Y-%m-%d")
    engine = Features()
    X = []
    y = []
    samples = []
    years = []
    for j in range(len(values) - 2):
        f = engine.add(
            int(times[j]), values[j], 3600, float(last[j]) if valid[j] else None
        )
        if dates[j][:4] != dates[j + 2][:4]:
            continue
        if not f or not valid[j + 2] or times[j + 2] - times[j] != 7200:
            continue
        x = [
            f["rsi"] / 100,
            f["atr"] / f["close"],
            f["adx"] / 100,
            f["volume_ratio"],
            f["decisions"]["trend"],
            float(last[j]),
        ]
        bar = values[j + 2]
        X.append(x)
        y.append(int(bar[3] > bar[0]))
        years.append(int(dates[j + 2][:4]))
        samples.append((f, bar, float(paid[j + 2]), dates[j + 2]))
    X = np.asarray(X)
    y = np.asarray(y)
    years = np.asarray(years)
    results = {}
    for name, model in [
        ("logistic", make_pipeline(StandardScaler(), LogisticRegression())),
        (
            "forest",
            RandomForestClassifier(
                n_estimators=50, max_depth=3, random_state=413, n_jobs=1
            ),
        ),
        (
            "boosting",
            HistGradientBoostingClassifier(
                max_iter=50, max_leaf_nodes=7, random_state=413
            ),
        ),
    ]:
        annual = {}
        for year in (2023, 2024, 2025):
            model.fit(X[years < year], y[years < year])
            test = np.flatnonzero(years == year)
            proba = model.predict_proba(X[test])[:, 1]
            book = Book()
            for idx, p in zip(test, proba):
                f, bar, rate, date = samples[idx]
                book.tick(date, int(p > 0.55) - int(p < 0.45), f, bar, rate)
            stats = book.summary()
            stats.pop("daily")
            annual[year] = dict(
                metrics=stats,
                balanced_target="next execution bar close > open",
                brier=float(np.mean((proba - y[test]) ** 2)),
                accuracy=float(np.mean((proba > 0.5) == y[test])),
                majority=float(max(y[test].mean(), 1 - y[test].mean())),
            )
        results[name] = annual
    return results


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(
        json.dumps(compare(Path(sys.argv[1])), indent=2, allow_nan=False)
    )
