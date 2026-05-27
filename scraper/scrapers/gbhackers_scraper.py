#!/usr/bin/env python3
"""
GBHackers Scraper

Scrapes cybersecurity news from GBHackers via their RSS feed.
Falls back to web scraping if RSS is unavailable.
Note: GBHackers uses Cloudflare protection which may block direct HTTP requests.

Dependencies (install with uv):
    uv add requests beautifulsoup4 lxml

Usage:
    python gbhackers_scraper.py          # Scrape 50 articles (default)
    python gbhackers_scraper.py 30       # Scrape 30 articles
"""

import os
import json
import csv
import sys
import time
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from email.utils import parsedate_to_datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
DATA_DIR = os.path.join(PROJECT_ROOT, "data", "scraped")
os.makedirs(DATA_DIR, exist_ok=True)

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

OUTPUT_FILE_MD = os.path.join(DATA_DIR, f"gbhackers_articles_{TIMESTAMP}.md")
OUTPUT_FILE_JSON = os.path.join(DATA_DIR, f"gbhackers_articles_{TIMESTAMP}.json")
OUTPUT_FILE_CSV = os.path.join(DATA_DIR, f"gbhackers_articles_{TIMESTAMP}.csv")

BASE_URL = "https://gbhackers.com"
RSS_URL = "https://gbhackers.com/feed/"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/115.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Cache-Control": "max-age=0",
}


def get_articles_from_rss(max_articles=50):
    headers = {**HEADERS, "Accept": "application/rss+xml, application/xml, text/xml, */*"}
    try:
        response = requests.get(RSS_URL, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "xml")

        items = soup.find_all("item")[:max_articles]
        articles = []

        for item in items:
            title_tag = item.find("title")
            link_tag = item.find("link")
            date_tag = item.find("pubDate")
            author_tag = item.find("author") or item.find("dc:creator")
            desc_tag = item.find("description") or item.find("content:encoded")

            url = link_tag.get_text(strip=True) if link_tag else "#"
            date = "N/A"
            if date_tag:
                try:
                    dt = parsedate_to_datetime(date_tag.get_text())
                    date = dt.strftime("%B %d, %Y")
                except Exception:
                    date = date_tag.get_text(strip=True)[:10]

            content = ""
            if desc_tag:
                content_soup = BeautifulSoup(desc_tag.get_text(), "lxml")
                content = content_soup.get_text(separator=" ", strip=True)

            articles.append(
                {
                    "source": "GBHackers",
                    "title": title_tag.get_text(strip=True) if title_tag else "No title",
                    "author": author_tag.get_text(strip=True) if author_tag else "Unknown",
                    "date": date,
                    "url": url,
                    "content": content or (title_tag.get_text(strip=True) if title_tag else ""),
                }
            )

        return articles
    except Exception as e:
        print(f"Error fetching GBHackers RSS: {e}")
        return []


def get_article_links(max_articles=50):
    headers = HEADERS
    try:
        response = requests.get(BASE_URL, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "lxml")

        links = []
        seen = set()

        for a in soup.find_all("a", href=True):
            href = a.get("href")
            if href and ("/news/" in href or "/cyber" in href) and href not in seen:
                if href.startswith("http"):
                    seen.add(href)
                    links.append(href)
                elif href.startswith("/"):
                    seen.add(BASE_URL + href)
                    links.append(BASE_URL + href)

            if len(links) >= max_articles:
                break

        return links
    except Exception as e:
        print(f"Error fetching homepage: {e}")
        return []


def scrape_article(url, headers):
    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "lxml")

        title = "No title"
        author = "Unknown"
        date = "N/A"
        content = ""

        og_title = soup.find("meta", property="og:title")
        if og_title:
            title = og_title.get("content", "No title")

        meta_author = soup.find("meta", {"name": "author"})
        if meta_author:
            author = meta_author.get("content", "Unknown")

        date_meta = soup.find("meta", property="article:published_time")
        if date_meta:
            date_str = date_meta.get("content", "")
            try:
                date = datetime.fromisoformat(date_str.split("T")[0]).strftime(
                    "%B %d, %Y"
                )
            except Exception:
                date = date_str[:10] if date_str else "N/A"

        article_body = soup.find("article")
        if article_body:
            paragraphs = article_body.find_all("p")
            content = " ".join(
                p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)
            )
        else:
            content = title

        return {
            "source": "GBHackers",
            "title": title,
            "author": author,
            "date": date,
            "url": url,
            "content": content or title,
        }
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return None


def save_to_markdown(articles):
    with open(OUTPUT_FILE_MD, "w", encoding="utf-8") as f:
        f.write("# GBHackers Articles\n\n")
        f.write(f"**Scraped on:** {datetime.now().strftime('%B %d, %Y at %H:%M')}\n\n")
        f.write(f"**Total articles:** {len(articles)}\n\n")
        f.write("---\n\n")

        for i, article in enumerate(articles, 1):
            f.write(f"## {i}. {article['title'][:100]}...\n\n")
            f.write(f"- **Date:** {article['date']}\n")
            f.write(f"- **Author:** {article['author']}\n")
            f.write(f"- **URL:** {article['url']}\n\n")
            f.write(f"{article['content']}\n\n")
            f.write("---\n\n")

    print(f"Saved {len(articles)} articles to {OUTPUT_FILE_MD}")


def save_to_json(articles):
    with open(OUTPUT_FILE_JSON, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(articles)} articles to {OUTPUT_FILE_JSON}")


def save_to_csv(articles):
    with open(OUTPUT_FILE_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["source", "title", "author", "date", "url", "content"]
        )
        writer.writeheader()
        for article in articles:
            writer.writerow(
                {
                    "source": article.get("source", ""),
                    "title": article.get("title", ""),
                    "author": article.get("author", ""),
                    "date": article.get("date", ""),
                    "url": article.get("url", ""),
                    "content": article.get("content", ""),
                }
            )
    print(f"Saved {len(articles)} articles to {OUTPUT_FILE_CSV}")


def scrape(max_articles=50):
    print("=" * 50)
    print("Scraping GBHackers...")
    print("=" * 50)

    articles = get_articles_from_rss(max_articles)
    if articles:
        print(f"Found {len(articles)} articles via RSS")
    else:
        print("RSS failed, trying web scraping fallback...")
        links = get_article_links(max_articles)
        print(f"Found {len(links)} article links")

        for i, url in enumerate(links, 1):
            print(f"[{i}/{len(links)}] Scraping...")
            article = scrape_article(url, HEADERS)
            if article:
                articles.append(article)
            time.sleep(0.5)

    if articles:
        save_to_json(articles)
        save_to_csv(articles)
        save_to_markdown(articles)

    print(f"\nCompleted! Scraped {len(articles)} articles from GBHackers")
    return articles


if __name__ == "__main__":
    max_articles = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    scrape(max_articles)