#!/usr/bin/env python3
"""
The Hacker News Scraper

This module scrapes cybersecurity news articles from The Hacker News website.
It first retrieves article links from the homepage, then scrapes each article's
details, and finally saves the data in multiple formats.

Dependencies (install with uv):
    uv add requests beautifulsoup4 lxml

Usage:
    python thehackernews_scraper.py          # Scrape 50 articles (default)
    python thehackernews_scraper.py 30       # Scrape 30 articles
"""

# =============================================================================
# Standard Library Imports
# =============================================================================
import os  # Operating system interface for path operations
import json  # JSON serialization for data persistence
import csv  # CSV file operations
import time  # Time delays to avoid rate limiting
import sys  # Command-line argument parsing

# =============================================================================
# Third-Party Imports
# =============================================================================
import requests  # HTTP client for fetching web pages
from bs4 import BeautifulSoup  # HTML parsing library
from datetime import datetime  # Date and time handling

# =============================================================================
# Path Configuration
# =============================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # Current script directory
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))  # Project root directory
DATA_DIR = os.path.join(PROJECT_ROOT, "data", "scraped")  # Data output directory
os.makedirs(DATA_DIR, exist_ok=True)  # Ensure directory exists

# Get current timestamp for filename
TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

# =============================================================================
# Output File Configuration
# Three output formats are produced:
#   - JSON: Structured data for programmatic processing
#   - CSV: Spreadsheet format for data analysis
#   - Markdown: Human-readable format for documentation
# =============================================================================
OUTPUT_FILE_MD = os.path.join(DATA_DIR, f"thehackernews_articles_{TIMESTAMP}.md")
OUTPUT_FILE_JSON = os.path.join(DATA_DIR, f"thehackernews_articles_{TIMESTAMP}.json")
OUTPUT_FILE_CSV = os.path.join(DATA_DIR, f"thehackernews_articles_{TIMESTAMP}.csv")

# =============================================================================
# Website Configuration
# =============================================================================
BASE_URL = "https://thehackernews.com"

# HTTP headers to simulate a real browser request
# Helps avoid being blocked by anti-bot protections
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
        url: Full URL of the article
        headers: HTTP request headers

    Returns:
        dict: Article information dictionary, or None on failure
        Dictionary fields:
            - source: Source website name
            - title: Article headline
            - author: Author name
            - date: Publication date
            - url: Article URL
            - content: Article body text

    Process:
        1. Send HTTP GET request to fetch page content
        2. Parse HTML using BeautifulSoup
        3. Extract title, date, author, and content
        4. Return structured data
    """
    try:
        response = request_with_retry(url, headers)
        response.raise_for_status()  # Raise exception for non-200 status codes

        # Parse HTML content using lxml parser (faster)
        soup = BeautifulSoup(response.content, "lxml")

        # Initialize default values
        date = "N/A"
        author = "Unknown"
        title = "No title"
        content = ""

        # -------------------------------------------------------------------------
        # Extract publication date from meta tag
        # Date is in ISO format (e.g., 2026-04-08T12:00:00+00:00)
        # -------------------------------------------------------------------------
        date_meta = soup.find("meta", itemprop="datePublished")
        if date_meta:
            date_str = date_meta.get("content", "")
            try:
                date = datetime.fromisoformat(date_str.split("T")[0]).strftime(
                    "%B %d, %Y"
                )
            except:
                date = date_str[:10] if date_str else "N/A"

        # -------------------------------------------------------------------------
        # Extract article title from Open Graph meta tag
        # -------------------------------------------------------------------------
        og_title = soup.find("meta", property="og:title")
        if og_title:
            title = og_title.get("content", "No title")

        # -------------------------------------------------------------------------
        # Extract article content from post-body div
        # -------------------------------------------------------------------------
        post_body = soup.find("div", class_="post-body")
        if post_body:
            # Find all paragraph tags
            paragraphs = post_body.find_all("p")
            # Extract text from each paragraph, filtering empty ones
            content = " ".join(
                p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)
            )

            # -------------------------------------------------------------------------
            # Extract author name from span tags
            # Author format: starts with uppercase, contains space, length > 2
            # -------------------------------------------------------------------------
            spans = post_body.find_all("span")
            for span in spans:
                text = span.get_text(strip=True)
                if text and len(text) > 2 and text != date and "/" not in text:
                    if text[0].isupper() and " " in text:
                        author = text
                        break

        # Return article information dictionary
        return {
            "source": "The Hacker News",
            "title": title,
            "author": author,
            "date": date,
            "url": url,
            "content": content or title,  # Use title if content is empty
        }
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return None


def get_article_links(max_articles=50):
    """
    Retrieve a list of article links from the homepage.

    Args:
        max_articles: Maximum number of links to retrieve (default: 50)

    Returns:
        list: List of article URLs

    Process:
        1. Fetch the homepage
        2. Parse HTML to find article links
        3. Filter for current year (2026) articles
        4. Deduplicate and return specified number of links
    """
    headers = HEADERS
    try:
        response = request_with_retry(BASE_URL, headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "lxml")

        links = []
        seen = set()

        # Iterate through all anchor tags
        current_year = datetime.now().year
        for a in soup.find_all("a", href=True):
            href = a.get("href")
            if href and f"/{current_year}/" in href and href not in seen:
                if href.startswith(f"https://thehackernews.com/{current_year}/"):
                    seen.add(href)
                    links.append(href)

            # Stop when max_articles is reached
            if len(links) >= max_articles:
                break

        return links
    except Exception as e:
        print(f"Error fetching homepage: {e}")
        return []


def save_to_markdown(articles):
    """
    Save articles in Markdown format.

    Args:
        articles: List of article dictionaries

    Markdown format:
        - Easy to read
        - Rich text rendering
        - Good for documentation
    """
    with open(OUTPUT_FILE_MD, "w", encoding="utf-8") as f:
        # Write header and metadata
        f.write("# The Hacker News Articles\n\n")
        f.write(f"**Scraped on:** {datetime.now().strftime('%B %d, %Y at %H:%M')}\n\n")
        f.write(f"**Total articles:** {len(articles)}\n\n")
        f.write("---\n\n")

        # Write each article
        for i, article in enumerate(articles, 1):
            f.write(f"## {i}. {article['title'][:100]}...\n\n")
            f.write(f"- **Date:** {article['date']}\n")
            f.write(f"- **Author:** {article['author']}\n")
            f.write(f"- **URL:** {article['url']}\n\n")
            f.write(f"{article['content']}\n\n")
            f.write("---\n\n")

    print(f"Saved {len(articles)} articles to {OUTPUT_FILE_MD}")


def save_to_json(articles):
    """
    Save articles in JSON format.

    Args:
        articles: List of article dictionaries

    JSON format:
        - Structured data, easy to parse programmatically
        - Supports nested structures
        - Good for API data transfer
    """
    with open(OUTPUT_FILE_JSON, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(articles)} articles to {OUTPUT_FILE_JSON}")


def save_to_csv(articles):
    """
    Save articles in CSV format.

    Args:
        articles: List of article dictionaries

    CSV format:
        - Tabular format, good for data analysis
        - Can be imported into Excel
        - Good for batch processing
    """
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
    """
    Main scraping function.

    Args:
        max_articles: Maximum number of articles to scrape (default: 50)

    Process:
        1. Get list of article links
        2. Scrape each article individually
        3. Save results in JSON, CSV, and Markdown formats

    Returns:
        list: List of scraped articles
    """
    print("=" * 50)
    print("Scraping The Hacker News...")
    print("=" * 50)

    # Step 1: Get article links
    links = get_article_links(max_articles)
    print(f"Found {len(links)} article links")

    # Step 2: Scrape each article
    articles = []
    for i, url in enumerate(links, 1):
        print(f"[{i}/{len(links)}] Scraping: {url.split('/')[-1][:50]}...")
        article = scrape_article(url, HEADERS)
        if article:
            articles.append(article)
        # Sleep 0.5 seconds to avoid being blocked
        time.sleep(0.5)

    # Step 3: Save results
    if articles:
        save_to_json(articles)
        save_to_csv(articles)
        save_to_markdown(articles)

    print(f"\nCompleted! Scraped {len(articles)} articles from The Hacker News")
    return articles


# =============================================================================
# Program Entry Point
# =============================================================================
# Execute when script is run directly
# Supports command-line argument for specifying number of articles
if __name__ == "__main__":
    # Get article count from command-line argument, default to 50
    max_articles = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    scrape(max_articles)
