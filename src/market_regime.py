def regime(close, fast, slow, atr, recent, baseline):
    if not baseline or not atr:
        return "uncertain"
    if recent > 1.8 * baseline:
        return "high_vol"
    if recent < 0.55 * baseline:
        return "low_vol"
    if close > fast > slow and fast - slow > atr:
        return "up"
    if close < fast < slow and slow - fast > atr:
        return "down"
    return "range"
