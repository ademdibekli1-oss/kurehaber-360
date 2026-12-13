import os
import logging
import textwrap
import requests
from PIL import Image, ImageDraw, ImageFont

try:
    import tweepy
except ImportError:
    tweepy = None

CARD_PATH = "latest_card.png"

FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:\\Windows\\Fonts\\arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]
FONT_CANDIDATES_REG = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def load_ttf(candidates, size):
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_news_card(item, tr_title, tr_summary, out_path=CARD_PATH):
    img = Image.new("RGB", (1200, 675), (15, 23, 42))
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient
    for y in range(675):
        r = int(15 + (y / 675) * 15)
        g = int(23 + (y / 675) * 18)
        b = int(42 + (y / 675) * 26)
        draw.line([(0, y), (1200, y)], fill=(r, g, b))

    accent = (220, 38, 38) if item["region"] == "Türkiye" else (37, 99, 235)
    draw.rectangle([(0, 0), (1200, 14)], fill=accent)
    draw.rectangle([(72, 64), (480, 112)], fill=accent)

    font_badge = load_ttf(FONT_CANDIDATES_BOLD, 20)
    font_title = load_ttf(FONT_CANDIDATES_BOLD, 38)
    font_body = load_ttf(FONT_CANDIDATES_REG, 23)
    font_meta = load_ttf(FONT_CANDIDATES_BOLD, 19)

    draw.text((92, 76), f"{item['region'].upper()} • {item['country'].upper()}", fill=(255, 255, 255), font=font_badge)
    draw.text((72, 150), textwrap.fill(tr_title, width=42), fill=(255, 255, 255), font=font_title, spacing=10)
    draw.text((72, 360), textwrap.fill(tr_summary[:230], width=68), fill=(203, 213, 225), font=font_body, spacing=8)

    draw.line([(72, 575), (1128, 575)], fill=(51, 65, 85), width=2)
    brand = os.getenv("BRAND_HANDLE", "@kurehaber360")
    draw.text((72, 602), f"{brand} • Önem Skoru: {item['importance_score']}/100", fill=(148, 163, 184), font=font_meta)
    img.save(out_path, "PNG")
    return out_path


def send_telegram_report(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_REPORT_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=10,
        )
    except Exception as exc:
        logging.warning("Telegram rapor hatası: %s", exc)


def post_thread_to_x(tweets, media_path=None):
    api_key = os.getenv("X_API_KEY")
    api_secret = os.getenv("X_API_SECRET")
    access_token = os.getenv("X_ACCESS_TOKEN")
    access_secret = os.getenv("X_ACCESS_SECRET")

    if not all([api_key, api_secret, access_token, access_secret]) or tweepy is None:
        logging.info("[ÖNİZLEME - X API Anahtarı Yok] Paylaşılacak Zincir (%d tweet):\n%s\n---", len(tweets), "\n---\n".join(tweets))
        return False

    media_ids = None
    if media_path and os.path.exists(media_path):
        auth = tweepy.OAuth1UserHandler(api_key, api_secret, access_token, access_secret)
        api_v1 = tweepy.API(auth)
        media = api_v1.media_upload(filename=media_path)
        media_ids = [media.media_id]

    client = tweepy.Client(
        consumer_key=api_key,
        consumer_secret=api_secret,
        access_token=access_token,
        access_token_secret=access_secret,
    )

    reply_to_id = None
    for idx, text in enumerate(tweets):
        resp = client.create_tweet(
            text=text,
            media_ids=media_ids if idx == 0 else None,
            in_reply_to_tweet_id=reply_to_id,
        )
        reply_to_id = resp.data["id"]

    logging.info("X'te %d parçalı görselli gönderi paylaşıldı.", len(tweets))
    return True
