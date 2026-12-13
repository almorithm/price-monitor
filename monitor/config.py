"""Settings loaded from environment variables (or a local .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    start_url: str
    max_pages: int
    concurrency: int
    alert_threshold_pct: float
    google_sheet_id: str | None
    google_credentials: str | None  # service-account JSON content, or a path to the JSON file
    telegram_bot_token: str | None
    telegram_chat_id: str | None

    @property
    def sheets_enabled(self) -> bool:
        return bool(self.google_sheet_id and self.google_credentials)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


def _env(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        start_url=_env("START_URL") or "https://web-scraping.dev/products",
        max_pages=int(_env("MAX_PAGES") or 50),
        concurrency=int(_env("CONCURRENCY") or 4),
        alert_threshold_pct=float(_env("ALERT_THRESHOLD_PCT") or 0),
        google_sheet_id=_env("GOOGLE_SHEET_ID"),
        google_credentials=_env("GOOGLE_CREDENTIALS"),
        telegram_bot_token=_env("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=_env("TELEGRAM_CHAT_ID"),
    )
