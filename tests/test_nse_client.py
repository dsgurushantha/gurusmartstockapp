"""Unit tests for NSEClient batch recovery and charting payload parsing."""

from __future__ import annotations

from nifty_rsi.file_parser import StockInput
from nifty_rsi.nse_client import NSEClient, StockQuoteResult, _parse_chart_bars, _select_equity_entry


def test_select_equity_entry_exact_match() -> None:
    items = [
        {"symbol": "RCOM-BE", "scripcode": "13188"},
        {"symbol": "RELIANCE-EQ", "scripcode": "2885"},
    ]
    matched = _select_equity_entry("RELIANCE", items)
    assert matched is not None
    assert matched["scripcode"] == "2885"


def test_parse_chart_bars_list_and_columnar() -> None:
    list_bars = [
        {"time": 1765411200000, "close": 947.8},
        {"time": 1765497600000, "close": 955.5},
    ]
    df1 = _parse_chart_bars(list_bars)
    assert len(df1) == 2
    assert df1.iloc[-1]["close"] == 955.5

    col_bars = {"t": [1765411200, 1765497600], "c": [947.8, 955.5]}
    df2 = _parse_chart_bars(col_bars)
    assert len(df2) == 2
    assert df2.iloc[-1]["close"] == 955.5


def test_fetch_batch_recovers_transient_failures(monkeypatch) -> None:
    stocks = [StockInput("RELIANCE"), StockInput("TECHM"), StockInput("TCS")]
    attempts: dict[str, int] = {"RELIANCE": 0, "TECHM": 0, "TCS": 0}

    def fake_fetch_stock_metrics(self, stock: StockInput, rsi_period: int = 14) -> StockQuoteResult:
        attempts[stock.symbol] += 1
        if stock.symbol == "TECHM" and attempts["TECHM"] == 1:
            return StockQuoteResult(
                symbol="TECHM",
                company_name="TECHM",
                current_price=None,
                rsi=None,
                ema10=None,
                ema20=None,
                error="curl: (28) Operation timed out",
            )
        return StockQuoteResult(
            symbol=stock.symbol,
            company_name=f"{stock.symbol} LIMITED",
            current_price=955.5,
            rsi=61.07,
            ema10=938.58,
            ema20=921.8,
        )

    monkeypatch.setattr(NSEClient, "fetch_stock_metrics", fake_fetch_stock_metrics)
    monkeypatch.setattr("nifty_rsi.nse_client.time.sleep", lambda _s: None)

    results = NSEClient().fetch_batch(stocks, rsi_period=14, max_workers=8)
    assert len(results) == 3
    assert all(r.error is None for r in results)
    assert attempts["TECHM"] == 2
    assert results[1].rsi == 61.07
