"""Freeze leading identifying columns of security tables & notice stale Trading Day metrics."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

_IDENT = {
    "symbol",
    "etf",
    "stock",
    "ticker",
    "etf nse code",
    "etf code",
    "nse_code",
}
_ID_LIKE = _IDENT | {
    "company",
    "company name",
    "company_name",
    "name",
    "underlying",
    "underlying asset",
    "sector",
}
_PRICE_PREFIXES = (
    "current price",
    "current_price",
    "curr_price",
    "cmp",
    "ltp",
    "last price",
    "buy price",
    "price (",
    "price",
    "close",
)

_MAX_PINNED = 6
_MAX_PRICE_POS = 5
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _pin_count(visible: list[str]) -> int:
    """Return number of leading columns to pin (0 leaves non-security tables unchanged)."""
    low = [str(c).strip().lower() for c in visible]
    if not any(c in _IDENT for c in low):
        return 0
    price_pos: int | None = None
    for prefix in _PRICE_PREFIXES:
        for i, name in enumerate(low):
            if name.startswith(prefix):
                price_pos = i
                break
        if price_pos is not None:
            break
    if price_pos is not None and price_pos <= _MAX_PRICE_POS:
        n = price_pos + 1
    else:
        ids = [i for i, c in enumerate(low[:4]) if c in _ID_LIKE]
        n = (max(ids) + 1) if ids else 0
    return min(n, _MAX_PINNED)


def pin_leading_columns(data: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Return updated kwargs with `pinned=True` on leading identifying & price columns."""
    df = getattr(data, "data", data)
    if not isinstance(df, pd.DataFrame) or isinstance(df.columns, pd.MultiIndex):
        return kwargs

    cfg = dict(kwargs.get("column_config") or {})
    order = [str(c) for c in (kwargs.get("column_order") or list(df.columns))]
    visible = [c for c in order if cfg.get(c, True) is not None]
    n = _pin_count(visible)
    if n <= 0:
        return kwargs

    for name in visible[:n]:
        cur = cfg.get(name)
        if cur is None:
            cfg[name] = {"pinned": True}
        elif isinstance(cur, str):
            cfg[name] = {"label": cur, "pinned": True}
        elif isinstance(cur, dict):
            cfg[name] = {**cur, "pinned": True}

    out = dict(kwargs)
    out["column_config"] = cfg
    return out


def install_pinned_dataframe() -> None:
    """Wrap `st.dataframe` once so every security table freezes leading columns."""
    if getattr(st.dataframe, "_pinned_wrapper", False):
        return
    original = st.dataframe

    def pinned_dataframe(data: Any = None, *args: Any, **kwargs: Any) -> Any:
        try:
            pinned_kwargs = pin_leading_columns(data, kwargs)
        except Exception:
            pinned_kwargs = kwargs
        if pinned_kwargs is not kwargs:
            try:
                return original(data, *args, **pinned_kwargs)
            except Exception:
                pass
        return original(data, *args, **kwargs)

    pinned_dataframe._pinned_wrapper = True  # type: ignore[attr-defined]
    st.dataframe = pinned_dataframe  # type: ignore[assignment]


def stale_trading_day_message(label: Any, value: Any, latest: date | None) -> str | None:
    """Return warning string when a Trading Day metric is older than latest NSE session."""
    if latest is None or not str(label).strip().lower().startswith("trading day"):
        return None
    v = str(value).strip()
    if not _ISO_DATE_RE.match(v) or v >= latest.isoformat():
        return None
    return (
        f"⚠️ Older than NSE's latest session ({latest.isoformat()}). "
        "Click Refresh for the latest session unless you picked an earlier Reference Date."
    )


def install_stale_notice() -> None:
    """Wrap `DeltaGenerator.metric` once to flag stale Trading Day metrics automatically."""
    from streamlit.delta_generator import DeltaGenerator

    original = DeltaGenerator.metric
    if getattr(original, "_stale_notice_wrapper", False):
        return

    def metric(self: Any, label: Any, value: Any, *args: Any, **kwargs: Any) -> Any:
        out = original(self, label, value, *args, **kwargs)
        try:
            if str(label).strip().lower().startswith("trading day"):
                from nifty_rsi.nse_mcp_client import get_latest_nse_trading_date

                latest = get_latest_nse_trading_date()
                msg = stale_trading_day_message(label, value, latest)
                if msg:
                    self.caption(msg)
        except Exception:
            pass
        return out

    metric._stale_notice_wrapper = True  # type: ignore[attr-defined]
    DeltaGenerator.metric = metric  # type: ignore[method-assign]
