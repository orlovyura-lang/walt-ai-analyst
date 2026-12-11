"""Generate a standalone historical report using only the standard library."""
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path


def chart(title, values, labels):
    if not values:
        return ""
    low, high = min(values), max(values)
    points = []
    for index,value in enumerate(values):
        x = 30+540*index/max(1,len(values)-1)
        y = 110-85*(value-low)/(high-low or 1)
        points.append(f"{x:.2f},{y:.2f}")
    return (f'<section><h2>{escape(title)}</h2><svg viewBox="0 0 600 145" role="img" aria-label="{escape(title)}">'
            f'<title>{escape(title)}</title><polyline fill="none" stroke="#146957" stroke-width="2" points="{" ".join(points)}"/>'
            f'<text x="30" y="139">{escape(labels[0])}</text><text x="570" y="139" text-anchor="end">{escape(labels[-1])}</text>'
            f'</svg><p>Минимум {low:.4f} · максимум {high:.4f}</p></section>')


def render(samples, filename):
    panels = []
    labels = [datetime.fromtimestamp(t/1000,timezone.utc).strftime("%d.%m %H:%M") for t,_,_,_ in samples]
    panels.append(chart("Стоимость портфеля, USDT",[e for _,e,_,_ in samples],labels))
    panels.append(chart("Просадка, %",[100*d for _,_,d,_ in samples],labels))
    for title,pattern in (("Дневной","%Y-%m-%d"),("Недельный","%G-W%V"),("Месячный","%Y-%m")):
        sums = defaultdict(float)
        for t,_,_,result in samples:
            sums[datetime.fromtimestamp(t/1000,timezone.utc).strftime(pattern)] += result or 0
        panels.append(chart(title+" реализованный PnL, USDT",list(sums.values()),list(sums)))
    trades = [r for _,_,_,r in samples if r is not None]
    panels.append(chart("Результат каждой сделки, USDT",trades,[str(i+1) for i in range(len(trades))]))
    Path(filename).write_text('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>Исторический тест BTCUSDT</title><style>body{max-width:760px;margin:auto;padding:20px;font:16px system-ui;color:#18362e}'
        'svg{width:100%}section{border-top:1px solid #ddd}text{font-size:12px}</style>'
        '<h1>BTCUSDT · январь 2025</h1><p>PAPER TRADING — учебная симуляция. Комбинированная стратегия, независимый период. UTC.</p>'
        +''.join(panels)+'</html>',encoding="utf-8")
