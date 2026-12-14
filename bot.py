import os
import sys
import time
import json
import hashlib
import logging
from datetime import datetime
from dotenv import load_dotenv

import db
import scanner
import editor
import publisher

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

REGIONAL_OUTPUT_FILE = "latest_regional_feed.json"


def within_active_hours():
    start_h = int(os.getenv("ACTIVE_START_HOUR", "8"))
    end_h = int(os.getenv("ACTIVE_END_HOUR", "23"))
    hour = datetime.now().hour
    return start_h <= hour <= end_h


def run_cycle(countries):
    tr_items = scanner.fetch_tr_rss_and_telegram()
    country_items, health = scanner.fetch_all_countries(countries)
    ranked_by_region = editor.cluster_and_rank_by_region(tr_items + country_items)

    regional_export = {}
    posted_count = 0

    for region, stories in ranked_by_region.items():
        regional_export[region] = []
        for item in stories[:3]:
            uid = hashlib.sha256(item["title"].lower().encode("utf-8")).hexdigest()[:16]
            tr_title, tr_summary, tweets = editor.rewrite_regionally_in_turkish(item)
            regional_export[region].append({
                "uid": uid,
                "country": item["country"],
                "importance_score": item["importance_score"],
                "corroboration_count": item["corroboration_count"],
                "title_tr": tr_title,
                "summary_tr": tr_summary,
                "x_thread": tweets,
                "sources": item["sources"],
            })

            if not db.is_seen(uid):
                card_file = publisher.generate_news_card(item, tr_title, tr_summary)
                posted = publisher.post_thread_to_x(tweets, card_file)
                db.save_article({
                    "uid": uid,
                    "country": item["country"],
                    "iso": item["iso"],
                    "region": item["region"],
                    "source": item["source"],
                    "title_raw": item["title"],
                    "title_tr": tr_title,
                    "summary_tr": tr_summary,
                    "x_post": "\n---\n".join(tweets),
                    "importance_score": item["importance_score"],
                    "corroboration_count": item["corroboration_count"],
                    "sources": item["sources"],
                    "posted_to_x": posted,
                })
                if posted:
                    posted_count += 1

    with open(REGIONAL_OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(regional_export, f, ensure_ascii=False, indent=2)

    if posted_count > 0:
        publisher.send_telegram_report(
            f"KüreHaber 360° Raporu: {health['ok']}/{len(countries)} ülke aktif tarandı, {posted_count} öncelikli haber X'te paylaşıldı."
        )


def main():
    db.init_db()
    countries = scanner.load_countries()
    interval = int(os.getenv("SCAN_INTERVAL_SEC", "300"))
    run_once = "--once" in sys.argv
    logging.info("KüreHaber 360° Tam Sistem Botu başlatıldı (%d ülke).", len(countries))

    while True:
        if run_once or within_active_hours():
            run_cycle(countries)
        else:
            logging.info("Aktif paylaşım saatleri dışında, bekleniyor...")

        if run_once:
            break
        time.sleep(interval)


if __name__ == "__main__":
    main()
