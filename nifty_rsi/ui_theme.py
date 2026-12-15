"""Cohesive dual-mode (Light/Dark) theme CSS, gradient page banners, and table stylers."""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import pandas as pd
import streamlit as st

_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_UI_THEME_BUILD = "2026-12-15-v4"


@lru_cache(maxsize=32)
def _load_static_data_uri(filename: str) -> str:
    """Return a cached base64 data URI for a static asset, or empty string if absent."""
    path = _STATIC_DIR / filename
    if not path.is_file():
        return ""
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    raw = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{raw}"

GLOBAL_UI_CSS = """
<style>
/* ── Luminous Keyframe Animations ─────────────────────────────────────────── */
@keyframes guruBeaconPulse {
    0%, 100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.75); }
    50%      { transform: scale(1.18); box-shadow: 0 0 12px 5px rgba(52, 211, 153, 0.25); }
}
@keyframes guruSweep {
    0%   { transform: translateX(-120%) skewX(-18deg); }
    55%  { transform: translateX(220%) skewX(-18deg); }
    100% { transform: translateX(220%) skewX(-18deg); }
}
@keyframes guruAuraFloat {
    0%, 100% { box-shadow: 0 10px 30px rgba(29, 78, 216, 0.25), 0 0 22px rgba(56, 189, 248, 0.16); }
    50%      { box-shadow: 0 12px 36px rgba(16, 185, 129, 0.28), 0 0 30px rgba(124, 58, 237, 0.22); }
}

/* ── Typography & Smooth Layout ───────────────────────────────────────────── */
section[data-testid="stMain"] .block-container {
    padding-top: 1.05rem !important;
    padding-bottom: 2.5rem !important;
}

/* ── Sidebar Brand Card & Luminous Status Pill ────────────────────────────── */
.guru-sidebar-brand {
    position: relative;
    overflow: hidden;
    background: linear-gradient(135deg, #0f172a 0%, #1d4ed8 52%, #047857 100%);
    border-radius: 14px;
    padding: 0.9rem 1rem;
    margin-bottom: 0.55rem;
    color: #ffffff;
    border: 1px solid rgba(96, 165, 250, 0.45);
    animation: guruAuraFloat 7s ease-in-out infinite;
}
.guru-sidebar-brand::after {
    content: "";
    position: absolute;
    top: 0; left: 0; width: 45%; height: 100%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.16), transparent);
    animation: guruSweep 8s ease-in-out infinite;
    pointer-events: none;
}
.guru-sidebar-brand .brand-top {
    display: flex;
    align-items: center;
    gap: 0.62rem;
    position: relative;
    z-index: 1;
}
.guru-sidebar-brand .brand-title {
    font-size: 0.98rem;
    font-weight: 800;
    color: #ffffff;
    margin: 0;
    line-height: 1.2;
    text-shadow: 0 1px 8px rgba(0, 0, 0, 0.45);
}
.guru-sidebar-brand .brand-sub {
    font-size: 0.71rem;
    color: rgba(224, 242, 254, 0.9);
    margin: 0.2rem 0 0 0;
    letter-spacing: 0.03em;
}
.guru-status-pill {
    display: flex;
    align-items: center;
    gap: 0.48rem;
    padding: 0.44rem 0.76rem;
    border-radius: 10px;
    font-size: 0.77rem;
    font-weight: 700;
    margin-bottom: 0.48rem;
    transition: transform 0.18s ease, box-shadow 0.18s ease;
}
.guru-status-pill:hover {
    transform: translateY(-1px);
}
.guru-status-pill.pg {
    background: linear-gradient(90deg, rgba(5, 150, 105, 0.18), rgba(16, 185, 129, 0.08));
    color: #10b981;
    border: 1px solid rgba(16, 185, 129, 0.42);
    box-shadow: 0 0 14px rgba(16, 185, 129, 0.14);
}
.guru-status-pill.sqlite {
    background: linear-gradient(90deg, rgba(217, 119, 6, 0.18), rgba(245, 158, 11, 0.08));
    color: #f59e0b;
    border: 1px solid rgba(245, 158, 11, 0.42);
    box-shadow: 0 0 14px rgba(245, 158, 11, 0.14);
}
.guru-beacon-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #34d399;
    animation: guruBeaconPulse 2.1s infinite ease-in-out;
    margin-right: 6px;
    vertical-align: middle;
}

/* ── Illuminated Sidebar Navigation ───────────────────────────────────────── */
section[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stVerticalBlock"] {
    gap: 0.22rem !important;
}
section[data-testid="stSidebar"] .stButton > button {
    justify-content: flex-start !important;
    text-align: left !important;
    border-radius: 9px !important;
    padding: 0.44rem 0.78rem !important;
    font-size: 0.85rem !important;
    transition: all 0.2s cubic-bezier(0.22, 1, 0.36, 1) !important;
}
section[data-testid="stSidebar"] .stButton > button p {
    text-align: left !important;
    margin: 0 !important;
}
section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: linear-gradient(95deg, #1d4ed8 0%, #2563eb 55%, #0284c7 100%) !important;
    border: 1px solid rgba(125, 211, 252, 0.55) !important;
    color: #ffffff !important;
    font-weight: 700 !important;
    box-shadow: 0 4px 16px rgba(37, 99, 235, 0.38), 0 0 14px rgba(56, 189, 248, 0.25) !important;
}
section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]):hover {
    background: rgba(37, 99, 235, 0.14) !important;
    border-color: rgba(96, 165, 250, 0.55) !important;
    box-shadow: 0 0 12px rgba(59, 130, 246, 0.18) !important;
    transform: translateX(3px);
}

/* ── Illuminated Hero Page Banner ─────────────────────────────────────────── */
.guru-hero-banner {
    position: relative;
    border-radius: 18px;
    padding: 1.28rem 1.6rem;
    margin-bottom: 1.1rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 1rem;
    color: #ffffff;
    box-shadow: 0 14px 36px rgba(15, 23, 42, 0.28), 0 0 28px rgba(56, 189, 248, 0.18);
    border: 1px solid rgba(148, 163, 184, 0.28);
    background-size: cover;
    background-position: right center;
    background-repeat: no-repeat;
    overflow: hidden;
    transition: transform 0.25s ease, box-shadow 0.25s ease;
}
.guru-hero-banner:hover {
    box-shadow: 0 16px 40px rgba(15, 23, 42, 0.32), 0 0 34px rgba(56, 189, 248, 0.28);
}
.guru-hero-banner::after {
    content: "";
    position: absolute;
    top: 0; left: 0; width: 38%; height: 100%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.11), transparent);
    animation: guruSweep 9s ease-in-out infinite;
    pointer-events: none;
}
.guru-hero-banner > div {
    position: relative;
    z-index: 1;
}
.guru-hero-banner.theme-tech {
    background-color: #0b1630;
    border-color: rgba(96, 165, 250, 0.42);
    background-image: linear-gradient(105deg, rgba(11, 22, 48, 0.94) 0%, rgba(29, 78, 216, 0.72) 56%, rgba(15, 23, 42, 0.34) 100%);
}
.guru-hero-banner.theme-fundamental {
    background-color: #062b26;
    border-color: rgba(52, 211, 153, 0.42);
    background-image: linear-gradient(105deg, rgba(6, 43, 38, 0.94) 0%, rgba(4, 120, 87, 0.72) 56%, rgba(6, 78, 59, 0.32) 100%);
}
.guru-hero-banner.theme-guru {
    background-color: #16133d;
    border-color: rgba(167, 139, 250, 0.45);
    background-image: linear-gradient(105deg, rgba(22, 19, 61, 0.94) 0%, rgba(67, 56, 202, 0.74) 56%, rgba(30, 58, 138, 0.32) 100%);
}
.guru-hero-banner.theme-etf {
    background-color: #07292a;
    border-color: rgba(45, 212, 191, 0.45);
    background-image: linear-gradient(105deg, rgba(7, 41, 42, 0.94) 0%, rgba(15, 118, 110, 0.74) 56%, rgba(2, 132, 199, 0.32) 100%);
}
.guru-hero-banner.theme-portfolio {
    background-color: #141e18;
    border-color: rgba(251, 191, 36, 0.45);
    background-image: linear-gradient(105deg, rgba(15, 23, 42, 0.94) 0%, rgba(20, 83, 45, 0.78) 54%, rgba(180, 83, 9, 0.36) 100%);
}
.guru-hero-banner.theme-cool {
    background-color: #06182c;
    border-color: rgba(34, 211, 238, 0.48);
    background-image: linear-gradient(105deg, rgba(6, 24, 44, 0.95) 0%, rgba(14, 116, 144, 0.76) 54%, rgba(16, 185, 129, 0.34) 100%);
}
.cool-concept-strip {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 0.72rem;
    margin: 0.45rem 0 0.85rem 0;
}
.cool-concept-card {
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.92) 0%, rgba(14, 116, 144, 0.34) 100%);
    border: 1px solid rgba(56, 189, 248, 0.38);
    border-radius: 14px;
    padding: 0.78rem 0.95rem;
    color: #f8fafc;
    box-shadow: 0 6px 20px rgba(8, 47, 73, 0.22);
}
.cool-concept-card .cc-label {
    font-size: 0.69rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #7dd3fc;
    font-weight: 800;
    margin-bottom: 0.2rem;
}
.cool-concept-card .cc-title {
    font-size: 0.95rem;
    font-weight: 800;
    color: #ffffff;
    margin-bottom: 0.18rem;
}
.cool-concept-card .cc-desc {
    font-size: 0.75rem;
    color: rgba(226, 232, 240, 0.88);
    line-height: 1.35;
}
.cool-pick-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(205px, 1fr));
    gap: 0.7rem;
    margin: 0.35rem 0 0.9rem 0;
}
.cool-pick-card {
    background: linear-gradient(145deg, rgba(6, 78, 59, 0.92) 0%, rgba(15, 23, 42, 0.95) 100%);
    border: 1px solid rgba(52, 211, 153, 0.52);
    border-radius: 14px;
    padding: 0.72rem 0.9rem;
    color: #ffffff;
    box-shadow: 0 6px 18px rgba(5, 150, 105, 0.22);
}
.cool-pick-card .pk-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.4rem;
}
.cool-pick-card .pk-sym {
    font-size: 0.98rem;
    font-weight: 800;
    color: #ecfdf5;
}
.cool-pick-card .pk-diff {
    font-size: 0.76rem;
    font-weight: 800;
    color: #34d399;
    background: rgba(16, 185, 129, 0.16);
    border: 1px solid rgba(52, 211, 153, 0.4);
    padding: 0.1rem 0.45rem;
    border-radius: 999px;
}
.cool-pick-card .pk-meta {
    font-size: 0.74rem;
    color: rgba(209, 250, 229, 0.88);
    margin-top: 0.28rem;
    line-height: 1.4;
}
.guru-hero-banner .hero-crumb {
    font-size: 0.73rem;
    text-transform: uppercase;
    letter-spacing: 0.09em;
    color: rgba(186, 230, 253, 0.92);
    font-weight: 700;
    margin-bottom: 0.2rem;
    display: flex;
    align-items: center;
}
.guru-hero-banner .hero-title {
    font-size: 1.44rem;
    font-weight: 800;
    color: #ffffff;
    margin: 0;
    line-height: 1.2;
    text-shadow: 0 2px 12px rgba(0, 0, 0, 0.45);
}
.guru-hero-banner .hero-sub {
    font-size: 0.84rem;
    color: rgba(241, 245, 249, 0.92);
    margin: 0.3rem 0 0 0;
}
.guru-hero-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
}
.guru-hero-pill {
    background: rgba(15, 23, 42, 0.46);
    backdrop-filter: blur(8px);
    border: 1px solid rgba(186, 230, 253, 0.38);
    box-shadow: 0 0 12px rgba(56, 189, 248, 0.22);
    color: #ffffff;
    padding: 0.26rem 0.72rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 700;
    white-space: nowrap;
    transition: transform 0.16s ease, box-shadow 0.16s ease;
}
.guru-hero-pill:hover {
    transform: translateY(-1px);
    box-shadow: 0 0 18px rgba(56, 189, 248, 0.48);
}

/* ── Illuminated Interactive Metric Cards ─────────────────────────────────── */
div[data-testid="stMetric"] {
    border-radius: 12px !important;
    border-top: 3px solid #2563eb !important;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(37, 99, 235, 0.06) !important;
    padding: 0.8rem 1rem !important;
    transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.2s ease !important;
}
div[data-testid="stMetric"]:hover {
    transform: translateY(-3px);
    box-shadow: 0 10px 26px rgba(37, 99, 235, 0.22), 0 0 16px rgba(59, 130, 246, 0.18) !important;
}
div[data-testid="stColumn"]:nth-child(4n+2) div[data-testid="stMetric"] {
    border-top-color: #10b981 !important;
}
div[data-testid="stColumn"]:nth-child(4n+2) div[data-testid="stMetric"]:hover {
    box-shadow: 0 10px 26px rgba(16, 185, 129, 0.22), 0 0 16px rgba(52, 211, 153, 0.2) !important;
}
div[data-testid="stColumn"]:nth-child(4n+3) div[data-testid="stMetric"] {
    border-top-color: #8b5cf6 !important;
}
div[data-testid="stColumn"]:nth-child(4n+3) div[data-testid="stMetric"]:hover {
    box-shadow: 0 10px 26px rgba(139, 92, 246, 0.24), 0 0 16px rgba(167, 139, 250, 0.22) !important;
}
div[data-testid="stColumn"]:nth-child(4n+4) div[data-testid="stMetric"] {
    border-top-color: #f59e0b !important;
}
div[data-testid="stColumn"]:nth-child(4n+4) div[data-testid="stMetric"]:hover {
    box-shadow: 0 10px 26px rgba(245, 158, 11, 0.24), 0 0 16px rgba(251, 191, 36, 0.22) !important;
}
div[data-testid="stMetricValue"] {
    font-variant-numeric: tabular-nums !important;
    font-weight: 800 !important;
}

/* ── Illuminated Tabs, Expanders & Interactive Controls ───────────────────── */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.4rem !important;
    border-bottom: 2px solid rgba(96, 165, 250, 0.28) !important;
    padding-bottom: 0 !important;
}
.stTabs [data-baseweb="tab"] {
    background: rgba(37, 99, 235, 0.06) !important;
    border-radius: 10px 10px 0 0 !important;
    padding: 0.5rem 1rem !important;
    font-weight: 600 !important;
    font-size: 0.85rem !important;
    border: 1px solid rgba(148, 163, 184, 0.24) !important;
    border-bottom: none !important;
    transition: all 0.18s ease !important;
}
.stTabs [data-baseweb="tab"]:hover {
    background: rgba(37, 99, 235, 0.14) !important;
    color: #3b82f6 !important;
    box-shadow: 0 -2px 12px rgba(59, 130, 246, 0.16) !important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] {
    background: linear-gradient(180deg, rgba(37, 99, 235, 0.22) 0%, rgba(37, 99, 235, 0.05) 100%) !important;
    color: #2563eb !important;
    border-top: 3px solid #38bdf8 !important;
    border-color: rgba(56, 189, 248, 0.45) !important;
    box-shadow: 0 -4px 16px rgba(56, 189, 248, 0.22) !important;
}
.stTabs [data-baseweb="tab-highlight"] {
    display: none !important;
}

/* ── Illuminated Primary Buttons, Containers & DataFrames ─────────────────── */
section[data-testid="stMain"] .stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #1d4ed8 0%, #2563eb 55%, #0284c7 100%) !important;
    border: 1px solid rgba(125, 211, 252, 0.45) !important;
    font-weight: 700 !important;
    box-shadow: 0 4px 16px rgba(29, 78, 216, 0.34), 0 0 12px rgba(56, 189, 248, 0.22) !important;
    transition: all 0.18s ease !important;
}
section[data-testid="stMain"] .stButton > button[kind="primary"]:hover {
    filter: brightness(1.09);
    transform: translateY(-2px);
    box-shadow: 0 8px 24px rgba(37, 99, 235, 0.45), 0 0 22px rgba(56, 189, 248, 0.38) !important;
}
section[data-testid="stMain"] [data-testid="stExpander"] {
    border-radius: 12px !important;
    transition: box-shadow 0.2s ease, border-color 0.2s ease !important;
}
section[data-testid="stMain"] [data-testid="stExpander"]:hover {
    box-shadow: 0 6px 20px rgba(37, 99, 235, 0.10) !important;
}
.stDataFrame {
    border-radius: 12px !important;
    overflow: hidden !important;
    box-shadow: 0 4px 18px rgba(15, 23, 42, 0.08) !important;
}
</style>
"""


def inject_global_theme() -> None:
    """Inject the dual-mode UI theme stylesheet into the active Streamlit page."""
    st.markdown(GLOBAL_UI_CSS, unsafe_allow_html=True)
    # Default miniature Nano Banana jewel icons beside every tab label across the app
    strat_uri = _load_static_data_uri("icon_strategy.jpg")
    hold_uri = _load_static_data_uri("icon_holdings.jpg")
    if strat_uri or hold_uri:
        s_bg = strat_uri or hold_uri
        h_bg = hold_uri or strat_uri
        tab_css = (
            "<style>"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]{'
            "display:inline-flex !important;align-items:center !important;gap:0.42rem !important;"
            "}"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]::before{'
            'content:"";display:inline-block;width:20px;height:20px;min-width:20px;'
            "border-radius:6px;background-size:cover;background-position:center;"
            "box-shadow:0 2px 6px rgba(15,23,42,0.35),0 0 8px rgba(56,189,248,0.28);"
            f"background-image:url('{s_bg}');"
            "}"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]:nth-of-type(even)::before{'
            f"background-image:url('{h_bg}');"
            "}"
            "</style>"
        )
        st.markdown(tab_css, unsafe_allow_html=True)


def inject_view_tab_icons(view_key: str) -> None:
    """Customize miniature tab jewel icons to match the active section/strategy."""
    cool_uri = _load_static_data_uri("icon_cool.jpg")
    fund_uri = _load_static_data_uri("icon_fundamental.jpg")
    rsi_uri = _load_static_data_uri("icon_rsi.jpg")
    hold_uri = _load_static_data_uri("icon_holdings.jpg")
    strat_uri = _load_static_data_uri("icon_strategy.jpg")

    odd_uri = strat_uri
    even_uri = hold_uri or strat_uri
    if view_key == "cool_cool" and cool_uri:
        odd_uri = cool_uri
    elif view_key in ("fundamental_scanner", "ltha", "valuation_stocks", "guru_smart_business", "base_price_screener") and fund_uri:
        odd_uri = fund_uri
    elif view_key in ("nifty50", "niftynext50", "niftylargecap250", "rsi_screener") and (rsi_uri or strat_uri):
        odd_uri = rsi_uri or strat_uri
    elif view_key in ("my_holdings", "firstok_holdings", "definedge_holdings", "dhan_holdings", "zerodha_holdings", "paiso_ka_jungle") and hold_uri:
        odd_uri = hold_uri
        even_uri = hold_uri

    if view_key in ("bullish_candle", "heikin_ashi") and strat_uri and hold_uri:
        css = (
            "<style>"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]::before{'
            f"background-image:url('{hold_uri}') !important;"
            "}"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]:first-of-type::before{'
            f"background-image:url('{strat_uri}') !important;"
            "}"
            "</style>"
        )
        st.markdown(css, unsafe_allow_html=True)
        return

    if odd_uri:
        css = (
            "<style>"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]:nth-of-type(odd)::before{'
            f"background-image:url('{odd_uri}') !important;"
            "}"
            'section[data-testid="stMain"] .stTabs [data-baseweb="tab"]:nth-of-type(even)::before{'
            f"background-image:url('{even_uri}') !important;"
            "}"
            "</style>"
        )
        st.markdown(css, unsafe_allow_html=True)


def render_section_emblem_header(
    title: str,
    subtitle: str = "",
    icon_file: str = "icon_strategy.jpg",
) -> None:
    """Render a compact zero-indent section header with a glowing Nano Banana 3 mini-emblem."""
    uri = _load_static_data_uri(icon_file) or _load_static_data_uri("brand_emblem.jpg")
    img = (
        f'<img src="{uri}" alt="" style="width:32px;height:32px;border-radius:9px;'
        'object-fit:cover;box-shadow:0 3px 10px rgba(37,99,235,0.28);flex-shrink:0;" />'
        if uri
        else ""
    )
    sub_html = (
        f'<div style="font-size:0.78rem;color:#64748b;margin-top:1px;">{subtitle}</div>'
        if subtitle
        else ""
    )
    html = (
        '<div style="display:flex;align-items:center;gap:0.6rem;margin:0.15rem 0 0.55rem 0;">'
        f"{img}"
        f'<div><div style="font-size:1.06rem;font-weight:800;line-height:1.2;">{title}</div>{sub_html}</div>'
        "</div>"
    )
    st.markdown(html, unsafe_allow_html=True)


def render_sidebar_brand(db_backend: str) -> None:
    """Render sidebar branding header with Gemini emblem and database status pill."""
    emblem_uri = _load_static_data_uri("brand_emblem.jpg")
    icon_html = (
        f'<img src="{emblem_uri}" alt="GURU emblem" '
        'style="width:42px;height:42px;border-radius:50%;object-fit:cover;'
        'border:1.5px solid rgba(251,191,36,0.75);box-shadow:0 2px 10px rgba(0,0,0,0.35);flex-shrink:0;" />'
        if emblem_uri
        else '<span style="font-size:1.45rem;line-height:1;">📈</span>'
    )
    st.markdown(
        f"""
        <div class="guru-sidebar-brand">
            <div class="brand-top">
                {icon_html}
                <div>
                    <p class="brand-title">GURU Smart Stock App</p>
                    <p class="brand-sub">NSE MCP · NSE Quote · Screener.in</p>
                </div>
            </div>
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


_HERO_IMAGE_BY_THEME = {
    "theme-tech": "hero_strategies.jpg",
    "theme-guru": "hero_quant.jpg",
    "theme-fundamental": "hero_fundamentals.jpg",
    "theme-etf": "hero_etf.jpg",
    "theme-portfolio": "hero_holdings.jpg",
    "theme-login": "hero_login.jpg",
    "theme-cool": "hero_cool_cool.jpg",
}


def _resolve_art_uri(theme: str) -> str:
    preferred = _HERO_IMAGE_BY_THEME.get(theme, "hero_strategies.jpg")
    uri = _load_static_data_uri(preferred)
    if uri:
        return uri
    return _load_static_data_uri("hero_strategies.jpg")


def render_hero_banner(
    title: str,
    subtitle: str,
    badges: Iterable[str],
    category: str = "TECH",
    theme: str = "theme-tech",
) -> None:
    """Render an illuminated gradient + custom Nano Banana artwork hero banner."""
    pills_html = "".join(f'<span class="guru-hero-pill">{b}</span>' for b in badges)
    art_uri = _resolve_art_uri(theme)
    bg_override = ""
    if art_uri:
        overlays = {
            "theme-tech": "linear-gradient(100deg, rgba(11,22,48,0.95) 0%, rgba(23,37,84,0.78) 50%, rgba(15,23,42,0.28) 100%)",
            "theme-guru": "linear-gradient(100deg, rgba(18,16,52,0.95) 0%, rgba(55,48,163,0.76) 50%, rgba(15,23,42,0.24) 100%)",
            "theme-fundamental": "linear-gradient(100deg, rgba(6,43,38,0.95) 0%, rgba(6,95,70,0.76) 50%, rgba(6,78,59,0.26) 100%)",
            "theme-etf": "linear-gradient(100deg, rgba(4,47,46,0.95) 0%, rgba(15,118,110,0.74) 50%, rgba(6,78,59,0.24) 100%)",
            "theme-portfolio": "linear-gradient(100deg, rgba(15,23,42,0.95) 0%, rgba(20,83,45,0.78) 50%, rgba(20,83,45,0.24) 100%)",
            "theme-login": "linear-gradient(100deg, rgba(5,8,20,0.95) 0%, rgba(15,23,42,0.75) 50%, rgba(30,58,138,0.25) 100%)",
            "theme-cool": "linear-gradient(100deg, rgba(4,19,38,0.95) 0%, rgba(14,116,144,0.74) 52%, rgba(5,150,105,0.22) 100%)",
        }
        ov = overlays.get(theme, overlays["theme-tech"])
        bg_override = (
            f"background-image:{ov},url('{art_uri}');"
            "background-size:cover;background-position:right center;"
        )

    st.markdown(
        f"""
        <div class="guru-hero-banner {theme}" style="{bg_override}">
            <div style="max-width:66%;min-width:240px;">
                <div class="hero-crumb"><span class="guru-beacon-dot"></span>GURU Smart Stock Platform · {category}</div>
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
        "bull phase",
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
        "bear phase",
        "bearish",
        "strong sell",
        "sell",
        "avoid",
        "exit low",
        "below",
        "not buy",
        "overbought",
        "premium",
        "not above",
    )
    if txt in ("near discount", "equilibrium", "hold / watch", "neutral", "short history"):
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
        return "background-color: rgba(16, 185, 129, 0.12); color: #059669; font-weight: 700;"
    if num < 0:
        return "background-color: rgba(239, 68, 68, 0.12); color: #dc2626; font-weight: 700;"
    return "color: #64748b; font-weight: 600;"


def _gold_pct_low_style(val: object) -> str:
    try:
        float(str(val).replace("%", "").replace("+", "").strip())
    except (TypeError, ValueError):
        return ""
    return "background-color: rgba(250, 204, 21, 0.28); color: #b45309; font-weight: 800;"


def _price_highlight_style(val: object) -> str:
    try:
        float(str(val))
    except (TypeError, ValueError):
        return ""
    return "background-color: rgba(37, 99, 235, 0.09); color: #1d4ed8; font-weight: 800;"


def _low_accent_style(val: object) -> str:
    s = str(val or "").strip()
    if not s or s in ("—", "None", "nan", "NaT"):
        return ""
    return "color: #059669; font-weight: 700;"


def _high_accent_style(val: object) -> str:
    s = str(val or "").strip()
    if not s or s in ("—", "None", "nan", "NaT"):
        return ""
    return "color: #7c3aed; font-weight: 700;"


def _pwh_accent_style(val: object) -> str:
    s = str(val or "").strip()
    if not s or s in ("—", "None", "nan", "NaT"):
        return ""
    return "color: #0284c7; font-weight: 700;"


def _rsi_cell_style(val: object) -> str:
    try:
        num = float(str(val))
    except (TypeError, ValueError):
        return ""
    if num <= 30:
        return "background-color: rgba(16, 185, 129, 0.18); color: #059669; font-weight: 800;"
    if num >= 70:
        return "background-color: rgba(239, 68, 68, 0.18); color: #dc2626; font-weight: 800;"
    return "color: #d97706; font-weight: 700;"


def _srtv_cell_style(val: object) -> str:
    try:
        num = float(str(val))
    except (TypeError, ValueError):
        return ""
    if num < 1.0:
        return "background-color: rgba(5, 150, 105, 0.18); color: #059669; font-weight: 800;"
    if num > 1.20:
        return "background-color: rgba(220, 38, 38, 0.16); color: #dc2626; font-weight: 800;"
    return "color: #2563eb; font-weight: 700;"


def _ltvi_cell_style(val: object) -> str:
    try:
        num = float(str(val))
    except (TypeError, ValueError):
        return ""
    if num <= 35:
        return "background-color: rgba(5, 150, 105, 0.18); color: #059669; font-weight: 800;"
    if num >= 100:
        return "color: #dc2626; font-weight: 700;"
    return "color: #1d4ed8; font-weight: 700;"


def _dma_cell_style(val: object) -> str:
    try:
        float(str(val))
    except (TypeError, ValueError):
        return ""
    return "color: #0369a1; font-weight: 700;"


def _yet_to_come_style(val: object) -> str:
    s = str(val or "").strip()
    if "day" in s.lower():
        return "background-color: rgba(245, 158, 11, 0.20); color: #b45309; font-weight: 800;"
    return "color: #64748b;"


def style_scanner_dataframe(df: pd.DataFrame):
    """Apply crisp color badges & numeric illumination to scanner tables while preserving raw values."""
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
            "output",
            "car_rating",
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

    gold_low_cols = [
        c
        for c in clean_df.columns
        if c.lower() in {"pct_above_52w_low", "pct_vs_low", "% above 52w low"}
    ]
    if gold_low_cols:
        styler = styler.map(_gold_pct_low_style, subset=gold_low_cols)

    pct_cols = [
        c
        for c in clean_df.columns
        if c not in gold_low_cols
        and any(
            k in c.lower()
            for k in (
                "pct_",
                "change %",
                "% from",
                "diff_from_200_dma",
                "qtr profit var",
                "diff_3yr_pct",
                "diff_5yr_pct",
                "gap_e7",
            )
        )
    ]
    if pct_cols:
        styler = styler.map(_pct_cell_style, subset=pct_cols)

    price_cols = [
        c
        for c in clean_df.columns
        if c.lower() in {"current_price", "cmp", "current price", "current price (₹)"}
    ]
    if price_cols:
        styler = styler.map(_price_highlight_style, subset=price_cols)

    low_cols = [
        c
        for c in clean_df.columns
        if c.lower() in {"week52_low", "52w low (₹)", "week52_low_date", "52w low date"}
    ]
    if low_cols:
        styler = styler.map(_low_accent_style, subset=low_cols)

    high_cols = [
        c
        for c in clean_df.columns
        if c.lower() in {"week52_high", "52w high (₹)", "week52_high_date", "52w high date"}
    ]
    if high_cols:
        styler = styler.map(_high_accent_style, subset=high_cols)

    pwh_cols = [
        c
        for c in clean_df.columns
        if c.lower() in {"prev_week_high", "prev_week_high_date", "prev_week_high_rounded"}
    ]
    if pwh_cols:
        styler = styler.map(_pwh_accent_style, subset=pwh_cols)

    for rsi_col in ("rsi", "RSI"):
        if rsi_col in clean_df.columns:
            styler = styler.map(_rsi_cell_style, subset=[rsi_col])

    for srtv_col in ("srtv", "SRTV"):
        if srtv_col in clean_df.columns:
            styler = styler.map(_srtv_cell_style, subset=[srtv_col])

    for ltvi_col in ("ltvi", "LTVI"):
        if ltvi_col in clean_df.columns:
            styler = styler.map(_ltvi_cell_style, subset=[ltvi_col])

    dma_cols = [c for c in clean_df.columns if c.lower() in {"dma50", "dma100", "dma200"}]
    if dma_cols:
        styler = styler.map(_dma_cell_style, subset=dma_cols)

    if "yet_to_come_in" in clean_df.columns:
        styler = styler.map(_yet_to_come_style, subset=["yet_to_come_in"])

    if "car_buy_price" in clean_df.columns:
        styler = styler.map(_low_accent_style, subset=["car_buy_price"])

    return styler


def render_rsi_pulse_charts(df: pd.DataFrame, key_prefix: str) -> None:
    """Render interactive Market Pulse ECharts analytics (RSI distribution & leaders)."""
    if df is None or df.empty or "RSI" not in df.columns or "symbol" not in df.columns:
        return
    work = df.copy()
    work["RSI"] = pd.to_numeric(work["RSI"], errors="coerce")
    work = work.dropna(subset=["RSI"]).reset_index(drop=True)
    if len(work) < 2:
        return

    with st.expander("✨ Market Pulse Visuals (Interactive RSI & Zone Radar)", expanded=False):
        c1, c2 = st.columns([1.45, 1])
        top_rsi = work.nsmallest(min(15, len(work)), "RSI")[["symbol", "RSI"]].copy()
        top_rsi["symbol"] = top_rsi["symbol"].astype(str)
        with c1:
            st.echarts_chart(
                {
                    "title": {"text": "Lowest RSI Leaders (Oversold Watch)", "left": "left", "textStyle": {"fontSize": 13}},
                    "tooltip": {"trigger": "axis"},
                    "dataset": {"source": top_rsi},
                    "xAxis": {"type": "category", "axisLabel": {"rotate": 30}},
                    "yAxis": {"type": "value", "min": 0, "max": 100},
                    "dataZoom": [{"type": "inside"}],
                    "series": [
                        {
                            "name": "RSI (14)",
                            "type": "bar",
                            "encode": {"x": "symbol", "y": "RSI"},
                            "markLine": {
                                "silent": True,
                                "data": [{"yAxis": 30, "name": "Oversold"}, {"yAxis": 70, "name": "Overbought"}],
                            },
                        }
                    ],
                },
                height=280,
                key=f"rsi_pulse_bar_{key_prefix}",
                alt="Lowest RSI stocks ranked ascending with 30 and 70 thresholds",
            )

        oversold = int((work["RSI"] <= 30).sum())
        overbought = int((work["RSI"] >= 70).sum())
        neutral = int(len(work) - oversold - overbought)
        zone_df = pd.DataFrame(
            [
                {"zone": "Oversold (<=30)", "count": oversold},
                {"zone": "Neutral (30-70)", "count": neutral},
                {"zone": "Overbought (>=70)", "count": overbought},
            ]
        )
        zone_df = zone_df[zone_df["count"] > 0].reset_index(drop=True)
        with c2:
            st.echarts_chart(
                {
                    "title": {"text": "RSI Zone Split", "left": "center", "textStyle": {"fontSize": 13}},
                    "tooltip": {"trigger": "item"},
                    "legend": {"bottom": 0},
                    "dataset": {"source": zone_df},
                    "series": [
                        {
                            "name": "RSI Zone",
                            "type": "pie",
                            "radius": ["42%", "70%"],
                            "encode": {"itemName": "zone", "value": "count"},
                            "label": {"formatter": "{b}: {c} ({d}%)"},
                        }
                    ],
                },
                height=280,
                key=f"rsi_zone_pie_{key_prefix}",
                alt="Distribution of scanned stocks across Oversold, Neutral, and Overbought RSI zones",
            )


def render_portfolio_charts(per_symbol: dict[str, dict[str, object]], key_prefix: str) -> None:
    """Render interactive Base Investment vs Current Value & Weight charts for Holdings."""
    open_items = [
        v for v in per_symbol.values()
        if float(v.get("net_qty") or 0) > 1e-9 or float(v.get("booked_proceeds") or 0) > 0
    ]
    if not open_items:
        return

    rows = []
    for v in open_items[:20]:
        sym = str(v["symbol"])
        base_c = round(float(v.get("buy_cost") or 0.0), 2)
        cur_v = round(float(v["current_value"]) if v.get("current_value") is not None else base_c, 2)
        booked = round(float(v.get("booked_proceeds") or 0.0), 2)
        rows.append(
            {
                "Symbol": sym,
                "Base Investment": base_c,
                "Current Value": cur_v,
                "Booked Proceeds": booked,
            }
        )
    df_port = pd.DataFrame(rows)
    if df_port.empty:
        return

    with st.expander("✨ Interactive Portfolio Capital & Profit Allocation", expanded=False):
        c1, c2 = st.columns([1.45, 1])
        with c1:
            st.echarts_chart(
                {
                    "title": {"text": "Locked Base vs Current Value & Booked Proceeds", "textStyle": {"fontSize": 13}},
                    "tooltip": {"trigger": "axis"},
                    "legend": {"bottom": 0},
                    "dataset": {"source": df_port},
                    "xAxis": {"type": "category", "axisLabel": {"rotate": 25}},
                    "yAxis": {"type": "value"},
                    "series": [
                        {"type": "bar", "name": "Base Investment", "encode": {"x": "Symbol", "y": "Base Investment"}},
                        {"type": "bar", "name": "Current Value", "encode": {"x": "Symbol", "y": "Current Value"}},
                        {"type": "bar", "name": "Booked Proceeds", "encode": {"x": "Symbol", "y": "Booked Proceeds"}},
                    ],
                },
                height=290,
                key=f"port_bar_{key_prefix}",
                alt="Comparison of locked base investment, live current value, and booked proceeds per symbol",
            )
        alloc_df = df_port[df_port["Base Investment"] > 0][["Symbol", "Base Investment"]].copy()
        with c2:
            if not alloc_df.empty:
                st.echarts_chart(
                    {
                        "title": {"text": "Capital Weight by Symbol", "left": "center", "textStyle": {"fontSize": 13}},
                        "tooltip": {"trigger": "item"},
                        "legend": {"bottom": 0},
                        "dataset": {"source": alloc_df},
                        "series": [
                            {
                                "name": "Base Investment",
                                "type": "pie",
                                "radius": ["42%", "70%"],
                                "encode": {"itemName": "Symbol", "value": "Base Investment"},
                                "label": {"formatter": "{b}: {d}%"},
                            }
                        ],
                    },
                    height=290,
                    key=f"port_pie_{key_prefix}",
                    alt="Portfolio base investment share across open symbols",
                )


def render_fundamental_charts(df_filtered: pd.DataFrame, key_prefix: str = "fund") -> None:
    """Render interactive LTVI vs ROCE scatter and Top Value bar charts."""
    if df_filtered is None or df_filtered.empty or len(df_filtered) < 2:
        return
    if "Symbol" not in df_filtered.columns or "LTVI" not in df_filtered.columns:
        return

    work = df_filtered.copy()
    work["LTVI"] = pd.to_numeric(work["LTVI"], errors="coerce")
    if "ROCE %" in work.columns:
        work["ROCE %"] = pd.to_numeric(work["ROCE %"], errors="coerce")
    valid_ltvi = work.dropna(subset=["LTVI"]).reset_index(drop=True)
    if len(valid_ltvi) < 2:
        return

    with st.expander("✨ Valuation & Quality Interactive Visuals (LTVI vs ROCE)", expanded=False):
        c1, c2 = st.columns(2)
        scatter_df = valid_ltvi.dropna(subset=["ROCE %"])[["Symbol", "LTVI", "ROCE %"]].copy() if "ROCE %" in valid_ltvi else pd.DataFrame()
        with c1:
            if len(scatter_df) >= 2:
                scatter_df["Symbol"] = scatter_df["Symbol"].astype(str)
                st.echarts_chart(
                    {
                        "title": {"text": "Quality vs Value Matrix (LTVI vs ROCE %)", "textStyle": {"fontSize": 13}},
                        "tooltip": {"trigger": "item"},
                        "dataset": {"source": scatter_df},
                        "xAxis": {"type": "value", "name": "LTVI"},
                        "yAxis": {"type": "value", "name": "ROCE %"},
                        "dataZoom": [{"type": "inside"}],
                        "series": [
                            {
                                "name": "Stocks",
                                "type": "scatter",
                                "symbolSize": 12,
                                "encode": {"x": "LTVI", "y": "ROCE %", "tooltip": ["Symbol", "LTVI", "ROCE %"]},
                                "markLine": {
                                    "silent": True,
                                    "data": [{"xAxis": 40}, {"yAxis": 15}],
                                },
                            }
                        ],
                    },
                    height=290,
                    key=f"{key_prefix}_scatter",
                    alt="Scatter plot comparing stock LTVI valuation ratio against ROCE profitability",
                )
            else:
                st.caption("Need >=2 symbols with both LTVI and ROCE % for scatter matrix.")

        top_val = valid_ltvi.nsmallest(min(12, len(valid_ltvi)), "LTVI")[["Symbol", "LTVI"]].copy()
        top_val["Symbol"] = top_val["Symbol"].astype(str)
        with c2:
            st.echarts_chart(
                {
                    "title": {"text": "Top Attractive LTVI (Lower = Better Value)", "textStyle": {"fontSize": 13}},
                    "tooltip": {"trigger": "axis"},
                    "dataset": {"source": top_val},
                    "xAxis": {"type": "category", "axisLabel": {"rotate": 30}},
                    "yAxis": {"type": "value"},
                    "series": [
                        {
                            "name": "LTVI",
                            "type": "bar",
                            "encode": {"x": "Symbol", "y": "LTVI"},
                            "markLine": {"silent": True, "data": [{"yAxis": 35}]},
                        }
                    ],
                },
                height=290,
                key=f"{key_prefix}_ltvi_bar",
                alt="Lowest LTVI stocks ranked from deepest value upward",
            )


def render_strategy_pulse_charts(df_show: pd.DataFrame, scan_key: str, title: str) -> None:
    """Dynamically render interactive Zone/Signal Donut + Top Metric Bar for GURU scanners."""
    if scan_key == "cool_cool":
        return
    if df_show is None or df_show.empty or len(df_show) < 2 or "symbol" not in df_show.columns:
        return

    sig_col = next(
        (
            c
            for c in ("zone", "car_rating", "output", "gtt_output", "signal", "breakout", "sig_all", "accumulate", "buy_signal", "marking")
            if c in df_show.columns
        ),
        None,
    )
    num_col = next(
        (
            c
            for c in ("diff_from_200_dma", "ltvi", "srtv", "pct_vs_dma20", "pct_above_52w_low", "pct_from_52w_low", "pct_from_52w_high", "rsi", "current_price", "cmp")
            if c in df_show.columns
        ),
        None,
    )
    if sig_col is None and num_col is None:
        return

    with st.expander(f"✨ {title} Interactive Signal Pulse", expanded=False):
        c1, c2 = st.columns([1.35, 1] if (sig_col and num_col) else [1, 1])
        if num_col:
            bar_src = df_show[["symbol", num_col]].copy()
            bar_src["symbol"] = bar_src["symbol"].astype(str)
            bar_src[num_col] = pd.to_numeric(bar_src[num_col], errors="coerce")
            bar_src = bar_src.dropna(subset=[num_col])
            asc = num_col in ("ltvi", "srtv", "pct_vs_dma20", "pct_from_52w_low", "rsi")
            bar_src = (bar_src.nsmallest(min(12, len(bar_src)), num_col) if asc else bar_src.nlargest(min(12, len(bar_src)), num_col)).reset_index(drop=True)
            if not bar_src.empty:
                target_col = c1 if sig_col else st.container()
                with target_col:
                    st.echarts_chart(
                        {
                            "title": {"text": f"Top Ranked by {num_col.upper()}", "textStyle": {"fontSize": 13}},
                            "tooltip": {"trigger": "axis"},
                            "dataset": {"source": bar_src},
                            "xAxis": {"type": "category", "axisLabel": {"rotate": 30}},
                            "yAxis": {"type": "value"},
                            "dataZoom": [{"type": "inside"}],
                            "series": [{"type": "bar", "name": num_col, "encode": {"x": "symbol", "y": num_col}}],
                        },
                        height=265,
                        key=f"{scan_key}_pulse_bar",
                        alt=f"Top symbols in {title} ranked by {num_col}",
                    )
        if sig_col:
            counts = (
                df_show[sig_col]
                .fillna("—")
                .astype(str)
                .value_counts()
                .head(8)
                .reset_index()
            )
            counts.columns = ["Signal", "Count"]
            if not counts.empty:
                target_col = c2 if num_col else c1
                with target_col:
                    st.echarts_chart(
                        {
                            "title": {"text": f"{sig_col.replace('_', ' ').title()} Breakdown", "left": "center", "textStyle": {"fontSize": 13}},
                            "tooltip": {"trigger": "item"},
                            "legend": {"bottom": 0},
                            "dataset": {"source": counts},
                            "series": [
                                {
                                    "name": sig_col,
                                    "type": "pie",
                                    "radius": ["40%", "68%"],
                                    "encode": {"itemName": "Signal", "value": "Count"},
                                    "label": {"formatter": "{b}: {c}"},
                                }
                            ],
                        },
                        height=265,
                        key=f"{scan_key}_pulse_pie",
                        alt=f"Signal category counts for {title}",
                    )


def render_admin_activity_chart(users_summary: list[dict[str, object]]) -> None:
    """Render multi-user activity chart inside Admin Overview."""
    if not users_summary:
        return
    df_u = pd.DataFrame(users_summary)
    if "user_id" not in df_u.columns:
        return
    work = df_u.copy()
    work["user_id"] = work["user_id"].astype(str)
    series_cols = [c for c in ("watchlists", "snapshots", "buy_rows", "sell_txns") if c in work.columns]
    if not series_cols:
        return
    st.echarts_chart(
        {
            "title": {"text": "Workspace Activity Across Users", "textStyle": {"fontSize": 13}},
            "tooltip": {"trigger": "axis"},
            "legend": {"bottom": 0},
            "dataset": {"source": work[["user_id"] + series_cols]},
            "xAxis": {"type": "category", "axisLabel": {"rotate": 20}},
            "yAxis": {"type": "value"},
            "series": [{"type": "bar", "name": col, "encode": {"x": "user_id", "y": col}} for col in series_cols],
        },
        height=260,
        key="admin_user_activity_chart",
        alt="Comparison of watchlists, snapshots, BUY rows, and SELL transactions across users",
    )


def render_cool_cool_highlights(rows: list[dict[str, object]], key_prefix: str = "cool_cool") -> None:
    """Render glowing Triple-DMA + CAR summary strip and Top Bull-Run Picks ('Final List') cards."""
    ok = [r for r in rows if not r.get("error")]
    bull_all = [r for r in ok if "BULL" in str(r.get("output") or "")]
    car_buy_all = [r for r in ok if r.get("car_rating") == "Buy/Average Out"]
    final_picks = [
        r
        for r in bull_all
        if r.get("car_rating") == "Buy/Average Out"
    ]
    final_picks.sort(key=lambda r: float(r.get("diff_from_200_dma") or 999.0))
    short_hist = sum(1 for r in ok if r.get("car_rating") == "Short History")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🟢 BULL PHASE", len(bull_all), f"of {len(ok)} loaded", border=True)
    m2.metric("💎 CAR Buy/Avg Out", len(car_buy_all), "10-day rising CAR", border=True)
    m3.metric("🏆 Final List (Bull+Buy)", len(final_picks), "0.01% < Δ200DMA < 10%", border=True)
    m4.metric("⏳ Short History (<10d)", short_hist, "Recent 364D High", border=True)

    if final_picks:
        top_cards: list[str] = []
        for r in final_picks[:8]:
            sym = str(r.get("symbol", ""))
            cmp_v = float(r.get("current_price") or 0.0)
            diff_v = float(r.get("diff_from_200_dma") or 0.0)
            pwh_v = r.get("prev_week_high")
            pwh_txt = f"₹{float(pwh_v):,.2f}" if pwh_v is not None else "—"
            cstart = r.get("car_buy_start_date") or "—"
            top_cards.append(
                f'<div class="cool-pick-card">'
                f'<div class="pk-top"><span class="pk-sym">{sym}</span>'
                f'<span class="pk-diff">+{diff_v:.2f}% vs 200D</span></div>'
                f'<div class="pk-meta">CMP: <b>₹{cmp_v:,.2f}</b> · Prev Wk High: <b>{pwh_txt}</b><br/>'
                f'CAR Start: <b>{cstart}</b> · 🟢 BULL PHASE</div>'
                f"</div>"
            )
        cool_uri = _load_static_data_uri("icon_cool.jpg")
        mini_img = (
            f'<img src="{cool_uri}" alt="" style="width:22px;height:22px;border-radius:6px;vertical-align:middle;margin-right:6px;" />'
            if cool_uri
            else ""
        )
        hdr_html = (
            '<div style="font-size:0.88rem;font-weight:800;margin:0.35rem 0 0.3rem 0;display:flex;align-items:center;">'
            f"{mini_img}🏆 Final List — Bull Phase + CAR Buy/Average Out Picks"
            "</div>"
            f'<div class="cool-pick-grid">{"".join(top_cards)}</div>'
        )
        st.markdown(hdr_html, unsafe_allow_html=True)

    if ok:
        chart_rows = []
        pool = final_picks[:12] if len(final_picks) >= 3 else ok[:12]
        for r in pool:
            if r.get("diff_from_200_dma") is not None:
                chart_rows.append(
                    {
                        "symbol": str(r["symbol"]),
                        "Diff vs 200 DMA (%)": float(r["diff_from_200_dma"]),
                        "Change %": float(r.get("pct_change") or 0.0),
                    }
                )
        if chart_rows:
            df_c = pd.DataFrame(chart_rows)
            with st.expander("✨ Triple-DMA Distance & CAR Breakdown Charts", expanded=False):
                c1, c2 = st.columns([1.35, 1])
                with c1:
                    st.echarts_chart(
                        {
                            "title": {"text": "Distance from 200 DMA (%) — Bull Sweet Spot (0.01%–10%)", "textStyle": {"fontSize": 13}},
                            "tooltip": {"trigger": "axis"},
                            "dataset": {"source": df_c},
                            "xAxis": {"type": "category", "axisLabel": {"rotate": 28}},
                            "yAxis": {"type": "value"},
                            "series": [
                                {
                                    "type": "bar",
                                    "name": "Diff vs 200 DMA (%)",
                                    "encode": {"x": "symbol", "y": "Diff vs 200 DMA (%)"},
                                    "markLine": {"silent": True, "data": [{"yAxis": 0}, {"yAxis": 10}]},
                                }
                            ],
                        },
                        height=265,
                        key=f"{key_prefix}_dma_bar",
                        alt="Percentage difference between current price and 200 DMA across scanned stocks",
                    )
                car_counts = pd.Series([str(r.get("car_rating") or "—") for r in ok]).value_counts().reset_index()
                car_counts.columns = ["CAR Rating", "Count"]
                with c2:
                    st.echarts_chart(
                        {
                            "title": {"text": "CAR Rating Distribution", "left": "center", "textStyle": {"fontSize": 13}},
                            "tooltip": {"trigger": "item"},
                            "legend": {"bottom": 0},
                            "dataset": {"source": car_counts},
                            "series": [
                                {
                                    "name": "CAR Rating",
                                    "type": "pie",
                                    "radius": ["40%", "68%"],
                                    "encode": {"itemName": "CAR Rating", "value": "Count"},
                                    "label": {"formatter": "{b}: {c} ({d}%)"},
                                }
                            ],
                        },
                        height=265,
                        key=f"{key_prefix}_car_pie",
                        alt="Distribution of stocks by Cumulative Average Rule CAR Rating",
                    )
