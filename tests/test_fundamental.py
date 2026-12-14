"""Unit & integration tests for price adjustment, Screener.in scraper, FundamentalAggregator, and UI."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from bs4 import BeautifulSoup
from streamlit.testing.v1 import AppTest

from nifty_rsi import storage
from nifty_rsi.fundamental_aggregator import _build_stock_data
from nifty_rsi.fundamental_models import StockData
from nifty_rsi.price_adjust import (
    action_factor,
    adjust_factor,
    adjusted_extremes,
    parse_actions,
    repair_unadjusted,
)
from nifty_rsi.screener_scraper import ScreenerScraper


def test_price_adjust_bonus_split_and_extremes() -> None:
    raw_actions = [
        {"exDate": "2026-06-15", "purpose": "Bonus 1:1", "adjustmentFactor": "0.5"},
        {
            "exDate": "2026-09-01",
            "purpose": "Face Value Split From Rs 10/- To Rs 2/-",
            "adjustmentFactor": "0.2",
        },
        {"exDate": "2026-10-01", "purpose": "Dividend - Rs 5 Per Share", "adjustmentFactor": "1.0"},
    ]
    actions = parse_actions(raw_actions)
    assert len(actions) == 2
    assert action_factor(raw_actions[0]) == 0.5
    assert abs(action_factor(raw_actions[1]) - 0.2) < 1e-9
    assert abs(adjust_factor(date(2026, 5, 1), actions) - 0.1) < 1e-9
    assert abs(adjust_factor(date(2026, 7, 1), actions) - 0.2) < 1e-9
    assert adjust_factor(date(2026, 10, 1), actions) == 1.0

    rows = [
        {"date": "2026-05-01", "high": 2000.0, "low": 1500.0},
        {"date": "2026-07-01", "high": 1200.0, "low": 900.0},
        {"date": "2026-11-01", "high": 250.0, "low": 170.0},
    ]
    ext = adjusted_extremes(rows, actions, latest=date(2026, 11, 1))
    assert ext is not None
    assert ext["week52_high"] == 250.0
    assert ext["week52_low"] == 150.0


def test_repair_unadjusted_split_jump() -> None:
    dates = pd.date_range("2026-06-01", periods=10, freq="B")
    closes = [1000.0, 1010.0, 1005.0, 995.0, 1002.0, 100.0, 101.0, 99.0, 102.0, 103.0]
    df = pd.DataFrame(
        {"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [1000] * 10},
        index=dates,
    )
    repaired, events = repair_unadjusted(df)
    assert len(events) == 1
    assert abs(events[0][1] - 0.1) < 1e-6
    assert abs(float(repaired.iloc[0]["Close"]) - 100.0) < 1e-6


def test_screener_scraper_parses_html_and_derived_ratios() -> None:
    html = """
    <html><body>
      <h1 class="margin-0">Test Industries Ltd</h1>
      <div id="company-info" data-company-id="999"></div>
      <section id="company-top">BSE: 500325 NSE: TESTIND</section>
      <section id="peers"><a title="Broad Industry">Energy</a></section>
      <ul id="top-ratios">
        <li><span class="name">Market Cap</span><span class="number">₹ 1,00,000 Cr.</span></li>
        <li><span class="name">Current Price</span><span class="number">₹ 1,000</span></li>
        <li><span class="name">High / Low</span><span class="number">₹ 1,200 / 800</span></li>
        <li><span class="name">Stock P/E</span><span class="number">20.0</span></li>
        <li><span class="name">Book Value</span><span class="number">₹ 250</span></li>
        <li><span class="name">Dividend Yield</span><span class="number">1.25 %</span></li>
        <li><span class="name">ROCE</span><span class="number">18.5 %</span></li>
        <li><span class="name">ROE</span><span class="number">16.0 %</span></li>
        <li><span class="name">Face Value</span><span class="number">₹ 10.0</span></li>
      </ul>
      <section id="profit-loss"><table>
        <tr><th></th><th>Mar 2023</th><th>Mar 2024</th><th>Mar 2025</th><th>Mar 2026</th><th>TTM</th></tr>
        <tr><td>Sales</td><td>30000</td><td>35000</td><td>40000</td><td>45000</td><td>50000</td></tr>
        <tr><td>Operating Profit</td><td>6000</td><td>7000</td><td>8000</td><td>9000</td><td>10000</td></tr>
        <tr><td>Depreciation</td><td>500</td><td>600</td><td>700</td><td>800</td><td>900</td></tr>
        <tr><td>EPS in Rs</td><td>25</td><td>30</td><td>38</td><td>50</td><td>52</td></tr>
      </table></section>
      <section id="balance-sheet"><table>
        <tr><th></th><th>Mar 2026</th></tr>
        <tr><td>Equity Capital</td><td>1000</td></tr>
        <tr><td>Reserves</td><td>24000</td></tr>
        <tr><td>Borrowings</td><td>5000</td></tr>
      </table></section>
      <section id="quarters"><table>
        <tr><td>Net Profit</td><td>1000</td><td>1100</td><td>1200</td><td>1300</td><td>1500</td></tr>
      </table></section>
    </body></html>
    """
    soup = BeautifulSoup(html, "lxml")
    scraper = ScreenerScraper()
    data: dict = {"symbol": "TESTIND"}
    scraper._extract_name(soup, data)
    scraper._extract_company_links(soup, data)
    scraper._extract_sector(soup, data)
    scraper._extract_top_ratios(soup, data)
    scraper._extract_pl_table(soup, data)
    scraper._extract_balance_sheet(soup, data)
    scraper._extract_quarterly(soup, data)
    scraper._calculate_derived(data)

    assert data["company_name"] == "Test Industries Ltd"
    assert data["bse_code"] == "500325"
    assert data["nse_code"] == "TESTIND"
    assert data["sector"] == "Energy"
    assert data["market_cap_cr"] == 100000.0
    assert data["book_value"] == 250.0
    assert data["qtr_profit_var"] == 50.0
    assert data["peg_ratio"] is not None
    assert data["ev_ebitda"] is not None


def test_build_stock_data_recalculates_from_nse_price() -> None:
    sc = {
        "company_name": "Reliance Industries Ltd",
        "current_price": 1200.0,
        "market_cap_str": "₹ 16,00,000 Cr.",
        "market_cap_cr": 1600000.0,
        "book_value": 500.0,
        "face_value": 10.0,
        "roce": 12.0,
        "roe": 10.0,
        "ronw": 10.0,
        "stock_pe": 25.0,
        "ev_ebitda": 14.0,
        "revenue_cr": 800000.0,
        "operating_profit_cr": 120000.0,
        "borrowings_cr": 200000.0,
        "equity_capital_cr": 6000.0,
        "reserves_cr": 794000.0,
        "eps": 50.0,
        "sector": "Energy",
    }
    mcp_quote = {"symbol": "RELIANCE", "close": 1500.0, "pct_change": 1.5, "date": "2026-12-14"}
    off_quote = {
        "current_price": 1500.0,
        "pct_change": 1.5,
        "week52_high": 1611.0,
        "week52_low": 1150.0,
        "trade_date": "2026-12-14",
    }
    sd = _build_stock_data("RELIANCE", sc, mcp_quote, off_quote)
    assert sd.current_price == 1500.0
    assert sd.high_52w == 1611.0
    assert sd.low_52w == 1150.0
    assert sd.pb_ratio == 3.0  # 1500 / 500
    assert sd.p_roe == 150.0  # 1500 / 10
    assert sd.nsps == 750.0  # 800000 * 1500 / 1600000
    assert sd.pnsps == 2.0  # 1500 / 750
    assert sd.ltvi == round(3.0 + 30.0 + 150.0 + 2.0, 2)
    assert sd.debt_equity == 0.25  # 200000 / 800000
    assert sd.num_shares_cr == 600.0


def test_fundamental_snapshot_persistence_and_isolation(tmp_path: Path) -> None:
    db_file = tmp_path / "fund_test.db"
    rows = [{"symbol": "TCS", "company_name": "TCS Ltd", "current_price": 3200.0}]
    snap_id = storage.save_fundamental_scan(
        rows=rows, name="Morning Scan", user_id="user1@example.com", db_path=db_file
    )
    assert snap_id > 0

    loaded = storage.load_latest_fundamental_scan(user_id="user1@example.com", db_path=db_file)
    assert loaded is not None
    assert loaded["name"] == "Morning Scan"
    assert loaded["rows"][0]["symbol"] == "TCS"

    assert storage.load_latest_fundamental_scan(user_id="other@example.com", db_path=db_file) is None


class _FakeFundamentalAggregator:
    def fetch_batch(self, symbols, max_workers=5, progress_callback=None):
        out = []
        for idx, sym in enumerate(symbols, start=1):
            sd = StockData(
                symbol=sym,
                company_name=f"{sym} Limited",
                current_price=1250.0 + idx,
                price_change_pct=1.25,
                high_52w=1500.0,
                low_52w=1000.0,
                market_cap="₹ 1,25,000 Cr.",
                market_cap_cr=125000.0,
                book_value=250.0,
                roce=18.5,
                roe=16.0,
                ronw=16.0,
                stock_pe=22.0,
                pb_ratio=5.0,
                ltvi=32.5,
                debt_equity=0.2,
                data_source="NSE MCP + NSE Quote + Screener.in",
            )
            out.append(sd)
            if progress_callback:
                progress_callback(idx, len(symbols), sd)
        return out


def test_app_fundamental_scanner_navigation_and_scan(tmp_path: Path) -> None:
    temp_db = tmp_path / "app_fund_test.db"
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")

    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=False),
        patch("nifty_rsi.fundamental_ui.FundamentalAggregator", _FakeFundamentalAggregator),
    ):
        at = AppTest.from_file(app_path, default_timeout=10).run()
        assert not at.exception
        assert at.sidebar.button(key="nav_fundamental_scanner")

        at.sidebar.button(key="nav_fundamental_scanner").click().run()
        assert not at.exception

        # Enter multiple symbols and scan
        at.text_area(key="fund_manual_symbols_input").set_value("RELIANCE, TCS").run()
        at.button(key="fund_scan_manual_btn").click().run()
        assert not at.exception

        assert len(at.dataframe) >= 1
        df = at.dataframe[0].value
        assert df["Symbol"].tolist() == ["RELIANCE", "TCS"]
        assert "LTVI" in df.columns
        assert "52W High (₹)" in df.columns

        saved = storage.load_latest_fundamental_scan(
            strategy="Fundamental Scanner", db_path=temp_db
        )
        assert saved is not None
        assert saved["stock_count"] == 2

        # Single-stock scan renders detailed card view instead of multi-stock dataframe
        at.text_area(key="fund_manual_symbols_input").set_value("TCS").run()
        at.button(key="fund_scan_manual_btn").click().run()
        assert not at.exception
        assert len(at.dataframe) == 0
