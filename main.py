"""Run one monitoring cycle: scrape -> compare with last snapshot -> save -> alert.

Usage:
    python main.py                 # full run (Google Sheet if configured, else local CSV)
    python main.py --dry-run       # scrape and compare, but save nothing and send nothing
    python main.py --store csv     # force local CSV storage
    python main.py --max-pages 2   # quick test on the first 2 listing pages
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime, timezone

from monitor.config import load_settings
from monitor.notify import format_changes, send_telegram
from monitor.scraper import scrape_products
from monitor.storage import CHANGES, HISTORY, CsvStore, SheetStore
from monitor.transform import detect_changes, normalize, to_frame

log = logging.getLogger("price-monitor")

# If a run finds far fewer products than last time, the site layout probably changed.
# Refuse to overwrite good data with a broken scrape.
MIN_PRODUCTS_RATIO = 0.5


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scrape product prices and alert on changes.")
    parser.add_argument("--dry-run", action="store_true", help="save nothing, send nothing")
    parser.add_argument("--store", choices=["auto", "sheets", "csv"], default="auto")
    parser.add_argument("--max-pages", type=int, help="limit listing pages (overrides MAX_PAGES)")
    return parser.parse_args()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy codepage
        stream.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
    args = parse_args()
    settings = load_settings()

    use_sheets = args.store == "sheets" or (args.store == "auto" and settings.sheets_enabled)
    if use_sheets and not settings.sheets_enabled:
        log.error("--store sheets needs GOOGLE_SHEET_ID and GOOGLE_CREDENTIALS")
        return 2
    store = SheetStore(settings.google_sheet_id, settings.google_credentials) if use_sheets else CsvStore()
    log.info("Storage: %s", store)

    records = asyncio.run(scrape_products(
        settings.start_url,
        max_pages=args.max_pages or settings.max_pages,
        concurrency=settings.concurrency,
    ))
    scraped_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    current = to_frame(records, scraped_at)
    previous = normalize(store.read_latest())

    if current.empty or (len(previous) and len(current) < MIN_PRODUCTS_RATIO * len(previous)):
        message = (f"Scrape looks broken: got {len(current)} products, expected about {len(previous)}. "
                   "Previous data kept. The site layout may have changed.")
        log.error(message)
        if settings.telegram_enabled and not args.dry_run:
            send_telegram(settings.telegram_bot_token, settings.telegram_chat_id, f"⚠️ {message}")
        return 1

    changes = detect_changes(previous, current, settings.alert_threshold_pct)
    log.info("%d products scraped, %d change(s) detected", len(current), len(changes))

    if args.dry_run:
        print(current[["product_id", "name", "price", "original_price", "discount_pct",
                       "rating", "review_count"]].to_string(index=False))
        if not changes.empty:
            print("\n" + format_changes(changes))
        return 0

    store.write_latest(current)
    store.append(HISTORY, current)
    store.append(CHANGES, changes)

    if not changes.empty:
        if settings.telegram_enabled:
            send_telegram(settings.telegram_bot_token, settings.telegram_chat_id, format_changes(changes))
        else:
            log.info("Telegram not configured; changes saved only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
