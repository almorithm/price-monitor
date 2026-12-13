# Price Monitor: e-commerce price tracking with Google Sheets and Telegram alerts

A scheduled scraper that tracks product prices on an e-commerce site, keeps a clean
history in Google Sheets, and sends a Telegram alert the moment a price drops, rises,
a product goes out of stock, or a new product appears.

It runs every morning on GitHub Actions: **no server, no manual work, no cost.**

> Demo target: [web-scraping.dev](https://web-scraping.dev), a public practice site built
> for scraping. The same approach works for competitor monitoring, supplier price lists,
> marketplace listings and similar sites.

## What you get

**An instant Telegram alert when something changes:**

<img src="docs/telegram.png" alt="Telegram alert listing a price drop, a price increase, a product back in stock and a new product" width="480">

**A Google Sheet that keeps itself up to date:**

![Google Sheet with scraped products: name, brand, price, original price, discount, rating, reviews and stock](docs/sheet.png)

The sheet has three tabs:
- **Latest**: today's prices, discounts, ratings and stock
- **History**: every daily snapshot, ready for trend charts
- **Changes**: a log of every detected change

Fields collected per product: name, brand, current price, original price, discount %,
rating, review count, stock status, latest review date, product URL, image URL.

## How it works

```
GitHub Actions (daily 09:00 IST)
        │
        ▼
  Playwright scraper ──► pandas cleaning ──► compare with yesterday ──► Google Sheet
  (pagination, JS pages,                      (price ▲▼, stock,          (Latest / History / Changes)
   retries, rate limits)                       new / removed)                    │
                                                        └──────────────► Telegram alert
```

## Built for reliability

- **Handles JavaScript pages.** Reviews on the product pages are rendered by JavaScript, so
  a headless browser (Playwright) is used instead of plain HTTP requests.
- **Reads structured data first.** Rating, review count and stock status come from the
  page's JSON-LD (schema.org) data, which breaks far less often than visible-text selectors.
- **Retries with backoff** on timeouts, `429` and `5xx` responses. One failing page never
  stops the whole run.
- **Polite by default:** limited concurrency, random delays, images and fonts not downloaded.
- **Protects your data.** If a run suddenly finds far fewer products (usually a site layout
  change), it keeps yesterday's data and sends a warning instead of overwriting it.
- **No alert spam:** the first run only builds a baseline, and an optional threshold
  (`ALERT_THRESHOLD_PCT`) ignores tiny price moves.
- **Tested:** unit tests for price parsing, cleaning and change detection run before every
  scheduled job.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m playwright install chromium

python main.py --dry-run --max-pages 2   # try it: prints results, saves nothing
python main.py                           # full run: saves to data/*.csv (no setup needed)
```

With no configuration, results are saved to local CSV files in `data/`. Add the settings
below to switch to Google Sheets and Telegram.

## Configuration

Copy `.env.example` to `.env` and fill in what you need:

| Variable | Purpose |
|---|---|
| `GOOGLE_SHEET_ID` | ID from the sheet URL: `docs.google.com/spreadsheets/d/<ID>/edit` |
| `GOOGLE_CREDENTIALS` | Path to a service-account JSON key (or the JSON itself, in CI) |
| `TELEGRAM_BOT_TOKEN` | Bot token from [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_CHAT_ID` | Chat that receives alerts (a person or a group) |
| `ALERT_THRESHOLD_PCT` | Minimum % price move to report (default `0` = every change) |
| `START_URL`, `MAX_PAGES`, `CONCURRENCY` | What to scrape and how fast |

**Google Sheets setup (5 minutes):** create a Google Cloud service account, enable the
Google Sheets API, download its JSON key, then share your sheet with the service
account's email address as an *Editor*. The worksheets are created automatically.

## Schedule it on GitHub Actions

1. Push this repository to GitHub.
2. Under *Settings → Secrets and variables → Actions*, add `GOOGLE_SHEET_ID`,
   `GOOGLE_CREDENTIALS` (paste the whole JSON key), `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
3. The workflow in `.github/workflows/monitor.yml` runs daily at 09:00 IST. Use
   *Actions → Daily price check → Run workflow* to run it on demand.

## Adapting it to another site

Site-specific code lives in one place, `monitor/scraper.py`: the listing selectors, the
"next page" rule and the product-page extraction. Cleaning, change detection, storage and
alerts are site-independent and are reused as they are.

## Project layout

```
main.py                  one monitoring cycle: scrape → compare → save → alert
monitor/scraper.py       Playwright scraping (pagination, product pages, retries)
monitor/transform.py     cleaning and change detection (pandas)
monitor/storage.py       Google Sheets and local CSV storage
monitor/notify.py        Telegram alerts
tests/                   unit tests (pytest)
.github/workflows/       daily schedule
```

## Need something like this?

**Almorithm** builds Python automations, web scrapers, data pipelines and AI agents.
Tell me what you'd like automated: [hello@almorithm.com](mailto:hello@almorithm.com)
