"""Unit and Streamlit UI tests for GURU COOL COOL STRATEGY (Triple DMA + CAR Rating)."""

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


def test_compute_car_rating_states() -> None:
    # 1. Short History: peak occurred within the last 5 trading days
    closes_short = [100.0] * 25
    highs_short = [101.0] * 20 + [150.0, 102.0, 102.0, 102.0, 102.0]
    df_short = _make_ohlcv(closes_short, highs=highs_short, end_date="2026-12-11")
    rating_s, hdate_s = compute_car_rating(df_short, date(2026, 12, 11))
    assert rating_s == "Short History"
    assert hdate_s == df_short.index[-5].date().isoformat()

    # 2. Buy/Average Out: peak 25 sessions ago, closes rise steadily afterward so last 10 cum avgs strictly rise
    closes_buy = [100.0] * 40 + [200.0] + [110.0 + i * 3.0 for i in range(25)]
    highs_buy = [101.0] * 40 + [250.0] + [112.0 + i * 3.0 for i in range(25)]
    df_buy = _make_ohlcv(closes_buy, highs=highs_buy, end_date="2026-12-11")
    rating_b, _ = compute_car_rating(df_buy, date(2026, 12, 11))
    assert rating_b == "Buy/Average Out"

    # 3. Avoid/Hold: peak 25 sessions ago, prices drift downward afterward so cumulative average decays
    closes_avoid = [100.0] * 40 + [200.0] + [180.0 - i * 2.5 for i in range(25)]
    highs_avoid = [101.0] * 40 + [250.0] + [182.0 - i * 2.5 for i in range(25)]
    df_avoid = _make_ohlcv(closes_avoid, highs=highs_avoid, end_date="2026-12-11")
    rating_a, _ = compute_car_rating(df_avoid, date(2026, 12, 11))
    assert rating_a == "Avoid/Hold"


def test_run_cool_cool_scan_columns_phases_and_sorting() -> None:
    rd = date(2026, 12, 11)

    # Stock A: Early BULL PHASE (~4% above 200 DMA) & CAR Buy/Average Out
    # 210 days at 100 then steady bounce from peak-high dip over last 25 days to ~104 (Wait: 200 DMA ~101.5, CMP=108 -> +6.4%)
    closes_a = [100.0] * 185 + [112.0] + [101.0 + i * 0.4 for i in range(25)]
    highs_a = [101.0] * 185 + [130.0] + [102.0 + i * 0.4 for i in range(25)]
    df_a = _make_ohlcv(closes_a, highs=highs_a, end_date="2026-12-11")
    # Latest close = 101 + 24*0.4 = 110.6; 50/100/200 DMA all ~101-103 -> diff ~8-9% (<10% and >0.01%)!

    # Stock B: BEAR PHASE (CMP far below 200 DMA) & Avoid/Hold
    closes_b = [200.0] * 170 + [220.0] + [190.0 - i * 1.5 for i in range(40)]
    highs_b = [202.0] * 170 + [260.0] + [192.0 - i * 1.5 for i in range(40)]
    df_b = _make_ohlcv(closes_b, highs=highs_b, end_date="2026-12-11")

    # Stock C: Overextended (>10% above 200 DMA -> should classify as BEAR PHASE per rule: 0.01 < diff < 10%)
    closes_c = [100.0] * 195 + [125.0 + i * 1.0 for i in range(25)]
    highs_c = [101.0] * 195 + [127.0 + i * 1.0 for i in range(25)]
    df_c = _make_ohlcv(closes_c, highs=highs_c, end_date="2026-12-11")

    mock_ohlcv = {
        "BULLCAR": {"df": df_a, "quote": {"close": float(closes_a[-1]), "prev_close": float(closes_a[-2]), "date": "2026-12-11", "company_name": "Bull Car Co"}, "source": "NSE MCP"},
        "BEARSTK": {"df": df_b, "quote": {"close": float(closes_b[-1]), "prev_close": float(closes_b[-2]), "date": "2026-12-11", "company_name": "Bear Stk Co"}, "source": "NSE MCP"},
        "STRETCH": {"df": df_c, "quote": {"close": float(closes_c[-1]), "prev_close": float(closes_c[-2]), "date": "2026-12-11", "company_name": "Stretch Co"}, "source": "NSE MCP"},
    }

    with patch("nifty_rsi.strategy_engines.nse_mcp_client.fetch_multi_ohlcv", return_value=mock_ohlcv), \
         patch(
             "nifty_rsi.strategy_engines._resolve_names_bulk",
             return_value={"BULLCAR": "Bull Car Co", "BEARSTK": "Bear Stk Co", "STRETCH": "Stretch Co"},
         ):
        rows = run_cool_cool_scan(["BEARSTK", "STRETCH", "BULLCAR"], ref_date=rd)

    assert [r["symbol"] for r in rows][0] == "BULLCAR"
    bull_row = rows[0]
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
        "prev_week_high",
        "prev_week_high_date",
        "pct_diff_prev_wk_high",
    }
    assert required_keys.issubset(bull_row.keys())
    assert bull_row["output"] == "🟢 BULL PHASE"
    assert 0.01 < float(bull_row["diff_from_200_dma"]) < 10.0

    by_sym = {r["symbol"]: r for r in rows}
    assert by_sym["BEARSTK"]["output"] == "🔴 BEAR PHASE"
    assert by_sym["BEARSTK"]["car_rating"] == "Avoid/Hold"
    assert by_sym["STRETCH"]["output"] == "🔴 BEAR PHASE"  # > 10% from 200 DMA -> excluded from BULL PHASE


def test_nifty100_preset_and_cool_cool_navigation(tmp_path: Path, monkeypatch) -> None:
    preset_path = Path("sample_data/nifty100_cool_stocks.csv")
    assert preset_path.exists()
    parsed = file_parser.parse_uploaded_file(preset_path.name, preset_path.read_bytes())
    assert len(parsed) == 100
    assert parsed[0].symbol == "VEDL"
    assert "DIVISLAB" in {s.symbol for s in parsed}

    assert "cool_cool" in GURU_NAV_BY_KEY
    assert GURU_NAV_BY_KEY["cool_cool"].group == "current"
    assert "cool_cool" in GURU_PAGE_RENDERERS

    temp_db = tmp_path / "cool_app.db"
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
