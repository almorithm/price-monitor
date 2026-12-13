"""Cleaning scraped records and detecting changes between two snapshots."""
from __future__ import annotations

import pandas as pd

COLUMNS = [
    "product_id", "name", "brand", "price", "original_price", "discount_pct",
    "rating", "review_count", "in_stock", "latest_review", "url", "image_url", "scraped_at",
]
CHANGE_COLUMNS = [
    "detected_at", "product_id", "name", "change", "old_price", "new_price", "change_pct", "url",
]


def to_frame(records: list[dict], scraped_at: str) -> pd.DataFrame:
    """Turn raw scraper output into a clean, typed, de-duplicated table."""
    df = pd.DataFrame.from_records(records)
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)
    df = df.drop_duplicates("product_id").sort_values("product_id")
    df["name"] = df["name"].str.strip()
    df["original_price"] = df["original_price"].fillna(df["price"])
    df["discount_pct"] = ((1 - df["price"] / df["original_price"]) * 100).round(1).clip(lower=0)
    df["scraped_at"] = scraped_at
    return df[COLUMNS].reset_index(drop=True)


def normalize(df: pd.DataFrame | None) -> pd.DataFrame:
    """Coerce a stored snapshot (CSV or Google Sheet, where everything may be text) to real types."""
    if df is None or df.empty or "product_id" not in df.columns:
        return pd.DataFrame(columns=COLUMNS)
    df = df.copy()
    df["product_id"] = pd.to_numeric(df["product_id"], errors="coerce")
    df = df.dropna(subset=["product_id"])
    df["product_id"] = df["product_id"].astype(int)
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["in_stock"] = df["in_stock"].astype(str).str.strip().str.lower().isin({"true", "1", "yes"})
    return df


def detect_changes(previous: pd.DataFrame, current: pd.DataFrame, threshold_pct: float = 0.0) -> pd.DataFrame:
    """Compare two snapshots and return price moves, stock changes, new and removed products.

    The first run (no previous snapshot) reports nothing, so it never floods the alert channel.
    """
    if previous.empty or current.empty:
        return pd.DataFrame(columns=CHANGE_COLUMNS)

    detected_at = current["scraped_at"].iloc[0]
    merged = previous[["product_id", "name", "price", "in_stock", "url"]].merge(
        current[["product_id", "name", "price", "in_stock", "url"]],
        on="product_id", how="outer", suffixes=("_old", "_new"), indicator="presence",
    )

    rows = []
    for r in merged.itertuples(index=False):
        base = {"detected_at": detected_at, "product_id": r.product_id}
        if r.presence == "right_only":
            rows.append({**base, "name": r.name_new, "change": "new_product",
                         "new_price": r.price_new, "url": r.url_new})
        elif r.presence == "left_only":
            rows.append({**base, "name": r.name_old, "change": "removed",
                         "old_price": r.price_old, "url": r.url_old})
        else:
            pct = (r.price_new - r.price_old) / r.price_old * 100 if r.price_old else 0.0
            if abs(r.price_new - r.price_old) > 0.005 and abs(pct) >= threshold_pct:
                rows.append({**base, "name": r.name_new,
                             "change": "price_drop" if pct < 0 else "price_increase",
                             "old_price": r.price_old, "new_price": r.price_new,
                             "change_pct": round(pct, 1), "url": r.url_new})
            if bool(r.in_stock_old) != bool(r.in_stock_new):
                rows.append({**base, "name": r.name_new,
                             "change": "back_in_stock" if r.in_stock_new else "out_of_stock",
                             "new_price": r.price_new, "url": r.url_new})

    return pd.DataFrame(rows, columns=CHANGE_COLUMNS)
