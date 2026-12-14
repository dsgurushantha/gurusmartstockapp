"""Unit tests for strategy sorting and external navigation link generation."""

from __future__ import annotations

from nifty_rsi.nse_client import StockQuoteResult
from nifty_rsi.strategies import STRATEGIES, build_external_links, sort_results_default


def test_strategies_registry_names_and_samples() -> None:
    titles = [s.title for s in STRATEGIES]
    assert titles == [
        "NIFTY50 RSI & EMA",
        "NIFTYNEXT50 RSI & EMA",
        "NIFTYLargeCap250 RSI & EMA",
    ]
    for s in STRATEGIES:
        assert s.sample_path.exists()
        assert s.holdings_title == f"{s.title} Holdings"


def test_sort_results_default_ascending_rsi_and_alert() -> None:
    items = [
        StockQuoteResult("C", "C Ltd", 100.0, 60.0, 99.0, 98.0, alert="NONE"),
        StockQuoteResult("A", "A Ltd", 100.0, 30.0, 99.0, 98.0, alert="NONE"),
        StockQuoteResult("B", "B Ltd", 100.0, 30.0, 99.0, 98.0, alert="▲ Bullish"),
        StockQuoteResult("D", "D Ltd", None, None, None, None, alert="NONE", error="err"),
    ]
    ordered = sort_results_default(items)
    # 30.0 ("NONE") < 30.0 ("▲ Bullish") -> wait: 'N' (78) < '▲' (9650)
    assert [r.symbol for r in ordered] == ["A", "B", "C", "D"]


def test_build_external_links_encodes_special_symbols() -> None:
    links = build_external_links("M&M")
    assert links["nse"] == "https://www.nseindia.in/get-quotes/equity?symbol=M%26M"
    assert links["tradingview"] == "https://www.tradingview.com/chart/?symbol=NSE%3AM_M"
    assert links["screener"] == "https://www.screener.in/company/M%26M/"
