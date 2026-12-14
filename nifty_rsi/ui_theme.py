"""Cohesive dual-mode (Light/Dark) theme CSS, gradient page banners, and table stylers."""

from __future__ import annotations

from typing import Iterable

import pandas as pd
import streamlit as st

GLOBAL_UI_CSS = """
<style>
/* ── Typography & Smooth Layout ───────────────────────────────────────────── */
section[data-testid="stMain"] .block-container {
    padding-top: 1.15rem !important;
    padding-bottom: 2.5rem !important;
}

/* ── Sidebar Brand Card & Status Pill ─────────────────────────────────────── */
.guru-sidebar-brand {
    background: linear-gradient(135deg, #1d4ed8 0%, #4338ca 55%, #0f766e 100%);
    border-radius: 12px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.55rem;
    color: #ffffff;
    box-shadow: 0 6px 18px rgba(29, 78, 216, 0.22);
    border: 1px solid rgba(255, 255, 255, 0.16);
}
.guru-sidebar-brand .brand-top {
    display: flex;
    align-items: center;
    gap: 0.55rem;
}
.guru-sidebar-brand .brand-title {
    font-size: 0.96rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0;
    line-height: 1.25;
}
.guru-sidebar-brand .brand-sub {
    font-size: 0.72rem;
    color: rgba(255, 255, 255, 0.84);
    margin: 0.25rem 0 0 0;
    letter-spacing: 0.02em;
}
.guru-status-pill {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.42rem 0.72rem;
    border-radius: 8px;
    font-size: 0.78rem;
    font-weight: 600;
    margin-bottom: 0.45rem;
}
.guru-status-pill.pg {
    background: rgba(5, 150, 105, 0.14);
    color: #059669;
    border: 1px solid rgba(5, 150, 105, 0.32);
}
.guru-status-pill.sqlite {
    background: rgba(217, 119, 6, 0.14);
    color: #d97706;
    border: 1px solid rgba(217, 119, 6, 0.32);
}

/* ── Sidebar Navigation Polish ────────────────────────────────────────────── */
section[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stVerticalBlock"] {
    gap: 0.22rem !important;
}
section[data-testid="stSidebar"] .stButton > button {
    justify-content: flex-start !important;
    text-align: left !important;
    border-radius: 8px !important;
    padding: 0.42rem 0.75rem !important;
    font-size: 0.85rem !important;
    transition: all 0.15s ease !important;
}
section[data-testid="stSidebar"] .stButton > button p {
    text-align: left !important;
    margin: 0 !important;
}
section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: linear-gradient(90deg, #1d4ed8 0%, #2563eb 100%) !important;
    border: 1px solid rgba(37, 99, 235, 0.4) !important;
    color: #ffffff !important;
    font-weight: 600 !important;
    box-shadow: 0 3px 10px rgba(29, 78, 216, 0.22) !important;
}
section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]):hover {
    background: rgba(37, 99, 235, 0.10) !important;
    border-color: rgba(37, 99, 235, 0.35) !important;
}

/* ── Hero Page Banner ─────────────────────────────────────────────────────── */
.guru-hero-banner {
    border-radius: 14px;
    padding: 1rem 1.35rem;
    margin-bottom: 1rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.75rem;
    color: #ffffff;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.14);
}
.guru-hero-banner.theme-tech {
    background: linear-gradient(125deg, #1d4ed8 0%, #4338ca 55%, #0284c7 100%);
}
.guru-hero-banner.theme-fundamental {
    background: linear-gradient(125deg, #047857 0%, #0f766e 52%, #1d4ed8 100%);
}
.guru-hero-banner.theme-guru {
    background: linear-gradient(125deg, #4338ca 0%, #6d28d9 52%, #1d4ed8 100%);
}
.guru-hero-banner.theme-etf {
    background: linear-gradient(125deg, #0f766e 0%, #059669 52%, #0284c7 100%);
}
.guru-hero-banner.theme-portfolio {
    background: linear-gradient(125deg, #b45309 0%, #0f766e 55%, #1e3a8a 100%);
}
.guru-hero-banner .hero-crumb {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: rgba(255, 255, 255, 0.78);
    font-weight: 600;
    margin-bottom: 0.15rem;
}
.guru-hero-banner .hero-title {
    font-size: 1.35rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0;
    line-height: 1.2;
}
.guru-hero-banner .hero-sub {
    font-size: 0.82rem;
    color: rgba(255, 255, 255, 0.88);
    margin: 0.25rem 0 0 0;
}
.guru-hero-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    align-items: center;
}
.guru-hero-pill {
    background: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.28);
    color: #ffffff;
    padding: 0.22rem 0.65rem;
    border-radius: 999px;
    font-size: 0.73rem;
    font-weight: 600;
    white-space: nowrap;
}

/* ── Colorful Metric Cards ────────────────────────────────────────────────── */
div[data-testid="stMetric"] {
    border-radius: 10px !important;
    border-top: 3px solid #2563eb !important;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05) !important;
    padding: 0.75rem 0.95rem !important;
    transition: transform 0.12s ease, box-shadow 0.12s ease !important;
}
div[data-testid="stMetric"]:hover {
    transform: translateY(-1px);
    box-shadow: 0 6px 16px rgba(37, 99, 235, 0.12) !important;
}
div[data-testid="stColumn"]:nth-child(4n+2) div[data-testid="stMetric"] {
    border-top-color: #059669 !important;
}
div[data-testid="stColumn"]:nth-child(4n+3) div[data-testid="stMetric"] {
    border-top-color: #7c3aed !important;
}
div[data-testid="stColumn"]:nth-child(4n+4) div[data-testid="stMetric"] {
    border-top-color: #d97706 !important;
}
div[data-testid="stMetricValue"] {
    font-variant-numeric: tabular-nums !important;
    font-weight: 700 !important;
}

/* ── Polished Tabs ────────────────────────────────────────────────────────── */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.35rem !important;
    border-bottom: 2px solid rgba(148, 163, 184, 0.28) !important;
    padding-bottom: 0 !important;
}
.stTabs [data-baseweb="tab"] {
    background: rgba(37, 99, 235, 0.05) !important;
    border-radius: 8px 8px 0 0 !important;
    padding: 0.48rem 0.95rem !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
    border: 1px solid rgba(148, 163, 184, 0.25) !important;
    border-bottom: none !important;
    transition: all 0.15s ease !important;
}
.stTabs [data-baseweb="tab"]:hover {
    background: rgba(37, 99, 235, 0.12) !important;
    color: #2563eb !important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] {
    background: linear-gradient(180deg, rgba(37, 99, 235, 0.15) 0%, rgba(37, 99, 235, 0.04) 100%) !important;
    color: #2563eb !important;
    border-top: 3px solid #2563eb !important;
    border-color: rgba(37, 99, 235, 0.35) !important;
}
.stTabs [data-baseweb="tab-highlight"] {
    display: none !important;
}

/* ── Buttons, Containers & DataFrames ─────────────────────────────────────── */
section[data-testid="stMain"] .stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #1d4ed8 0%, #2563eb 100%) !important;
    border: none !important;
    font-weight: 600 !important;
    box-shadow: 0 3px 10px rgba(29, 78, 216, 0.24) !important;
}
section[data-testid="stMain"] .stButton > button[kind="primary"]:hover {
    filter: brightness(1.06);
    transform: translateY(-1px);
}
.stDataFrame {
    border-radius: 10px !important;
    overflow: hidden !important;
}
</style>
"""


def inject_global_theme() -> None:
    """Inject the dual-mode UI theme stylesheet into the active Streamlit page."""
    st.markdown(GLOBAL_UI_CSS, unsafe_allow_html=True)


def render_sidebar_brand(db_backend: str) -> None:
    """Render sidebar branding header and active database indicator pill."""
    st.markdown(
        """
        <div class="guru-sidebar-brand">
            <div class="brand-top">
                <span style="font-size:1.35rem;line-height:1;">📈</span>
                <p class="brand-title">GURU Smart Stock App</p>
            </div>
            <p class="brand-sub">NSE MCP · NSE Quote · Screener.in</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if db_backend == "PostgreSQL":
        st.markdown(
            '<div class="guru-status-pill pg">● Cloud PostgreSQL Active</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="guru-status-pill sqlite">● Local SQLite Mode</div>',
            unsafe_allow_html=True,
        )


def render_hero_banner(
    title: str,
    subtitle: str,
    badges: Iterable[str],
    category: str = "TECH",
    theme: str = "theme-tech",
) -> None:
    """Render a full-width gradient hero banner for the active strategy/portfolio page."""
    pills_html = "".join(f'<span class="guru-hero-pill">{b}</span>' for b in badges)
    st.markdown(
        f"""
        <div class="guru-hero-banner {theme}">
            <div>
                <div class="hero-crumb">GURU Smart Stock Platform · {category}</div>
                <div class="hero-title">{title}</div>
                <div class="hero-sub">{subtitle}</div>
            </div>
            <div class="guru-hero-badges">{pills_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _signal_cell_style(val: object) -> str:
    txt = str(val or "").strip().lower()
    if not txt or txt in ("none", "—", "n/a"):
        return "color: #64748b;"
    positive_tokens = (
        "green",
        "bullish",
        "strong buy",
        "buy",
        "breakout",
        "crossed above",
        "above all",
        "above",
        "oversold",
        "discount",
        "nearly crossing",
        "just above",
    )
    negative_tokens = (
        "red",
        "bearish",
        "strong sell",
        "sell",
        "exit low",
        "below",
        "not buy",
        "overbought",
        "premium",
        "not above",
    )
    if txt in ("near discount", "equilibrium", "hold / watch", "neutral"):
        return "background-color: rgba(217, 119, 6, 0.14); color: #b45309; font-weight: 600;"
    if any(tok in txt for tok in negative_tokens):
        return "background-color: rgba(220, 38, 38, 0.14); color: #dc2626; font-weight: 700;"
    if any(tok in txt for tok in positive_tokens):
        return "background-color: rgba(5, 150, 105, 0.16); color: #059669; font-weight: 700;"
    if txt == "true":
        return "background-color: rgba(5, 150, 105, 0.16); color: #059669; font-weight: 700;"
    return ""


def _pct_cell_style(val: object) -> str:
    if isinstance(val, bool):
        return ""
    s = str(val or "").replace("%", "").replace("+", "").strip()
    try:
        num = float(s)
    except (TypeError, ValueError):
        return ""
    if num > 0:
        return "color: #059669; font-weight: 600;"
    if num < 0:
        return "color: #dc2626; font-weight: 600;"
    return ""


def _srtv_cell_style(val: object) -> str:
    try:
        num = float(str(val))
    except (TypeError, ValueError):
        return ""
    if num < 1.0:
        return "background-color: rgba(5, 150, 105, 0.16); color: #059669; font-weight: 700;"
    if num > 1.20:
        return "background-color: rgba(220, 38, 38, 0.14); color: #dc2626; font-weight: 700;"
    return "color: #2563eb; font-weight: 600;"


def _ltvi_cell_style(val: object) -> str:
    try:
        num = float(str(val))
    except (TypeError, ValueError):
        return ""
    if num <= 35:
        return "background-color: rgba(5, 150, 105, 0.16); color: #059669; font-weight: 700;"
    if num >= 100:
        return "color: #dc2626; font-weight: 600;"
    return "color: #1d4ed8; font-weight: 600;"


def style_scanner_dataframe(df: pd.DataFrame):
    """Apply crisp color badges & numeric styling to scanner tables while preserving raw values."""
    if df is None or df.empty or len(df) > 600:
        return df

    clean_df = df.reset_index(drop=True)
    styler = clean_df.style

    signal_cols = [
        c
        for c in clean_df.columns
        if c.lower()
        in {
            "zone",
            "gtt_output",
            "signal",
            "alert",
            "guru_signal",
            "sig_7_22",
            "sig_all",
            "sig_e7",
            "fvg",
            "accumulate",
            "breakout",
            "buy_signal",
            "reached_discount",
            "any_match",
            "patterns",
        }
    ]
    if signal_cols:
        styler = styler.map(_signal_cell_style, subset=signal_cols)

    pct_cols = [
        c
        for c in clean_df.columns
        if any(
            k in c.lower()
            for k in (
                "pct_",
                "change %",
                "qtr profit var",
                "diff_3yr_pct",
                "diff_5yr_pct",
                "gap_e7",
            )
        )
    ]
    if pct_cols:
        styler = styler.map(_pct_cell_style, subset=pct_cols)

    for srtv_col in ("srtv", "SRTV"):
        if srtv_col in clean_df.columns:
            styler = styler.map(_srtv_cell_style, subset=[srtv_col])

    for ltvi_col in ("ltvi", "LTVI"):
        if ltvi_col in clean_df.columns:
            styler = styler.map(_ltvi_cell_style, subset=[ltvi_col])

    return styler
