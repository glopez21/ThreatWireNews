#!/usr/bin/env python3
"""
ThreatWire News Scraper

This is the main entry point that coordinates running multiple news source scrapers.
Supports both sequential and parallel execution modes.

Usage:
    python main_scraper.py              # Run all scrapers
    python main_scraper.py --all       # Run all scrapers
    python main_scraper.py --thn        # Run only TheHackerNews
    python main_scraper.py --nww        # Run only NetworkWorld
    python main_scraper.py --reg        # Run only TheRegister
    python main_scraper.py --cn         # Run only CyberNews
    python main_scraper.py --gbh        # Run only GBHackers
    python main_scraper.py --list       # List all available scrapers
    python main_scraper.py --all --parallel  # Run all scrapers in parallel
"""

# =============================================================================
# Standard Library Imports
# =============================================================================
import os
import sys
import json
import glob
import logging
import argparse
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRAPERS_DIR = os.path.join(SCRIPT_DIR, "scrapers")
DATA_DIR = os.path.join(SCRIPT_DIR, "data", "scraped")

log = logging.getLogger(__name__)

try:
    from db_store import store_articles as db_store_articles, HAS_POSTGRES as DB_AVAILABLE
except ImportError:
    DB_AVAILABLE = False

# =============================================================================
# Scraper Configuration
# Defines all available news source scrapers. Each entry contains:
#   - name: Display name
#   - file: Corresponding Python script filename
#   - description: Function description
# =============================================================================
SCRAPERS = {
    "thn": {
        "name": "TheHackerNews",
        "file": "thehackernews_scraper.py",
        "description": "The Hacker News - Full scraping with dates and authors",
    },
    "nww": {
        "name": "NetworkWorld",
        "file": "networkworld_scraper.py",
        "description": "NetworkWorld - Via RSS feed",
    },
    "reg": {
        "name": "TheRegister",
        "file": "theregister_scraper.py",
        "description": "The Register - Enterprise tech news",
    },
    "cn": {
        "name": "CyberNews",
        "file": "cybernews_scraper.py",
        "description": "CyberNews - Cyber security news",
    },
    "gbh": {
        "name": "GBHackers",
        "file": "gbhackers_scraper.py",
        "description": "GBHackers - May be blocked by Cloudflare",
    },
}


def list_scrapers():
    """
    List all available scrapers.

    Prints a formatted list showing each scraper's:
    - Short code (e.g., thn, nww)
    - Display name
    - Function description

    Also displays usage examples.
    """
    print("\n" + "=" * 60)
    print("Available ThreatWire News Scrapers")
    print("=" * 60)
    for key, scraper in SCRAPERS.items():
        print(f"\n[{key}] {scraper['name']}")
        print(f"    {scraper['description']}")
    print("\n" + "=" * 60)
    print("\nUsage examples:")
    print("  python main_scraper.py --all      # Run all scrapers")
    print("  python main_scraper.py --thn      # Run only TheHackerNews")
    print("  python main_scraper.py --thn --nww  # Run THN and NetworkWorld")
    print("=" * 60 + "\n")


def run_scraper(scraper_key, max_articles=50):
    scraper = SCRAPERS.get(scraper_key)
    if not scraper:
        print(f"Unknown scraper: {scraper_key}")
        return {"key": scraper_key, "status": "skipped", "articles": 0}

    scraper_path = os.path.join(SCRAPERS_DIR, scraper["file"])
    if not os.path.exists(scraper_path):
        print(f"Scraper file not found: {scraper_path}")
        return {"key": scraper_key, "status": "skipped", "articles": 0}

    print(f"\n{'=' * 60}")
    print(f"Running: {scraper['name']}")
    print(f"{'=' * 60}\n")

    try:
        import subprocess
        result = subprocess.run(
            [sys.executable, scraper_path, str(max_articles)],
            cwd=SCRAPERS_DIR,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr)

        articles = _find_latest_articles(scraper_key)

        if articles and DB_AVAILABLE:
            stored = db_store_articles(articles)
            print(f"[db] Stored {stored} new articles from {scraper['name']}")

        return {
            "key": scraper_key,
            "status": "success" if result.returncode == 0 else "failed",
            "articles": len(articles) if articles else 0,
        }
    except Exception as e:
        print(f"Error running {scraper['name']}: {e}")
        return {"key": scraper_key, "status": "error", "articles": 0}


def _find_latest_articles(scraper_key):
    scraper = SCRAPERS.get(scraper_key)
    if not scraper:
        return []

    file_pattern = scraper["file"].replace("_scraper.py", "_articles_*.json")

    search_dirs = [
        os.path.join(SCRIPT_DIR, "data", "scraped"),
        os.path.join(SCRAPERS_DIR, "data", "scraped"),
        DATA_DIR,
        "/app/data/scraped",
        "/data/scraped",
    ]

    for search_dir in search_dirs:
        pattern = os.path.join(search_dir, file_pattern)
        json_files = sorted(glob.glob(pattern), key=os.path.getmtime, reverse=True)
        if json_files:
            try:
                with open(json_files[0], "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return data
                    if isinstance(data, dict) and "articles" in data:
                        return data["articles"]
            except (json.JSONDecodeError, IOError):
                continue

    return []


def main():
    parser = argparse.ArgumentParser(
        description="ThreatWire News Scraper - Run scrapers and store to PostgreSQL",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --all              Run all scrapers
  %(prog)s --thn --nww        Run specific scrapers
  %(prog)s --list             Show available scrapers
  %(prog)s --max 30           Limit to 30 articles per source
  %(prog)s --all --parallel   Run all scrapers in parallel
        """,
    )

    # Add command-line arguments
    parser.add_argument("--all", action="store_true", help="Run all scrapers")
    parser.add_argument(
        "--list", action="store_true", help="List all available scrapers"
    )
    parser.add_argument(
        "--max", type=int, default=50, help="Max articles per source (default: 50)"
    )
    parser.add_argument(
        "--parallel", action="store_true", help="Run scrapers in parallel (multithread)"
    )

    # Add individual switch arguments for each scraper
    for key in SCRAPERS.keys():
        parser.add_argument(
            f"--{key}", action="store_true", help=f"Run {SCRAPERS[key]['name']}"
        )

    # Parse command-line arguments
    args = parser.parse_args()

    # If list is requested, print the list and exit
    if args.list:
        list_scrapers()
        return

    # Determine list of scrapers to run
    scrapers_to_run = []

    # If --all is specified, run all scrapers
    if args.all:
        scrapers_to_run = list(SCRAPERS.keys())
    else:
        # Otherwise, check which specific scrapers were specified
        for key in SCRAPERS.keys():
            if getattr(args, key):
                scrapers_to_run.append(key)

    # If no scrapers are selected, print help information
    if not scrapers_to_run:
        print("No scrapers selected. Use --all or specify scrapers.")
        print("Run with --list to see available scrapers.")
        return

    # Print startup information
    print("\n" + "=" * 60)
    print("ThreatWire News Scraper")
    print("=" * 60)
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Scrapers to run: {', '.join(scrapers_to_run)}")
    print(f"Max articles: {args.max}")
    print(f"Mode: {'Parallel' if args.parallel else 'Sequential'}")
    print("=" * 60)

    # Store execution results for each scraper
    results = {}
    # (total_articles variable reserved for future total article count)
    total_articles = 0

    # Choose execution method based on mode
    if args.parallel:
        print("\nRunning scrapers in parallel...\n")
        with ThreadPoolExecutor(max_workers=len(scrapers_to_run)) as executor:
            future_to_scraper = {
                executor.submit(run_scraper, key, args.max): key
                for key in scrapers_to_run
            }
            for future in as_completed(future_to_scraper):
                scraper_key = future_to_scraper[future]
                try:
                    results[scraper_key] = future.result()
                except Exception as e:
                    print(f"Error running {scraper_key}: {e}")
                    results[scraper_key] = {"key": scraper_key, "status": "error", "articles": 0}
    else:
        for scraper_key in scrapers_to_run:
            results[scraper_key] = run_scraper(scraper_key, args.max)

    total_articles = sum(r.get("articles", 0) for r in results.values())
    print("\n" + "=" * 60)
    print("Results Summary")
    print("=" * 60)
    for key, result in results.items():
        status = "OK" if result.get("status") == "success" else "FAILED"
        count = result.get("articles", 0)
        print(f"  [{status}] {SCRAPERS[key]['name']}: {count} articles")
    print(f"\n  Total: {total_articles} articles scraped")
    print("=" * 60)
    print(f"Completed at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)


# =============================================================================
# Program Entry Point
# =============================================================================
# When the script is run directly, call main()
# When imported as a module, do not auto-execute
if __name__ == "__main__":
    main()
