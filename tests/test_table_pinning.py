"""Unit tests for leading-column pinning and stale Trading Day alerts."""

from __future__ import annotations

from datetime import date

import pandas as pd

from nifty_rsi.table_pinning import pin_leading_columns, stale_trading_day_message


def test_pin_leading_columns_freezes_through_price_for_both_cases() -> None:
    df_snake = pd.DataFrame(
        [{"symbol": "RELIANCE", "company_name": "Reliance", "current_price": 1280.0, "rsi": 55.0}]
    )
    out = pin_leading_columns(df_snake, {})
    cfg = out["column_config"]
    assert cfg["symbol"]["pinned"] is True
    assert cfg["company_name"]["pinned"] is True
    assert cfg["current_price"]["pinned"] is True
    assert "rsi" not in cfg

    df_styled = pd.DataFrame(
        [{"Symbol": "TCS", "Company": "TCS Ltd", "Current Price (₹)": 4000.0, "ROCE %": 45.0}]
    ).style
    out2 = pin_leading_columns(
        df_styled, {"column_config": {"Symbol": "Symbol Label"}}
    )
    assert out2["column_config"]["Symbol"] == {"label": "Symbol Label", "pinned": True}
    assert out2["column_config"]["Company"]["pinned"] is True
    assert out2["column_config"]["Current Price (₹)"]["pinned"] is True
    assert "ROCE %" not in out2["column_config"]


def test_pin_leading_columns_leaves_non_security_tables_untouched() -> None:
    df = pd.DataFrame([{"metric": "Users", "count": 4}])
    kwargs = {"hide_index": True}
    out = pin_leading_columns(df, kwargs)
    assert out is kwargs


def test_stale_trading_day_message() -> None:
    latest = date(2026, 12, 14)
    assert stale_trading_day_message("Trading Day", "2026-12-14", latest) is None
    assert stale_trading_day_message("Other Metric", "2026-12-10", latest) is None
    msg = stale_trading_day_message("Trading Day (NSE)", "2026-12-11", latest)
    assert msg is not None and "2026-12-14" in msg
