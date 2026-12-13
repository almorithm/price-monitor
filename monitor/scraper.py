"""Playwright scraper: walks the paginated listing, then reads every product page.

Product pages render their reviews with JavaScript, so a real browser is used.
Rating, review count and stock status come from the page's JSON-LD structured
data, which is more stable than scraping visible text.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re

from playwright.async_api import BrowserContext, Page, Route
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
BLOCKED_RESOURCES = {"image", "font", "media"}  # not needed for data; saves bandwidth
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

NEXT_PAGE_JS = """() => {
    const next = [...document.querySelectorAll('.paging a')]
        .find(a => a.textContent.trim() === '>');
    return next && next.getAttribute('href') ? next.href : null;
}"""

PRODUCT_JS = """() => {
    const text = sel => document.querySelector(sel)?.textContent.trim() ?? null;
    const rows = [...document.querySelectorAll('.product-features tr')]
        .map(r => [...r.cells].map(c => c.textContent.trim()));
    const brandRow = rows.find(r => (r[0] || '').toLowerCase() === 'brand');
    return {
        name: text('h3.product-title'),
        price: text('.product-price'),
        full_price: text('.product-price-full'),
        brand: brandRow ? brandRow[1] : null,
        image: document.querySelector('.product-images img')?.src ?? null,
        review_dates: [...document.querySelectorAll('#reviews .review > span:first-child')]
            .map(e => e.textContent.trim()),
        json_ld: [...document.querySelectorAll('script[type="application/ld+json"]')]
            .map(e => e.textContent),
    };
}"""


def parse_money(text: str | None) -> float | None:
    """'$1,299.50' -> 1299.5; None or no digits -> None."""
    if not text:
        return None
    match = re.search(r"\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group()) if match else None


def _to_number(value, cast):
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def _product_json_ld(blocks: list[str]) -> dict:
    for raw in blocks:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "Product":
                return item
    return {}


async def _block_heavy_resources(route: Route) -> None:
    if route.request.resource_type in BLOCKED_RESOURCES:
        await route.abort()
    else:
        await route.continue_()


async def _goto(page: Page, url: str, retries: int = 3) -> None:
    """Navigate with retries and exponential backoff on timeouts / 429 / 5xx."""
    for attempt in range(1, retries + 1):
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            if response and response.status in RETRYABLE_STATUS:
                raise RuntimeError(f"HTTP {response.status}")
            return
        except (PlaywrightTimeout, RuntimeError) as exc:
            if attempt == retries:
                raise
            delay = 2**attempt + random.random()
            log.warning("Retry %d/%d for %s in %.1fs (%s)", attempt, retries, url, delay, exc)
            await asyncio.sleep(delay)


async def _collect_product_urls(page: Page, start_url: str, max_pages: int) -> list[str]:
    urls: list[str] = []
    next_url: str | None = start_url
    pages = 0
    while next_url and pages < max_pages:
        await _goto(page, next_url)
        pages += 1
        found = await page.eval_on_selector_all(".row.product h3 a", "els => els.map(a => a.href)")
        urls.extend(u for u in found if u not in urls)
        log.info("Listing page %d: %d products", pages, len(found))
        next_url = await page.evaluate(NEXT_PAGE_JS)
    return urls


async def _scrape_product(context: BrowserContext, url: str, limit: asyncio.Semaphore) -> dict | None:
    async with limit:
        page = await context.new_page()
        try:
            await _goto(page, url)
            try:
                await page.wait_for_selector("#reviews .review", timeout=8_000)
            except PlaywrightTimeout:
                log.info("No reviews rendered for %s", url)
            raw = await page.evaluate(PRODUCT_JS)
        except Exception as exc:  # one bad page must not kill the whole run
            log.error("Failed to scrape %s: %s", url, exc)
            return None
        finally:
            await page.close()
        await asyncio.sleep(random.uniform(0.3, 0.8))  # be polite to the server

    ld = _product_json_ld(raw["json_ld"])
    rating = ld.get("aggregateRating") or {}
    offers = ld.get("offers") or {}
    price = parse_money(raw["price"])
    id_match = re.search(r"/product/(\d+)", url)
    return {
        "product_id": int(id_match.group(1)) if id_match else None,
        "name": raw["name"] or ld.get("name"),
        "brand": raw["brand"],
        "price": price,
        "original_price": parse_money(raw["full_price"]) or price,
        "rating": _to_number(rating.get("ratingValue"), float),
        "review_count": _to_number(rating.get("reviewCount"), int),
        "in_stock": str(offers.get("availability", "")).endswith("InStock"),
        "latest_review": max(raw["review_dates"]) if raw["review_dates"] else None,
        "url": url,
        "image_url": raw["image"],
    }


async def scrape_products(start_url: str, max_pages: int = 50, concurrency: int = 4) -> list[dict]:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(user_agent=USER_AGENT)
        await context.route("**/*", _block_heavy_resources)

        listing_page = await context.new_page()
        urls = await _collect_product_urls(listing_page, start_url, max_pages)
        await listing_page.close()

        limit = asyncio.Semaphore(concurrency)
        results = await asyncio.gather(*(_scrape_product(context, u, limit) for u in urls))
        await browser.close()

    products = [r for r in results if r and r["product_id"] is not None and r["price"] is not None]
    log.info("Scraped %d/%d products", len(products), len(urls))
    return products
