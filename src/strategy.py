def decisions(i, previous):
    price = i["close"]
    trend = int(price > i["ema50"] > i["ema200"]) - int(price < i["ema50"] < i["ema200"])
    spread = i["ema20"] - i["ema50"]
    cross = int(spread > 0 >= previous) - int(spread < 0 <= previous)
    reversal = int(price < i["lower"] and i["rsi"] < 30) - int(price > i["upper"] and i["rsi"] > 70)
    breakout = int(price > i["resistance"]) - int(price < i["support"])
    return dict(trend=trend, ema=cross, mean=reversal, breakout=breakout,
                combined=trend if trend == breakout and i["volume_ratio"] > 1 else 0)
