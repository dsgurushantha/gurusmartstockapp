"""Unit and Streamlit UI tests for GURU COOL COOL STRATEGY (Triple DMA + CAR Rating + 52W + 5D Forecast)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from nifty_rsi import file_parser, storage
from nifty_rsi.guru_ui import GURU_NAV_BY_KEY, GURU_PAGE_RENDERERS, _COOL_COOL_TABLE_COLS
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


def test_compute_car_rating_states_buy_price_and_5day_forecast() -> None:
    # 1. Short History: peak 5 days ago -> rating=Short History, no buy price
    closes_short = [100.0] * 25
    highs_short = [101.0] * 20 + [150.0, 102.0, 102.0, 102.0, 102.0]
    df_short = _make_ohlcv(closes_short, highs=highs_short, end_date="2026-12-11")
    rating_s, hdate_s, start_s, price_s, yet_s = compute_car_rating(df_short, date(2026, 12, 11))
    assert rating_s == "Short History"
    assert hdate_s == df_short.index[-5].date().isoformat()
    assert start_s is None and price_s is None and yet_s is None

    # 2. Buy/Average Out: peak 25 sessions ago, steady uptrend so cum avg rises 10+ consecutive days
    closes_buy = [100.0] * 40 + [200.0] + [110.0 + i * 3.0 for i in range(25)]
    highs_buy = [101.0] * 40 + [250.0] + [112.0 + i * 3.0 for i in range(25)]
    df_buy = _make_ohlcv(closes_buy, highs=highs_buy, end_date="2026-12-11")
    rating_b, _, start_b, price_b, yet_b = compute_car_rating(df_buy, date(2026, 12, 11))
    assert rating_b == "Buy/Average Out"
    assert start_b is not None and date.fromisoformat(start_b) <= date(2026, 12, 11)
    assert price_b is not None
    expected_close = round(float(df_buy.loc[pd.Timestamp(start_b), "Close"]), 2)
    assert price_b == expected_close
    assert yet_b is None

    # 3. Avoid/Hold: falling prices -> no buy price, no 5-day trigger
    closes_avoid = [100.0] * 40 + [200.0] + [180.0 - i * 2.5 for i in range(25)]
    highs_avoid = [101.0] * 40 + [250.0] + [182.0 - i * 2.5 for i in range(25)]
    df_avoid = _make_ohlcv(closes_avoid, highs=highs_avoid, end_date="2026-12-11")
    rating_a, _, start_a, price_a, yet_a = compute_car_rating(df_avoid, date(2026, 12, 11))
    assert rating_a == "Avoid/Hold"
    assert start_a is None and price_a is None and yet_a is None

    # 4. Upcoming within 2 Days: peak at day 0 (200), pullback for 10 days to build high avg, then 8 closes rising
    # above cum_avg (7 rising cum_avg transitions -> needs 2 more sessions at cur_px to hit 9 rising transitions / 10 avgs!)
    closes_up = [100.0] * 20 + [200.0] + [120.0] * 10 + [180.0 + i * 4.0 for i in range(8)]
    highs_up = [101.0] * 20 + [260.0] + [122.0] * 10 + [182.0 + i * 4.0 for i in range(8)]
    df_up = _make_ohlcv(closes_up, highs=highs_up, end_date="2026-12-11")
    rating_u, _, start_u, price_u, yet_u = compute_car_rating(df_up, date(2026, 12, 11))
    assert rating_u == "Avoid/Hold"
    assert start_u is None and price_u is None
    assert yet_u is not None and 1 <= yet_u <= 5


def test_run_cool_cool_scan_columns_zone_buy_price_and_sorting() -> None:
    rd = date(2026, 12, 11)

    closes_a = [100.0] * 185 + [112.0] + [101.0 + i * 0.4 for i in range(25)]
    highs_a = [101.0] * 185 + [130.0] + [102.0 + i * 0.4 for i in range(25)]
    df_a = _make_ohlcv(closes_a, highs=highs_a, end_date="2026-12-11")
    df_d = _make_ohlcv(closes_a, highs=highs_a, end_date="2026-12-11")

    closes_b = [200.0] * 170 + [220.0] + [190.0 - i * 1.5 for i in range(40)]
    highs_b = [202.0] * 170 + [260.0] + [192.0 - i * 1.5 for i in range(40)]
    df_b = _make_ohlcv(closes_b, highs=highs_b, end_date="2026-12-11")

    closes_up = [100.0] * 180 + [200.0] + [120.0] * 10 + [180.0 + i * 4.0 for i in range(8)]
    highs_up = [101.0] * 180 + [260.0] + [122.0] * 10 + [182.0 + i * 4.0 for i in range(8)]
    df_up = _make_ohlcv(closes_up, highs=highs_up, end_date="2026-12-11")

    mock_ohlcv = {
        "BULLOLD": {"df": df_a, "quote": {"close": float(closes_a[-1]), "prev_close": float(closes_a[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
        "BULLNEW": {"df": df_d, "quote": {"close": float(closes_a[-1]), "prev_close": float(closes_a[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
        "BEARSTK": {"df": df_b, "quote": {"close": float(closes_b[-1]), "prev_close": float(closes_b[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
        "UPCOM5D": {"df": df_up, "quote": {"close": float(closes_up[-1]), "prev_close": float(closes_up[-2]), "date": "2026-12-11"}, "source": "NSE MCP"},
    }
    mock_off = {
        "BULLOLD": {"week52_high": 130.0, "week52_high_date": "2026-11-05", "week52_low": 90.0, "week52_low_date": "2026-03-10", "company_name": "Bull Old Co"},
        "BULLNEW": {"week52_high": 130.0, "week52_high_date": "2026-11-05", "week52_low": 92.0, "week52_low_date": "2026-11-20", "company_name": "Bull New Co"},
        "BEARSTK": {"week52_high": 260.0, "week52_high_date": "2026-10-16", "week52_low": 120.0, "week52_low_date": "2026-12-10", "company_name": "Bear Stk Co"},
        "UPCOM5D": {"week52_high": 260.0, "week52_high_date": "2026-11-15", "week52_low": 100.0, "week52_low_date": "2026-01-10", "company_name": "Upcoming Co"},
    }

    with patch("nifty_rsi.strategy_engines.nse_mcp_client.fetch_multi_ohlcv", return_value=mock_ohlcv), \
         patch("nifty_rsi.strategy_engines.nse_mcp_client.fetch_official_52w", return_value=mock_off), \
         patch(
             "nifty_rsi.strategy_engines._resolve_names_bulk",
             return_value={k: mock_off[k]["company_name"] for k in mock_off},
         ):
        rows = run_cool_cool_scan(["BEARSTK", "UPCOM5D", "BULLOLD", "BULLNEW"], ref_date=rd)

    assert rows[0]["symbol"] == "BULLNEW"
    assert rows[1]["symbol"] == "BULLOLD"

    assert _COOL_COOL_TABLE_COLS.index("car_buy_price") == _COOL_COOL_TABLE_COLS.index("car_rating") + 1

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
        "car_buy_price",
        "car_buy_start_date",
        "car_yet_to_come_days",
        "yet_to_come_in",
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
    assert rows[0]["car_buy_price"] is not None
    assert rows[0]["car_buy_start_date"] is not None
    assert rows[0]["zone"] == "🟢 GREEN ZONE"
    assert rows[1]["zone"] == "🔴 RED ZONE"

    by_sym = {r["symbol"]: r for r in rows}
    assert by_sym["BEARSTK"]["car_buy_price"] is None
    assert by_sym["UPCOM5D"]["car_yet_to_come_days"] is not None
    assert 1 <= int(by_sym["UPCOM5D"]["car_yet_to_come_days"]) <= 5
    assert "Day" in str(by_sym["UPCOM5D"]["yet_to_come_in"])


def test_nifty100_preset_icons_persistence_and_cool_ui(tmp_path: Path) -> None:
    preset_path = Path("sample_data/nifty100_cool_stocks.csv")
    assert preset_path.exists()
    parsed = file_parser.parse_uploaded_file(preset_path.name, preset_path.read_bytes())
    assert len(parsed) == 100
    assert "car_buy_price" in _COOL_COOL_TABLE_COLS
    assert "zone" in _COOL_COOL_TABLE_COLS

    for icon_name in ("icon_cool.jpg", "icon_holdings.jpg", "icon_strategy.jpg", "icon_fundamental.jpg", "icon_rsi.jpg"):
        assert (Path("static") / icon_name).is_file(), f"Missing generated tab icon: {icon_name}"

    assert "cool_cool" in GURU_NAV_BY_KEY
    assert GURU_NAV_BY_KEY["cool_cool"].group == "current"
    assert "cool_cool" in GURU_PAGE_RENDERERS

    temp_db = tmp_path / "cool_app.db"
    sample_rows = [
        {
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
            "car_buy_price": 141.25,
            "car_buy_start_date": "2026-12-01",
            "car_yet_to_come_days": None,
            "yet_to_come_in": "—",
            "week52_low": 110.0,
            "week52_low_date": "2026-10-15",
            "pct_above_52w_low": 32.71,
            "week52_high_date": "2026-12-10",
            "week52_high": 152.0,
            "pct_from_52w_high": -3.96,
            "zone": "🔴 RED ZONE",
            "prev_week_high": 149.7,
            "prev_week_high_date": "2026-12-04",
            "pct_diff_prev_wk_high": -2.48,
            "high_364_date": "2026-11-15",
            "ref_date": "2026-12-11",
            "source": "NSE MCP",
            "error": None,
        },
        {
            "symbol": "WIPRO",
            "company_name": "Wipro Ltd",
            "current_price": 295.0,
            "prev_close": 292.0,
            "pct_change": 1.03,
            "dma50": 280.0,
            "dma100": 275.0,
            "dma200": 285.0,
            "diff_from_200_dma": 3.51,
            "output": "🟢 BULL PHASE",
            "car_rating": "Avoid/Hold",
            "car_buy_price": None,
            "car_buy_start_date": None,
            "car_yet_to_come_days": 2,
            "yet_to_come_in": "⏳ 2 Days",
            "week52_low": 240.0,
            "week52_low_date": "2026-11-10",
            "pct_above_52w_low": 22.92,
            "week52_high_date": "2026-09-01",
            "week52_high": 320.0,
            "pct_from_52w_high": -7.81,
            "zone": "🟢 GREEN ZONE",
            "prev_week_high": 298.0,
            "prev_week_high_date": "2026-12-04",
            "pct_diff_prev_wk_high": -1.01,
            "high_364_date": "2026-09-01",
            "ref_date": "2026-12-11",
            "source": "NSE MCP",
            "error": None,
        },
    ]
    storage.save_watchlist(
        strategy="cool_cool",
        stocks=[
            file_parser.StockInput(symbol="IOC", company_name="Indian Oil Corporation Ltd"),
            file_parser.StockInput(symbol="WIPRO", company_name="Wipro Ltd"),
        ],
        source_filename="test_cool.csv",
        user_id=storage.DEFAULT_USER_ID,
        db_path=temp_db,
    )
    storage.save_fundamental_scan(
        rows=sample_rows,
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
        md_blob = "\n".join(m.value for m in at.markdown)
        assert "CAR Qualified Stocks" in md_blob
        assert "Upcoming CAR Buy Date" in md_blob
        assert "```" not in md_blob

        info_blob = "\n".join(i.value for i in at.info)
        assert "Upcoming Stocks (Next 5 Days)" in info_blob
        assert "WIPRO (⏳ 2 Days)" in info_blob

        df_by_key = {d.key: d.value for d in at.dataframe}
        assert "cool_cool_qual_df" in df_by_key
        assert list(df_by_key["cool_cool_qual_df"]["symbol"]) == ["IOC"]
        assert "car_buy_price" in df_by_key["cool_cool_qual_df"].columns

        assert "cool_cool_upcoming_df" in df_by_key
        up_df = df_by_key["cool_cool_upcoming_df"]
        assert list(up_df["symbol"]) == ["WIPRO"]
        up_cols = list(up_df.columns)
        assert up_cols.index("yet_to_come_in") == up_cols.index("pct_change") + 1
        assert list(up_df["yet_to_come_in"]) == ["⏳ 2 Days"]

        assert "cool_cool_df" in df_by_key
        assert set(df_by_key["cool_cool_df"]["symbol"]) == {"IOC", "WIPRO"}

        # Toggle Light -> Dark mode cleanly via main topbar toggle button
        t_btn = at.button(key="main_theme_toggle")
        assert "Dark" in t_btn.label
        t_btn.click().run()
        assert not at.exception
        assert "Light" in at.button(key="main_theme_toggle").label
        saved_mode = storage.load_user_plan("ui_theme_mode", user_id=storage.DEFAULT_USER_ID, db_path=temp_db)
        assert saved_mode is not None and saved_mode.get("mode") == "dark"
