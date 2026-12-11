from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from .security import fetch

FEEDS = {"ФРС":"https://www.federalreserve.gov/feeds/press_all.xml",
         "CoinDesk":"https://www.coindesk.com/arc/outboundfeeds/rss/"}


def headlines():
    now = datetime.now(timezone.utc)
    found = {}
    for source,url in FEEDS.items():
        try:
            for item in ElementTree.fromstring(fetch(url)).findall(".//item"):
                title = " ".join((item.findtext("title") or "").split())[:220]
                date = parsedate_to_datetime(item.findtext("pubDate"))
                if title and timedelta(0)<=now-date<=timedelta(days=3):
                    found.setdefault(title.casefold(),(date,source,title))
        except (ValueError,TypeError,RuntimeError,ElementTree.ParseError):
            continue
    return "\n".join(f"{date:%d.%m} · {source} · {title}" for date,source,title in sorted(found.values(),reverse=True)[:6]) or "Свежие публикации недоступны"
