#!/usr/bin/env python3
"""Health check for scraper stage."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from main_scraper import SCRAPERS

    print("ok")
    sys.exit(0)
except Exception as e:
    print(f"failed: {e}")
    sys.exit(1)
