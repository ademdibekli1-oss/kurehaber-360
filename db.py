import sqlite3
import json
from datetime import datetime

DB_PATH = "kurehaber.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS articles (
                uid TEXT PRIMARY KEY,
                country TEXT,
                iso TEXT,
                region TEXT,
                source TEXT,
                title_raw TEXT,
                title_tr TEXT,
                summary_tr TEXT,
                x_post TEXT,
                importance_score INTEGER,
                corroboration_count INTEGER,
                sources_json TEXT,
                posted_to_x INTEGER DEFAULT 0,
                created_at TEXT
            )
        """)
        conn.commit()


def is_seen(uid):
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM articles WHERE uid = ?", (uid,)).fetchone()
        return row is not None


def save_article(record):
    with get_conn() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO articles (
                uid, country, iso, region, source, title_raw, title_tr, summary_tr,
                x_post, importance_score, corroboration_count, sources_json, posted_to_x, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            record["uid"],
            record["country"],
            record["iso"],
            record["region"],
            record["source"],
            record["title_raw"],
            record["title_tr"],
            record["summary_tr"],
            record["x_post"],
            record["importance_score"],
            record["corroboration_count"],
            json.dumps(record["sources"], ensure_ascii=False),
            1 if record.get("posted_to_x") else 0,
            datetime.utcnow().isoformat()
        ))
        conn.commit()
