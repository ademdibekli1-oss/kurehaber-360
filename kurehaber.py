#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KüreHaber 360° — TEK DOSYA SÜRÜM (v3)

Bu dosya şunların hepsini içerir:
  • 197 ülke tarayıcısı (Google News, ülkenin kendi dilinde) + Türkiye RSS + Telegram
  • Editör (çeviri, kümeleme, önem puanı, tweet metni)
  • Yayıncı (1200x675 haber kartı, X'e zincir paylaşım, Telegram raporu)
  • SQLite arşivi
  • Web sunucusu: index.html, /api/news, /api/health, /api/command, PWA (manifest, sw.js, ikonlar)

Çalıştırma:
  python kurehaber.py          -> sunucu + bot (7/24)
  python kurehaber.py --once   -> tek tarama döngüsü yapıp çıkar (test)

Ayarlar ortam değişkenleri (.env) ile yapılır; liste README.md içinde.
"""
import hashlib
import hmac
import io
import json
import logging
import math
import os
import re
import sqlite3
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # .env yoksa ortam değişkenleri yeterli
    pass

try:
    import feedparser
except ImportError:
    feedparser = None
try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None
try:
    import tweepy
except ImportError:
    tweepy = None
try:
    from google import genai
except ImportError:
    genai = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("kurehaber")

APP_VERSION = "3.0.0"
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "kurehaber.db"
CARD_PATH = DATA_DIR / "latest_card.png"


def env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


# ----------------------------------------------------------------------------
# AYARLAR
# ----------------------------------------------------------------------------
try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo(os.getenv("TZ_NAME", "Europe/Istanbul"))
except Exception:  # tzdata yoksa sabit UTC+3
    LOCAL_TZ = timezone(timedelta(hours=3))

SCAN_INTERVAL = env_int("SCAN_INTERVAL_SEC", 300)
ACTIVE_START = env_int("ACTIVE_START_HOUR", 8)
ACTIVE_END = env_int("ACTIVE_END_HOUR", 23)
TOP_PER_REGION = env_int("TOP_PER_REGION", 3)
MAX_TRANSLATE = env_int("MAX_TRANSLATE_PER_CYCLE", 250)

X_AUTO_POST = os.getenv("X_AUTO_POST", "1").strip() not in ("0", "false", "no", "")
X_MIN_SCORE = env_int("X_MIN_SCORE", 70)
X_MIN_SOURCES = env_int("X_MIN_SOURCES", 1)
X_MAX_PER_CYCLE = env_int("X_MAX_POSTS_PER_CYCLE", 2)
X_DAILY_TWEET_LIMIT = env_int("X_DAILY_TWEET_LIMIT", 15)

API_TOKEN = os.getenv("API_TOKEN", "").strip()
PORT = env_int("PORT", 8000)

# ----------------------------------------------------------------------------
# ÜLKELER (iso, ad, bölge)
# ----------------------------------------------------------------------------
_COUNTRY_ROWS = [
    ("TR", "Türkiye", "Türkiye"),
    ("DE", "Almanya", "Avrupa"),
    ("AD", "Andorra", "Avrupa"),
    ("AL", "Arnavutluk", "Avrupa"),
    ("AT", "Avusturya", "Avrupa"),
    ("AZ", "Azerbaycan", "Avrupa"),
    ("BE", "Belçika", "Avrupa"),
    ("BY", "Belarus", "Avrupa"),
    ("BA", "Bosna-Hersek", "Avrupa"),
    ("BG", "Bulgaristan", "Avrupa"),
    ("CZ", "Çekya", "Avrupa"),
    ("DK", "Danimarka", "Avrupa"),
    ("AM", "Ermenistan", "Avrupa"),
    ("EE", "Estonya", "Avrupa"),
    ("FI", "Finlandiya", "Avrupa"),
    ("FR", "Fransa", "Avrupa"),
    ("GE", "Gürcistan", "Avrupa"),
    ("HR", "Hırvatistan", "Avrupa"),
    ("NL", "Hollanda", "Avrupa"),
    ("GB", "Birleşik Krallık", "Avrupa"),
    ("IE", "İrlanda", "Avrupa"),
    ("ES", "İspanya", "Avrupa"),
    ("SE", "İsveç", "Avrupa"),
    ("CH", "İsviçre", "Avrupa"),
    ("IT", "İtalya", "Avrupa"),
    ("IS", "İzlanda", "Avrupa"),
    ("ME", "Karadağ", "Avrupa"),
    ("XK", "Kosova", "Avrupa"),
    ("CY", "Kıbrıs", "Avrupa"),
    ("LV", "Letonya", "Avrupa"),
    ("LI", "Lihtenştayn", "Avrupa"),
    ("LT", "Litvanya", "Avrupa"),
    ("LU", "Lüksemburg", "Avrupa"),
    ("HU", "Macaristan", "Avrupa"),
    ("MK", "Kuzey Makedonya", "Avrupa"),
    ("MT", "Malta", "Avrupa"),
    ("MD", "Moldova", "Avrupa"),
    ("MC", "Monako", "Avrupa"),
    ("NO", "Norveç", "Avrupa"),
    ("PL", "Polonya", "Avrupa"),
    ("PT", "Portekiz", "Avrupa"),
    ("RO", "Romanya", "Avrupa"),
    ("RU", "Rusya", "Avrupa"),
    ("SM", "San Marino", "Avrupa"),
    ("RS", "Sırbistan", "Avrupa"),
    ("SK", "Slovakya", "Avrupa"),
    ("SI", "Slovenya", "Avrupa"),
    ("UA", "Ukrayna", "Avrupa"),
    ("VA", "Vatikan", "Avrupa"),
    ("GR", "Yunanistan", "Avrupa"),
    ("AE", "Birleşik Arap Emirlikleri", "Orta Doğu"),
    ("BH", "Bahreyn", "Orta Doğu"),
    ("PS", "Filistin", "Orta Doğu"),
    ("IQ", "Irak", "Orta Doğu"),
    ("IR", "İran", "Orta Doğu"),
    ("IL", "İsrail", "Orta Doğu"),
    ("QA", "Katar", "Orta Doğu"),
    ("KW", "Kuveyt", "Orta Doğu"),
    ("LB", "Lübnan", "Orta Doğu"),
    ("EG", "Mısır", "Orta Doğu"),
    ("OM", "Umman", "Orta Doğu"),
    ("SY", "Suriye", "Orta Doğu"),
    ("SA", "Suudi Arabistan", "Orta Doğu"),
    ("JO", "Ürdün", "Orta Doğu"),
    ("YE", "Yemen", "Orta Doğu"),
    ("US", "ABD", "Amerika"),
    ("AG", "Antigua ve Barbuda", "Amerika"),
    ("AR", "Arjantin", "Amerika"),
    ("BS", "Bahamalar", "Amerika"),
    ("BB", "Barbados", "Amerika"),
    ("BZ", "Belize", "Amerika"),
    ("BO", "Bolivya", "Amerika"),
    ("BR", "Brezilya", "Amerika"),
    ("DM", "Dominika", "Amerika"),
    ("DO", "Dominik Cumhuriyeti", "Amerika"),
    ("EC", "Ekvador", "Amerika"),
    ("SV", "El Salvador", "Amerika"),
    ("GD", "Grenada", "Amerika"),
    ("GT", "Guatemala", "Amerika"),
    ("GY", "Guyana", "Amerika"),
    ("HT", "Haiti", "Amerika"),
    ("HN", "Honduras", "Amerika"),
    ("JM", "Jamaika", "Amerika"),
    ("CA", "Kanada", "Amerika"),
    ("CO", "Kolombiya", "Amerika"),
    ("CR", "Kosta Rika", "Amerika"),
    ("CU", "Küba", "Amerika"),
    ("MX", "Meksika", "Amerika"),
    ("NI", "Nikaragua", "Amerika"),
    ("PA", "Panama", "Amerika"),
    ("PY", "Paraguay", "Amerika"),
    ("PE", "Peru", "Amerika"),
    ("KN", "Saint Kitts ve Nevis", "Amerika"),
    ("LC", "Saint Lucia", "Amerika"),
    ("VC", "Saint Vincent ve Grenadinler", "Amerika"),
    ("SR", "Surinam", "Amerika"),
    ("CL", "Şili", "Amerika"),
    ("TT", "Trinidad ve Tobago", "Amerika"),
    ("UY", "Uruguay", "Amerika"),
    ("VE", "Venezuela", "Amerika"),
    ("AF", "Afganistan", "Asya-Pasifik"),
    ("AU", "Avustralya", "Asya-Pasifik"),
    ("BD", "Bangladeş", "Asya-Pasifik"),
    ("BT", "Butan", "Asya-Pasifik"),
    ("BN", "Brunei", "Asya-Pasifik"),
    ("CN", "Çin", "Asya-Pasifik"),
    ("TL", "Doğu Timor", "Asya-Pasifik"),
    ("ID", "Endonezya", "Asya-Pasifik"),
    ("FJ", "Fiji", "Asya-Pasifik"),
    ("PH", "Filipinler", "Asya-Pasifik"),
    ("KR", "Güney Kore", "Asya-Pasifik"),
    ("IN", "Hindistan", "Asya-Pasifik"),
    ("JP", "Japonya", "Asya-Pasifik"),
    ("KH", "Kamboçya", "Asya-Pasifik"),
    ("KZ", "Kazakistan", "Asya-Pasifik"),
    ("KG", "Kırgızistan", "Asya-Pasifik"),
    ("KI", "Kiribati", "Asya-Pasifik"),
    ("KP", "Kuzey Kore", "Asya-Pasifik"),
    ("LA", "Laos", "Asya-Pasifik"),
    ("MV", "Maldivler", "Asya-Pasifik"),
    ("MY", "Malezya", "Asya-Pasifik"),
    ("MH", "Marshall Adaları", "Asya-Pasifik"),
    ("FM", "Mikronezya", "Asya-Pasifik"),
    ("MN", "Moğolistan", "Asya-Pasifik"),
    ("MM", "Myanmar", "Asya-Pasifik"),
    ("NR", "Nauru", "Asya-Pasifik"),
    ("NP", "Nepal", "Asya-Pasifik"),
    ("UZ", "Özbekistan", "Asya-Pasifik"),
    ("PK", "Pakistan", "Asya-Pasifik"),
    ("PW", "Palau", "Asya-Pasifik"),
    ("PG", "Papua Yeni Gine", "Asya-Pasifik"),
    ("WS", "Samoa", "Asya-Pasifik"),
    ("SG", "Singapur", "Asya-Pasifik"),
    ("SB", "Solomon Adaları", "Asya-Pasifik"),
    ("LK", "Sri Lanka", "Asya-Pasifik"),
    ("TJ", "Tacikistan", "Asya-Pasifik"),
    ("TH", "Tayland", "Asya-Pasifik"),
    ("TW", "Tayvan", "Asya-Pasifik"),
    ("TO", "Tonga", "Asya-Pasifik"),
    ("TM", "Türkmenistan", "Asya-Pasifik"),
    ("TV", "Tuvalu", "Asya-Pasifik"),
    ("VU", "Vanuatu", "Asya-Pasifik"),
    ("VN", "Vietnam", "Asya-Pasifik"),
    ("NZ", "Yeni Zelanda", "Asya-Pasifik"),
    ("AO", "Angola", "Afrika"),
    ("BJ", "Benin", "Afrika"),
    ("BW", "Botsvana", "Afrika"),
    ("BF", "Burkina Faso", "Afrika"),
    ("BI", "Burundi", "Afrika"),
    ("DZ", "Cezayir", "Afrika"),
    ("DJ", "Cibuti", "Afrika"),
    ("TD", "Çad", "Afrika"),
    ("GQ", "Ekvator Ginesi", "Afrika"),
    ("ER", "Eritre", "Afrika"),
    ("SZ", "Esvatini", "Afrika"),
    ("ET", "Etiyopya", "Afrika"),
    ("MA", "Fas", "Afrika"),
    ("CI", "Fildişi Sahili", "Afrika"),
    ("GA", "Gabon", "Afrika"),
    ("GM", "Gambiya", "Afrika"),
    ("GH", "Gana", "Afrika"),
    ("GN", "Gine", "Afrika"),
    ("GW", "Gine-Bissau", "Afrika"),
    ("ZA", "Güney Afrika", "Afrika"),
    ("SS", "Güney Sudan", "Afrika"),
    ("CM", "Kamerun", "Afrika"),
    ("CV", "Kabo Verde", "Afrika"),
    ("KE", "Kenya", "Afrika"),
    ("KM", "Komorlar", "Afrika"),
    ("CG", "Kongo", "Afrika"),
    ("CD", "Kongo DC", "Afrika"),
    ("LS", "Lesotho", "Afrika"),
    ("LR", "Liberya", "Afrika"),
    ("LY", "Libya", "Afrika"),
    ("MG", "Madagaskar", "Afrika"),
    ("MW", "Malavi", "Afrika"),
    ("ML", "Mali", "Afrika"),
    ("MU", "Mauritius", "Afrika"),
    ("MR", "Moritanya", "Afrika"),
    ("MZ", "Mozambik", "Afrika"),
    ("NA", "Namibya", "Afrika"),
    ("NE", "Nijer", "Afrika"),
    ("NG", "Nijerya", "Afrika"),
    ("CF", "Orta Afrika Cum.", "Afrika"),
    ("RW", "Ruanda", "Afrika"),
    ("ST", "Sao Tome ve Principe", "Afrika"),
    ("SN", "Senegal", "Afrika"),
    ("SC", "Seyşeller", "Afrika"),
    ("SL", "Sierra Leone", "Afrika"),
    ("SO", "Somali", "Afrika"),
    ("SD", "Sudan", "Afrika"),
    ("TZ", "Tanzanya", "Afrika"),
    ("TG", "Togo", "Afrika"),
    ("TN", "Tunus", "Afrika"),
    ("UG", "Uganda", "Afrika"),
    ("ZM", "Zambiya", "Afrika"),
    ("ZW", "Zimbabve", "Afrika"),
]
COUNTRIES = [{"iso": i, "name": n, "region": r} for i, n, r in _COUNTRY_ROWS]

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

HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (KureHaber360 bot)"}


def utcnow():
    return datetime.now(timezone.utc)


def within_active_hours():
    hour = datetime.now(LOCAL_TZ).hour
    if ACTIVE_START <= ACTIVE_END:
        return ACTIVE_START <= hour <= ACTIVE_END
    return hour >= ACTIVE_START or hour <= ACTIVE_END  # gece yarısını aşan aralık


# ----------------------------------------------------------------------------
# VERİTABANI
# ----------------------------------------------------------------------------
@contextmanager
def conn():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB_PATH), timeout=20)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db():
    with conn() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("""
            CREATE TABLE IF NOT EXISTS articles (
                uid TEXT PRIMARY KEY, country TEXT, iso TEXT, region TEXT, source TEXT,
                title_raw TEXT, title_tr TEXT, summary_tr TEXT, x_post TEXT,
                importance_score INTEGER, corroboration_count INTEGER, sources_json TEXT,
                posted_to_x INTEGER DEFAULT 0, created_at TEXT, url TEXT
            )""")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(articles)")}
        if "url" not in cols:  # eski veritabanı için geçiş
            c.execute("ALTER TABLE articles ADD COLUMN url TEXT")
        c.execute("CREATE TABLE IF NOT EXISTS tr_cache (h TEXT PRIMARY KEY, tr TEXT, created_at TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS x_log (ts TEXT, n INTEGER)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_articles_created ON articles(created_at)")


def seen_uids(uids):
    uids = list(uids)
    found = set()
    with conn() as c:
        for i in range(0, len(uids), 500):
            chunk = uids[i:i + 500]
            q = "SELECT uid FROM articles WHERE uid IN (%s)" % ",".join("?" * len(chunk))
            found.update(r["uid"] for r in c.execute(q, chunk))
    return found


def save_article(rec):
    with conn() as c:
        c.execute("""
            INSERT OR IGNORE INTO articles (uid, country, iso, region, source, title_raw, title_tr,
              summary_tr, x_post, importance_score, corroboration_count, sources_json,
              posted_to_x, created_at, url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (rec["uid"], rec["country"], rec["iso"], rec["region"], rec["source"],
                   rec["title_raw"], rec["title_tr"], rec["summary_tr"], rec["x_post"],
                   rec["importance_score"], rec["corroboration_count"],
                   json.dumps(rec["sources"], ensure_ascii=False), 0,
                   utcnow().isoformat(), rec.get("url") or ""))


def mark_posted(uid, x_post=None):
    with conn() as c:
        if x_post:
            c.execute("UPDATE articles SET posted_to_x=1, x_post=? WHERE uid=?", (x_post, uid))
        else:
            c.execute("UPDATE articles SET posted_to_x=1 WHERE uid=?", (uid,))


def log_x_tweets(n):
    with conn() as c:
        c.execute("INSERT INTO x_log (ts, n) VALUES (?, ?)", (utcnow().isoformat(), n))


def x_tweets_today():
    midnight = datetime.now(LOCAL_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    since = midnight.astimezone(timezone.utc).isoformat()
    with conn() as c:
        row = c.execute("SELECT COALESCE(SUM(n),0) AS s FROM x_log WHERE ts >= ?", (since,)).fetchone()
    return int(row["s"])


def row_to_news(r):
    d = dict(r)
    try:
        d["sources"] = json.loads(d.pop("sources_json") or "[]")
    except Exception:
        d["sources"] = []
    d["posted_to_x"] = bool(d.get("posted_to_x"))
    return d


def list_news(region=None, limit=50, hours=None):
    limit = max(1, min(int(limit), 300))
    sql, args = "SELECT * FROM articles WHERE 1=1", []
    if region and region != "all":
        sql += " AND region = ?"
        args.append(region)
    if hours:
        sql += " AND created_at >= ?"
        args.append((utcnow() - timedelta(hours=float(hours))).isoformat())
    sql += " ORDER BY created_at DESC, importance_score DESC LIMIT ?"
    args.append(limit)
    with conn() as c:
        return [row_to_news(r) for r in c.execute(sql, args)]


def top_unposted(n, hours=24):
    since = (utcnow() - timedelta(hours=hours)).isoformat()
    with conn() as c:
        rows = c.execute("""SELECT * FROM articles WHERE posted_to_x=0 AND created_at >= ?
                            ORDER BY importance_score DESC, corroboration_count DESC LIMIT ?""",
                         (since, n)).fetchall()
    return [row_to_news(r) for r in rows]


def top_recent(n, hours=24):
    since = (utcnow() - timedelta(hours=hours)).isoformat()
    with conn() as c:
        rows = c.execute("""SELECT * FROM articles WHERE created_at >= ?
                            ORDER BY importance_score DESC, corroboration_count DESC LIMIT ?""",
                         (since, n)).fetchall()
    return [row_to_news(r) for r in rows]


def db_stats():
    with conn() as c:
        total = c.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        posted = c.execute("SELECT COUNT(*) FROM articles WHERE posted_to_x=1").fetchone()[0]
        regs = c.execute("SELECT region, COUNT(*) AS cnt FROM articles GROUP BY region").fetchall()
    return {"total_articles": total, "posted_to_x": posted,
            "by_region": {r["region"]: r["cnt"] for r in regs}}


# ----------------------------------------------------------------------------
# TARAYICI
# ----------------------------------------------------------------------------
def _html_text(html):
    if not html:
        return ""
    if BeautifulSoup is None:
        return re.sub(r"<[^>]+>", " ", html).strip()
    return BeautifulSoup(html, "html.parser").get_text(" ", strip=True)


def _parse_feed(url):
    """Zaman aşımlı indirme + feedparser (feedparser tek başına zaman aşımı kullanmaz)."""
    res = requests.get(url, headers=HTTP_HEADERS, timeout=10)
    res.raise_for_status()
    return feedparser.parse(res.content)


def fetch_country_local_news(country):
    iso, name, region = country["iso"], country["name"], country["region"]
    hl, ceid = NATIVE_LANG_MAP.get(iso, ("en", f"{iso}:en"))
    url = f"https://news.google.com/rss?hl={hl}&gl={iso}&ceid={ceid}"
    for attempt in range(2):
        try:
            feed = _parse_feed(url)
            items = []
            for entry in feed.entries[:3]:
                raw_title = (entry.get("title") or "").strip()
                src = entry.get("source") or {}
                source_name = (src.get("title") if hasattr(src, "get") else None) or f"{name} Yerel Medya"
                summary = _html_text(entry.get("summary") or "")
                if raw_title:
                    items.append({"country": name, "iso": iso, "region": region, "source": source_name,
                                  "title": raw_title, "summary": (summary or raw_title)[:360],
                                  "link": entry.get("link") or ""})
            return items, True
        except Exception:
            if attempt == 0:
                time.sleep(1.0)
    return [], False


def fetch_all_countries(countries):
    results, ok_count, fail_count = [], 0, 0
    workers = env_int("SCAN_WORKERS", 20)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for items, ok in pool.map(fetch_country_local_news, countries):
            results.extend(items)
            if ok and items:
                ok_count += 1
            else:
                fail_count += 1
    log.info("Ülke tarama sağlığı: %d başarılı, %d boş/hatalı.", ok_count, fail_count)
    return results, {"ok": ok_count, "failed": fail_count}


def fetch_tr_rss_and_telegram():
    items = []
    for source, url, country, region in TR_RSS_FEEDS:
        try:
            feed = _parse_feed(url)
            for entry in feed.entries[:5]:
                title = (entry.get("title") or "").strip()
                if title:
                    items.append({"country": country, "iso": "TR", "region": region, "source": source,
                                  "title": title, "summary": _html_text(entry.get("summary") or "")[:360],
                                  "link": entry.get("link") or ""})
        except Exception as exc:
            log.warning("RSS hatası (%s): %s", source, exc)

    channels = [c.strip().lstrip("@") for c in os.getenv("TELEGRAM_CHANNELS", "").split(",") if c.strip()]
    if BeautifulSoup is None:
        return items
    for ch in channels:
        try:
            res = requests.get(f"https://t.me/s/{ch}", headers=HTTP_HEADERS, timeout=10)
            if res.status_code != 200:
                continue
            soup = BeautifulSoup(res.text, "html.parser")
            for msg in soup.select(".tgme_widget_message_text")[-4:]:
                text = msg.get_text(" ", strip=True)
                if len(text) <= 20:
                    continue
                link = ""
                box = msg.find_parent(class_="tgme_widget_message")
                if box is not None:
                    a = box.select_one("a.tgme_widget_message_date")
                    link = a.get("href", "") if a else ""
                items.append({"country": "Türkiye", "iso": "TR", "region": "Türkiye",
                              "source": f"Telegram @{ch}", "title": text[:115], "summary": text[:360],
                              "link": link})
        except Exception as exc:
            log.warning("Telegram hatası (@%s): %s", ch, exc)
    return items


# ----------------------------------------------------------------------------
# EDİTÖR: çeviri, puanlama, kümeleme, tweet metni
# ----------------------------------------------------------------------------
CRITICAL_KEYWORDS = re.compile(
    r"\b(son dakika|zirve|g20|merkez bankası|enflasyon|yapay zeka|siber|deprem|ateşkes|savaş|ekonomi|"
    r"enerji|seçim|kriz|rekor|saldırı|patlama|nükleer|füze|darbe|protesto|istifa|"
    r"summit|central bank|war|ceasefire|earthquake|cyber|ai|election|crisis|inflation)\b",
    re.IGNORECASE,
)
TURKISH_ONLY_CHARS = re.compile(r"[ğışĞİŞ]")  # ü ö ç Almanca/Fransızca'da da var, bilerek yok


def looks_turkish(text):
    return bool(TURKISH_ONLY_CHARS.search(text or ""))


def _cache_get(text):
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    with conn() as c:
        row = c.execute("SELECT tr FROM tr_cache WHERE h=?", (h,)).fetchone()
    return row["tr"] if row else None


def _cache_put(text, tr):
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO tr_cache (h, tr, created_at) VALUES (?,?,?)",
                  (h, tr, utcnow().isoformat()))


def _translate_remote(text):
    """Çeviri başarısız olursa None döner (sessizce özgün metni döndürmez)."""
    try:
        res = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "tr", "dt": "t", "q": text[:500]},
            headers=HTTP_HEADERS, timeout=6)
        if res.ok:
            data = res.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                joined = "".join(p[0] for p in data[0] if p and p[0]).strip()
                if joined:
                    return joined
    except Exception:
        pass
    return None


def translate_text(text, iso=None):
    """(metin, başarılı_mı). Türkiye kaynakları ve Türkçe metinler çevrilmez."""
    clean = (text or "").strip()
    if not clean:
        return "", True
    if iso == "TR" or looks_turkish(clean):
        return clean, True
    cached = _cache_get(clean[:500])
    if cached:
        return cached, True
    tr = _translate_remote(clean)
    if tr:
        _cache_put(clean[:500], tr)
        return tr, True
    return clean, False


def translate_titles(items):
    """Başlıkları Türkçeleştirir; çevrilemeyen yabancı başlıklar bu döngüde elenir."""
    todo = []
    for it in items:
        t = it["title"]
        if it["iso"] == "TR" or looks_turkish(t):
            it["title_tr"], it["tr_ok"] = t, True
            continue
        cached = _cache_get(t[:500])
        if cached:
            it["title_tr"], it["tr_ok"] = cached, True
        else:
            todo.append(it)
    todo = todo[:MAX_TRANSLATE]

    def work(it):
        return _translate_remote(it["title"])

    if todo:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for it, tr in zip(todo, pool.map(work, todo)):
                if tr:
                    _cache_put(it["title"][:500], tr)
                    it["title_tr"], it["tr_ok"] = tr, True
    return [it for it in items if it.get("tr_ok")]


def compute_importance(item, corroboration_count=1):
    score = 40
    blob = f"{item.get('title_tr') or item['title']} {item.get('summary', '')}"
    score += min(30, len(CRITICAL_KEYWORDS.findall(blob)) * 10)
    score += min(25, (corroboration_count - 1) * 12)
    if item["region"] == "Türkiye":
        score += 10
    return min(99, score)


def _tokens(text):
    return {w for w in re.findall(r"\w+", (text or "").lower()) if len(w) >= 4}


def cluster_and_rank_by_region(items):
    """Çevrilmiş başlıklara göre benzer haberleri birleştirir (Jaccard >= 0.5)."""
    clusters = []
    for it in items:
        title = it.get("title_tr") or it["title"]
        tok = _tokens(title)
        key = re.sub(r"[\W_]+", "", title.lower())[:36]
        if not key:
            continue
        target = None
        for cl in clusters:
            if key == cl["_key"]:
                target = cl
                break
            inter = len(tok & cl["_tok"])
            union = len(tok | cl["_tok"])
            if inter >= 2 and union and inter / union >= 0.5:
                target = cl
                break
        if target:
            target["sources"].add(it["source"])
        else:
            clusters.append({**it, "sources": {it["source"]}, "_key": key, "_tok": tok})

    by_region = {}
    for cl in clusters:
        cl["corroboration_count"] = len(cl["sources"])
        cl["sources"] = sorted(cl["sources"])
        cl["importance_score"] = compute_importance(cl, cl["corroboration_count"])
        cl.pop("_key", None)
        cl.pop("_tok", None)
        by_region.setdefault(cl["region"], []).append(cl)
    for reg in by_region:
        by_region[reg].sort(key=lambda x: (x["importance_score"], x["corroboration_count"]), reverse=True)
    return by_region


def _hashtag(word):
    return "#" + re.sub(r"[^a-zA-ZçğıöşüÇĞİÖŞÜ0-9]", "", word)


def build_tweets(item, tr_title, tr_summary):
    """Ağ gerektirmeyen yedek tweet metni."""
    tags = f"{_hashtag(item['country'])} {_hashtag(item['region'])}".strip()
    if item["importance_score"] >= 80 and len(tr_summary) > 120:
        t1 = f"🚨 {item['country']} ({item['region']}): {tr_title}"[:275]
        body = f"🔎 Detaylar: {tr_summary}"
        limit = 280 - len(tags) - 2
        if len(body) > limit:
            body = body[: limit - 3].strip() + "..."
        return [t1, f"{body}\n\n{tags}"]
    body = f"📍 {item['country']} ({item['region']}): {tr_title}. {tr_summary}".strip()
    limit = 280 - len(tags) - 2
    if len(body) > limit:
        body = body[: limit - 3].strip() + "..."
    return [f"{body}\n\n{tags}"]


def gemini_rewrite(item, tr_title, tr_summary):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key or genai is None:
        return None
    try:
        client = genai.Client(api_key=key)
        prompt = (
            f"Bölge: {item['region']} | Ülke: {item['country']} | Önem Skoru: {item['importance_score']}/100\n"
            "Bu haberi kendi editoryal üslubunla, tamamen Türkçe, link içermeyen, "
            "en fazla 240 karakterlik tek bir X gönderisi olarak yeniden yaz ve sonuna 2 Türkçe hashtag ekle. "
            "Haberde olmayan hiçbir bilgi ekleme:\n"
            f"Başlık: {tr_title}\nÖzet: {tr_summary}")
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        text = (resp.text or "").strip()
        return [text[:280]] if text else None
    except Exception as exc:
        log.warning("Gemini yeniden yazım hatası: %s", exc)
        return None


# ----------------------------------------------------------------------------
# YAYINCI: haber kartı, X, Telegram
# ----------------------------------------------------------------------------
_FONTS_BOLD = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:\\Windows\\Fonts\\arialbd.ttf",
               "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
_FONTS_REG = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:\\Windows\\Fonts\\arial.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf"]


def _ttf(cands, size):
    for p in cands:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_news_card(item, tr_title, tr_summary, out_path=CARD_PATH):
    if Image is None:
        return None
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1200, 675), (15, 23, 42))
    d = ImageDraw.Draw(img)
    for y in range(675):
        d.line([(0, y), (1200, y)], fill=(int(15 + y / 675 * 15), int(23 + y / 675 * 18), int(42 + y / 675 * 26)))
    accent = (220, 38, 38) if item["region"] == "Türkiye" else (37, 99, 235)
    d.rectangle([(0, 0), (1200, 14)], fill=accent)
    d.rectangle([(72, 64), (480, 112)], fill=accent)
    d.text((92, 76), f"{item['region'].upper()} • {item['country'].upper()}", fill=(255, 255, 255),
           font=_ttf(_FONTS_BOLD, 20))
    d.text((72, 150), textwrap.fill(tr_title, width=42), fill=(255, 255, 255), font=_ttf(_FONTS_BOLD, 38), spacing=10)
    d.text((72, 360), textwrap.fill(tr_summary[:230], width=68), fill=(203, 213, 225), font=_ttf(_FONTS_REG, 23),
           spacing=8)
    d.line([(72, 575), (1128, 575)], fill=(51, 65, 85), width=2)
    brand = os.getenv("BRAND_HANDLE", "@kurehaber360")
    d.text((72, 602), f"{brand} • Önem Skoru: {item['importance_score']}/100", fill=(148, 163, 184),
           font=_ttf(_FONTS_BOLD, 19))
    img.save(str(out_path), "PNG")
    return str(out_path)


def send_telegram_report(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_REPORT_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat_id, "text": message[:4000]}, timeout=10)
        return True
    except Exception as exc:
        log.warning("Telegram rapor hatası: %s", exc)
        return False


def x_keys_ready():
    keys = [os.getenv(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")]
    return all(keys) and tweepy is not None


def post_thread_to_x(tweets, media_path=None):
    """Paylaşılan tweet sayısını döndürür (0 = hiçbir şey paylaşılmadı)."""
    if not x_keys_ready():
        log.info("[ÖNİZLEME - X anahtarı yok] %d tweet:\n%s", len(tweets), "\n---\n".join(tweets))
        return 0
    k = [os.getenv(n) for n in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")]
    media_ids = None
    if media_path and os.path.exists(media_path):
        try:
            api_v1 = tweepy.API(tweepy.OAuth1UserHandler(k[0], k[1], k[2], k[3]))
            media_ids = [api_v1.media_upload(filename=media_path).media_id]
        except Exception as exc:  # ücretsiz katmanda görsel yükleme kapalı olabilir
            log.warning("Görsel yüklenemedi, metin olarak paylaşılacak: %s", exc)
    client = tweepy.Client(consumer_key=k[0], consumer_secret=k[1], access_token=k[2], access_token_secret=k[3])
    posted, reply_to = 0, None
    for idx, text in enumerate(tweets):
        try:
            resp = client.create_tweet(text=text, media_ids=media_ids if idx == 0 else None,
                                       in_reply_to_tweet_id=reply_to)
            reply_to = resp.data["id"]
            posted += 1
        except Exception as exc:
            log.error("X paylaşım hatası: %s", exc)
            break
    if posted:
        log_x_tweets(posted)
        log.info("X'te %d tweet paylaşıldı.", posted)
    return posted


def publish_article(art):
    """Kayıtlı bir haberi X'e gönderir. (başarılı_mı, mesaj)"""
    if not x_keys_ready():
        return False, "X API anahtarları tanımlı değil."
    tr_title, tr_summary = art["title_tr"], art["summary_tr"]
    item = {"country": art["country"], "region": art["region"], "importance_score": art["importance_score"]}
    planned = (art.get("x_post") or "").split("\n---\n")
    if x_tweets_today() + len([t for t in planned if t.strip()]) > X_DAILY_TWEET_LIMIT:
        return False, f"Günlük X limiti ({X_DAILY_TWEET_LIMIT} tweet) doldu."
    tweets = gemini_rewrite(item, tr_title, tr_summary) or planned
    tweets = [t for t in tweets if t.strip()]
    if not tweets:
        return False, "Tweet metni boş."
    card = generate_news_card({**item}, tr_title, tr_summary)
    n = post_thread_to_x(tweets, card)
    if n:
        mark_posted(art["uid"], "\n---\n".join(tweets))
        return True, f"Paylaşıldı: {tr_title[:70]}"
    return False, "X paylaşımı başarısız oldu (günlüğe bakın)."


# ----------------------------------------------------------------------------
# BOT: tarama döngüsü
# ----------------------------------------------------------------------------
cycle_lock = threading.Lock()
BOT_STATE = {"last_cycle_at": None, "last_result": None, "running": False}


def run_cycle(manual=False):
    if not cycle_lock.acquire(blocking=False):
        return {"ok": False, "message": "Tarama zaten sürüyor."}
    BOT_STATE["running"] = True
    try:
        started = time.time()
        tr_items = fetch_tr_rss_and_telegram()
        country_items, health = fetch_all_countries(COUNTRIES)
        raw = tr_items + country_items

        # 1) Aynı başlığı tek kayda indir, daha önce görülenleri çeviriden ÖNCE ele
        by_uid = {}
        for it in raw:
            uid = hashlib.sha256(it["title"].lower().encode("utf-8")).hexdigest()[:16]
            it["uid"] = uid
            by_uid.setdefault(uid, it)
        seen = seen_uids(by_uid.keys())
        fresh = [it for uid, it in by_uid.items() if uid not in seen]

        # 2) Çevir (başarısız yabancı başlıklar bu döngüde elenir), kümele, puanla
        translated = translate_titles(fresh)
        ranked = cluster_and_rank_by_region(translated)

        # 3) Bölge başına en iyi N haberi kaydet
        saved = []
        for region, stories in ranked.items():
            for item in stories[:TOP_PER_REGION]:
                tr_title = item["title_tr"]
                tr_summary, ok = translate_text(item["summary"], item["iso"])
                if not ok or not tr_summary:
                    tr_summary = tr_title
                tweets = build_tweets(item, tr_title, tr_summary)
                rec = {"uid": item["uid"], "country": item["country"], "iso": item["iso"],
                       "region": item["region"], "source": item["source"], "title_raw": item["title"],
                       "title_tr": tr_title, "summary_tr": tr_summary, "x_post": "\n---\n".join(tweets),
                       "importance_score": item["importance_score"],
                       "corroboration_count": item["corroboration_count"], "sources": item["sources"],
                       "url": item.get("link", "")}
                save_article(rec)
                saved.append(rec)

        # 4) Otomatik X paylaşımı (yalnızca yüksek puanlı, sınırlı sayıda)
        posted = 0
        if X_AUTO_POST and x_keys_ready():
            cands = [r for r in saved if r["importance_score"] >= X_MIN_SCORE
                     and r["corroboration_count"] >= X_MIN_SOURCES]
            cands.sort(key=lambda r: (r["importance_score"], r["corroboration_count"]), reverse=True)
            for rec in cands[:X_MAX_PER_CYCLE]:
                ok, msg = publish_article(rec)
                log.info("Otomatik paylaşım: %s", msg)
                if ok:
                    posted += 1
                elif "limit" in msg.lower():
                    break

        result = {"ok": True, "scanned": len(raw), "new": len(fresh), "saved": len(saved), "posted": posted,
                  "countries_ok": health["ok"], "countries_failed": health["failed"],
                  "seconds": round(time.time() - started, 1)}
        BOT_STATE["last_cycle_at"] = utcnow().isoformat()
        BOT_STATE["last_result"] = result
        log.info("Döngü bitti: %s", result)
        if posted:
            send_telegram_report(f"KüreHaber 360° Raporu: {health['ok']}/{len(COUNTRIES)} ülke tarandı, "
                                 f"{posted} haber X'te paylaşıldı.")
        result["message"] = (f"Tarama bitti: {len(saved)} haber kaydedildi, {posted} paylaşıldı "
                             f"({health['ok']}/{len(COUNTRIES)} ülke).")
        return result
    except Exception as exc:
        log.exception("Tarama döngüsü hatası")
        BOT_STATE["last_result"] = {"ok": False, "error": str(exc)}
        return {"ok": False, "message": f"Tarama hatası: {exc}"}
    finally:
        BOT_STATE["running"] = False
        cycle_lock.release()


def build_digest(n=5):
    rows = top_recent(n, 24)
    if not rows:
        return "Son 24 saatte kayıtlı haber yok."
    lines = ["KüreHaber 360° — Günün Özeti"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. [{r['region']}] {r['title_tr']} ({r['importance_score']}/100)")
    return "\n".join(lines)


def publish_top(n):
    if not cycle_lock.acquire(blocking=False):
        return {"ok": False, "message": "Tarama sürüyor, birazdan tekrar deneyin."}
    try:
        arts = top_unposted(n)
        if not arts:
            return {"ok": False, "message": "Paylaşılacak yeni haber yok."}
        msgs, ok_count = [], 0
        for a in arts:
            ok, msg = publish_article(a)
            msgs.append(msg)
            ok_count += 1 if ok else 0
            if not ok and "limit" in msg.lower():
                break
        return {"ok": ok_count > 0, "message": f"{ok_count}/{len(arts)} paylaşıldı. " + " | ".join(msgs)[:300]}
    finally:
        cycle_lock.release()


def handle_command(cmd):
    cmd = (cmd or "").strip().lower()
    if cmd.startswith("/tara"):
        if cycle_lock.locked():
            return {"ok": False, "message": "Tarama zaten sürüyor."}
        threading.Thread(target=run_cycle, kwargs={"manual": True}, daemon=True).start()
        return {"ok": True, "message": "Tarama başlatıldı (1-2 dk sürebilir); haberler arayüze düşecek."}
    if cmd.startswith("/ozet"):
        text = build_digest()
        sent = send_telegram_report(text)
        return {"ok": True, "message": text + ("\n(Telegram'a gönderildi)" if sent else "")}
    if cmd.startswith("/paylas"):
        parts = cmd.split()
        try:
            n = max(1, min(5, int(parts[1]))) if len(parts) > 1 else 1
        except ValueError:
            n = 1
        return publish_top(n)
    return {"ok": False, "message": f"Bilinmeyen komut: {cmd}. Kullanılabilir: /tara /ozet /paylas N"}


def bot_loop(stop):
    log.info("Bot döngüsü başladı (%d ülke, %d sn aralık).", len(COUNTRIES), SCAN_INTERVAL)
    stop.wait(3)
    while not stop.is_set():
        try:
            if within_active_hours():
                run_cycle()
            else:
                log.info("Aktif saatler dışında, bekleniyor...")
        except Exception:
            log.exception("Bot döngüsü beklenmedik hata (devam ediliyor)")
        stop.wait(SCAN_INTERVAL)


# ----------------------------------------------------------------------------
# PWA: manifest, service worker, ikonlar
# ----------------------------------------------------------------------------
MANIFEST = {
    "name": "KüreHaber 360°", "short_name": "KüreHaber",
    "description": "Türkiye ve dünyadan otomatik haber tarayıcı ve X yayın stüdyosu",
    "start_url": "./", "scope": "./", "display": "standalone",
    "background_color": "#0f172a", "theme_color": "#1d4ed8", "orientation": "portrait-primary",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
    ],
    "version": APP_VERSION,
}

SW_JS = """const CACHE_NAME = 'kurehaber-360-v%s';
const SHELL = ['./', './manifest.json', './icon-192.png'];
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((c) => c.addAll(SHELL)).catch(() => {}));
});
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(
    fetch(req).then((res) => {
      if (res && res.ok) {
        const copy = res.clone();
        caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
      }
      return res;
    }).catch(() =>
      caches.match(req).then((hit) => hit || (req.mode === 'navigate' ? caches.match('./') : undefined))
    )
  );
});
""" % APP_VERSION

_icon_cache = {}


def make_icon_png(size):
    """Mavi küre + radar halkası ikonu (Pillow ile çizilir). Klasörde icon-<boyut>.png varsa o kullanılır."""
    name = "apple-touch-icon.png" if size == 180 else f"icon-{size}.png"
    custom = BASE_DIR / name
    if custom.exists():
        return custom.read_bytes()
    if size in _icon_cache:
        return _icon_cache[size]
    if Image is None:
        return b""
    S = size * 4
    img = Image.new("RGBA", (S, S), (15, 23, 42, 255))
    d = ImageDraw.Draw(img)
    c, r, R = S / 2, S * 0.28, S * 0.40
    lw = max(2, int(S * 0.010))
    d.ellipse([c - r, c - r, c + r, c + r], fill=(29, 78, 216, 255), outline=(147, 197, 253, 255), width=lw * 2)
    for k in (-0.5, 0.0, 0.5):
        y = c + k * r
        half = math.sqrt(max(0.0, r * r - (k * r) ** 2))
        d.line([c - half, y, c + half, y], fill=(147, 197, 253, 190), width=lw)
    d.ellipse([c - r * 0.45, c - r, c + r * 0.45, c + r], outline=(147, 197, 253, 190), width=lw)
    d.line([c, c - r, c, c + r], fill=(147, 197, 253, 190), width=lw)
    d.ellipse([c - R, c - R, c + R, c + R], outline=(34, 211, 238, 255), width=max(3, int(S * 0.016)))
    d.arc([c - R, c - R, c + R, c + R], start=-80, end=-10, fill=(251, 146, 60, 255), width=max(4, int(S * 0.03)))
    bx, by = c + R * math.cos(math.radians(-45)), c + R * math.sin(math.radians(-45))
    br = S * 0.025
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=(251, 146, 60, 255))
    img = img.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    _icon_cache[size] = buf.getvalue()
    return _icon_cache[size]


# ----------------------------------------------------------------------------
# WEB SUNUCUSU (Starlette + uvicorn)
# ----------------------------------------------------------------------------
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

_stop = threading.Event()
_fail_count = {}


async def page_index(request):
    p = BASE_DIR / "index.html"
    if p.exists():
        return FileResponse(str(p), headers={"Cache-Control": "no-cache"})
    return JSONResponse({"status": "KüreHaber 360° API aktif", "endpoints": ["/api/news", "/api/health"]})


async def page_manifest(request):
    return Response(json.dumps(MANIFEST, ensure_ascii=False), media_type="application/manifest+json",
                    headers={"Cache-Control": "no-cache"})


async def page_sw(request):
    return Response(SW_JS, media_type="application/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


def _icon_route(size):
    async def handler(request):
        data = make_icon_png(size)
        if not data:
            return Response(status_code=404)
        return Response(data, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})
    return handler


async def api_news(request):
    q = request.query_params
    try:
        limit = int(q.get("limit", "50"))
        hours = float(q["hours"]) if q.get("hours") else None
    except ValueError:
        return JSONResponse({"error": "limit/hours sayı olmalı"}, status_code=400)
    return JSONResponse(await run_in_threadpool(list_news, q.get("region"), limit, hours))


async def api_health(request):
    stats = await run_in_threadpool(db_stats)
    return JSONResponse({"status": "ok", "version": APP_VERSION, **stats,
                         "bot": BOT_STATE, "x_tweets_today": await run_in_threadpool(x_tweets_today),
                         "x_daily_limit": X_DAILY_TWEET_LIMIT, "x_auto_post": X_AUTO_POST,
                         "commands_enabled": bool(API_TOKEN)})


async def api_command(request):
    if not API_TOKEN:
        return JSONResponse({"ok": False, "message": "Sunucuda API_TOKEN ayarlı değil; komutlar kapalı."},
                            status_code=403)
    ip = request.client.host if request.client else "?"
    given = request.headers.get("x-token", "")
    auth = request.headers.get("authorization", "")
    if not given and auth.lower().startswith("bearer "):
        given = auth[7:]
    if not hmac.compare_digest(given.encode("utf-8"), API_TOKEN.encode("utf-8")):
        _fail_count[ip] = _fail_count.get(ip, 0) + 1
        import asyncio
        await asyncio.sleep(min(5, _fail_count[ip]))  # kaba kuvveti yavaşlat
        return JSONResponse({"ok": False, "message": "Şifre hatalı."}, status_code=401)
    _fail_count.pop(ip, None)
    try:
        body = await request.json()
    except Exception:
        body = {}
    result = await run_in_threadpool(handle_command, str((body or {}).get("command", "")))
    return JSONResponse(result)


@asynccontextmanager
async def lifespan(app):
    init_db()
    if os.getenv("RUN_BOT", "1").strip() not in ("0", "false", "no"):
        threading.Thread(target=bot_loop, args=(_stop,), daemon=True).start()
    yield
    _stop.set()


def make_app():
    origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
    return Starlette(
        routes=[
            Route("/", page_index), Route("/index.html", page_index),
            Route("/manifest.json", page_manifest), Route("/sw.js", page_sw),
            Route("/icon-192.png", _icon_route(192)), Route("/icon-512.png", _icon_route(512)),
            Route("/apple-touch-icon.png", _icon_route(180)),
            Route("/api/news", api_news), Route("/api/health", api_health),
            Route("/api/command", api_command, methods=["POST"]),
        ],
        middleware=[Middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "OPTIONS"],
                               allow_headers=["Content-Type", "X-Token", "Authorization"])],
        lifespan=lifespan,
    )


app = make_app()


def main():
    if "--once" in sys.argv:
        init_db()
        print(json.dumps(run_cycle(manual=True), ensure_ascii=False, indent=2))
        return
    import uvicorn
    if not API_TOKEN:
        log.warning("API_TOKEN tanımlı değil: arayüzden bot komutları (/tara /ozet /paylas) kapalı.")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")


if __name__ == "__main__":
    main()
