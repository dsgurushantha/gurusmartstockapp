"""Comprehensive unit & AppTest tests for all ported GURU strategies (NSE-only)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from nifty_rsi import storage
from nifty_rsi.guru_ui import GURU_NAV_ITEMS
from nifty_rsi.strategy_engines import (
    analyze_ha_ema,
    body_ratio,
    calculate_dma124,
    calculate_srtv,
    derive_etf_shop,
    evaluate_candle_patterns,
    is_bullish_engulfing,
    is_bullish_harami,
    is_piercing_line,
    run_bullish_candle_scan,
    run_darvas_scan,
    run_dma_scan,
    run_ema_scan,
    run_etf_dma_scan,
    run_etf_magic_sip_scan,
    run_etf_shop_scan,
    run_guru_buy_scan,
    run_heikin_ashi_scan,
    run_ll_eff_scan,
    run_post_rd_scan,
    run_reit_invit_scan,
    run_rsi_screener_scan,
    run_smc_scan,
    run_turtle_scan,
    tension_free_plan,
    top_etf_shop_lists,
    units_for,
)


def test_tension_free_plan_and_etf_shop_math() -> None:
    plan = tension_free_plan(30000.0, 12, 20.0, 15)
    assert plan["total_planned"] == 360000.0
    assert plan["first"] == 6000.0
    assert plan["remaining"] == 24000.0
    assert plan["sip"] == 1600.0

    closes = [100.0 + i * 0.5 for i in range(130)]
    d124 = calculate_dma124(closes)
    assert d124 is not None
    assert calculate_srtv(100.0, d124) is not None
    assert units_for(10000, 330.0) == 31

    rec = {
        "symbol": "NIFTYBEES",
        "cmp": 250.0,
        "dma20": 260.0,
        "dma124": 240.0,
        "week52_high": 280.0,
        "week52_high_date": "2026-09-01",
        "week52_low": 220.0,
        "week52_low_date": "2026-11-15",
    }
    derived = derive_etf_shop(rec)
    assert derived["cmp_minus_dma20"] == -10.0
    assert derived["gtt_output"] == "Stock in green zone"
    top = top_etf_shop_lists([{**rec, **derived}], n=5)
    assert len(top["by_dma20"]) == 1


def test_candle_patterns_and_heikin_ashi_math() -> None:
    assert is_bullish_harami(110.0, 100.0, 102.0, 108.0) is True
    assert is_bullish_engulfing(110.0, 100.0, 99.0, 112.0) is True
    # Doji followed by green engulfing candle
    assert is_bullish_engulfing(100.0, 100.2, 99.5, 105.0, prev_high=105.0, prev_low=95.0) is True
    assert is_piercing_line(110.0, 100.0, 98.0, 106.0) is True
    assert body_ratio(110.0, 100.0, 100.0, 115.0) == 1.5
    ev = evaluate_candle_patterns(110.0, 100.0, 99.0, 112.0)
    assert ev["engulfing"] is True

    n = 220
    opens = [100.0 + i for i in range(n)]
    highs = [102.0 + i for i in range(n)]
    lows = [99.0 + i for i in range(n)]
    closes = [101.0 + i for i in range(n)]
    ha = analyze_ha_ema(opens, highs, lows, closes)
    assert ha["sig_7_22"] == "ABOVE"
    assert ha["sig_all"] == "ABOVE ALL"


def test_nse_only_scanners_with_mocked_ohlcv(monkeypatch) -> None:
    dates = pd.bdate_range("2025-11-01", periods=260)
    df = pd.DataFrame(
        {
            "Open": [100.0 + i * 0.4 for i in range(260)],
            "High": [102.0 + i * 0.4 for i in range(260)],
            "Low": [98.0 + i * 0.4 for i in range(260)],
            "Close": [101.0 + i * 0.4 for i in range(260)],
            "Volume": [50000.0] * 260,
        },
        index=dates,
    )
    df.iloc[-2, df.columns.get_loc("Open")] = 210.0
    df.iloc[-2, df.columns.get_loc("Close")] = 200.0
    df.iloc[-1, df.columns.get_loc("Open")] = 198.0
    df.iloc[-1, df.columns.get_loc("Close")] = 215.0

    fake_bundle = {
        "RELIANCE": {
            "df": df,
            "quote": {"symbol": "RELIANCE", "close": 215.0, "prev_close": 200.0, "date": str(dates[-1].date())},
            "actions": [],
            "week52": None,
            "company_name": "Reliance Industries Ltd",
            "source": "NSE MCP",
        }
    }
    monkeypatch.setattr("nifty_rsi.nse_mcp_client.fetch_multi_ohlcv", lambda *_a, **_kw: fake_bundle)
    monkeypatch.setattr(
        "nifty_rsi.nse_mcp_client.fetch_official_52w",
        lambda *_a, **_kw: {
            "RELIANCE": {
                "current_price": 215.0,
                "prev_close": 200.0,
                "pct_change": 7.5,
                "week52_high": 240.0,
                "week52_high_date": "2026-08-10",
                "week52_low": 150.0,
                "week52_low_date": "2026-11-20",
                "trade_date": str(dates[-1].date()),
                "company_name": "Reliance Industries Ltd",
            }
        },
    )
    monkeypatch.setattr(
        "nifty_rsi.nse_mcp_client.fetch_official_52w_reit",
        lambda *_a, **_kw: {
            "EMBASSY": {
                "current_price": 380.0,
                "prev_close": 378.0,
                "pct_change": 0.53,
                "week52_high": 400.0,
                "week52_high_date": "2026-07-01",
                "week52_low": 330.0,
                "week52_low_date": "2026-10-01",
                "trade_date": str(dates[-1].date()),
                "company_name": "Embassy Office Parks REIT",
            }
        },
    )

    rd = date(2026, 12, 14)
    assert run_darvas_scan(["RELIANCE"], ref_date=rd)[0]["zone"] == "🟢 Green"
    assert run_etf_dma_scan(["RELIANCE"], ref_date=rd)[0]["dma20"] is not None
    assert run_etf_magic_sip_scan(["RELIANCE"], ref_date=rd)[0]["dma124"] is not None
    assert run_etf_shop_scan(["RELIANCE"], ref_date=rd)[0]["gtt_output"] == "Stock in green zone"
    assert run_bullish_candle_scan(["RELIANCE"], ref_date=rd)[0]["engulfing"] is True
    assert run_heikin_ashi_scan(["RELIANCE"], ref_date=rd)[0]["ha_close"] is not None
    assert run_dma_scan(["RELIANCE"], ref_date=rd)[0]["dma200"] is not None
    assert run_ema_scan(["RELIANCE"], ref_date=rd)[0]["ema200"] is not None
    assert run_guru_buy_scan(["RELIANCE"], ref_date=rd)[0]["buy_count"] >= 0
    assert run_smc_scan(["RELIANCE"], ref_date=rd)[0]["zone"] in (
        "Discount",
        "Near Discount",
        "Equilibrium",
        "Near Premium",
        "Premium",
    )
    assert run_turtle_scan(["RELIANCE"], ref_date=rd)[0]["day55_high"] is not None
    assert run_post_rd_scan(["RELIANCE"], ref_date=rd)[0]["week52_high"] is not None
    assert run_ll_eff_scan(["RELIANCE"], ref_date=rd)[0]["avg_price_3y"] is not None
    assert run_rsi_screener_scan(["RELIANCE"], ref_date=rd)[0]["rsi"] is not None
    reit_res = run_reit_invit_scan(["EMBASSY"], ref_date=rd)
    assert reit_res[0]["zone"] == "GREEN"


def test_user_plans_and_scan_history_storage(tmp_path: Path) -> None:
    db_file = tmp_path / "guru_storage.db"
    storage.save_user_plan("plan_darvas", {"amount": 50000.0, "n": 10}, user_id="u@x.com", db_path=db_file)
    loaded = storage.load_user_plan("plan_darvas", user_id="u@x.com", db_path=db_file)
    assert loaded is not None and loaded["amount"] == 50000.0
    storage.delete_user_plan("plan_darvas", user_id="u@x.com", db_path=db_file)
    assert storage.load_user_plan("plan_darvas", user_id="u@x.com", db_path=db_file) is None

    sid = storage.save_fundamental_scan(
        rows=[{"symbol": "NIFTYBEES", "cmp": 250.0}],
        strategy="etf_shop",
        name="Shop Run",
        user_id="u@x.com",
        db_path=db_file,
    )
    listing = storage.list_fundamental_scans("etf_shop", user_id="u@x.com", db_path=db_file)
    assert len(listing) == 1 and listing[0]["id"] == sid
    by_id = storage.load_fundamental_scan_by_id(sid, user_id="u@x.com", db_path=db_file)
    assert by_id is not None and by_id["rows"][0]["symbol"] == "NIFTYBEES"
    storage.delete_fundamental_scan(sid, user_id="u@x.com", db_path=db_file)
    assert storage.list_fundamental_scans("etf_shop", user_id="u@x.com", db_path=db_file) == []


def test_app_navigates_every_guru_strategy_and_portfolio_page(tmp_path: Path) -> None:
    temp_db = tmp_path / "guru_nav.db"
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")

    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=False),
    ):
        at = AppTest.from_file(app_path, default_timeout=15).run()
        assert not at.exception
        for item in GURU_NAV_ITEMS:
            btn = at.sidebar.button(key=f"nav_{item.key}")
            assert btn is not None, f"Missing sidebar nav button for {item.key}"
            btn.click().run()
            assert not at.exception, f"Exception rendering {item.key}: {at.exception}"


def test_darvas_paired_columns_and_green_zone_low_date_sort(monkeypatch) -> None:
    from nifty_rsi.guru_ui import _DARVAS_TABLE_COLS

    # Verify paired column adjacency matches user specification
    idx_cp = _DARVAS_TABLE_COLS.index("current_price")
    assert _DARVAS_TABLE_COLS[idx_cp : idx_cp + 3] == ["current_price", "prev_close", "pct_change"]

    idx_lo = _DARVAS_TABLE_COLS.index("week52_low")
    assert _DARVAS_TABLE_COLS[idx_lo : idx_lo + 3] == [
        "week52_low",
        "week52_low_date",
        "pct_above_52w_low",
    ]

    idx_hi = _DARVAS_TABLE_COLS.index("week52_high")
    assert _DARVAS_TABLE_COLS[idx_hi : idx_hi + 3] == [
        "week52_high",
        "week52_high_date",
        "pct_from_52w_high",
    ]

    idx_pwh = _DARVAS_TABLE_COLS.index("prev_week_high")
    assert _DARVAS_TABLE_COLS[idx_pwh : idx_pwh + 2] == [
        "prev_week_high",
        "prev_week_high_date",
    ]

    # Verify sort order: Green Zone first, then 52W Low Date descending
    dates = pd.bdate_range("2026-01-01", periods=250)
    df = pd.DataFrame(
        {
            "Open": [100.0] * 250,
            "High": [105.0] * 250,
            "Low": [95.0] * 250,
            "Close": [102.0] * 250,
            "Volume": [10000.0] * 250,
        },
        index=dates,
    )
    bundle = {
        sym: {
            "df": df,
            "quote": {"symbol": sym, "close": 102.0, "prev_close": 100.0, "date": str(dates[-1].date())},
            "actions": [],
            "week52": None,
            "company_name": sym,
            "source": "NSE MCP",
        }
        for sym in ("RED_RECENT", "GREEN_OLDER", "GREEN_NEWEST")
    }
    official = {
        "RED_RECENT": {
            "current_price": 102.0,
            "prev_close": 100.0,
            "pct_change": 2.0,
            "week52_high": 120.0,
            "week52_high_date": "2026-12-01",
            "week52_low": 80.0,
            "week52_low_date": "2026-11-30",
        },
        "GREEN_OLDER": {
            "current_price": 102.0,
            "prev_close": 100.0,
            "pct_change": 2.0,
            "week52_high": 120.0,
            "week52_high_date": "2026-05-01",
            "week52_low": 80.0,
            "week52_low_date": "2026-10-01",
        },
        "GREEN_NEWEST": {
            "current_price": 102.0,
            "prev_close": 100.0,
            "pct_change": 2.0,
            "week52_high": 120.0,
            "week52_high_date": "2026-05-01",
            "week52_low": 80.0,
            "week52_low_date": "2026-11-15",
        },
    }
    monkeypatch.setattr("nifty_rsi.nse_mcp_client.fetch_multi_ohlcv", lambda *_a, **_kw: bundle)
    monkeypatch.setattr("nifty_rsi.nse_mcp_client.fetch_official_52w", lambda *_a, **_kw: official)

    scanned = run_darvas_scan(["RED_RECENT", "GREEN_OLDER", "GREEN_NEWEST"], ref_date=date(2026, 12, 14))
    assert [r["symbol"] for r in scanned] == ["GREEN_NEWEST", "GREEN_OLDER", "RED_RECENT"]
    assert scanned[0]["pct_from_prev_wk_high"] is not None
