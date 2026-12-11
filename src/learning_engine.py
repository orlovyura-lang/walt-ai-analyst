from .strategies import BASE


def fit(cells):
    """Regime-specific empirical mean, shrunk toward zero by 50 pseudo-observations."""
    model = {}
    for regime, stats in cells.items():
        scores = {
            name: pnl / (count + 50)
            for name, (count, pnl) in stats.items()
            if name in BASE and count >= 100
        }
        if scores:
            best = max(scores, key=scores.get)
            if scores[best] > 0:
                model[regime] = best
    return model
