#!/usr/bin/env python3
"""
Database initialization script.
Migrates data from JSON files to PostgreSQL if database is empty.
"""

import os
import sys
import json
from datetime import datetime
from contextlib import contextmanager

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    HAS_POSTGRES = True
except ImportError:
    HAS_POSTGRES = False
    print("[init] PostgreSQL not available, skipping migration")
    sys.exit(0)

DB_CONFIG = {
    "host": os.environ.get("POSTGRES_HOST", "localhost"),
    "port": int(os.environ.get("POSTGRES_PORT", "5432")),
    "dbname": os.environ.get("POSTGRES_DB", "threatwirenews"),
    "user": os.environ.get("POSTGRES_USER", "newsuser"),
    "password": os.environ.get("POSTGRES_PASSWORD", "newspass"),
}

SOURCE_MAP = {
    "thehackernews": {"name": "The Hacker News", "slug": "thn"},
    "thn": {"name": "The Hacker News", "slug": "thn"},
    "networkworld": {"name": "Network World", "slug": "nww"},
    "nww": {"name": "Network World", "slug": "nww"},
    "theregister": {"name": "The Register", "slug": "reg"},
    "reg": {"name": "The Register", "slug": "reg"},
    "cybernews": {"name": "CyberNews", "slug": "cn"},
    "cn": {"name": "CyberNews", "slug": "cn"},
    "gbhackers": {"name": "GBHackers", "slug": "gbh"},
    "gbh": {"name": "GBHackers", "slug": "gbh"},
}


@contextmanager
def get_db():
    conn = psycopg2.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()


def check_has_data():
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM articles")
                count = cur.fetchone()[0]
                return count > 0
    except Exception as e:
        print(f"[init] Error checking database: {e}")
        return False


def get_or_create_source(conn, source_name):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        slug = source_name.lower().replace(" ", "")
        cur.execute(
            "SELECT id FROM sources WHERE slug = %s",
            (slug,)
        )
        row = cur.fetchone()
        if row:
            return row["id"]

        cur.execute(
            "INSERT INTO sources (name, slug, url, active) VALUES (%s, %s, %s, %s) RETURNING id",
            (source_name, slug, f"https://{slug}.com", True)
        )
        return cur.fetchone()["id"]


def parse_date(date_str):
    if not date_str:
        return None
    for fmt in ["%B %d, %Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]:
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return None


def migrate_articles():
    data_dir = os.environ.get("DATA_DIR", os.path.join(PROJECT_ROOT, "data", "scraped"))
    if not os.path.exists(data_dir):
        print(f"[init] No data directory found at {data_dir}, skipping migration")
        return

    articles = []
    for json_file in sorted(os.listdir(data_dir)):
        if not json_file.endswith("_articles_.json"):
            continue
        try:
            with open(os.path.join(data_dir, json_file), "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    articles.extend(data)
                elif isinstance(data, dict) and "articles" in data:
                    articles.extend(data["articles"])
        except (json.JSONDecodeError, IOError) as e:
            print(f"[init] Warning: Could not read {json_file}: {e}")

    if not articles:
        print("[init] No articles found to migrate")
        return

    print(f"[init] Found {len(articles)} articles to migrate")

    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT COUNT(*) FROM articles")
            existing = cur.fetchone()["count"]
            if existing > 0:
                print(f"[init] Database already has {existing} articles, skipping migration")
                return

        source_ids = {}
        for source_name in set(a.get("source", "Unknown") for a in articles):
            source_id = get_or_create_source(conn, source_name)
            source_ids[source_name] = source_id

        imported = 0
        for article in articles:
            source_name = article.get("source", "Unknown")
            source_id = source_ids.get(source_name)

            published_date = parse_date(article.get("date", ""))

            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """INSERT INTO articles (source_id, title, url, author, content, published_date, created_at, is_duplicate)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE)
                           ON CONFLICT DO NOTHING""",
                        (
                            source_id,
                            article.get("title", "Untitled"),
                            article.get("url", ""),
                            article.get("author", ""),
                            article.get("content", ""),
                            published_date,
                            datetime.now(),
                        )
                    )
                    if cur.rowcount > 0:
                        imported += 1
            except Exception as e:
                print(f"[init] Error inserting article: {e}")
                continue

        conn.commit()
        print(f"[init] Migrated {imported} articles to PostgreSQL")


def create_schema():
    schema_path = os.environ.get("SCHEMA_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql"))
    if not os.path.exists(schema_path):
        print(f"[init] No schema file found, skipping schema creation")
        return False

    print(f"[init] Applying schema from {schema_path}...")
    with open(schema_path, "r") as f:
        schema_sql = f.read()

    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
        conn.commit()
    print("[init] Schema applied successfully")
    return True


def main():
    print("[init] Starting database initialization...")

    if not HAS_POSTGRES:
        print("[init] PostgreSQL not available")
        return

    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        print("[init] PostgreSQL connection OK")
    except Exception as e:
        print(f"[init] Could not connect to PostgreSQL: {e}")
        return

    create_schema()

    if check_has_data():
        print("[init] Database already has data")
        return

    migrate_articles()
    print("[init] Database initialization complete")


if __name__ == "__main__":
    main()
