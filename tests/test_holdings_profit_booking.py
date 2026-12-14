"""Unit tests for locked Base Investment, FIFO profit booking, Sell gate, and Edit BUY/SELL."""

from __future__ import annotations

from pathlib import Path

import pytest

from nifty_rsi import storage
from nifty_rsi.strategies import (
    MIN_SELL_PROFIT,
    compute_portfolio_snapshot,
    compute_qty_to_sell,
    sell_gate,
)


def test_locked_base_investment_and_fifo_profit_booking(tmp_path: Path) -> None:
    db_path = tmp_path / "profit_booking.db"
    strat = "NIFTY50 GURU Magic BOX"

    # Lot 1: 6 shares @ 1000 = 6,000; Lot 2: 4 shares @ 1000 = 4,000 => Base Investment = 10,000
    buy1 = storage.add_holding_buy(
        strategy=strat,
        symbol="TCS",
        company_name="TCS Limited",
        buy_price=1000.0,
        buy_qty=6.0,
        buy_date="2026-11-01",
        db_path=db_path,
    )
    buy2 = storage.add_holding_buy(
        strategy=strat,
        symbol="TCS",
        company_name="TCS Limited",
        buy_price=1000.0,
        buy_qty=4.0,
        buy_date="2026-11-10",
        db_path=db_path,
    )

    buys = storage.list_holding_buys(strat, db_path=db_path)
    sells = storage.list_holding_sells(strat, db_path=db_path)
    snap_before = compute_portfolio_snapshot(buys, sells, {"TCS": 1200.0})

    assert snap_before["base_investment"] == 10000.0
    assert snap_before["net_qty"] == 10.0
    assert snap_before["current_value"] == 12000.0
    assert snap_before["virtual_pnl"] == 2000.0
    assert snap_before["per_symbol"]["TCS"]["qty_to_sell"] == 1
    assert snap_before["any_qty_to_sell"] is True

    # FIFO sell 7 shares @ 1200 splits across lot 1 (6) and lot 2 (1)
    sell_ids = storage.add_holding_sell_fifo(
        strategy=strat,
        symbol="TCS",
        sell_price=1200.0,
        sell_qty=7.0,
        sell_date="2026-12-14",
        notes="Profit harvest",
        db_path=db_path,
    )
    assert len(sell_ids) == 2

    buys_after = storage.list_holding_buys(strat, db_path=db_path)
    sells_after = storage.list_holding_sells(strat, db_path=db_path)
    snap_after = compute_portfolio_snapshot(buys_after, sells_after, {"TCS": 1200.0})

    # Base Investment stays LOCKED at gross 10,000 after profit booking!
    assert snap_after["base_investment"] == 10000.0
    assert snap_after["net_qty"] == pytest.approx(3.0)
    assert snap_after["sold_qty"] == pytest.approx(7.0)
    assert snap_after["booked_profit"] == pytest.approx(8400.0)
    assert snap_after["realized_gain"] == pytest.approx(1400.0)
    assert snap_after["current_value"] == pytest.approx(3600.0)

    # Update BUY 1 price and validate SELL edit guards
    storage.update_holding_buy(
        buy_id=buy1,
        symbol="TCS",
        company_name="Tata Consultancy Services Limited",
        buy_price=1050.0,
        buy_qty=6.0,
        buy_date="2026-11-01",
        db_path=db_path,
    )
    with pytest.raises(ValueError):
        storage.update_holding_buy(
            buy_id=buy1,
            symbol="TCS",
            company_name="TCS",
            buy_price=1050.0,
            buy_qty=2.0,  # already sold 6 from lot 1
            buy_date="2026-11-01",
            db_path=db_path,
        )

    storage.update_holding_sell(
        sell_id=sell_ids[1],
        sell_price=1250.0,
        sell_qty=2.0,
        sell_date="2026-12-14",
        notes="Updated lot 2 sell",
        db_path=db_path,
    )
    sells_edited = storage.list_holding_sells(strat, db_path=db_path)
    edited_row = next(s for s in sells_edited if int(s["id"]) == sell_ids[1])
    assert edited_row["sell_price"] == 1250.0
    assert edited_row["sell_qty"] == 2.0
    assert buy2 != buy1


def test_sell_gate_and_qty_to_sell() -> None:
    ok_none, msg_none = sell_gate(None)
    assert ok_none is False
    assert "refresh prices" in msg_none.lower()

    ok_low, msg_low = sell_gate(MIN_SELL_PROFIT - 1.0)
    assert ok_low is False
    assert "1,000" in msg_low

    ok_pass, _ = sell_gate(MIN_SELL_PROFIT)
    assert ok_pass is True

    assert compute_qty_to_sell(2500.0, 1200.0, 10.0) == 2
    assert compute_qty_to_sell(-100.0, 1200.0, 10.0) == 0
