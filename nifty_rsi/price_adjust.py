"""Corporate-action price adjustment (splits / bonus) and NSE-style 52-week extremes.

NSE's published 52-week high/low are adjusted for splits and bonus issues (not for
dividends) and use a window that starts on the same calendar date one year before the
latest session. Raw exchange history is NOT adjusted, so a stock that split or issued
bonus shares inside the window shows a distorted high/low unless adjusted here.

Pure functions only (no network) so they can be unit-tested offline.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional, Tuple

Action = Tuple[date, float]  # (ex-date, price factor applied to earlier prices)

_BONUS = re.compile(r"bonus\s*(\d+)\s*:\s*(\d+)", re.I)
_SPLIT = re.compile(r"from\s+r[se]\.?\s*([\d.]+).*?to\s+r[se]\.?\s*([\d.]+)", re.I)


def _to_date(v) -> Optional[date]:
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def action_factor(action: dict) -> float:
    """Price factor for one corporate action (e.g. 1:1 bonus -> 0.5, 5->1 split -> 0.2)."""
    try:
        given = float(action.get("adjustmentFactor") or 1.0)
    except (TypeError, ValueError):
        given = 1.0
    purpose = str(action.get("purpose") or "")
    exact = None
    m = _BONUS.search(purpose)
    if m:
        a, b = int(m.group(1)), int(m.group(2))  # a bonus shares for every b held
        if a + b > 0:
            exact = b / (a + b)
    else:
        m = _SPLIT.search(purpose)
        if m:
            try:
                old, new = float(m.group(1)), float(m.group(2))
                if old > 0 and new > 0:
                    exact = new / old
            except ValueError:
                pass
    if exact and (given == 1.0 or (0 < given <= 1 and abs(exact - given) / given <= 0.01)):
        return exact
    return given if given > 0 else 1.0


def parse_actions(raw_actions: Iterable[dict]) -> List[Action]:
    """Keep only actions that change the share price (factor != 1), sorted by ex-date."""
    out: List[Action] = []
    for a in raw_actions or []:
        ex, f = _to_date(a.get("exDate")), action_factor(a)
        if ex and abs(f - 1.0) > 1e-6:
            out.append((ex, f))
    return sorted(out)


def adjust_factor(d: date, actions: List[Action]) -> float:
    """Cumulative factor to apply to a price recorded on `d` (actions with ex-date after d)."""
    f = 1.0
    for ex, fac in actions:
        if ex > d:
            f *= fac
    return f


def window_start(latest: date) -> date:
    """NSE's 52-week window starts on the same calendar date one year before the latest session."""
    try:
        return date(latest.year - 1, latest.month, latest.day)
    except ValueError:  # 29-Feb
        return date(latest.year - 1, latest.month, 28)


def _clean_rows(rows: Iterable[dict]) -> List[Tuple[date, float, float]]:
    out: Dict[date, Tuple[float, float]] = {}
    for r in rows or []:
        d = _to_date(r.get("date"))
        try:
            h, l = float(r.get("high")), float(r.get("low"))
        except (TypeError, ValueError):
            continue
        if d and h > 0 and l > 0:
            out[d] = (h, l)
    return [(d, h, l) for d, (h, l) in sorted(out.items())]


def adjusted_extremes(
    rows: Iterable[dict],
    actions: List[Action],
    latest: Optional[date] = None,
) -> Optional[dict]:
    """52-week high/low (with dates) from daily rows, adjusted and windowed like NSE."""
    data = _clean_rows(rows)
    if not data:
        return None
    latest = latest or data[-1][0]
    start = window_start(latest)
    best_h = best_l = None  # (value, date)
    used = 0
    for d, h, l in data:
        if d < start or d > latest:
            continue
        used += 1
        f = adjust_factor(d, actions)
        hv, lv = round(h * f, 2), round(l * f, 2)
        if best_h is None or hv >= best_h[0]:
            best_h = (hv, d)
        if best_l is None or lv <= best_l[0]:
            best_l = (lv, d)
    if best_h is None:
        return None
    return {
        "week52_high": best_h[0],
        "week52_high_date": best_h[1].isoformat(),
        "week52_low": best_l[0],
        "week52_low_date": best_l[1].isoformat(),
        "rows_used": used,
    }


def adjusted_period_high(
    rows: Iterable[dict],
    actions: List[Action],
    start: date,
    end: date,
) -> Optional[Tuple[float, str]]:
    """Highest adjusted 'high' (and its date) within [start, end]; earliest date wins ties."""
    best = None
    for d, h, _l in _clean_rows(rows):
        if not (start <= d <= end):
            continue
        v = round(h * adjust_factor(d, actions), 2)
        if best is None or v > best[0]:
            best = (v, d)
    return (best[0], best[1].isoformat()) if best else None


SPLIT_RATIOS = (2, 3, 4, 5, 6, 8, 10, 20, 25, 50, 100)
_MIN_JUMP = 1.4
_SNAP_TOLERANCE = 0.08
_STABLE_TOLERANCE = 0.15


def detect_split_events(closes, dates=None) -> List[Tuple[int, float]]:
    """[(index of first post-event day, factor for ALL earlier prices)] in oldest-first closes."""
    vals = [float(x) for x in list(closes)]
    out: List[Tuple[int, float]] = []
    for i in range(1, len(vals)):
        prev, cur = vals[i - 1], vals[i]
        if not (prev > 0 and cur > 0):
            continue
        r = prev / cur
        magnitude = r if r >= 1 else 1 / r
        if magnitude < _MIN_JUMP:
            continue
        snapped = min(SPLIT_RATIOS, key=lambda n: abs(magnitude / n - 1))
        if abs(magnitude / snapped - 1) > _SNAP_TOLERANCE:
            continue
        before = [v for v in vals[max(0, i - 3) : i] if v > 0]
        after = [v for v in vals[i + 1 : i + 4] if v > 0]
        if any(abs(v / prev - 1) > _STABLE_TOLERANCE for v in before) or any(
            abs(v / cur - 1) > _STABLE_TOLERANCE for v in after
        ):
            continue
        out.append((i, (1 / snapped) if r >= 1 else float(snapped)))
    return out


def repair_unadjusted(df, price_cols=("Open", "High", "Low", "Close")):
    """(DataFrame with unlisted splits/consolidations removed, [(date, factor), ...]). Never raises."""
    try:
        import pandas as pd

        if df is None or df.empty or "Close" not in df.columns:
            return df, []
        d = df.sort_index().copy()
        events = detect_split_events(d["Close"].tolist())
        if not events:
            return df, []
        cols = [c for c in price_cols if c in d.columns]
        d[cols] = d[cols].astype(float)
        for i, factor in events:
            d.iloc[:i, [d.columns.get_loc(c) for c in cols]] = d.iloc[:i][cols] * factor
        return d, [(pd.Timestamp(d.index[i]).date(), f) for i, f in events]
    except Exception:
        return df, []
