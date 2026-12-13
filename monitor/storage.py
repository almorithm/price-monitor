"""Where snapshots live: a Google Sheet (production) or local CSV files (development).

Both stores keep three tables:
  Latest  - the most recent snapshot (also the baseline for the next comparison)
  History - every snapshot, appended, for trend analysis
  Changes - every detected change, appended
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import gspread
import pandas as pd

log = logging.getLogger(__name__)

LATEST, HISTORY, CHANGES = "Latest", "History", "Changes"


def _rows(df: pd.DataFrame) -> list[list]:
    """DataFrame -> JSON-safe rows (no numpy types, no NaN)."""
    values = json.loads(df.to_json(orient="values", date_format="iso"))
    return [["" if v is None else v for v in row] for row in values]


class CsvStore:
    def __init__(self, folder: str | Path = "data"):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, table: str) -> Path:
        return self.folder / f"{table.lower()}.csv"

    def read_latest(self) -> pd.DataFrame:
        path = self._path(LATEST)
        return pd.read_csv(path) if path.exists() else pd.DataFrame()

    def write_latest(self, df: pd.DataFrame) -> None:
        df.to_csv(self._path(LATEST), index=False)

    def append(self, table: str, df: pd.DataFrame) -> None:
        path = self._path(table)
        df.to_csv(path, mode="a", header=not path.exists(), index=False)

    def __str__(self) -> str:
        return f"CSV files in {self.folder}/"


class SheetStore:
    def __init__(self, sheet_id: str, credentials: str):
        if credentials.lstrip().startswith("{"):
            client = gspread.service_account_from_dict(json.loads(credentials))
        else:
            client = gspread.service_account(filename=credentials)
        self.book = client.open_by_key(sheet_id)

    def _worksheet(self, title: str, columns: list[str]) -> gspread.Worksheet:
        try:
            return self.book.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = self.book.add_worksheet(title=title, rows=1000, cols=max(len(columns), 1))
            ws.append_row(columns)
            log.info("Created worksheet %r", title)
            return ws

    def read_latest(self) -> pd.DataFrame:
        try:
            records = self.book.worksheet(LATEST).get_all_records()
        except gspread.WorksheetNotFound:
            return pd.DataFrame()
        return pd.DataFrame(records)

    def write_latest(self, df: pd.DataFrame) -> None:
        ws = self._worksheet(LATEST, list(df.columns))
        ws.clear()
        ws.update([list(df.columns)] + _rows(df), value_input_option="USER_ENTERED")
        ws.freeze(rows=1)
        self._format_latest(ws, df)

    @staticmethod
    def _format_latest(ws: gspread.Worksheet, df: pd.DataFrame) -> None:
        """Bold header, currency/percent formats, readable column widths."""
        def column(name: str) -> str:
            return gspread.utils.rowcol_to_a1(1, df.columns.get_loc(name) + 1)[:-1]

        last = column(df.columns[-1])
        formats = [{"range": f"A1:{last}1", "format": {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.86, "green": 0.92, "blue": 0.98},
        }}]
        for name in ("price", "original_price"):
            if name in df.columns:
                formats.append({"range": f"{column(name)}2:{column(name)}", "format": {
                    "numberFormat": {"type": "CURRENCY", "pattern": "$#,##0.00"}}})
        if "discount_pct" in df.columns:
            formats.append({"range": f"{column('discount_pct')}2:{column('discount_pct')}", "format": {
                "numberFormat": {"type": "NUMBER", "pattern": '0.0"%"'}}})
        ws.batch_format(formats)
        # Size the data columns to fit; leave the long URL columns at default width
        resizable = [c for c in df.columns if c not in ("url", "image_url")]
        ws.columns_auto_resize(0, df.columns.get_loc(resizable[-1]))

    def append(self, table: str, df: pd.DataFrame) -> None:
        if df.empty:
            return
        ws = self._worksheet(table, list(df.columns))
        ws.append_rows(_rows(df), value_input_option="USER_ENTERED")

    def __str__(self) -> str:
        return f"Google Sheet '{self.book.title}'"
