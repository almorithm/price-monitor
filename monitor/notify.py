"""Telegram alerts for detected changes."""
from __future__ import annotations

import html
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4000  # Telegram's hard limit is 4096 characters per message
ICONS = {
    "price_drop": "📉", "price_increase": "📈", "new_product": "🆕",
    "removed": "❌", "back_in_stock": "✅", "out_of_stock": "⛔",
}


def _money(value) -> str:
    return "—" if pd.isna(value) else f"${value:,.2f}"


def format_changes(changes: pd.DataFrame) -> str:
    lines = [f"<b>Price monitor: {len(changes)} change(s)</b>", ""]
    for r in changes.itertuples(index=False):
        name = f'<a href="{html.escape(str(r.url))}">{html.escape(str(r.name))}</a>'
        icon = ICONS.get(r.change, "•")
        if r.change in ("price_drop", "price_increase"):
            lines.append(f"{icon} {name}: {_money(r.old_price)} → {_money(r.new_price)} ({r.change_pct:+.1f}%)")
        elif r.change == "removed":
            lines.append(f"{icon} Removed: {name}")
        else:
            label = r.change.replace("_", " ").capitalize()
            lines.append(f"{icon} {label}: {name} ({_money(r.new_price)})")
    return "\n".join(lines)


def _chunks(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > limit:
            chunks.append(current)
            current = ""
        current += line
    return chunks + [current] if current else chunks


def send_telegram(token: str, chat_id: str, text: str) -> None:
    for chunk in _chunks(text):
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": chunk, "parse_mode": "HTML",
                  "disable_web_page_preview": True},
            timeout=15,
        )
        response.raise_for_status()
    log.info("Telegram alert sent")
