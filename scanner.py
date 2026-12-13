import os
import time
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
import feedparser
from bs4 import BeautifulSoup

COUNTRIES_FILE = "countries.json"

NATIVE_LANG_MAP = {
    "TR": ("tr", "TR:tr"),
    "DE": ("de", "DE:de"), "AT": ("de", "AT:de"), "CH": ("de", "CH:de"),
    "FR": ("fr", "FR:fr"), "BE": ("fr", "BE:fr"),
    "ES": ("es", "ES:es"), "MX": ("es-419", "MX:es-419"), "AR": ("es-419", "AR:es-419"),
    "IT": ("it", "IT:it"), "PT": ("pt-PT", "PT:pt-PT"), "BR": ("pt-BR", "BR:pt-BR"),
    "RU": ("ru", "RU:ru"), "JP": ("ja", "JP:ja"), "KR": ("ko", "KR:ko"),
    "CN": ("zh-CN", "CN:zh-Hans"), "SA": ("ar", "SA:ar"), "EG": ("ar", "EG:ar"),
    "AE": ("ar", "AE:ar"), "NL": ("nl", "NL:nl"), "PL": ("pl", "PL:pl"),
}

TR_RSS_FEEDS = [
    ("TRT Haber", "https://www.trthaber.com/sondakika.rss", "Türkiye", "Türkiye"),
    ("BBC Türkçe", "https://feeds.bbci.co.uk/turkce/rss.xml", "Türkiye", "Türkiye"),
    ("NTV", "https://www.ntv.com.tr/son-dakika.rss", "Türkiye", "Türkiye"),
    ("Euronews Türkçe", "https://tr.euronews.com/rss", "Avrupa", "Avrupa"),
]


def load_countries():
    if os.path.exists(COUNTRIES_FILE):
        with open(COUNTRIES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return [{"iso": "TR", "name": "Türkiye", "region": "Türkiye"}]


def fetch_country_local_news(country):
    iso = country["iso"]
    name = country["name"]
    region = country["region"]
    hl, ceid = NATIVE_LANG_MAP.get(iso, ("en", f"{iso}:en"))
    url = f"https://news.google.com/rss?hl={hl}&gl={iso}&ceid={ceid}"

    for attempt in range(2):
        try:
            feed = feedparser.parse(url)
            items = []
            for entry in feed.entries[:3]:
                raw_title = (entry.get("title") or "").strip()
                source_name = entry.get("source", {}).get("title") or f"{name} Yerel Medya"
                summary = BeautifulSoup(entry.get("summary") or "", "html.parser").get_text(" ", strip=True)
                if raw_title:
                    items.append({
                        "country": name,
                        "iso": iso,
                        "region": region,
                        "source": source_name,
                        "title": raw_title,
                        "summary": (summary or raw_title)[:360],
                    })
            return items, True
        except Exception:
            if attempt == 0:
                time.sleep(1.0)
    return [], False


def fetch_all_countries(countries):
    results = []
    ok_count = 0
    fail_count = 0
    max_workers = int(os.getenv("SCAN_WORKERS", "20"))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(fetch_country_local_news, c) for c in countries]
        for fut in as_completed(futures):
            try:
                items, ok = fut.result()
                results.extend(items)
                if ok and items:
                    ok_count += 1
                else:
                    fail_count += 1
            except Exception:
                fail_count += 1
    logging.info("Ülke tarama sağlığı: %d başarılı, %d boş/hatalı.", ok_count, fail_count)
    return results, {"ok": ok_count, "failed": fail_count}


def fetch_tr_rss_and_telegram():
    items = []
    for source, url, country, region in TR_RSS_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:5]:
                title = (entry.get("title") or "").strip()
                summary = BeautifulSoup(entry.get("summary") or "", "html.parser").get_text(" ", strip=True)
                if title:
                    items.append({
                        "country": country,
                        "iso": "TR",
                        "region": region,
                        "source": source,
                        "title": title,
                        "summary": summary[:360],
                    })
        except Exception as exc:
            logging.warning("RSS hatası (%s): %s", source, exc)

    channels = [c.strip().lstrip("@") for c in os.getenv("TELEGRAM_CHANNELS", "").split(",") if c.strip()]
    headers = {"User-Agent": "Mozilla/5.0"}
    for ch in channels:
        try:
            res = requests.get(f"https://t.me/s/{ch}", headers=headers, timeout=10)
            if res.status_code != 200:
                continue
            soup = BeautifulSoup(res.text, "html.parser")
            for msg in soup.select(".tgme_widget_message_text")[-4:]:
                text = msg.get_text(" ", strip=True)
                if len(text) > 20:
                    items.append({
                        "country": "Türkiye",
                        "iso": "TR",
                        "region": "Türkiye",
                        "source": f"Telegram @{ch}",
                        "title": text[:115],
                        "summary": text[:360],
                    })
        except Exception as exc:
            logging.warning("Telegram hatası (@%s): %s", ch, exc)
    return items
