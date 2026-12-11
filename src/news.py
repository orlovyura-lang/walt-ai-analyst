from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from .security import fetch

FEEDS = {"ФРС":"https://www.federalreserve.gov/feeds/press_all.xml",
         "BLS":"https://www.bls.gov/feed/bls_latest.rss",
         "ЕЦБ":"https://www.ecb.europa.eu/rss/press.html",
         "CoinDesk":"https://www.coindesk.com/arc/outboundfeeds/rss/"}
TOPICS = {"Инцидент безопасности":(" exploit"," hack"," breach"," stolen"),
          "Листинг":(" listing"," delist"," lists "),
          "Регулирование":(" regulation"," legislation"," law "," lawsuit"," sec "),
          "Инфляция":(" inflation"," cpi"," consumer price"," producer price"),
          "Ставки":(" interest rate"," policy rate"," monetary policy"," fomc"," rate cut"," rate hike"),
          "Макроэкономика":(" employment"," payroll"," economy"," gdp"," recession")}


def classify(title,source):
    words=" "+title.casefold()+" "
    topic=next((k for k,terms in TOPICS.items() if any(t in words for t in terms)),
               "Макроэкономика" if source!="CoinDesk" else "Крипторынок")
    tone="негативный" if any(k in words for k in (" hack"," exploit"," stolen"," delist"," recession"," bankrupt")) else "неопределённый"
    if tone=="неопределённый" and any(k in words for k in (" approval"," recovery"," upgrade"," approved"," rate cut")):
        tone="позитивный"
    return topic,tone


def headlines():
    now=datetime.now(timezone.utc)
    found={}
    for source,url in FEEDS.items():
        try:
            root=ElementTree.fromstring(fetch(url))
        except (RuntimeError,ElementTree.ParseError):
            continue
        for item in root.findall(".//item")+root.findall(".//{*}item"):
            title=" ".join((item.findtext("{*}title") or "").split())[:220]
            raw=item.findtext("{*}pubDate") or item.findtext("{*}date") or ""
            try:
                date=parsedate_to_datetime(raw) if "," in raw else datetime.fromisoformat(raw)
                if title and timedelta(0)<=now-date<=timedelta(days=3):
                    topic,tone=classify(title,source)
                    found.setdefault(title.casefold(),(date,source,title,topic,tone))
            except (TypeError,ValueError):
                continue
    return "\n".join(f"{date:%d.%m} · {source} · {topic} ({tone}) · {title}" for date,source,title,topic,tone
                     in sorted(found.values(),reverse=True)[:10]) or "Свежие публикации недоступны"
