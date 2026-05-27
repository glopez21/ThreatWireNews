#!/usr/bin/env python3
"""
CyberNews Scraper

This module scrapes cybersecurity news from the CyberNews website.

Dependencies (install with uv):
    uv add requests beautifulsoup4 lxml

Usage:
    python cybernews_scraper.py          # Scrape 50 articles (default)
    python cybernews_scraper.py 30       # Scrape 30 articles
"""

# =============================================================================
# Standard Library Imports
# =============================================================================
import os  # Operating system interface for path operations
import json  # JSON serialization
import csv  # CSV file operations
import sys  # Command-line argument parsing
import time  # Time delays to avoid rate limiting

# =============================================================================
# Third-Party Imports
# =============================================================================
import requests  # HTTP client for fetching web pages
from bs4 import BeautifulSoup  # HTML parsing library
from datetime import datetime  # Date and time handling

# =============================================================================
# Path Configuration
# =============================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
DATA_DIR = os.path.join(PROJECT_ROOT, "data", "scraped")
os.makedirs(DATA_DIR, exist_ok=True)

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

OUTPUT_FILE_MD = os.path.join(DATA_DIR, f"cybernews_articles_{TIMESTAMP}.md")
OUTPUT_FILE_JSON = os.path.join(DATA_DIR, f"cybernews_articles_{TIMESTAMP}.json")
OUTPUT_FILE_CSV = os.path.join(DATA_DIR, f"cybernews_articles_{TIMESTAMP}.csv")

# =============================================================================
# Website Configuration
# =============================================================================
BASE_URL = "https://cybernews.com"
RSS_URL = "https://cybernews.com/feed/"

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
            "source": "CyberNews",
            "title": title,
            "author": author,
            "date": date,
            "url": url,
            "content": content or title,
        }
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return None


def get_article_links(max_articles=50):
    """
    Retrieve a list of article links from the homepage.

    Extracts article links from /news/ and /security/ paths.
    """
    headers = HEADERS
    try:
        response = request_with_retry(BASE_URL, headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "lxml")

        links = []
        seen = set()

        for a in soup.find_all("a", href=True):
            href = a.get("href")
            # Filter for news and security article links
            if href and ("/news/" in href or "/security/" in href) and href not in seen:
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


def save_to_markdown(articles):
    """Save articles in Markdown format"""
    with open(OUTPUT_FILE_MD, "w", encoding="utf-8") as f:
        f.write("# CyberNews Articles\n\n")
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
    print("Scraping CyberNews...")
    print("=" * 50)

    links = get_article_links(max_articles)
    print(f"Found {len(links)} article links")

    articles = []
    for i, url in enumerate(links, 1):
        # Skip invalid URLs
        if not url.startswith("http"):
            continue
        print(f"[{i}/{len(links)}] Scraping...")
        article = scrape_article(url, HEADERS)
        if article:
            articles.append(article)
        time.sleep(0.5)

    if articles:
        save_to_json(articles)
        save_to_csv(articles)
        save_to_markdown(articles)

    print(f"\nCompleted! Scraped {len(articles)} articles from CyberNews")
    return articles


if __name__ == "__main__":
    max_articles = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    scrape(max_articles)
