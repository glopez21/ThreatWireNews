#!/usr/bin/env python3
"""
NetworkWorld Scraper

This module scrapes articles from NetworkWorld using their RSS feed.
RSS provides a more stable and faster method of obtaining articles
without needing to parse individual pages.

Dependencies (install with uv):
    uv add requests beautifulsoup4 lxml

Usage:
    python networkworld_scraper.py          # Scrape 50 articles (default)
    python networkworld_scraper.py 30       # Scrape 30 articles
"""

# =============================================================================
# Standard Library Imports
# =============================================================================
import os  # Operating system interface for path operations
import json  # JSON serialization
import csv  # CSV file operations
import sys  # Command-line argument parsing
import time

# =============================================================================
# Third-Party Imports
# =============================================================================
import requests  # HTTP client for fetching web pages
from bs4 import BeautifulSoup  # HTML/XML parsing library
from datetime import datetime  # Date and time handling
from email.utils import parsedate_to_datetime  # RSS date parsing

# =============================================================================
# Path Configuration
# =============================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
DATA_DIR = os.path.join(PROJECT_ROOT, "data", "scraped")
os.makedirs(DATA_DIR, exist_ok=True)

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

OUTPUT_FILE_MD = os.path.join(DATA_DIR, f"networkworld_articles_{TIMESTAMP}.md")
OUTPUT_FILE_JSON = os.path.join(DATA_DIR, f"networkworld_articles_{TIMESTAMP}.json")
OUTPUT_FILE_CSV = os.path.join(DATA_DIR, f"networkworld_articles_{TIMESTAMP}.csv")

# =============================================================================
# Website Configuration
# =============================================================================
RSS_URL = "https://www.networkworld.com/feed/"
BASE_URL = "https://www.networkworld.com"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def request_with_retry(url, headers, max_retries=3, timeout=15):
    for attempt in range(max_retries):
        try:
            response = requests.get(url, headers=headers, timeout=timeout)
            if response.status_code == 403:
                if attempt < max_retries - 1:
                    wait = (2 ** attempt) + (0.5 * attempt)
                    print(f"  403 Forbidden, retrying in {wait:.1f}s (attempt {attempt+1}/{max_retries})...")
                    time.sleep(wait)
                    continue
                return response
            response.raise_for_status()
            return response
        except requests.exceptions.RequestException as e:
            if attempt < max_retries - 1:
                wait = (2 ** attempt) + (0.5 * attempt)
                print(f"  Request error: {e}, retrying in {wait:.1f}s...")
                time.sleep(wait)
            else:
                raise
    return None


def scrape_article(url, headers):
    """
    Scrape detailed content from a single article.

    Args:
        url: Article URL
        headers: HTTP request headers

    Returns:
        dict: Article information dictionary, or None on failure
    """
    try:
        response = request_with_retry(url, headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "lxml")

        title = "No title"
        author = "Unknown"
        date = "N/A"
        content = ""

        # Extract title from Open Graph meta tag
        og_title = soup.find("meta", property="og:title")
        if og_title:
            title = og_title.get("content", "No title")

        # Extract author from meta tag
        meta_author = soup.find("meta", {"name": "author"})
        if meta_author:
            author = meta_author.get("content", "Unknown")

        # Extract date from article:published_time
        date_meta = soup.find("meta", property="article:published_time")
        if date_meta:
            date_str = date_meta.get("content", "")
            try:
                date = datetime.fromisoformat(date_str.split("T")[0]).strftime(
                    "%B %d, %Y"
                )
            except:
                date = date_str[:10] if date_str else "N/A"

        # Extract content from article tag
        article_body = soup.find("article")
        if article_body:
            paragraphs = article_body.find_all("p")
            content = " ".join(
                p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)
            )
        else:
            content = title

        return {
            "source": "NetworkWorld",
            "title": title,
            "author": author,
            "date": date,
            "url": url,
            "content": content or title,
        }
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return None


def get_articles_from_rss(max_articles=50):
    """
    Fetch article list from RSS feed.

    Args:
        max_articles: Maximum number of articles to fetch (default: 50)

    Returns:
        list: List of article dictionaries

    Note:
        - RSS provides fast and stable access
        - Contains title, link, date, and author information
        - No need to make additional requests for each article
    """
    headers = HEADERS
    try:
        response = request_with_retry(RSS_URL, headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "xml")  # Use XML parser for RSS

        articles = []
        items = soup.find_all("item")[:max_articles]  # Get first N items

        for item in items:
            # Extract each field
            title_tag = item.find("title")
            link_tag = item.find("link")
            date_tag = item.find("pubDate")
            author_tag = item.find("author") or item.find("dc:creator")

            url = link_tag.get_text(strip=True) if link_tag else "#"
            date = "N/A"

            # Parse RSS date format
            if date_tag:
                try:
                    dt = parsedate_to_datetime(date_tag.get_text())
                    date = dt.strftime("%B %d, %Y")
                except:
                    pass

            articles.append(
                {
                    "source": "NetworkWorld",
                    "title": title_tag.get_text(strip=True)
                    if title_tag
                    else "No title",
                    "author": author_tag.get_text(strip=True)
                    if author_tag
                    else "Unknown",
                    "date": date,
                    "url": url,
                    "content": title_tag.get_text(strip=True) if title_tag else "",
                }
            )

        return articles
    except Exception as e:
        print(f"Error fetching RSS: {e}")
        return []


def save_to_markdown(articles):
    """Save articles in Markdown format"""
    with open(OUTPUT_FILE_MD, "w", encoding="utf-8") as f:
        f.write("# NetworkWorld Articles\n\n")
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
    """Save articles in JSON format"""
    with open(OUTPUT_FILE_JSON, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(articles)} articles to {OUTPUT_FILE_JSON}")


def save_to_csv(articles):
    """Save articles in CSV format"""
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
    """Main scraping function"""
    print("=" * 50)
    print("Scraping NetworkWorld...")
    print("=" * 50)

    articles = get_articles_from_rss(max_articles)
    print(f"Found {len(articles)} articles from RSS")

    if articles:
        save_to_json(articles)
        save_to_csv(articles)
        save_to_markdown(articles)

    print(f"\nCompleted! Scraped {len(articles)} articles from NetworkWorld")
    return articles


if __name__ == "__main__":
    max_articles = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    scrape(max_articles)
