"""Unit settlement shared by retrospective and prospective portfolios."""

from .risk import quantity

CFG = dict(risk=0.01, aggregate_risk=0.01, fee=0.0005, slippage=0.0004)


def execute(
    cash,
    opening,
    side,
    features,
    bar,
    rate,
    cost_scale=1.0,
    atr_scale=1.0,
    net_target=False,
    limits=None,
):
    o, h, l, c, volume = bar
    distance = features["atr"] * atr_scale
    if (
        volume <= 0
        or not side
        or distance <= 0
        or not 0 < distance < o / 2
        or rate is None
    ):
        return None
    cfg = {
        **CFG,
        "fee": CFG["fee"] * cost_scale,
        "slippage": CFG["slippage"] * cost_scale,
    }
    remaining = cash - 0.98 * opening
    if limits:
        cfg["risk"] = min(cfg["risk"], limits["risk"])
        cfg["aggregate_risk"] = min(cfg["aggregate_risk"], limits["aggregate_risk"])
        remaining = min(remaining, limits["remaining"])
    qty = min(
        quantity(cash, o, distance, remaining, cfg),
        0.001 * features["quote"] / o,
        0.001 * volume,
    )
    if qty * o < 5:
        return None
    target_distance = 2 * distance
    if net_target:
        costs = cfg["fee"] + cfg["slippage"]
        target_distance = (2 * distance + 3 * (2 * o + distance) * costs) / (1 - costs)
    stop, target = o - side * distance, o + side * target_distance
    if target <= 0:
        return None
    if (side == 1 and l <= stop) or (side == -1 and h >= stop):
        price, reason = stop, "stop"
    elif (side == 1 and h >= target) or (side == -1 and l <= target):
        price, reason = target, "target"
    else:
        price, reason = c, "timeout"
    turnover = qty * (o + price)
    fee, slip = turnover * cfg["fee"], turnover * cfg["slippage"]
    funding = qty * o * side * rate
    pnl = qty * side * (price - o) - fee - slip - funding
    return dict(
        pnl=pnl,
        fee=fee,
        slippage=slip,
        funding=funding,
        qty=qty,
        entry=o,
        exit=price,
        stop=stop,
        target=target,
        side=side,
        reason=reason,
    )
