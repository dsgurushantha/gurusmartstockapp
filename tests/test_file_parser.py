"""Unit tests for CSV, XLSX, and TXT stock symbol parsing."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from nifty_rsi.file_parser import parse_uploaded_file


def test_parse_csv_with_nse_columns() -> None:
    csv_text = (
        "Company Name,Industry,Symbol,Series,ISIN Code\n"
        "Reliance Industries Ltd.,Oil Gas,RELIANCE,EQ,INE002A01018\n"
        "Tata Consultancy Services Ltd.,IT,tcs.ns,EQ,INE467B01029\n"
        "Reliance Industries Ltd.,Oil Gas,RELIANCE,EQ,INE002A01018\n"
    )
    items = parse_uploaded_file("nifty50.csv", csv_text.encode("utf-8"))
    assert [i.symbol for i in items] == ["RELIANCE", "TCS"]
    assert items[0].company_name == "Reliance Industries Ltd."


def test_parse_xlsx() -> None:
    df = pd.DataFrame({"Ticker": ["HDFCBANK", "INFY", "M&M"]})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)

    items = parse_uploaded_file("stocks.xlsx", buf.getvalue())
    assert [i.symbol for i in items] == ["HDFCBANK", "INFY", "M&M"]


def test_parse_txt_mixed_delimiters_and_comments() -> None:
    txt = (
        "symbol\n"
        "# Core holdings\n"
        "RELIANCE, TCS; INFY\n"
        "BAJAJ-AUTO\n"
        "M&M.NS\n"
    )
    items = parse_uploaded_file("stocks.txt", txt.encode("utf-8"))
    assert [i.symbol for i in items] == [
        "RELIANCE",
        "TCS",
        "INFY",
        "BAJAJ-AUTO",
        "M&M",
    ]


def test_parse_sample_files_all_have_50_stocks() -> None:
    sample_dir = Path(__file__).resolve().parent.parent / "sample_data"
    for filename in ("nifty50_stocks.csv", "nifty50_stocks.xlsx", "nifty50_stocks.txt"):
        path = sample_dir / filename
        items = parse_uploaded_file(path.name, path.read_bytes())
        assert len(items) == 50


def test_parse_invalid_extension_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported file format"):
        parse_uploaded_file("stocks.json", b'["RELIANCE"]')
