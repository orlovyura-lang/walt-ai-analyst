from .strategies import BASE


def historical_gate(years, btc, lower, stress):
    if any(
        y["trades"] < 100
        or y["pnl"] <= 0
        or y["positive"] <= y["instruments"] / 2
        or y["worst_dd"] > 0.10
        for y in years
    ):
        return False
    return btc > 0 and lower is not None and lower > 0 and stress > 0


def select(ranking, books, regime, current=None, blocked=False):
    if blocked or regime in ("uncertain", "news_stress"):
        return None
    eligible = {}
    for name in BASE + ("adaptive",):
        evidence = ranking.get(name, {})
        b = books.get(name, {})
        local = b.get("cells", {}).get(regime, [0, 0])
        if (
            evidence.get("admitted")
            and b.get("trades", 0) >= 50
            and b.get("cash", 0) > 30
            and b.get("dd", 1) <= 0.10
            and local[0] >= 10
            and local[1] > 0
            and sum(b.get("last", [])) > 0
        ):
            eligible[name] = evidence["lower"]
    if current in eligible:
        return current
    return max(eligible, key=eligible.get, default=None)
