from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from .security import fetch
from urllib.parse import urlencode,urlsplit
from html import unescape
import json
import re

FEEDS = {"ФРС":"https://www.federalreserve.gov/feeds/press_all.xml",
         "BLS":"https://www.bls.gov/feed/bls_latest.rss",
         "ЕЦБ":"https://www.ecb.europa.eu/rss/press.html",
         "CoinDesk":"https://www.coindesk.com/arc/outboundfeeds/rss/"}
TOPICS = {"Золото":(" gold "," bullion"," precious metal"),
          "Геополитика":(" sanctions"," geopolitical"," ceasefire"," conflict"," invasion"),
          "Банкротство":(" bankrupt"," insolvency"," chapter 11"),
          "Обновление сети":(" hard fork"," mainnet"," network upgrade"),
          "Институциональные события":(" etf"," etp"," institutional"),"Инцидент безопасности":(" exploit"," hack"," breach"," stolen"),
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


EXPLANATIONS = {
    "Золото":"Сообщение касается рынка драгоценных металлов.",
    "Геополитика":"Возможна переоценка риска. Направление реакции пока неизвестно.",
    "Банкротство":"Возможны перебои ликвидности и контрагентский риск.",
    "Обновление сети":"Изменяются технические условия работы сети.",
    "Институциональные события":"Может измениться доступ инвесторов к активу.",
    "Инцидент безопасности":"Событие может снизить доверие к затронутому проекту.",
    "Листинг":"Может измениться доступность торгов и ликвидность актива.",
    "Регулирование":"Возможны изменения правил доступа к рынку.",
    "Инфляция":"Данные могут повлиять на ожидания по ставкам.",
    "Ставки":"Событие может изменить стоимость заимствований.",
    "Макроэкономика":"Возможна реакция широкого рынка на экономические данные.",
    "Крипторынок":"Направление ценовой реакции по заголовку неизвестно."
}


def translate(title, cache, today):
    if title in cache.get("titles",{}):
        return cache["titles"][title]
    if cache.get("day")!=today:
        cache.update(day=today,used=0)
    if cache["used"]+len(title)>4500 or len(title.encode())>500:
        return title
    cache["used"]+=len(title)
    try:
        raw=json.loads(fetch("https://api.mymemory.translated.net/get?"+urlencode({"q":title,"langpair":"en|ru"})))
        text=unescape(raw["responseData"]["translatedText"])
        if str(raw.get("responseStatus"))=="200" and re.search("[А-Яа-я]",text):
            titles=cache.setdefault("titles",{})
            if len(titles)>=200:
                del titles[next(iter(titles))]
            titles[title]=" ".join(text.split())[:300]
            return titles[title]
    except (ValueError,TypeError,KeyError,RuntimeError):
        pass
    return title


def headlines(cache=None):
    now=datetime.now(timezone.utc)
    found={}
    for source,url in FEEDS.items():
        try:
            root=ElementTree.fromstring(fetch(url))
        except (RuntimeError,ElementTree.ParseError):
            continue
        for item in root.findall(".//{*}item"):
            title=" ".join((item.findtext("{*}title") or "").split())[:220]
            raw=item.findtext("{*}pubDate") or item.findtext("{*}date") or ""
            try:
                date=parsedate_to_datetime(raw) if "," in raw else datetime.fromisoformat(raw)
                if title and timedelta(0)<=now-date<=timedelta(days=3):
                    topic,tone=classify(title,source)
                    link=(item.findtext("{*}link") or "").strip()
                    if urlsplit(link).scheme!="https" or not urlsplit(link).hostname:
                        link=""
                    found.setdefault(title.casefold(),(date,source,title,topic,tone,link))
            except (TypeError,ValueError):
                continue
    observations=[]
    lines=[]
    links=set()
    for date,source,title,topic,tone,link in sorted(found.values(),reverse=True):
        if link and link in links:
            continue
        links.add(link)
        assets=[ticker for ticker,pattern in (("XAU","gold|bullion|xau"),("BTC","bitcoin|btc"),("ETH","ethereum|eth"),("TON","toncoin|ton"),("SOL","solana|sol"),("BNB","bnb"),("XRP","xrp|ripple"),("DOGE","doge|dogecoin"),("ADA","ada|cardano"),("AVAX","avax|avalanche"),("LINK","link|chainlink"),("LTC","ltc|litecoin"))
                if re.search(r"\b(?:"+pattern+r")\b",title,re.I)]
        observations.append(dict(published=int(date.timestamp()),observed=int(now.timestamp()),event_time=None,
            source=source,assets=assets,category=topic,link=link,tone=tone,
            source_type="официальная публикация" if source!="CoinDesk" else "СМИ",uncertainty="оценка по заголовку"))
        display=translate(title,cache,now.date().isoformat()) if cache is not None else title
        observations[-1].update(original=title,title=display,summary=EXPLANATIONS[topic],
            importance="повышенная" if topic in ("Инфляция","Ставки","Геополитика","Инцидент безопасности","Банкротство","Регулирование") else "обычная")
        mood="нейтральный" if tone=="неопределённый" else tone
        lines.append(f"{date:%d.%m} · {source} · {topic} ({mood}, оценка по заголовку) · {display}. "
                     +EXPLANATIONS[topic]+" Активы: "+(", ".join(assets) or "не указаны")+". "+link)
        if len(lines)>=8:
            break
    if cache is not None:
        cache["news_observations"]=observations
    return "\n".join(lines) or "Свежие публикации недоступны"
