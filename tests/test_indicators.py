"""Unit tests for RSI, EMA10, and EMA20 calculations."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from nifty_rsi.indicators import (
    calculate_ema,
    calculate_rsi,
    detect_current_candle_ema_crossover,
    detect_ema_crossover_from_history,
    extract_latest_metrics,
)


def test_calculate_ema_exact_seed_and_step() -> None:
    closes = pd.Series([10.0, 12.0, 14.0, 16.0])
    ema3 = calculate_ema(closes, period=3)
    # Seed at index 2: mean(10, 12, 14) = 12.0
    assert ema3.iloc[2] == pytest.approx(12.0)
    # Alpha = 2 / (3 + 1) = 0.5 -> index 3: 16 * 0.5 + 12 * 0.5 = 14.0
    assert ema3.iloc[3] == pytest.approx(14.0)


def test_calculate_rsi_monotonic_up_is_100() -> None:
    closes = pd.Series([float(100 + i) for i in range(25)])
    rsi = calculate_rsi(closes, period=14)
    assert rsi.iloc[-1] == pytest.approx(100.0)


def test_calculate_rsi_monotonic_down_is_0() -> None:
    closes = pd.Series([float(200 - i) for i in range(25)])
    rsi = calculate_rsi(closes, period=14)
    assert rsi.iloc[-1] == pytest.approx(0.0)


def test_calculate_rsi_flat_is_50() -> None:
    closes = pd.Series([100.0] * 25)
    rsi = calculate_rsi(closes, period=14)
    assert rsi.iloc[-1] == pytest.approx(50.0)


def test_extract_latest_metrics_sorts_unsorted_dates() -> None:
    start = date(2026, 1, 1)
    rows = [
        {"date": start + timedelta(days=i), "close": 100.0 + (i * 1.5)}
        for i in range(30)
    ]
    unsorted_df = pd.DataFrame(list(reversed(rows)))
    metrics, enriched = extract_latest_metrics(unsorted_df, rsi_period=14)
    assert metrics["rsi"] == 100.0
    assert metrics["ema10"] is not None
    assert metrics["ema20"] is not None
    assert metrics["ema10"] > metrics["ema20"]
    assert enriched["date"].is_monotonic_increasing


def test_detect_current_candle_ema_crossover() -> None:
    # Bullish cross on latest candle (prev: 10 <= 20, curr: 10 > 20)
    bullish_df = pd.DataFrame({"ema10": [98.0, 99.0, 101.0], "ema20": [100.0, 100.0, 100.0]})
    assert detect_current_candle_ema_crossover(bullish_df) == "▲ Bullish"

    # Bearish cross on latest candle (prev: 10 >= 20, curr: 10 < 20)
    bearish_df = pd.DataFrame({"ema10": [102.0, 100.0, 99.0], "ema20": [100.0, 100.0, 100.0]})
    assert detect_current_candle_ema_crossover(bearish_df) == "▼ Bearish"

    # Already above on previous candle (no cross on current candle) -> NONE
    no_cross_up = pd.DataFrame({"ema10": [99.0, 101.0, 103.0], "ema20": [100.0, 100.0, 100.5]})
    assert detect_current_candle_ema_crossover(no_cross_up) == "NONE"

    # Already below on previous candle -> NONE
    no_cross_down = pd.DataFrame({"ema10": [101.0, 99.0, 97.0], "ema20": [100.0, 100.0, 99.5]})
    assert detect_current_candle_ema_crossover(no_cross_down) == "NONE"

    # Insufficient rows -> NONE
    assert detect_current_candle_ema_crossover(pd.DataFrame({"ema10": [101.0], "ema20": [100.0]})) == "NONE"

    # History dict list check
    assert (
        detect_ema_crossover_from_history(
            [
                {"ema10": 99.5, "ema20": 100.0},
                {"ema10": 100.5, "ema20": 100.0},
            ]
        )
        == "▲ Bullish"
    )
