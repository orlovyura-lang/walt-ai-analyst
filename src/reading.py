"""Small fixed reading list. External text is never interpreted as an instruction."""

from hashlib import sha256
from html.parser import HTMLParser
from .security import fetch

OCW = "https://ocw.mit.edu/courses/18-s096-topics-in-mathematics-with-applications-in-finance-fall-2013/"
SOURCES = (
    (
        "Peter Kempthorne · MIT OCW",
        "Time Series Analysis I",
        OCW + "d3a8ec94d8ab5a47a2a714633fe756dd_uBeM1FUk4Ps.vtt",
        "2013",
        "Проверить устойчивость признаков на последовательных временных окнах.",
    ),
    (
        "CME Group",
        "Proper Position Size",
        "https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size.html",
        None,
        "Сравнить просадку при фиксированном бюджете риска в разных режимах волатильности.",
    ),
    (
        "QuantConnect",
        "Walk Forward Optimization",
        "https://www.quantconnect.com/docs/v2/writing-algorithms/optimization/walk-forward-optimization",
        None,
        "Сравнить фиксированные окна повторной проверки с действующим допуском.",
    ),
    (
        "Binance",
        "Binance Public Data",
        "https://raw.githubusercontent.com/binance/binance-public-data/master/README.md",
        None,
        "Переоценить покрытие и пропуски архивов перед очередным бэктестом.",
    ),
    (
        "CME Group",
        "Gold Futures",
        "https://www.cmegroup.com/markets/metals/precious/gold.html",
        None,
        "Проверить доступность истории отдельных поставочных контрактов до тестирования GC.",
    ),
)


class Description(HTMLParser):
    def __init__(self):
        super().__init__()
        self.description = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and (
            a.get("name") == "description" or a.get("property") == "og:description"
        ):
            self.description = self.description or a.get("content", "")


def reading(prior, now):
    by_url = {r["url"]: r for r in prior}
    for author, title, url, published, hypothesis in SOURCES:
        try:
            raw = fetch(url, retry=False).decode("utf8")
            if url.endswith(".vtt"):
                lines = [
                    line.strip()
                    for line in raw.splitlines()
                    if line.strip()
                    and not line.startswith("WEBVTT")
                    and not line.isdigit()
                    and "-->" not in line
                ]
                text = " ".join(lines)
                kind = "официальные субтитры"
            elif url.endswith(".md"):
                text = raw
                kind = "текст документации"
            else:
                parser = Description()
                parser.feed(raw)
                text = parser.description
                kind = "описание страницы"
            if not text.strip():
                continue
            fingerprint = sha256(text.encode()).hexdigest()
            by_url[url] = dict(
                author=author,
                title=title,
                url=url,
                published=published,
                checked=now.isoformat(),
                kind=kind,
                excerpt=" ".join(text.split())[:260],
                fingerprint=fingerprint,
                hypothesis=hypothesis,
            )
        except (RuntimeError, ValueError, UnicodeError):
            continue
    return list(by_url.values())
