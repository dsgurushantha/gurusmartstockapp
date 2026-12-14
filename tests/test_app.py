"""Streamlit AppTest integration tests for multi-strategy, watchlists, refresh, and admin."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from nifty_rsi import storage
from nifty_rsi.nse_client import StockQuoteResult


class _FakeNSEClient:
    def fetch_batch(self, stocks, rsi_period=14, max_workers=8, progress_callback=None):
        results = []
        for idx, stock in enumerate(stocks, start=1):
            rsi_val = 70.0 - idx * 5.0
            res = StockQuoteResult(
                symbol=stock.symbol,
                company_name=f"{stock.symbol} Limited",
                current_price=1000.0 + idx * 10,
                rsi=rsi_val,
                ema10=995.0 + idx * 10,
                ema20=985.0 + idx * 10,
                alert="▲ Bullish" if idx == 2 else "NONE",
                history=[
                    {
                        "date": "2026-12-10",
                        "close": 990.0 + idx * 10,
                        "rsi": rsi_val - 2,
                        "ema10": 992.0 + idx * 10,
                        "ema20": 983.0 + idx * 10,
                    },
                    {
                        "date": "2026-12-11",
                        "close": 1000.0 + idx * 10,
                        "rsi": rsi_val,
                        "ema10": 995.0 + idx * 10,
                        "ema20": 985.0 + idx * 10,
                    },
                ],
            )
            results.append(res)
            if progress_callback:
                progress_callback(idx, len(stocks), res)
        return results


def test_app_multi_strategy_watchlist_refresh_and_holdings(tmp_path: Path) -> None:
    temp_db = tmp_path / "app_test.db"
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")

    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=False),
        patch("nifty_rsi.nse_client.NSEClient", _FakeNSEClient),
    ):
        at = AppTest.from_file(app_path, default_timeout=10).run()
        assert not at.exception

        # Sidebar has Current Strategies -> 3 strategy buttons + Admin Overview
        assert at.sidebar.button(key="nav_nifty50")
        assert at.sidebar.button(key="nav_niftynext50")
        assert at.sidebar.button(key="nav_niftylargecap250")
        assert at.sidebar.button(key="nav_admin")

        # Upload a TXT stock list on NIFTY50 RSI & EMA -> automatically saved to user_watchlists
        at.file_uploader(key="uploader_nifty50").upload(
            "my_stocks.txt", b"RELIANCE\nTCS\n"
        ).run()
        assert not at.exception
        saved_wl = storage.load_watchlist("NIFTY50 RSI & EMA", db_path=temp_db)
        assert saved_wl is not None
        assert [s.symbol for s in saved_wl["stocks"]] == ["RELIANCE", "TCS"]

        # Trigger Fetch & Save from NSE -> auto-persists snapshot with last_trading_date
        at.button(key="fetch_nse_btn_nifty50").click().run()
        assert not at.exception
        assert len(at.dataframe) >= 1

        df = at.dataframe[0].value
        assert list(df.columns) == [
            "symbol",
            "company name",
            "current price",
            "RSI",
            "EMA10",
            "EMA20",
            "Alert",
        ]
        assert df["symbol"].tolist() == ["TCS", "RELIANCE"]
        assert df["RSI"].tolist() == [60.0, 65.0]
        assert df["Alert"].tolist() == ["▲ Bullish", "NONE"]

        # Refresh Latest (NSE) re-fetches persisted watchlist and auto-saves new snapshot
        at.button(key="refresh_screener_btn_nifty50").click().run()
        assert not at.exception
        snaps = storage.list_snapshots(profile="NIFTY50 RSI & EMA", db_path=temp_db)
        assert len(snaps) == 2
        assert snaps[0]["last_trading_date"] == "2026-12-11"

        # Add a BUY entry in Holdings tab -> verify Company Name auto-fills when Symbol is entered
        at.text_input(key="buy_symbol_nifty50").set_value("TCS").run()
        assert not at.exception
        assert at.text_input(key="buy_company_nifty50").value == "TCS Limited"

        at.number_input(key="buy_price_nifty50").set_value(2600.0)
        at.number_input(key="buy_qty_nifty50").set_value(5.0)
        at.button(key="save_buy_btn_nifty50").click().run()
        assert not at.exception

        buys = storage.list_holding_buys("NIFTY50 RSI & EMA", db_path=temp_db)
        assert len(buys) == 1
        assert buys[0]["symbol"] == "TCS"
        assert buys[0]["company_name"] == "TCS Limited"

        # Check Admin Overview page renders user summary cleanly
        at.sidebar.button(key="nav_admin").click().run()
        assert not at.exception
        assert len(at.dataframe) == 1

        # Switch back to NIFTY50 then to NIFTYLargeCap250 -> no leftover NIFTY50 dataframe
        at.sidebar.button(key="nav_nifty50").click().run()
        assert not at.exception
        assert len(at.dataframe) >= 1
        at.sidebar.button(key="nav_niftylargecap250").click().run()
        assert not at.exception
        assert len(at.dataframe) == 0

        # New session automatically restores NIFTY50 saved snapshot & watchlist
        at_new = AppTest.from_file(app_path, default_timeout=10).run()
        assert not at_new.exception
        restored_df = at_new.dataframe[0].value
        assert restored_df["symbol"].tolist() == ["TCS", "RELIANCE"]


def test_app_oidc_login_gate_and_user_isolation(tmp_path: Path) -> None:
    temp_db = tmp_path / "oidc_test.db"
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")

    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=True),
        patch("nifty_rsi.auth._get_admin_emails", return_value={"admin@example.com"}),
    ):
        # Unauthenticated visitor sees Sign in screen only
        at_anon = AppTest.from_file(app_path, default_timeout=10)
        at_anon.user = {"is_logged_in": False}
        at_anon.run()
        assert not at_anon.exception
        assert at_anon.button(key="oidc_login_btn")

        # Signed-in regular user does not see Admin Overview
        at_user = AppTest.from_file(app_path, default_timeout=10)
        at_user.user = {
            "is_logged_in": True,
            "email": "trader@example.com",
            "name": "Trader",
        }
        at_user.run()
        assert not at_user.exception
        assert at_user.sidebar.button(key="nav_nifty50")
        assert at_user.sidebar.button(key="oidc_logout_btn")

        # Signed-in admin user sees Admin Overview
        at_admin = AppTest.from_file(app_path, default_timeout=10)
        at_admin.user = {
            "is_logged_in": True,
            "email": "admin@example.com",
            "name": "Admin",
        }
        at_admin.run()
        assert not at_admin.exception
        assert at_admin.sidebar.button(key="nav_admin")
