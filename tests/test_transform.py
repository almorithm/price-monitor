import pandas as pd

from monitor.scraper import parse_money
from monitor.transform import detect_changes, normalize, to_frame

NOW = "2026-12-13 09:00:00 UTC"


def product(pid, price, original=None, in_stock=True, name=None):
    return {
        "product_id": pid, "name": name or f"Product {pid}", "brand": "Acme",
        "price": price, "original_price": original, "rating": 4.5, "review_count": 3,
        "in_stock": in_stock, "latest_review": "2026-01-01",
        "url": f"https://example.com/product/{pid}", "image_url": None,
    }


def test_parse_money():
    assert parse_money("$1,299.50") == 1299.5
    assert parse_money("€ 4.99") == 4.99
    assert parse_money("Free") is None
    assert parse_money(None) is None


def test_to_frame_computes_discount_and_dedupes():
    df = to_frame([product(2, 9.99, 12.99), product(1, 5.0), product(2, 9.99, 12.99)], NOW)
    assert list(df["product_id"]) == [1, 2]
    assert df.loc[df.product_id == 1, "original_price"].item() == 5.0  # no full price -> same as price
    assert df.loc[df.product_id == 2, "discount_pct"].item() == 23.1
    assert (df["scraped_at"] == NOW).all()


def test_first_run_reports_no_changes():
    current = to_frame([product(1, 10.0)], NOW)
    assert detect_changes(normalize(pd.DataFrame()), current).empty


def test_detects_price_moves_new_removed_and_stock():
    previous = to_frame([product(1, 10.0), product(2, 20.0), product(3, 30.0, in_stock=False)], "yesterday")
    current = to_frame([product(1, 8.0), product(2, 25.0), product(3, 30.0), product(4, 40.0)], NOW)
    changes = detect_changes(previous, current).set_index("product_id")["change"].to_dict()
    assert changes == {1: "price_drop", 2: "price_increase", 3: "back_in_stock", 4: "new_product"}

    removed = detect_changes(current, previous)
    assert "removed" in set(removed["change"])


def test_threshold_ignores_small_moves():
    previous = to_frame([product(1, 100.0)], "yesterday")
    current = to_frame([product(1, 99.0)], NOW)
    assert detect_changes(previous, current, threshold_pct=5).empty
    assert len(detect_changes(previous, current, threshold_pct=0)) == 1


def test_normalize_handles_sheet_text_values():
    from_sheet = pd.DataFrame({
        "product_id": ["1", "2", ""], "name": ["A", "B", ""], "price": ["9.99", "5", ""],
        "in_stock": ["TRUE", "FALSE", ""], "url": ["u1", "u2", ""],
    })
    df = normalize(from_sheet)
    assert list(df["product_id"]) == [1, 2]
    assert list(df["price"]) == [9.99, 5.0]
    assert list(df["in_stock"]) == [True, False]
