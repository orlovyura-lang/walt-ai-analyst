from statistics import mean, pstdev


def ema(values, period):
    result = [values[0]]
    for value in values[1:]:
        result.append(result[-1] + 2 / (1 + period) * (value - result[-1]))
    return result


def indicators(rows):
    if len(rows) < 201:
        raise ValueError("Недостаточно данных")
    o, h, l, c, v = zip(*rows)
    delta = [b-a for a, b in zip(c[-15:], c[-14:])]
    gain = sum(max(x, 0) for x in delta)
    loss = sum(max(-x, 0) for x in delta)
    atr = mean(max(high-low, abs(high-prev), abs(low-prev))
               for high, low, prev in zip(h[-14:], l[-14:], c[-15:-1]))
    sma, sd = mean(c[-20:]), pstdev(c[-20:])
    vol = sum(v[-20:])
    return dict(close=c[-1], ema20=ema(c,20)[-1], ema50=ema(c,50)[-1],
                ema200=ema(c,200)[-1], sma=sma, atr=atr,
                rsi=100*gain/(gain+loss) if gain+loss else 50,
                macd=ema(c,12)[-1]-ema(c,26)[-1], lower=sma-2*sd, upper=sma+2*sd,
                support=min(l[-21:-1]), resistance=max(h[-21:-1]),
                vwap=sum((a+b+d)/3*q for a,b,d,q in zip(h[-20:],l[-20:],c[-20:],v[-20:]))/vol if vol else None,
                volume_ratio=v[-1]/mean(v[-21:-1]) if sum(v[-21:-1]) else 0)
