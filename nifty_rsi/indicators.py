"""Technical indicator calculations (Wilder's RSI, EMA10, EMA20)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def calculate_ema(closes: pd.Series, period: int) -> pd.Series:
    """Compute Exponential Moving Average seeded with the initial SMA."""
    if period <= 0:
        raise ValueError("EMA period must be a positive integer.")

    values = pd.to_numeric(closes, errors="coerce").astype(float).to_numpy()
    result = np.full(len(values), np.nan, dtype=float)
    if len(values) < period:
        return pd.Series(result, index=closes.index)

    alpha = 2.0 / (period + 1)
    sma_seed = float(np.mean(values[:period]))
    result[period - 1] = sma_seed

    prev_ema = sma_seed
    for idx in range(period, len(values)):
        prev_ema = values[idx] * alpha + prev_ema * (1.0 - alpha)
        result[idx] = prev_ema

    return pd.Series(result, index=closes.index)


def calculate_rsi(closes: pd.Series, period: int = 14) -> pd.Series:
    """Compute Wilder's Relative Strength Index (RSI)."""
    if period <= 0:
        raise ValueError("RSI period must be a positive integer.")

    values = pd.to_numeric(closes, errors="coerce").astype(float).to_numpy()
    result = np.full(len(values), np.nan, dtype=float)
    if len(values) <= period:
        return pd.Series(result, index=closes.index)

    deltas = np.diff(values)
    gains = np.where(deltas > 0.0, deltas, 0.0)
    losses = np.where(deltas < 0.0, -deltas, 0.0)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    result[period] = _rs_to_rsi(avg_gain, avg_loss)

    for idx in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[idx]) / period
        avg_loss = (avg_loss * (period - 1) + losses[idx]) / period
        result[idx + 1] = _rs_to_rsi(avg_gain, avg_loss)

    return pd.Series(result, index=closes.index)


def _rs_to_rsi(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0.0 and avg_gain == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    if avg_gain == 0.0:
        return 0.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def enrich_history_with_indicators(
    history_df: pd.DataFrame, rsi_period: int = 14
) -> pd.DataFrame:
    """Sort historical OHLCV data ascending by date and append RSI, EMA10, EMA20."""
    if history_df.empty:
        return history_df.copy()

    df = history_df.sort_values("date", kind="mergesort").reset_index(drop=True)
    df["close"] = pd.to_numeric(df["close"], errors="coerce").astype(float)
    df["rsi"] = calculate_rsi(df["close"], period=rsi_period)
    df["ema10"] = calculate_ema(df["close"], period=10)
    df["ema20"] = calculate_ema(df["close"], period=20)
    return df


def extract_latest_metrics(
    history_df: pd.DataFrame, rsi_period: int = 14
) -> tuple[dict[str, float | None], pd.DataFrame]:
    """Compute enriched history and return the latest RSI, EMA10, and EMA20 values."""
    enriched = enrich_history_with_indicators(history_df, rsi_period=rsi_period)
    if enriched.empty:
        return {"rsi": None, "ema10": None, "ema20": None}, enriched

    last = enriched.iloc[-1]

    def _clean(val: object) -> float | None:
        if val is None or pd.isna(val):
            return None
        return round(float(val), 2)

    metrics = {
        "rsi": _clean(last.get("rsi")),
        "ema10": _clean(last.get("ema10")),
        "ema20": _clean(last.get("ema20")),
    }
    return metrics, enriched


def detect_current_candle_ema_crossover(enriched_df: pd.DataFrame) -> str:
    """Return '▲ Bullish' or '▼ Bearish' only if EMA10 crosses EMA20 on the latest candle, else 'NONE'."""
    if enriched_df.empty or len(enriched_df) < 2:
        return "NONE"

    prev = enriched_df.iloc[-2]
    curr = enriched_df.iloc[-1]

    prev_10 = prev.get("ema10")
    prev_20 = prev.get("ema20")
    curr_10 = curr.get("ema10")
    curr_20 = curr.get("ema20")

    if any(v is None or pd.isna(v) for v in (prev_10, prev_20, curr_10, curr_20)):
        return "NONE"

    p10, p20 = float(prev_10), float(prev_20)
    c10, c20 = float(curr_10), float(curr_20)

    if p10 <= p20 and c10 > c20:
        return "▲ Bullish"
    if p10 >= p20 and c10 < c20:
        return "▼ Bearish"
    return "NONE"


def detect_ema_crossover_from_history(history: list[dict[str, object]]) -> str:
    """Compute current-candle EMA10/EMA20 crossover alert from stored history records."""
    if len(history) < 2:
        return "NONE"
    prev = history[-2]
    curr = history[-1]
    vals = (
        prev.get("ema10"),
        prev.get("ema20"),
        curr.get("ema10"),
        curr.get("ema20"),
    )
    if any(v is None or pd.isna(v) for v in vals):
        return "NONE"
    p10, p20, c10, c20 = (float(v) for v in vals)  # type: ignore[arg-type]
    if p10 <= p20 and c10 > c20:
        return "▲ Bullish"
    if p10 >= p20 and c10 < c20:
        return "▼ Bearish"
    return "NONE"

