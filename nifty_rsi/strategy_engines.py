"""Pure-Python strategy math and NSE-only (NSE MCP / Quote / Charting + Screener.in) scanners."""

from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

from nifty_rsi import file_parser, nse_mcp_client
from nifty_rsi.fundamental_aggregator import FundamentalAggregator
from nifty_rsi.indicators import (
    detect_current_candle_ema_crossover,
    extract_latest_metrics,
)
from nifty_rsi.price_adjust import adjusted_period_high, window_start
from nifty_rsi.screener_scraper import ScreenerScraper

_IST = timezone(timedelta(hours=5, minutes=30))

# ── Default Asset Registries ────────────────────────────────────────────────────────────────

DEFAULT_REITS_INVITS: List[Dict[str, str]] = [
    {"symbol": "EMBASSY", "name": "Embassy Office Parks REIT", "type": "REIT"},
    {"symbol": "KRT", "name": "Knowledge Realty Trust", "type": "REIT"},
    {"symbol": "BIRET", "name": "Brookfield India Real Estate Trust", "type": "REIT"},
    {"symbol": "NXST", "name": "Nexus Select Trust", "type": "REIT"},
    {"symbol": "MINDSPACE", "name": "Mindspace Business Parks REIT", "type": "REIT"},
    {"symbol": "BAGMANE", "name": "Bagmane Prime Office REIT", "type": "REIT"},
    {"symbol": "INDIGRID", "name": "IndiGrid Infrastructure Trust", "type": "InvIT"},
    {"symbol": "CAPINVIT", "name": "Capital InvIT", "type": "InvIT"},
    {"symbol": "CUBEINVIT", "name": "Cube Highways Trust", "type": "InvIT"},
    {"symbol": "IRBINVIT", "name": "IRB InvIT Fund", "type": "InvIT"},
    {"symbol": "PGINVIT", "name": "PowerGrid Infrastructure Investment Trust", "type": "InvIT"},
    {"symbol": "NHIT", "name": "National Highways Infra Trust", "type": "InvIT"},
]

DEFAULT_BANKNIFTY_SYMBOLS: List[str] = [
    "HDFCBANK",
    "ICICIBANK",
    "SBIN",
    "KOTAKBANK",
    "AXISBANK",
    "INDUSINDBK",
    "BANKBARODA",
    "PNB",
    "FEDERALBNK",
    "AUBANK",
    "CANBK",
    "IDFCFIRSTB",
]

DEFAULT_GOLD_SILVER_ETFS: List[str] = [
    "GOLDBEES",
    "GOLDCASE",
    "SETFGOLD",
    "HDFCGOLD",
    "AXISGOLD",
    "SILVERBEES",
    "SILVERIETF",
    "HDFCSILVER",
    "SBISILVER",
]

DEFAULT_ETF_SHOP_ETFS: List[Tuple[str, str]] = [
    ("NIFTYBEES", "Nippon India ETF Nifty 50 BeES"),
    ("BANKBEES", "Nippon India Etf Nifty Bank Bees"),
    ("ITBEES", "Nippon India ETF Nifty IT"),
    ("PHARMABEES", "Nippon India Nifty Pharma ETF"),
    ("CONSUMBEES", "Nippon India ETF Nifty India Consumption"),
    ("INFRAIETF", "ICICI Prudential Nifty Infrastructure ETF"),
    ("CPSEETF", "Cpse Etf"),
    ("GOLDBEES", "Nippon India ETF Gold BeES"),
    ("SILVERBEES", "Nippon India Silver ETF"),
    ("EVINDIA", "Mirae Asset Nifty EV and New Age Automotive ETF"),
    ("MON100", "Motilal Oswal NASDAQ 100 ETF"),
    ("AUTOIETF", "ICICI Prudential Nifty Auto ETF"),
    ("MAKEINDIA", "Mirae Asset Nifty India Manufacturing ETF"),
    ("NEXT50IETF", "ICICI Prudential Nifty Next 50 ETF"),
    ("MODEFENCE", "Motilal Oswal Nifty India Defence ETF"),
    ("MAHKTECH", "Mirae Asset Hang Seng TECH ETF"),
    ("METALIETF", "ICICI Prudential Nifty Metal ETF"),
    ("MIDSMALL", "Mirae Asset Nifty Midsmallcap400 Momentum Quality 100 ETF"),
    ("HDFCMID150", "HDFC NIFTY Midcap 150 ETF"),
    ("HDFCSML250", "HDFC NIFTY Smallcap 250 ETF"),
    ("MAFANG", "Mirae Asset NYSE FANG+ ETF"),
    ("OILIETF", "ICICI Prudential Nifty Oil & Gas ETF"),
    ("PVTBANIETF", "Icici Prudential Nifty Private Bank Etf"),
    ("PSUBNKBEES", "Nippon India ETF Nifty PSU Bank BeES"),
    ("TNIDETF", "Tata Nifty India Digital Exchange Traded Fund"),
    ("FMCGIETF", "Icici Prudential Nifty Fmcg Etf"),
    ("HEALTHY", "Aditya BSL Nifty Healthcare ETF"),
    ("MOREALTY", "Motilal Oswal Nifty Realty ETF"),
    ("MONQ50", "Motilal Oswal NASDAQ Q 50 ETF"),
    ("ESG", "Mirae Asset Nifty 100 ESG Sector Leaders ETF"),
]
DEFAULT_ETF_SHOP_SYMBOLS: List[str] = [s for s, _ in DEFAULT_ETF_SHOP_ETFS]
ETF_UNDERLYING_MAP: Dict[str, str] = dict(DEFAULT_ETF_SHOP_ETFS)

REIT_INVIT_NAMES: Dict[str, str] = {
    **{r["symbol"]: r["name"] for r in DEFAULT_REITS_INVITS},
    "BROOKFIELD": "Brookfield India Real Estate Trust",
    "NEXUS": "Nexus Select Trust",
    "POWERGRIDINV": "PowerGrid Infrastructure Investment Trust",
    "IRB": "IRB Infrastructure Trust InvIT",
    "NHAI": "NHAI InvIT",
}

DMA_PERIODS: Tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 10, 20, 22, 50, 100, 200)
EMA_PERIODS_TECH: Tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 10, 20, 22, 50, 100, 200)
HA_EMA_PERIODS: Tuple[int, ...] = (7, 10, 20, 22, 50, 100, 200)

MIN_BODY_RATIO = 1.0
DOJI_BODY_FRACTION = 0.10
DOJI_BODY_PCT = 0.10
MIN_PENETRATION = 0.5

SIG_722_CROSS = "CROSSED ABOVE"
SIG_ALL_CROSS = "CROSSED ABOVE ALL"
NEAR_SIGNALS = ("CROSSED ABOVE EMA7", "JUST ABOVE EMA7", "NEARLY CROSSING")
GREEN_ZONE_LABEL = "Stock in green zone"
RED_ZONE_LABEL = "Stock in red zone"


def _r2(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(float(v) + 0.0, 2)


def _num(v: Any) -> Optional[float]:
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _clip_history(df: pd.DataFrame, ref_date: Optional[date]) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    d = df.copy()
    d.index = pd.to_datetime(d.index)
    if d.index.tz is not None:
        d.index = d.index.tz_localize(None)
    if ref_date is not None:
        d = d[d.index.date <= ref_date]
    return d.sort_index()


def _overlay_quote(df: pd.DataFrame, quote: Optional[dict], ref_date: date) -> tuple[pd.DataFrame, Optional[float], Optional[float]]:
    """Overlay latest NSE MCP quote close if its session date <= ref_date and newer/present."""
    if df is None or df.empty:
        return pd.DataFrame(), None, None
    d = _clip_history(df, ref_date)
    if d.empty:
        return d, None, None
    prev_close = float(d["Close"].iloc[-2]) if len(d) >= 2 else None
    if quote:
        q_close = _num(quote.get("close"))
        q_prev = _num(quote.get("prev_close"))
        q_date_raw = quote.get("date")
        if q_close and q_close > 0 and q_date_raw:
            try:
                q_date = pd.to_datetime(q_date_raw).date()
                last_d = d.index[-1].date()
                if q_date <= ref_date and q_date > last_d:
                    new_row = pd.DataFrame(
                        {
                            "Open": [_num(quote.get("open")) or q_close],
                            "High": [_num(quote.get("high")) or q_close],
                            "Low": [_num(quote.get("low")) or q_close],
                            "Close": [q_close],
                            "Volume": [_num(quote.get("volume")) or 0.0],
                        },
                        index=[pd.Timestamp(q_date)],
                    )
                    d = pd.concat([d, new_row]).sort_index()
                    prev_close = q_prev or float(d["Close"].iloc[-2])
                elif q_date == last_d and q_prev:
                    prev_close = q_prev
            except Exception:
                pass
    return d, float(d["Close"].iloc[-1]), prev_close


# ── Week & Investment Plan Helpers ──────────────────────────────────────────────────────────


def today_ist() -> date:
    return datetime.now(_IST).date()


def prev_weekday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def prev_week_bounds(d: date) -> Tuple[date, date]:
    this_mon = d - timedelta(days=d.weekday())
    if d.weekday() >= 5:
        return this_mon, this_mon + timedelta(days=4)
    prev_mon = this_mon - timedelta(weeks=1)
    return prev_mon, prev_mon + timedelta(days=4)


def scan_week_bounds(
    ref_date: Optional[date] = None, today: Optional[date] = None
) -> Tuple[date, date]:
    today = today or today_ist()
    if ref_date is None or ref_date >= prev_weekday(today):
        return prev_week_bounds(today)
    return prev_week_bounds(ref_date)


def tension_free_plan(
    amount: float,
    instruments: int = 12,
    first_pct: float = 20.0,
    sip_count: int = 15,
) -> Dict[str, float]:
    amount = max(float(amount or 0.0), 0.0)
    instruments = max(int(instruments or 1), 1)
    sip_count = max(int(sip_count or 1), 1)
    first_pct = min(max(float(first_pct or 0.0), 0.0), 100.0)

    first = amount * first_pct / 100.0
    remaining = amount - first
    sip = remaining / sip_count
    return {
        "amount": amount,
        "instruments": instruments,
        "first_pct": first_pct,
        "sip_count": sip_count,
        "total_planned": amount * instruments,
        "first": first,
        "remaining": remaining,
        "sip": sip,
        "first_total": first * instruments,
        "remaining_total": remaining * instruments,
        "sip_total": sip * instruments,
    }


def units_for(gtt_amount: Any, price: Any) -> Optional[int]:
    g, p = _num(gtt_amount), _num(price)
    return math.ceil(g / p) if g and g > 0 and p and p > 0 else None


# ── Pure Candlestick Pattern Math ───────────────────────────────────────────────────────────


def is_doji(
    open_: float,
    close: float,
    high: Optional[float] = None,
    low: Optional[float] = None,
) -> bool:
    body = abs(close - open_)
    if high is not None and low is not None:
        if high <= low:
            return False
        return body <= (high - low) * DOJI_BODY_FRACTION
    return open_ > 0 and body / open_ * 100.0 <= DOJI_BODY_PCT


def is_bullish_harami(
    prev_open: float, prev_close: float, curr_open: float, curr_close: float
) -> bool:
    return (
        prev_close < prev_open
        and curr_close > curr_open
        and curr_open > prev_close
        and curr_close < prev_open
    )


def is_bullish_engulfing(
    prev_open: float,
    prev_close: float,
    curr_open: float,
    curr_close: float,
    min_body_ratio: float = MIN_BODY_RATIO,
    prev_high: Optional[float] = None,
    prev_low: Optional[float] = None,
) -> bool:
    if curr_close <= curr_open:
        return False
    if not (prev_close < prev_open or is_doji(prev_open, prev_close, prev_high, prev_low)):
        return False
    lo, hi = min(prev_open, prev_close), max(prev_open, prev_close)
    if not (curr_open <= lo and curr_close >= hi):
        return False
    prev_body = hi - lo
    return prev_body == 0 or (curr_close - curr_open) >= prev_body * min_body_ratio


def is_piercing_line(
    prev_open: float,
    prev_close: float,
    curr_open: float,
    curr_close: float,
    min_penetration: float = MIN_PENETRATION,
) -> bool:
    if not (
        prev_close < prev_open
        and curr_close > curr_open
        and curr_open < prev_close
        and curr_close < prev_open
    ):
        return False
    midpoint = prev_close + (prev_open - prev_close) * min_penetration
    return curr_close >= midpoint


def body_ratio(
    prev_open: float, prev_close: float, curr_open: float, curr_close: float
) -> Optional[float]:
    prev_body = abs(prev_open - prev_close)
    return round(abs(curr_open - curr_close) / prev_body, 2) if prev_body else None


def evaluate_candle_patterns(
    prev_open: float,
    prev_close: float,
    curr_open: float,
    curr_close: float,
    prev_high: Optional[float] = None,
    prev_low: Optional[float] = None,
) -> Dict[str, bool]:
    return {
        "harami": is_bullish_harami(prev_open, prev_close, curr_open, curr_close),
        "engulfing": is_bullish_engulfing(
            prev_open, prev_close, curr_open, curr_close, prev_high=prev_high, prev_low=prev_low
        ),
        "piercing": is_piercing_line(prev_open, prev_close, curr_open, curr_close),
    }


# ── Pure Heikin-Ashi EMA Math ───────────────────────────────────────────────────────────────


def ha_close(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> List[float]:
    return [(o + h + l + c) / 4.0 for o, h, l, c in zip(opens, highs, lows, closes)]


def ema_series(values: Sequence[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(values)
    if len(values) < period:
        return out
    ema = sum(values[:period]) / period
    out[period - 1] = ema
    k = 2.0 / (period + 1)
    for i in range(period, len(values)):
        ema = values[i] * k + ema * (1 - k)
        out[i] = ema
    return out


def _streak_signal(cond, last: int, cross_label: str, above_label: str, below_label: str, is_defined) -> str:
    s = 0
    i = last
    while i >= 0 and cond(i):
        s += 1
        i -= 1
    if s == 0:
        return below_label
    prior = last - s
    if s <= 1 and prior >= 0 and is_defined(prior):
        return cross_label
    return above_label


def analyze_ha_ema(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
) -> Dict[str, Any]:
    n = len(closes)
    last = n - 1
    hc = ha_close(opens, highs, lows, closes)
    emas = {p: ema_series(hc, p) for p in HA_EMA_PERIODS}
    e7, e22 = emas[7], emas[22]

    if e7[last] is None or e22[last] is None:
        sig722 = "N/A"
    else:
        sig722 = _streak_signal(
            lambda i: i >= 0 and e7[i] is not None and e22[i] is not None and e7[i] > e22[i],
            last,
            SIG_722_CROSS,
            "ABOVE",
            "BELOW",
            lambda i: i >= 0 and e7[i] is not None and e22[i] is not None,
        )

    def above_all(i: int) -> bool:
        return i >= 0 and all(emas[p][i] is not None and hc[i] > emas[p][i] for p in HA_EMA_PERIODS)

    def all_defined(i: int) -> bool:
        return i >= 0 and all(emas[p][i] is not None for p in HA_EMA_PERIODS)

    sig_all = (
        "N/A"
        if not all_defined(last)
        else _streak_signal(above_all, last, SIG_ALL_CROSS, "ABOVE ALL", "NOT ABOVE ALL", all_defined)
    )

    sig_e7, gap = "N/A", None
    if e7[last] is not None and e7[last] != 0:
        gap = (hc[last] - e7[last]) / e7[last] * 100.0
        prev_known = last >= 1 and e7[last - 1] is not None
        prev_below = prev_known and hc[last - 1] <= e7[last - 1]
        rising = last >= 1 and hc[last] > hc[last - 1]
        if gap >= 0:
            sig_e7 = (
                ("CROSSED ABOVE EMA7" if prev_below else "JUST ABOVE EMA7")
                if gap <= 1.0
                else "ABOVE EMA7"
            )
        elif gap >= -1.0 and rising:
            sig_e7 = "NEARLY CROSSING"
        else:
            sig_e7 = "BELOW EMA7"

    return {
        "ha_close": _r2(hc[last]),
        "emas": {p: _r2(emas[p][last]) for p in HA_EMA_PERIODS},
        "sig_7_22": sig722,
        "sig_all": sig_all,
        "sig_e7": sig_e7,
        "gap_e7": _r2(gap),
        "cross722": sig722 == SIG_722_CROSS,
        "crossall": sig_all == SIG_ALL_CROSS,
        "nearema7": sig_e7 in NEAR_SIGNALS,
    }


# ── ETF Shop / ETF Magic SIP Pure Math ──────────────────────────────────────────────────────


def mean_of_last(closes: Any, n: int) -> Optional[float]:
    vals = [x for x in (_num(c) for c in list(closes)) if x is not None]
    if len(vals) < n:
        return None
    return round(sum(vals[-n:]) / n, 2)


def calculate_dma124(closes: Any) -> Optional[float]:
    return mean_of_last(closes, 124)


def calculate_srtv(current_price: Any, dma124: Any) -> Optional[float]:
    cur, avg = _num(current_price), _num(dma124)
    if cur is None or avg is None or cur <= 0 or avg <= 0:
        return None
    return round(cur / avg, 2)


def zone_text(low_date: Optional[str], high_date: Optional[str]) -> str:
    if not low_date or not high_date:
        return "—"
    return GREEN_ZONE_LABEL if str(low_date) > str(high_date) else RED_ZONE_LABEL


def _zone_sort_rank(val: Any) -> int:
    txt = str(val or "").strip().lower()
    if "green" in txt:
        return 0
    if "neutral" in txt or "equilibrium" in txt:
        return 1
    if "red" in txt:
        return 2
    return 3


def _date_desc_sort_key(val: Any) -> tuple[int, int]:
    """Return (missing_flag, -ordinal) so valid ISO dates sort descending, missing last."""
    s = str(val or "").strip()[:10]
    if not s or s in ("—", "None", "NaT"):
        return (1, 0)
    try:
        return (0, -date.fromisoformat(s).toordinal())
    except ValueError:
        return (1, 0)


def sort_by_zone_and_low_date(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sort rows ascending by Green Zone first, then by 52W Low Date descending."""
    return sorted(
        rows,
        key=lambda r: (
            1 if r.get("error") else 0,
            _zone_sort_rank(r.get("zone") or r.get("gtt_output")),
            _date_desc_sort_key(r.get("week52_low_date")),
            str(r.get("symbol") or ""),
        ),
    )


def derive_etf_shop(rec: Dict[str, Any]) -> Dict[str, Any]:
    cmp_, d20, d124 = _num(rec.get("cmp")), _num(rec.get("dma20")), _num(rec.get("dma124"))
    hi, lo = _num(rec.get("week52_high")), _num(rec.get("week52_low"))
    out: Dict[str, Any] = {
        "cmp_minus_dma20": None,
        "pct_vs_dma20": None,
        "srtv": None,
        "cmp_minus_low": None,
        "pct_vs_low": None,
        "pct_from_high": None,
        "gtt_output": "—",
    }
    if cmp_ and d20:
        out["cmp_minus_dma20"] = round(cmp_ - d20, 2)
        out["pct_vs_dma20"] = round((cmp_ - d20) / d20 * 100, 2)
    if cmp_ and d124 and cmp_ > 0 and d124 > 0:
        out["srtv"] = round(cmp_ / d124, 4)
    if cmp_ and lo and lo > 0:
        out["cmp_minus_low"] = round(cmp_ - lo, 2)
        out["pct_vs_low"] = round((cmp_ - lo) / lo * 100, 2)
    if cmp_ and hi and hi > 0:
        out["pct_from_high"] = round((cmp_ - hi) / hi * 100, 2)
    if hi and lo:
        out["gtt_output"] = zone_text(rec.get("week52_low_date"), rec.get("week52_high_date"))
    return out


def top_etf_shop_lists(rows: List[Dict[str, Any]], n: int = 5) -> Dict[str, List[Dict[str, Any]]]:
    def _ranked(key: str) -> List[Dict[str, Any]]:
        have = [r for r in rows if not r.get("error") and r.get(key) is not None]
        return sorted(have, key=lambda r: (r[key], r.get("symbol", "")))[:n]

    return {
        "by_dma20": _ranked("pct_vs_dma20"),
        "by_srtv": _ranked("srtv"),
        "by_low52": _ranked("pct_vs_low"),
    }


# ── Helper to enrich company names consistently ──────────────────────────────────────────────


def _resolve_names_bulk(
    symbols: List[str],
    name_hints: Optional[Dict[str, str]] = None,
    official_map: Optional[Dict[str, dict]] = None,
    ohlcv_map: Optional[Dict[str, dict]] = None,
) -> Dict[str, str]:
    hints = name_hints or {}
    off = official_map or {}
    ohlc = ohlcv_map or {}
    out: Dict[str, str] = {}
    for sym in symbols:
        c = (
            (off.get(sym) or {}).get("company_name")
            or (ohlc.get(sym) or {}).get("company_name")
            or hints.get(sym)
            or ETF_UNDERLYING_MAP.get(sym)
            or REIT_INVIT_NAMES.get(sym)
            or sym
        )
        out[sym] = str(c)
    return out


# ── NSE-Only Strategy Batch Runners ──────────────────────────────────────────────────────────


def _fetch_ohlcv_and_official_parallel(
    syms: List[str],
    rd: date,
    days: int = 420,
    reit: bool = False,
) -> tuple[Dict[str, dict], Dict[str, dict]]:
    with ThreadPoolExecutor(max_workers=2) as ex:
        fut_ohlcv = ex.submit(nse_mcp_client.fetch_multi_ohlcv, syms, rd, days)
        fut_off = (
            ex.submit(nse_mcp_client.fetch_official_52w_reit, syms, 6, (0, 1))
            if reit
            else ex.submit(nse_mcp_client.fetch_official_52w, syms, 12, (0, 1))
        )
        return fut_ohlcv.result() or {}, fut_off.result() or {}


def run_darvas_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """GURU Magic BOX / Peace Of Mind / Gold & Silver breakout + 52W Green/Red zone scan."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    mon, fri = scan_week_bounds(rd, today_ist())

    ohlcv, official = _fetch_ohlcv_and_official_parallel(syms, rd, days=420)
    names = _resolve_names_bulk(syms, name_hints, official, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        off = official.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue

        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": f"No trading bars up to {rd}"})
            continue

        actual_date = df.index[-1].date().isoformat()
        pct_chg = round((cur_px - prev_px) / prev_px * 100, 2) if prev_px and prev_px > 0 else None

        if off and off.get("week52_high") and off.get("week52_low"):
            w52_hi = off["week52_high"]
            w52_hi_dt = off.get("week52_high_date")
            w52_lo = off["week52_low"]
            w52_lo_dt = off.get("week52_low_date")
            w_src = "NSE Quote API"
        else:
            start_1y = pd.Timestamp(window_start(df.index[-1].date()))
            win_df = df[df.index >= start_1y]
            w52_hi = round(float(win_df["High"].max()), 2)
            w52_lo = round(float(win_df["Low"].min()), 2)
            w52_hi_dt = win_df["High"].idxmax().date().isoformat()
            w52_lo_dt = win_df["Low"].idxmin().date().isoformat()
            w_src = item.get("source", "NSE MCP")

        # Prev week high using shared calendar bounds
        pw_mask = (df.index.date >= mon) & (df.index.date <= fri)
        pw_df = df[pw_mask]
        if not pw_df.empty:
            pwh = round(float(pw_df["High"].max()), 2)
            pwh_dt = pw_df["High"].idxmax().date().isoformat()
            pwh_ceil = math.ceil(pwh)
        else:
            pwh = pwh_dt = pwh_ceil = None

        zone = "🟢 Green" if (w52_lo_dt and w52_hi_dt and str(w52_lo_dt) > str(w52_hi_dt)) else "🔴 Red"
        breakout = bool(pwh is not None and cur_px >= pwh)
        pct_from_hi = round((cur_px - w52_hi) / w52_hi * 100, 2) if w52_hi else None
        pct_above_lo = round((cur_px - w52_lo) / w52_lo * 100, 2) if w52_lo else None
        pct_from_pwh = round((cur_px - pwh) / pwh * 100, 2) if (pwh and pwh > 0) else None

        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "current_price": round(cur_px, 2),
                "prev_close": round(prev_px, 2) if prev_px else None,
                "pct_change": pct_chg,
                "week52_low": w52_lo,
                "week52_low_date": w52_lo_dt,
                "pct_above_52w_low": pct_above_lo,
                "week52_high": w52_hi,
                "week52_high_date": w52_hi_dt,
                "pct_from_52w_high": pct_from_hi,
                "zone": zone,
                "prev_week_high": pwh,
                "prev_week_high_date": pwh_dt,
                "pct_from_prev_wk_high": pct_from_pwh,
                "prev_week_high_rounded": pwh_ceil,
                "breakout": breakout,
                "ref_date": actual_date,
                "w52_source": w_src,
                "error": None,
            }
        )
    return sort_by_zone_and_low_date(rows)


def run_reit_invit_scan(
    symbols: Optional[Iterable[str]] = None,
    ref_date: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """REIT & InvIT tracker via NSE Quote API (RR/IV/IL series) + NSE history for prev-week high."""
    if symbols is None:
        entries = DEFAULT_REITS_INVITS
        syms = [e["symbol"] for e in entries]
        type_map = {e["symbol"]: e["type"] for e in entries}
    else:
        syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
        type_map = {
            e["symbol"]: e["type"] for e in DEFAULT_REITS_INVITS
        }
    rd = ref_date or today_ist()
    mon, fri = scan_week_bounds(rd, today_ist())

    ohlcv, official = _fetch_ohlcv_and_official_parallel(syms, rd, days=120, reit=True)
    rows: List[Dict[str, Any]] = []
    for sym in syms:
        off = official.get(sym) or {}
        item = ohlcv.get(sym)
        df = _clip_history(item["df"], rd) if item else pd.DataFrame()

        cname = off.get("company_name") or REIT_INVIT_NAMES.get(sym) or sym
        kind = type_map.get(sym, "REIT" if "REIT" in cname.upper() else "InvIT")
        cur_px = off.get("current_price")
        prev_px = off.get("prev_close")
        pct_chg = off.get("pct_change")
        w52_hi = off.get("week52_high")
        w52_hi_dt = off.get("week52_high_date")
        w52_lo = off.get("week52_low")
        w52_lo_dt = off.get("week52_low_date")
        trade_dt = off.get("trade_date")

        if cur_px is None and not df.empty:
            cur_px = round(float(df["Close"].iloc[-1]), 2)
            trade_dt = df.index[-1].date().isoformat()
            if len(df) >= 2:
                prev_px = round(float(df["Close"].iloc[-2]), 2)
                pct_chg = round((cur_px - prev_px) / prev_px * 100, 2)

        pwh = pwh_dt = None
        if not df.empty:
            pw_df = df[(df.index.date >= mon) & (df.index.date <= fri)]
            if not pw_df.empty:
                pwh = round(float(pw_df["High"].max()), 2)
                pwh_dt = pw_df["High"].idxmax().date().isoformat()

        if cur_px is None and w52_hi is None:
            rows.append(
                {
                    "symbol": sym,
                    "company_name": cname,
                    "type": kind,
                    "error": "Unavailable on NSE REIT/InvIT endpoints",
                }
            )
            continue

        zone = "GREEN" if (w52_lo_dt and w52_hi_dt and str(w52_lo_dt) > str(w52_hi_dt)) else (
            "RED" if (w52_lo_dt and w52_hi_dt) else "N/A"
        )
        pct_from_hi = round((cur_px - w52_hi) / w52_hi * 100, 2) if (cur_px and w52_hi) else None
        pct_above_lo = round((cur_px - w52_lo) / w52_lo * 100, 2) if (cur_px and w52_lo) else None
        pct_from_pwh = round((cur_px - pwh) / pwh * 100, 2) if (cur_px and pwh and pwh > 0) else None
        rows.append(
            {
                "symbol": sym,
                "company_name": cname,
                "type": kind,
                "current_price": cur_px,
                "prev_close": prev_px,
                "pct_change": pct_chg,
                "week52_low": w52_lo,
                "week52_low_date": w52_lo_dt,
                "pct_above_52w_low": pct_above_lo,
                "week52_high": w52_hi,
                "week52_high_date": w52_hi_dt,
                "pct_from_52w_high": pct_from_hi,
                "zone": zone,
                "prev_week_high": pwh,
                "prev_week_high_date": pwh_dt,
                "pct_from_prev_wk_high": pct_from_pwh,
                "prev_week_high_rounded": math.ceil(pwh) if pwh else None,
                "breakout": bool(cur_px is not None and pwh is not None and cur_px >= pwh),
                "ref_date": trade_dt,
                "w52_source": "NSE Quote API (REIT/InvIT)" if off else "NSE History",
                "error": None,
            }
        )
    return sort_by_zone_and_low_date(rows)


def run_etf_dma_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """20-DMA scanner (Daily Dukaan, 20DMA ETF, GURU Reverse BOX)."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=90)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No trading bars"})
            continue
        closes = df["Close"].dropna()
        dma20 = round(float(closes.tail(20).mean()), 2) if len(closes) >= 20 else None
        diff = round(cur_px - dma20, 2) if dma20 else None
        pct = round((cur_px - dma20) / dma20 * 100, 2) if dma20 and dma20 > 0 else None
        chg_pct = round((cur_px - prev_px) / prev_px * 100, 2) if prev_px and prev_px > 0 else None
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "prev_close": round(prev_px, 2) if prev_px else None,
                "pct_change": chg_pct,
                "dma20": dma20,
                "price_vs_dma20": diff,
                "pct_vs_dma20": pct,
                "data_source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (r.get("pct_vs_dma20") is None, r.get("pct_vs_dma20") or 0.0))


def run_etf_magic_sip_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """ETF Magic SIP (124 DMA & SRTV = Current Price / 124 DMA, ascending)."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=280)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for idx, sym in enumerate(syms, start=1):
        item = ohlcv.get(sym)
        if not item:
            rows.append({"number": idx, "symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"number": idx, "symbol": sym, "company_name": names[sym], "error": "No trading bars"})
            continue
        dma124 = calculate_dma124(df["Close"])
        srtv = calculate_srtv(cur_px, dma124)
        pct_chg = round((cur_px - prev_px) / prev_px * 100, 2) if prev_px and prev_px > 0 else None
        rows.append(
            {
                "number": idx,
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "prev_close": round(prev_px, 2) if prev_px else None,
                "pct_prev_close_change": pct_chg,
                "dma124": dma124,
                "srtv": srtv,
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (r.get("srtv") is None, r.get("srtv") or 0.0))


def run_etf_shop_scan(
    symbols: Optional[Iterable[str]] = None,
    ref_date: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """GURU ETF SHOP: CMP, 20 DMA, 124 DMA, SRTV, 52W H/L, and Green/Red GTT Output."""
    syms = list(
        dict.fromkeys(
            str(s).strip().upper()
            for s in (symbols if symbols is not None else DEFAULT_ETF_SHOP_SYMBOLS)
            if str(s).strip()
        )
    )
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv, official = _fetch_ohlcv_and_official_parallel(syms, rd, days=420)
    names = _resolve_names_bulk(syms, ETF_UNDERLYING_MAP, official, ohlcv)

    out: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        off = official.get(sym)
        if not item:
            out.append({"symbol": sym, "underlying": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            out.append({"symbol": sym, "underlying": names[sym], "error": "No trading bars"})
            continue
        closes = df["Close"].dropna()
        dma20 = mean_of_last(closes, 20)
        dma124 = calculate_dma124(closes)
        if off and off.get("week52_high") and off.get("week52_low"):
            w_hi, w_hi_dt = off["week52_high"], off.get("week52_high_date")
            w_lo, w_lo_dt = off["week52_low"], off.get("week52_low_date")
        else:
            start_1y = pd.Timestamp(window_start(df.index[-1].date()))
            win_df = df[df.index >= start_1y]
            w_hi = round(float(win_df["High"].max()), 2)
            w_lo = round(float(win_df["Low"].min()), 2)
            w_hi_dt = win_df["High"].idxmax().date().isoformat()
            w_lo_dt = win_df["Low"].idxmin().date().isoformat()

        pct_chg = round((cur_px - prev_px) / prev_px * 100, 2) if prev_px and prev_px > 0 else None
        rec = {
            "symbol": sym,
            "underlying": names[sym],
            "ref_date": df.index[-1].date().isoformat(),
            "cmp": round(cur_px, 2),
            "prev_close": round(prev_px, 2) if prev_px else None,
            "pct_change": pct_chg,
            "dma20": dma20,
            "dma124": dma124,
            "week52_high": w_hi,
            "week52_high_date": w_hi_dt,
            "week52_low": w_lo,
            "week52_low_date": w_lo_dt,
            "source": item.get("source", "NSE MCP"),
            "error": None,
        }
        rec.update(derive_etf_shop(rec))
        out.append(rec)
    return sort_by_zone_and_low_date(out)


def run_bullish_candle_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Bullish Harami, Bullish Engulfing, and Piercing Line scanner on NSE OHLCV."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=60)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, _, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if len(df) < 2:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "Need >= 2 candles"})
            continue
        prev_bar, curr_bar = df.iloc[-2], df.iloc[-1]
        po, ph, pl, pc = (float(prev_bar["Open"]), float(prev_bar["High"]), float(prev_bar["Low"]), float(prev_bar["Close"]))
        co, ch, cl, cc = (float(curr_bar["Open"]), float(curr_bar["High"]), float(curr_bar["Low"]), float(curr_bar["Close"]))
        flags = evaluate_candle_patterns(po, pc, co, cc, prev_high=ph, prev_low=pl)
        matched = [
            label
            for k, label in (("harami", "Bullish Harami"), ("engulfing", "Bullish Engulfing"), ("piercing", "Piercing Line"))
            if flags[k]
        ]
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "prev_date": df.index[-2].date().isoformat(),
                "current_price": round(cc, 2),
                "prev_close": round(pc, 2),
                "pct_change": round((cc - pc) / pc * 100, 2) if pc else None,
                "prev_open": round(po, 2),
                "prev_high": round(ph, 2),
                "prev_low": round(pl, 2),
                "curr_open": round(co, 2),
                "curr_high": round(ch, 2),
                "curr_low": round(cl, 2),
                "harami": flags["harami"],
                "engulfing": flags["engulfing"],
                "piercing": flags["piercing"],
                "patterns": ", ".join(matched) if matched else "None",
                "any_match": bool(matched),
                "body_ratio": body_ratio(po, pc, co, cc),
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (not r.get("any_match", False), r["symbol"]))


def run_heikin_ashi_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Heikin-Ashi Close & EMA(7,10,20,22,50,100,200) scanner via NSE OHLCV."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=460)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if len(df) < 30 or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "Insufficient candles (need >= 30)"})
            continue
        ana = analyze_ha_ema(
            df["Open"].astype(float).tolist(),
            df["High"].astype(float).tolist(),
            df["Low"].astype(float).tolist(),
            df["Close"].astype(float).tolist(),
        )
        emas = ana["emas"]
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "pct_change": round((cur_px - prev_px) / prev_px * 100, 2) if prev_px else None,
                "ha_close": ana["ha_close"],
                "ema7": emas[7],
                "ema10": emas[10],
                "ema20": emas[20],
                "ema22": emas[22],
                "ema50": emas[50],
                "ema100": emas[100],
                "ema200": emas[200],
                "sig_7_22": ana["sig_7_22"],
                "sig_all": ana["sig_all"],
                "sig_e7": ana["sig_e7"],
                "gap_e7": ana["gap_e7"],
                "cross722": ana["cross722"],
                "crossall": ana["crossall"],
                "nearema7": ana["nearema7"],
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (not (r.get("cross722") or r.get("crossall") or r.get("nearema7")), r["symbol"]))


def run_dma_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=460)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue
        closes = df["Close"].dropna()
        dmas = {p: (round(float(closes.tail(p).mean()), 2) if len(closes) >= p else None) for p in DMA_PERIODS}
        above_cnt = sum(1 for v in dmas.values() if v is not None and cur_px > v)
        row = {
            "symbol": sym,
            "company_name": names[sym],
            "ref_date": df.index[-1].date().isoformat(),
            "current_price": round(cur_px, 2),
            "above_dma_count": above_cnt,
            "source": item.get("source", "NSE MCP"),
            "error": None,
        }
        for p in DMA_PERIODS:
            row[f"dma{p}"] = dmas[p]
        rows.append(row)
    return rows


def run_ema_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=460)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue
        closes = df["Close"].dropna()
        emas = {
            p: (round(float(closes.ewm(span=p, adjust=False).mean().iloc[-1]), 2) if len(closes) >= p else None)
            for p in EMA_PERIODS_TECH
        }
        above_cnt = sum(1 for v in emas.values() if v is not None and cur_px > v)
        row = {
            "symbol": sym,
            "company_name": names[sym],
            "ref_date": df.index[-1].date().isoformat(),
            "current_price": round(cur_px, 2),
            "above_ema_count": above_cnt,
            "source": item.get("source", "NSE MCP"),
            "error": None,
        }
        for p in EMA_PERIODS_TECH:
            row[f"ema{p}"] = emas[p]
        rows.append(row)
    return rows


def run_guru_buy_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Chained EMA(2) 7-stage GURU BUY signal scanner."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=90)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if len(df) < 2 or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "Need >= 2 bars"})
            continue
        closes = df["Close"].dropna()
        ema_s = closes.ewm(span=2, adjust=False).mean()
        d1_s = ema_s.ewm(span=2, adjust=False).mean()
        d2_s = d1_s.ewm(span=2, adjust=False).mean()
        d3_s = d2_s.ewm(span=2, adjust=False).mean()
        d4_s = d3_s.ewm(span=2, adjust=False).mean()
        d5_s = d4_s.ewm(span=2, adjust=False).mean()
        d6_s = d5_s.ewm(span=2, adjust=False).mean()

        ema, d1, d2, d3, d4, d5, d6 = [
            round(float(s.iloc[-1]), 2) for s in (ema_s, d1_s, d2_s, d3_s, d4_s, d5_s, d6_s)
        ]
        sigs = [ema >= d1, d1 >= d2, d2 >= d3, d3 >= d4, d4 >= d5, d5 >= d6, ema >= d6]
        buy_count = sum(sigs)
        if buy_count == 7:
            label = "STRONG BUY"
        elif buy_count >= 5:
            label = "BUY"
        elif buy_count == 4:
            label = "NEUTRAL"
        elif buy_count >= 2:
            label = "SELL"
        else:
            label = "STRONG SELL"

        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "buy_count": buy_count,
                "guru_signal": label,
                "ema": ema,
                "emad1": d1,
                "emad2": d2,
                "emad3": d3,
                "emad4": d4,
                "emad5": d5,
                "emad6": d6,
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (-(r.get("buy_count") or -1), r["symbol"]))


def _find_swing_extremes(high_s: pd.Series, low_s: pd.Series, swing_size: int):
    n = len(high_s)
    if n < 3:
        return None, None
    sz = min(swing_size, max(2, n // 3))
    sh_idx = sl_idx = None
    for j in range(n - sz - 1, -1, -1):
        end = min(n, j + sz + 1)
        if sh_idx is None and float(high_s.iloc[j]) > float(high_s.iloc[j + 1 : end].max()):
            sh_idx = j
        if sl_idx is None and float(low_s.iloc[j]) < float(low_s.iloc[j + 1 : end].min()):
            sl_idx = j
        if sh_idx is not None and sl_idx is not None:
            break
    return sh_idx, sl_idx


def run_smc_scan(
    symbols: Iterable[str],
    swing_size: int = 50,
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Smart Money Concepts (Premium / Discount zone + Fair Value Gap) scanner."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=420)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue

        highs, lows = df["High"].dropna(), df["Low"].dropna()
        sh_idx, sl_idx = _find_swing_extremes(highs, lows, swing_size)
        top = round(float(highs.iloc[sh_idx:].max()), 2) if sh_idx is not None else round(float(highs.max()), 2)
        bot = round(float(lows.iloc[sl_idx:].min()), 2) if sl_idx is not None else round(float(lows.min()), 2)
        if top <= bot:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "Invalid swing range"})
            continue

        premium_bot = round(0.95 * top + 0.05 * bot, 2)
        eq_top = round(0.525 * top + 0.475 * bot, 2)
        eq_bot = round(0.525 * bot + 0.475 * top, 2)
        disc_top = round(0.95 * bot + 0.05 * top, 2)

        if cur_px >= premium_bot:
            zone = "Premium"
        elif cur_px >= eq_top:
            zone = "Near Premium"
        elif cur_px >= eq_bot:
            zone = "Equilibrium"
        elif cur_px >= disc_top:
            zone = "Near Discount"
        else:
            zone = "Discount"

        zone_pct = round((cur_px - bot) / (top - bot) * 100, 1)
        last_low = float(df.iloc[-1]["Low"])
        reached_discount = last_low <= disc_top

        fvg = None
        if len(df) >= 3:
            c0, c2 = df.iloc[-3], df.iloc[-1]
            if float(c0["High"]) < float(c2["Low"]):
                fvg = "Bullish"
            elif float(c0["Low"]) > float(c2["High"]):
                fvg = "Bearish"

        buy_signal = zone in ("Discount", "Near Discount") and fvg == "Bullish"
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "swing_high": top,
                "swing_low": bot,
                "discount_top": disc_top,
                "eq_mid": round((top + bot) / 2, 2),
                "zone": zone,
                "zone_pct": zone_pct,
                "reached_discount": reached_discount,
                "fvg": fvg or "None",
                "buy_signal": buy_signal,
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (not r.get("buy_signal", False), r.get("zone_pct") or 999.0))


def run_ll_eff_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """52W Low + 3Y Avg + 5Y Avg statistical mean-reversion scan (LL ETF & EFF)."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=1860)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue
        closes = df["Close"].dropna()
        last_ts = closes.index[-1]
        c_1y = closes[closes.index >= last_ts - pd.DateOffset(days=365)]
        c_3y = closes[closes.index >= last_ts - pd.DateOffset(days=1095)]
        w52_low = round(float(c_1y.min()), 2) if not c_1y.empty else None
        avg_3y = round(float(c_3y.mean()), 2) if len(c_3y) >= 10 else None
        avg_5y = round(float(closes.mean()), 2) if len(closes) >= 10 else None

        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": last_ts.date().isoformat(),
                "current_price": round(cur_px, 2),
                "week52_low": w52_low,
                "pct_vs_52w_low": round((cur_px - w52_low) / w52_low * 100, 2) if w52_low else None,
                "avg_price_3y": avg_3y,
                "pct_vs_3y": round((cur_px - avg_3y) / avg_3y * 100, 2) if avg_3y else None,
                "avg_price_5y": avg_5y,
                "pct_vs_5y": round((cur_px - avg_5y) / avg_5y * 100, 2) if avg_5y else None,
                "source": item.get("source", "NSE Charting"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (r.get("pct_vs_52w_low") is None, r.get("pct_vs_52w_low") or 0.0))


def run_turtle_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Turtle Trading 55D High breakout & 20D Low exit strategy using NSE data."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv, official = _fetch_ohlcv_and_official_parallel(syms, rd, days=420)
    names = _resolve_names_bulk(syms, name_hints, official, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        off = official.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue

        h55 = df.tail(55)
        h20 = df.tail(20)
        day55_hi = round(float(h55["High"].max()), 2)
        day55_hi_dt = h55["High"].idxmax().date().isoformat()
        day20_lo = round(float(h20["Low"].min()), 2)
        day20_lo_dt = h20["Low"].idxmin().date().isoformat()
        diff_pct = round((day55_hi - cur_px) / cur_px * 100, 2) if cur_px > 0 else None
        gtt_trigger = day55_hi if (diff_pct is not None and diff_pct > 10.0) else None

        if off and off.get("week52_high") and off.get("week52_low"):
            w52_hi, w52_hi_dt = off["week52_high"], off.get("week52_high_date")
            w52_lo, w52_lo_dt = off["week52_low"], off.get("week52_low_date")
        else:
            start_1y = pd.Timestamp(window_start(df.index[-1].date()))
            win_df = df[df.index >= start_1y]
            w52_hi = round(float(win_df["High"].max()), 2)
            w52_lo = round(float(win_df["Low"].min()), 2)
            w52_hi_dt = win_df["High"].idxmax().date().isoformat()
            w52_lo_dt = win_df["Low"].idxmin().date().isoformat()

        zone = "Green" if (w52_lo_dt and w52_hi_dt and str(w52_lo_dt) > str(w52_hi_dt)) else "Red"
        signal = "BREAKOUT" if cur_px >= day55_hi else ("EXIT LOW" if cur_px <= day20_lo else "HOLD / WATCH")
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "prev_close": round(prev_px, 2) if prev_px else None,
                "day55_high": day55_hi,
                "day55_high_date": day55_hi_dt,
                "day20_low": day20_lo,
                "day20_low_date": day20_lo_dt,
                "diff_pct": diff_pct,
                "gtt_trigger": gtt_trigger,
                "week52_high": w52_hi,
                "week52_low": w52_lo,
                "zone": zone,
                "signal": signal,
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (r.get("diff_pct") is None, r.get("diff_pct") or 999.0))


def run_post_rd_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Post RD Base Price Screener: 3Y SMA (738D), 5Y SMA (1230D), and 52W Green/Red Zone."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=2200)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_px = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue
        closes = df["Close"].dropna()
        hist_52w = closes.tail(252)
        low_idx, high_idx = hist_52w.idxmin(), hist_52w.idxmax()
        w52_low = round(float(hist_52w.loc[low_idx]), 2)
        w52_high = round(float(hist_52w.loc[high_idx]), 2)
        low_dt, high_dt = low_idx.date().isoformat(), high_idx.date().isoformat()
        zone = "Green" if low_dt >= high_dt else "Red"

        sma3 = round(float(closes.tail(738).mean()), 2) if len(closes) >= 738 else None
        sma5 = round(float(closes.tail(1230).mean()), 2) if len(closes) >= 1230 else None
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "prev_close": round(prev_px, 2) if prev_px else None,
                "week52_low": w52_low,
                "week52_low_date": low_dt,
                "week52_high": w52_high,
                "week52_high_date": high_dt,
                "zone": zone,
                "sma_3yr": sma3,
                "diff_3yr_pct": round((cur_px - sma3) / sma3 * 100, 2) if sma3 else None,
                "sma_5yr": sma5,
                "diff_5yr_pct": round((cur_px - sma5) / sma5 * 100, 2) if sma5 else None,
                "source": item.get("source", "NSE Charting"),
                "error": None,
            }
        )
    return rows


def run_rsi_screener_scan(
    symbols: Iterable[str],
    rsi_period: int = 14,
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """General RSI Screener via NSE MCP / NSE Charting."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv = nse_mcp_client.fetch_multi_ohlcv(syms, end=rd, days=365)
    names = _resolve_names_bulk(syms, name_hints, None, ohlcv)

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, _ = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue
        close_df = pd.DataFrame(
            {"date": [ts.date() for ts in df.index], "close": df["Close"].astype(float).tolist()}
        )
        metrics, enriched = extract_latest_metrics(close_df, rsi_period=rsi_period)
        alert = detect_current_candle_ema_crossover(enriched)
        rsi_val = metrics.get("rsi")
        zone = (
            "Oversold"
            if rsi_val is not None and rsi_val <= 30
            else ("Overbought" if rsi_val is not None and rsi_val >= 70 else "Neutral")
        )
        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "ref_date": df.index[-1].date().isoformat(),
                "current_price": round(cur_px, 2),
                "rsi": rsi_val,
                "ema10": metrics.get("ema10"),
                "ema20": metrics.get("ema20"),
                "alert": alert,
                "zone": zone,
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )
    return sorted(rows, key=lambda r: (r.get("rsi") is None, r.get("rsi") or 999.0))


def run_ltha_scan(
    symbols: Iterable[str],
    username: Optional[str] = None,
    password: Optional[str] = None,
    enrich_top20: bool = False,
) -> List[Dict[str, Any]]:
    """Long Term Holding Stocks Analysis (LTVI ranking via Screener.in + NSE MCP prices)."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []

    scraper = ScreenerScraper()
    if username and password:
        scraper._ensure_session(username=username, password=password)
    aggregator = FundamentalAggregator(scraper=scraper)
    stock_list = aggregator.fetch_batch(syms, max_workers=10)

    records: List[Dict[str, Any]] = []
    for idx, sd in enumerate(stock_list, start=1):
        pb = sd.pb_ratio or 0.0
        pe = sd.stock_pe or 0.0
        pronw = sd.pronw or 0.0
        pnsps = sd.pnsps or 0.0
        ltha_ltvi = (
            round(pb + pe + pronw + pnsps, 2)
            if any((sd.pb_ratio, sd.stock_pe, sd.pronw, sd.pnsps))
            else sd.ltvi
        )
        records.append(
            {
                "number": idx,
                "symbol": sd.symbol,
                "company_name": sd.company_name,
                "sector": sd.sector,
                "current_price": sd.current_price,
                "market_cap_cr": sd.market_cap_cr,
                "book_value": sd.book_value,
                "roe": sd.roe,
                "ronw": sd.ronw,
                "pledged_pct": sd.promoter_pledging,
                "eps": sd.eps,
                "enterprise_value": sd.enterprise_value,
                "sales_cr": sd.sales_cr,
                "nsps": sd.nsps,
                "pb_ratio": sd.pb_ratio,
                "stock_pe": sd.stock_pe,
                "pronw": sd.pronw,
                "pnsps": sd.pnsps,
                "ltvi": ltha_ltvi,
                "pe_pb_ltvi": sd.ltvi,
                "ev_ebitda": sd.ev_ebitda,
                "peg_ratio": sd.peg_ratio,
                "marking": sd.marking,
                "roce": sd.roce,
                "debt_equity": sd.debt_equity,
                "qtr_profit_var": sd.qtr_profit_var,
                "high_52w": sd.high_52w,
                "low_52w": sd.low_52w,
                "zone": (
                    "🟢 Green"
                    if (sd.week52_low_date and sd.week52_high_date and sd.week52_low_date > sd.week52_high_date)
                    else ("🔴 Red" if (sd.week52_low_date and sd.week52_high_date) else None)
                ),
                "ref_date": sd.data_as_of,
                "data_source": sd.data_source,
                "error": sd.error,
            }
        )

    records.sort(key=lambda r: (r.get("ltvi") is None, r.get("ltvi") or 999999.0))
    if enrich_top20 and records:
        need_enrich = [
            r["symbol"] for r in records[:20] if not r.get("error") and not r.get("zone")
        ]
        if need_enrich:
            off = nse_mcp_client.fetch_official_52w(need_enrich, workers=12, pauses=(0, 1))
            for rec in records[:20]:
                o = off.get(rec["symbol"])
                if o:
                    rec["high_52w"] = o.get("week52_high") or rec.get("high_52w")
                    rec["low_52w"] = o.get("week52_low") or rec.get("low_52w")
                    hd, ld = o.get("week52_high_date"), o.get("week52_low_date")
                    if hd and ld:
                        rec["zone"] = "🟢 Green" if ld > hd else "🔴 Red"
    return records


def compute_car_rating(
    df: pd.DataFrame, ref_date: Optional[date] = None
) -> Tuple[str, Optional[str], Optional[str], Optional[float], Optional[int]]:
    """Compute Cumulative Average Rule (CAR) Rating, Buy-Start Date, Buy Price & 5-Day Forecast.

    Finds ``high_date`` = date of the maximum daily ``High`` over ``[ref_date - 364d, ref_date]``
    (fallback ``ref_date - 30d``), slices daily ``Close`` from ``high_date..ref_date``, builds the
    expanding cumulative average, and checks whether the latest 10 trading days' cumulative
    averages are strictly rising day-over-day.

    When not yet ``Buy/Average Out``, simulates holding the current closing price for 1..5
    upcoming trading sessions to detect whether ``Buy/Average Out`` will trigger within the
    next 5 trading days (``yet_to_come_days`` in ``1..5``).

    Returns ``(rating, high_364_date, car_buy_start_date, car_buy_price, yet_to_come_days)``.
    """
    if df is None or df.empty or "Close" not in df.columns or "High" not in df.columns:
        return "Short History", None, None, None, None

    rd = ref_date or df.index[-1].date()
    d = _clip_history(df, rd)
    if d.empty:
        return "Short History", None, None, None, None

    w_start = rd - timedelta(days=364)
    raw_high = d[d.index.date >= w_start]
    high_series = raw_high["High"].dropna().astype(float) if not raw_high.empty else pd.Series(dtype=float)

    if not high_series.empty:
        high_date = pd.Timestamp(high_series.idxmax()).date()
    else:
        high_date = rd - timedelta(days=30)

    closes = d[d.index.date >= high_date]["Close"].dropna().astype(float)
    if closes.empty:
        return "Short History", high_date.isoformat(), None, None, None

    close_vals = closes.tolist()
    cum_avgs = closes.expanding().mean().tolist()
    close_dates = [pd.Timestamp(ts).date().isoformat() for ts in closes.index]

    def _is_buy_at(avgs: List[float], idx: int) -> bool:
        if idx < 9:
            return False
        # Strict 10-day rising expanding cumulative average: avgs[idx] > ... > avgs[idx-9] > 0
        return (
            avgs[idx - 9] > 0.0
            and all(avgs[j] > avgs[j - 1] for j in range(idx - 8, idx + 1))
        )

    last_idx = len(cum_avgs) - 1
    if len(close_vals) >= 10 and _is_buy_at(cum_avgs, last_idx):
        start_idx = last_idx
        while start_idx - 1 >= 9 and _is_buy_at(cum_avgs, start_idx - 1):
            start_idx -= 1
        return (
            "Buy/Average Out",
            high_date.isoformat(),
            close_dates[start_idx],
            _r2(close_vals[start_idx]),
            None,
        )

    rating = "Short History" if len(close_vals) < 10 else "Avoid/Hold"

    # Forward simulation over next 1..5 sessions at current closing price
    sim_avgs = list(cum_avgs)
    running_sum = sum(close_vals)
    count = len(close_vals)
    cur_close = close_vals[-1]
    yet_to_come_days: Optional[int] = None
    for day_offset in range(1, 6):
        running_sum += cur_close
        count += 1
        sim_avgs.append(running_sum / count)
        if _is_buy_at(sim_avgs, len(sim_avgs) - 1):
            yet_to_come_days = day_offset
            break

    return rating, high_date.isoformat(), None, None, yet_to_come_days


def run_cool_cool_scan(
    symbols: Iterable[str],
    ref_date: Optional[date] = None,
    name_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """GURU COOL COOL STRATEGY: 50/100/200 DMA Bull-Phase + CAR Rating + 52W Metrics via NSE."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return []
    rd = ref_date or today_ist()
    ohlcv, official = _fetch_ohlcv_and_official_parallel(syms, rd, days=520)
    names = _resolve_names_bulk(syms, name_hints, official, ohlcv)
    wk_start, wk_end = scan_week_bounds(rd, today_ist())

    rows: List[Dict[str, Any]] = []
    for sym in syms:
        item = ohlcv.get(sym)
        off = official.get(sym)
        if not item:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No NSE data"})
            continue
        df, cur_px, prev_close = _overlay_quote(item["df"], item.get("quote"), rd)
        if df.empty or cur_px is None:
            rows.append({"symbol": sym, "company_name": names[sym], "error": "No bars"})
            continue

        closes = df["Close"].dropna().astype(float).tolist()
        pct_change = (
            _r2(((cur_px - prev_close) * 100.0) / prev_close)
            if (prev_close and prev_close > 0)
            else None
        )
        dma50 = _r2(mean_of_last(closes, 50))
        dma100 = _r2(mean_of_last(closes, 100))
        dma200 = _r2(mean_of_last(closes, 200))
        diff_200 = (
            _r2(((cur_px - dma200) * 100.0) / dma200)
            if (dma200 and dma200 > 0)
            else None
        )

        is_bull_phase = (
            dma50 is not None
            and dma100 is not None
            and dma200 is not None
            and diff_200 is not None
            and cur_px > dma50
            and cur_px > dma100
            and cur_px > dma200
            and 0.01 < diff_200 < 10.0
        )
        output = "🟢 BULL PHASE" if is_bull_phase else "🔴 BEAR PHASE"

        car_rating, high_364_date, car_buy_start_date, car_buy_price, yet_days = compute_car_rating(df, rd)
        yet_to_come_in = (
            f"⏳ {yet_days} Day" if yet_days == 1 else (f"⏳ {yet_days} Days" if yet_days else "—")
        )

        if off and off.get("week52_high") and off.get("week52_low"):
            w52_hi = off["week52_high"]
            w52_hi_dt = off.get("week52_high_date")
            w52_lo = off["week52_low"]
            w52_lo_dt = off.get("week52_low_date")
        else:
            start_1y = pd.Timestamp(window_start(df.index[-1].date()))
            win_df = df[df.index >= start_1y]
            w52_hi = _r2(float(win_df["High"].max()))
            w52_lo = _r2(float(win_df["Low"].min()))
            w52_hi_dt = win_df["High"].idxmax().date().isoformat()
            w52_lo_dt = win_df["Low"].idxmin().date().isoformat()

        pct_above_52w_low = _r2(((cur_px - w52_lo) * 100.0) / w52_lo) if (w52_lo and w52_lo > 0) else None
        pct_from_52w_high = _r2(((cur_px - w52_hi) * 100.0) / w52_hi) if (w52_hi and w52_hi > 0) else None
        zone = (
            "🟢 GREEN ZONE"
            if (w52_lo_dt and w52_hi_dt and str(w52_lo_dt) > str(w52_hi_dt))
            else ("🔴 RED ZONE" if (w52_lo_dt and w52_hi_dt) else "—")
        )

        pw_mask = (df.index.date >= wk_start) & (df.index.date <= wk_end)
        pw_df = df[pw_mask]
        if not pw_df.empty:
            pwh = _r2(float(pw_df["High"].max()))
            pwh_date = pw_df["High"].idxmax().date().isoformat()
        else:
            pwh = pwh_date = None
        pct_diff_pwh = (
            _r2(((cur_px - pwh) * 100.0) / pwh)
            if (pwh and pwh > 0)
            else None
        )

        rows.append(
            {
                "symbol": sym,
                "company_name": names[sym],
                "current_price": _r2(cur_px),
                "prev_close": _r2(prev_close),
                "pct_change": pct_change,
                "dma50": dma50,
                "dma100": dma100,
                "dma200": dma200,
                "diff_from_200_dma": diff_200,
                "output": output,
                "car_rating": car_rating,
                "car_buy_price": car_buy_price,
                "car_buy_start_date": car_buy_start_date,
                "car_yet_to_come_days": yet_days,
                "yet_to_come_in": yet_to_come_in,
                "week52_low": w52_lo,
                "week52_low_date": w52_lo_dt,
                "pct_above_52w_low": pct_above_52w_low,
                "week52_high_date": w52_hi_dt,
                "week52_high": w52_hi,
                "pct_from_52w_high": pct_from_52w_high,
                "zone": zone,
                "prev_week_high": pwh,
                "prev_week_high_date": pwh_date,
                "pct_diff_prev_wk_high": pct_diff_pwh,
                "high_364_date": high_364_date,
                "ref_date": df.index[-1].date().isoformat(),
                "source": item.get("source", "NSE MCP"),
                "error": None,
            }
        )

    def _sort_key(r: Dict[str, Any]) -> Tuple[int, int, int, int, float]:
        has_err = 1 if r.get("error") else 0
        car = str(r.get("car_rating") or "")
        car_rank = 0 if car == "Buy/Average Out" else (1 if car == "Short History" else 2)
        low_rank, low_ord = _date_desc_sort_key(r.get("week52_low_date"))
        d200 = r.get("diff_from_200_dma")
        return (has_err, car_rank, low_rank, low_ord, float(d200 if d200 is not None else 9999.0))

    return sorted(rows, key=_sort_key)

