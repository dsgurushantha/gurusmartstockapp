"""Unit and Streamlit UI tests for GURU COOL COOL STRATEGY (Triple DMA + CAR Rating + 52W)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from nifty_rsi import file_parser, storage
from nifty_rsi.guru_ui import GURU_NAV_BY_KEY, GURU_PAGE_RENDERERS
from nifty_rsi.strategy_engines import compute_car_rating, run_cool_cool_scan


def _make_ohlcv(closes: list[float], highs: list[float] | None = None, end_date: str = "2026-12-11") -> pd.DataFrame:
    dates = pd.bdate_range(end=end_date, periods=len(closes))
    h_vals = highs if highs is not None else [c * 1.01 for c in closes]
    return pd.DataFrame(
        {
            "Open": closes,
            "High": h_vals,
            "Low": [c * 0.99 for c in closes],
            "Close": closes,
            "Volume": [100_000.0] * len(closes),
        },
        index=dates,
    )


def test_compute_car_rating_states_and_buy_start_date() -> None:
    # 1. Short History: peak occurred within the last 5 trading days
    closes_short = [100.0] * 25
    highs_short = [101.0] * 20 + [150.0, 102.0, 102.0, 102.0, 102.0]
    df_short = _make_ohlcv(closes_short, highs=highs_short, end_date="2026-12-11")
    rating_s, hdate_s, start_s = compute_car_rating(df_short, date(2026, 12, 11))
    assert rating_s == "Short History"
    assert hdate_s == df_short.index[-5].date().isoformat()
    assert start_s is None

    # 2. Buy/Average Out: peak 25 sessions ago, closes rise steadily afterward so last 10 cum avgs strictly rise
    closes_buy = [100.0] * 40 + [200.0] + [110.0 + i * 3.0 for i in range(25)]
    highs_buy = [101.0] * 40 + [250.0] + [112.0 + i * 3.0 for i in range(25)]
    df_buy = _make_ohlcv(closes_buy, highs=highs_buy, end_date="2026-12-11")
    rating_b, _, start_b = compute_car_rating(df_buy, date(2026, 12, 11))
    assert rating_b == "Buy/Average Out"
    assert start_b is not None and date.fromisoformat(start_b) <= date(2026, 12, 11)

    # 3. Avoid/Hold: peak 25 sessions ago, prices drift downward afterward so cumulative average decays
    closes_avoid = [100.0] * 40 + [200.0] + [180.0 - i * 2.5 for i in range(25)]
    highs_avoid = [101.0] * 40 + [250.0] + [182.0 - i * 2.5 for i in range(25)]
    df_avoid = _make_ohlcv(closes_avoid, highs=highs_avoid, end_date="2026-12-11")
    rating_a, _, start_a = compute_car_rating(df_avoid, date(2026, 12, 11))
    assert rating_a == "Avoid/Hold"
    assert start_a is None


def test_run_cool_cool_scan_columns_52w_and_sorting() -> None:
    rd = date(2026, 12, 11)

    # Stock A: Early BULL PHASE (~8% above 200 DMA) & CAR Buy/Average Out, older 52W low date (2026-03-10)
    closes_a = [100.0] * 185 + [112.0] + [101.0 + i * 0.4 for i in range(25)]
    highs_a = [101.0] * 185 + [130.0] + [102.0 + i * 0.4 for i in range(25)]
    df_a = _make_ohlcv(closes_a, highs=highs_a, end_date="2026-12-11")

    # Stock D: CAR Buy/Average Out with MORE RECENT 52W low date (2026-11-20) -> must sort BEFORE Stock A!
    df_d = _make_ohlcv(closes_a, highs=highs_a, end_date="2026-12-11")

    # Stock B: BEAR PHASE & Avoid/Hold
    closes_b = [200.0] * 170 + [220.0] + [190.0 - i * 1.5 for i in range(40)]
    highs_b = [202.0] * 170 + [260.0] + [192.0 - i * 1.5 for i in range(40)]
    df_b = _make_ohlcv(closes_b, highs=highs_b, end_date="2026-12-11")

    # Stock C: Overextended (>10% above 200 DMA -> BEAR PHASE)
    closes_c = [100.0] * 195 + [125.0 + i * 1.0 for i in range(25)]
    highs_c = [101.0] * 195 + [127.0 + i * 1.0 for i in range(25)]
    df_c = _make_ohlcv(closes_c, highs=highs_c, end_date="2026-12-11")

    mock_ohlcv = {
        "BULLOLD": {"df": df_a, "quote": {"close": float(closes_a[-1]), "prev_close": float(closes_a[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
        "BULLNEW": {"df": df_d, "quote": {"close": float(closes_a[-1]), "prev_close": float(closes_a[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
        "BEARSTK": {"df": df_b, "quote": {"close": float(closes_b[-1]), "prev_close": float(closes_b[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
        "STRETCH": {"df": df_c, "quote": {"close": float(closes_c[-1]), "prev_close": float(closes_c[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
    }
    mock_off = {
        "BULLOLD": {"week52_high": 130.0, "week52_high_date": "2026-11-05", "week52_low": 90.0, "week52_low_date": "2026-03-10", "company_name": "Bull Old Co"},
        "BULLNEW": {"week52_high": 130.0, "week52_high_date": "2026-11-05", "week52_low": 92.0, "week52_low_date": "2026-11-20", "company_name": "Bull New Co"},
        "BEARSTK": {"week52_high": 260.0, "week52_high_date": "2026-10-16", "week52_low": 120.0, "week52_low_date": "2026-12-10", "company_name": "Bear Stk Co"},
        "STRETCH": {"week52_high": 150.0, "week52_high_date": "2026-12-10", "week52_low": 95.0, "week52_low_date": "2026-02-01", "company_name": "Stretch Co"},
    }

    with patch("nifty_rsi.strategy_engines.nse_mcp_client.fetch_multi_ohlcv", return_value=mock_ohlcv), \
         patch("nifty_rsi.strategy_engines.nse_mcp_client.fetch_official_52w", return_value=mock_off), \
         patch(
             "nifty_rsi.strategy_engines._resolve_names_bulk",
             return_value={k: mock_off[k]["company_name"] for k in mock_off},
         ):
        rows = run_cool_cool_scan(["BEARSTK", "STRETCH", "BULLOLD", "BULLNEW"], ref_date=rd)

    # Buy/Average Out first, then sorted descending by week52_low_date -> BULLNEW (2026-11-20) before BULLOLD (2026-03-10)
    assert rows[0]["symbol"] == "BULLNEW"
    assert rows[1]["symbol"] == "BULLOLD"

    required_keys = {
        "symbol",
        "company_name",
        "current_price",
        "prev_close",
        "pct_change",
        "dma50",
        "dma100",
        "dma200",
        "diff_from_200_dma",
        "output",
        "car_rating",
        "car_buy_start_date",
        "prev_week_high",
        "prev_week_high_date",
        "pct_diff_prev_wk_high",
        "week52_low",
        "week52_low_date",
        "pct_above_52w_low",
        "week52_high_date",
        "week52_high",
        "pct_from_52w_high",
        "zone",
    }
    assert required_keys.issubset(rows[0].keys())
    assert rows[0]["output"] == "🟢 BULL PHASE"
    assert rows[0]["car_rating"] == "Buy/Average Out"
    assert rows[0]["car_buy_start_date"] is not None
    assert rows[0]["week52_low"] == 92.0
    assert rows[0]["week52_high"] == 130.0
    # BULLNEW: low=2026-11-20 > high=2026-11-05 -> GREEN ZONE; BULLOLD: low=2026-03-10 < high=2026-11-05 -> RED ZONE
    assert rows[0]["zone"] == "🟢 GREEN ZONE"
    assert rows[1]["zone"] == "🔴 RED ZONE"

    by_sym = {r["symbol"]: r for r in rows}
    assert by_sym["BEARSTK"]["output"] == "🔴 BEAR PHASE"
    assert by_sym["BEARSTK"]["car_rating"] == "Avoid/Hold"
    assert by_sym["STRETCH"]["output"] == "🔴 BEAR PHASE"


def test_nifty100_preset_icons_persistence_and_cool_ui(tmp_path: Path) -> None:
    preset_path = Path("sample_data/nifty100_cool_stocks.csv")
    assert preset_path.exists()
    parsed = file_parser.parse_uploaded_file(preset_path.name, preset_path.read_bytes())
    assert len(parsed) == 100
    assert parsed[0].symbol == "VEDL"
    assert "DIVISLAB" in {s.symbol for s in parsed}

    from nifty_rsi.guru_ui import _COOL_COOL_TABLE_COLS
    assert "zone" in _COOL_COOL_TABLE_COLS

    for icon_name in ("icon_cool.jpg", "icon_holdings.jpg", "icon_strategy.jpg", "icon_fundamental.jpg", "icon_rsi.jpg"):
        assert (Path("static") / icon_name).is_file(), f"Missing generated tab icon: {icon_name}"

    assert "cool_cool" in GURU_NAV_BY_KEY
    assert GURU_NAV_BY_KEY["cool_cool"].group == "current"
    assert "cool_cool" in GURU_PAGE_RENDERERS

    temp_db = tmp_path / "cool_app.db"
    # Seed persisted watchlist + snapshot to verify cross-login restoration AND Qualified CAR table rendering
    sample_row = {
        "symbol": "IOC",
        "company_name": "Indian Oil Corporation Ltd",
        "current_price": 145.98,
        "prev_close": 144.0,
        "pct_change": 1.38,
        "dma50": 140.0,
        "dma100": 139.0,
        "dma200": 142.0,
        "diff_from_200_dma": 2.8,
        "output": "🟢 BULL PHASE",
        "car_rating": "Buy/Average Out",
        "car_buy_start_date": "2026-12-01",
        "week52_low": 110.0,
        "week52_low_date": "2026-10-15",
        "pct_above_52w_low": 32.71,
        "week52_high_date": "2026-12-10",
        "week52_high": 152.0,
        "pct_from_52w_high": -3.96,
        "prev_week_high": 149.7,
        "prev_week_high_date": "2026-12-04",
        "pct_diff_prev_wk_high": -2.48,
        "high_364_date": "2026-11-15",
        "ref_date": "2026-12-11",
        "source": "NSE MCP",
        "error": None,
    }
    storage.save_watchlist(
        strategy="cool_cool",
        stocks=[file_parser.StockInput(symbol="IOC", company_name="Indian Oil Corporation Ltd")],
        source_filename="test_cool.csv",
        user_id=storage.DEFAULT_USER_ID,
        db_path=temp_db,
    )
    storage.save_fundamental_scan(
        rows=[sample_row],
        strategy="cool_cool",
        name="Test Cool Snapshot",
        source_filename="test_cool.csv",
        user_id=storage.DEFAULT_USER_ID,
        db_path=temp_db,
    )

    app_path = str(Path(__file__).resolve().parent.parent / "app.py")
    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=False),
    ):
        at = AppTest.from_file(app_path, default_timeout=25).run()
        assert not at.exception

        btn = at.sidebar.button(key="nav_cool_cool")
        btn.click().run()
        assert not at.exception
        # Verify both CAR Qualified Picks table and Complete table render cleanly with no raw HTML code leaks
        md_blob = "\n".join(m.value for m in at.markdown)
        assert "CAR Qualified Stocks" in md_blob
        assert "```" not in md_blob
