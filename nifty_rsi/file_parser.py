"""Parse uploaded CSV, XLSX, and TXT stock symbol files."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

SYMBOL_COLUMN_ALIASES = (
    "symbol",
    "ticker",
    "nse_symbol",
    "stock_symbol",
    "tradingsymbol",
    "trading_symbol",
    "scrip",
    "stock",
    "code",
)

COMPANY_COLUMN_ALIASES = (
    "company name",
    "company_name",
    "company",
    "name",
    "security name",
    "security_name",
)

TXT_HEADER_TOKENS = {
    "symbol",
    "symbols",
    "ticker",
    "tickers",
    "stock",
    "stocks",
    "nse",
    "tradingsymbol",
    "scrip",
}


@dataclass(frozen=True)
class StockInput:
    """Normalized stock entry parsed from an uploaded file."""

    symbol: str
    company_name: str | None = None


def normalize_symbol(raw: object) -> str:
    """Clean and normalize a raw NSE equity symbol string."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ""
    text = str(raw).strip().upper()
    if not text or text in {"NAN", "NONE", "NULL", "-"}:
        return ""
    if text.endswith(".NS") or text.endswith(".BO"):
        text = text[:-3].strip()
    return text


def _find_matching_column(columns: list[str], aliases: tuple[str, ...]) -> str | None:
    normalized = {str(col).strip().lower(): col for col in columns}
    for alias in aliases:
        if alias in normalized:
            return normalized[alias]
    # Substring fallback (e.g. "NSE Symbol")
    for alias in aliases:
        for norm_name, orig_name in normalized.items():
            if alias in norm_name:
                return orig_name
    return None


def _extract_from_dataframe(df: pd.DataFrame) -> list[StockInput]:
    if df.empty:
        return []
    columns = [str(c) for c in df.columns]
    df = df.copy()
    df.columns = columns

    symbol_col = _find_matching_column(columns, SYMBOL_COLUMN_ALIASES)
    if symbol_col is None:
        symbol_col = columns[0]

    company_col = _find_matching_column(columns, COMPANY_COLUMN_ALIASES)
    if company_col == symbol_col:
        company_col = None

    items: list[StockInput] = []
    seen: set[str] = set()
    for _, row in df.iterrows():
        sym = normalize_symbol(row.get(symbol_col))
        if not sym or sym in seen:
            continue
        seen.add(sym)
        comp_raw = row.get(company_col) if company_col else None
        comp = (
            str(comp_raw).strip()
            if comp_raw is not None and not pd.isna(comp_raw) and str(comp_raw).strip()
            else None
        )
        items.append(StockInput(symbol=sym, company_name=comp))
    return items


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _parse_txt(content: bytes) -> list[StockInput]:
    text = _decode_text(content)
    lines = [line.strip() for line in text.splitlines()]
    items: list[StockInput] = []
    seen: set[str] = set()

    for line_idx, line in enumerate(lines):
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        # Strip inline comments
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        tokens = [tok.strip() for tok in re.split(r"[,;\t\s]+", line) if tok.strip()]
        for tok in tokens:
            if line_idx == 0 and tok.lower() in TXT_HEADER_TOKENS:
                continue
            sym = normalize_symbol(tok)
            if sym and sym not in seen:
                seen.add(sym)
                items.append(StockInput(symbol=sym))
    return items


def parse_uploaded_file(filename: str, content: bytes) -> list[StockInput]:
    """Parse stock symbols from CSV, XLSX/XLS, or TXT bytes."""
    if not content:
        raise ValueError("Uploaded file is empty.")

    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        text = _decode_text(content)
        df = pd.read_csv(io.StringIO(text))
        items = _extract_from_dataframe(df)
    elif ext in {".xlsx", ".xls"}:
        df = pd.read_excel(io.BytesIO(content), engine="openpyxl")
        items = _extract_from_dataframe(df)
    elif ext == ".txt":
        items = _parse_txt(content)
    else:
        raise ValueError(
            f"Unsupported file format '{ext}'. Please upload a .csv, .xlsx, or .txt file."
        )

    if not items:
        raise ValueError("No valid stock symbols were found in the uploaded file.")
    return items
