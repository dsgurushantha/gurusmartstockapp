"""Unit tests for SQLite snapshot persistence."""

from __future__ import annotations

from pathlib import Path

from nifty_rsi.file_parser import StockInput
from nifty_rsi.nse_client import StockQuoteResult
from nifty_rsi.storage import (
    add_holding_buy,
    add_holding_sell,
    delete_holding_buy,
    delete_holding_sell,
    delete_snapshot,
    list_all_users_summary,
    list_holding_buys,
    list_holding_sells,
    list_profiles,
    list_snapshots,
    load_latest_snapshot,
    load_snapshot,
    load_watchlist,
    save_snapshot,
    save_watchlist,
)


def test_save_and_restore_snapshot(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    rows = [
        StockQuoteResult(
            symbol="RELIANCE",
            company_name="Reliance Industries Limited",
            current_price=1284.7,
            rsi=54.32,
            ema10=1279.15,
            ema20=1270.40,
            alert="▲ Bullish",
            history=[{"date": "2026-12-11", "close": 1284.7, "rsi": 54.32, "ema10": 1279.15, "ema20": 1270.4}],
        ),
        StockQuoteResult(
            symbol="TCS",
            company_name="Tata Consultancy Services Limited",
            current_price=4120.5,
            rsi=61.10,
            ema10=4090.0,
            ema20=4050.0,
            alert="NONE",
        ),
    ]

    snap_id = save_snapshot(
        results=rows,
        profile="TraderA",
        name="Morning scan",
        source_filename="nifty50_stocks.csv",
        rsi_period=14,
        db_path=db_path,
    )

    assert "TraderA" in list_profiles(db_path=db_path)
    snaps = list_snapshots(profile="TraderA", db_path=db_path)
    assert len(snaps) == 1
    assert snaps[0]["id"] == snap_id

    latest = load_latest_snapshot(profile="TraderA", db_path=db_path)
    assert latest is not None
    assert latest["name"] == "Morning scan"
    assert latest["symbols"] == ["RELIANCE", "TCS"]
    restored_rows = latest["results"]
    assert len(restored_rows) == 2
    assert restored_rows[0].symbol == "RELIANCE"
    assert restored_rows[0].rsi == 54.32
    assert restored_rows[0].alert == "▲ Bullish"
    assert restored_rows[1].alert == "NONE"
    assert len(restored_rows[0].history) == 1

    delete_snapshot(snap_id, db_path=db_path)
    assert load_snapshot(snap_id, db_path=db_path) is None


def test_holdings_buy_sell_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "holdings.db"
    buy_id = add_holding_buy(
        strategy="NIFTY50 RSI & EMA",
        symbol="RELIANCE",
        company_name="Reliance Industries Limited",
        buy_price=1250.0,
        buy_qty=10.0,
        buy_date="2026-12-10",
        notes="RSI reversal",
        db_path=db_path,
    )
    buys = list_holding_buys("NIFTY50 RSI & EMA", db_path=db_path)
    assert len(buys) == 1
    assert buys[0]["remaining_qty"] == 10.0

    sell_id = add_holding_sell(
        buy_id=buy_id,
        sell_price=1300.0,
        sell_qty=4.0,
        sell_date="2026-12-14",
        notes="Partial book",
        db_path=db_path,
    )
    buys_after = list_holding_buys("NIFTY50 RSI & EMA", db_path=db_path)
    assert buys_after[0]["sold_qty"] == 4.0
    assert buys_after[0]["remaining_qty"] == 6.0

    sells = list_holding_sells("NIFTY50 RSI & EMA", db_path=db_path)
    assert len(sells) == 1
    assert sells[0]["booked_profit"] == 200.0

    delete_holding_sell(sell_id, db_path=db_path)
    assert list_holding_buys("NIFTY50 RSI & EMA", db_path=db_path)[0]["remaining_qty"] == 10.0

    delete_holding_buy(buy_id, db_path=db_path)
    assert list_holding_buys("NIFTY50 RSI & EMA", db_path=db_path) == []


def test_watchlist_persistence_and_user_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "multiuser.db"

    save_watchlist(
        strategy="NIFTY50 RSI & EMA",
        stocks=[StockInput("RELIANCE"), StockInput("TCS")],
        source_filename="alice.xlsx",
        user_id="alice@example.com",
        db_path=db_path,
    )
    save_watchlist(
        strategy="NIFTY50 RSI & EMA",
        stocks=[StockInput("INFY")],
        source_filename="bob.csv",
        user_id="bob@example.com",
        db_path=db_path,
    )

    alice_wl = load_watchlist("NIFTY50 RSI & EMA", user_id="alice@example.com", db_path=db_path)
    bob_wl = load_watchlist("NIFTY50 RSI & EMA", user_id="bob@example.com", db_path=db_path)
    assert alice_wl is not None and [s.symbol for s in alice_wl["stocks"]] == ["RELIANCE", "TCS"]
    assert bob_wl is not None and [s.symbol for s in bob_wl["stocks"]] == ["INFY"]

    add_holding_buy(
        strategy="NIFTY50 RSI & EMA",
        symbol="INFY",
        company_name="Infosys",
        buy_price=1200.0,
        buy_qty=3.0,
        buy_date="2026-12-14",
        user_id="bob@example.com",
        db_path=db_path,
    )
    assert list_holding_buys("NIFTY50 RSI & EMA", user_id="alice@example.com", db_path=db_path) == []
    assert len(list_holding_buys("NIFTY50 RSI & EMA", user_id="bob@example.com", db_path=db_path)) == 1

    summary = list_all_users_summary(db_path=db_path)
    assert [u["user_id"] for u in summary] == ["alice@example.com", "bob@example.com"]
    assert summary[0]["watchlists"] == 1
    assert summary[1]["buy_rows"] == 1


def test_legacy_sqlite_schema_migration(tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile TEXT NOT NULL DEFAULT 'Default',
                name TEXT NOT NULL,
                source_filename TEXT,
                rsi_period INTEGER NOT NULL DEFAULT 14,
                created_at TEXT NOT NULL,
                stock_count INTEGER NOT NULL,
                symbols_json TEXT NOT NULL
            );
            CREATE TABLE snapshot_rows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_id INTEGER NOT NULL,
                row_order INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                company_name TEXT,
                current_price REAL,
                rsi REAL,
                ema10 REAL,
                ema20 REAL,
                history_json TEXT,
                error TEXT
            );
            """
        )

    assert load_latest_snapshot(profile="Default", db_path=db_path) is None
    assert load_watchlist("NIFTY50 RSI & EMA", db_path=db_path) is None
