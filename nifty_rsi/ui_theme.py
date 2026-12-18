"""Cohesive dual-mode (Light/Dark) theme CSS, gradient page banners, and table stylers."""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import pandas as pd
import streamlit as st

_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_UI_THEME_BUILD = "2026-12-18-v5"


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
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=DM+Sans:wght@400;500;600;700&display=swap');

/* ── OmniAgent Editorial Animations ────────────────────────────────────────── */
@keyframes guruBeaconPulse {
    0%, 100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(234, 96, 32, 0.72); }
    50%      { transform: scale(1.16); box-shadow: 0 0 12px 4px rgba(26, 106, 255, 0.35); }
}
@keyframes guruSweep {
    0%   { transform: translateX(-120%) skewX(-18deg); }
    55%  { transform: translateX(220%) skewX(-18deg); }
    100% { transform: translateX(220%) skewX(-18deg); }
}
@keyframes guruAuraFloat {
    0%, 100% { box-shadow: 0 10px 28px rgba(8, 8, 8, 0.30), 0 0 22px rgba(26, 106, 255, 0.18); }
    50%      { box-shadow: 0 14px 34px rgba(26, 106, 255, 0.28), 0 0 24px rgba(234, 96, 32, 0.16); }
}

/* ── Typography & Smooth Editorial Layout (omniagent.in signature) ─────────── */
html, body, [class*="css"] {
    font-family: 'DM Sans', 'Inter', system-ui, -apple-system, sans-serif;
}
h1, h2, h3, .hero-title, div[data-testid="stMetricValue"] {
    font-family: 'Space Grotesk', 'Inter', system-ui, sans-serif !important;
    letter-spacing: -0.025em !important;
}
[data-testid="stMain"] .block-container {
    padding-top: 0.85rem !important;
    padding-bottom: 2.5rem !important;
}
[data-testid="stAppViewContainer"] {
    background-image: radial-gradient(rgba(15, 23, 42, 0.055) 1px, transparent 1px);
    background-size: 22px 22px;
}
[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] {
    border-radius: 20px !important;
    transition: box-shadow 0.22s ease, border-color 0.22s ease !important;
}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] {
    border-radius: 16px !important;
    border-style: dashed !important;
    transition: border-color 0.2s ease, background-color 0.2s ease !important;
}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"]:hover {
    border-color: #1A6AFF !important;
}

/* ── OmniAgent Top Sticky Console Bar ──────────────────────────────────────── */
.omni-topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.65rem;
    padding: 0.54rem 1.05rem;
    margin-bottom: 0.82rem;
    border-radius: 999px;
    background: linear-gradient(95deg, #080808 0%, #121318 65%, #0f172a 100%);
    border: 1px solid rgba(26, 106, 255, 0.34);
    box-shadow: 0 10px 28px rgba(8, 8, 8, 0.20), 0 0 18px rgba(26, 106, 255, 0.12);
    color: #ffffff;
}
.omni-topbar-left {
    display: flex;
    align-items: center;
    gap: 0.6rem;
}
.omni-brand-word {
    font-family: 'Space Grotesk', sans-serif;
    font-weight: 700;
    font-size: 0.95rem;
    letter-spacing: -0.02em;
    color: #ffffff;
}
.omni-brand-tag {
    font-size: 0.72rem;
    font-weight: 700;
    color: #93C5FD;
    background: rgba(26, 106, 255, 0.20);
    border: 1px solid rgba(96, 165, 250, 0.50);
    padding: 0.14rem 0.55rem;
    border-radius: 999px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}
.omni-topbar-pills {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.42rem;
}
.omni-top-pill {
    font-size: 0.71rem;
    font-weight: 600;
    color: #e5e7eb;
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.14);
    padding: 0.18rem 0.62rem;
    border-radius: 999px;
}
.omni-top-pill.spark {
    color: #FFC55D;
    border-color: rgba(234, 96, 32, 0.45);
    background: rgba(234, 96, 32, 0.14);
}

/* ── Sidebar Brand Card & Pill Status ──────────────────────────────────────── */
.guru-sidebar-brand {
    position: relative;
    overflow: hidden;
    background: linear-gradient(135deg, #080808 0%, #151414 62%, #1A6AFF 135%);
    border-radius: 20px;
    padding: 0.95rem 1.05rem;
    margin-bottom: 0.58rem;
    color: #ffffff;
    border: 1px solid rgba(26, 106, 255, 0.42);
    animation: guruAuraFloat 8s ease-in-out infinite;
}
.guru-sidebar-brand::after {
    content: "";
    position: absolute;
    top: 0; left: 0; width: 45%; height: 100%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.12), transparent);
    animation: guruSweep 9s ease-in-out infinite;
    pointer-events: none;
}
.guru-sidebar-brand .brand-top {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    position: relative;
    z-index: 1;
}
.guru-sidebar-brand .brand-title {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.02rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0;
    line-height: 1.2;
}
.guru-sidebar-brand .brand-sub {
    font-size: 0.71rem;
    color: rgba(255, 255, 255, 0.78);
    margin: 0.22rem 0 0 0;
    letter-spacing: 0.03em;
}
.guru-status-pill {
    display: flex;
    align-items: center;
    gap: 0.48rem;
    padding: 0.42rem 0.85rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 700;
    margin-bottom: 0.52rem;
    transition: transform 0.18s ease, box-shadow 0.18s ease;
}
.guru-status-pill:hover {
    transform: translateY(-1px);
}
.guru-status-pill.pg {
    background: var(--guru-pos-bg, rgba(5, 150, 105, 0.12));
    color: var(--guru-pos, #047857);
    border: 1px solid rgba(5, 150, 105, 0.40);
}
.guru-status-pill.sqlite {
    background: rgba(234, 96, 32, 0.14);
    color: var(--guru-orange, #C2410C);
    border: 1px solid rgba(234, 96, 32, 0.42);
}
.omni-section-kicker {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.10em;
    text-transform: uppercase;
    color: var(--guru-fg-muted, #475569);
    margin: 0.12rem 0 0.38rem 0.15rem;
}
.guru-otp-box {
    background: linear-gradient(135deg, #080808 0%, #0F172A 68%, #1A6AFF 145%);
    border: 1.5px solid rgba(96, 165, 250, 0.65);
    border-radius: 18px;
    padding: 0.95rem 1.2rem;
    margin: 0.55rem 0 0.75rem 0;
    color: #FFFFFF !important;
    box-shadow: 0 10px 26px rgba(8, 8, 8, 0.24), 0 0 18px rgba(26, 106, 255, 0.18);
}
.guru-otp-box .otp-kicker {
    font-size: 0.70rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #FFC55D !important;
    margin-bottom: 0.22rem;
}
.guru-otp-box .otp-code {
    font-family: 'Space Grotesk', 'JetBrains Mono', monospace;
    font-size: 1.95rem;
    font-weight: 800;
    letter-spacing: 0.24em;
    color: #FFFFFF !important;
    line-height: 1.2;
}
.guru-otp-box .otp-meta {
    font-size: 0.76rem;
    color: rgba(241, 245, 249, 0.90) !important;
    margin-top: 0.28rem;
}
.guru-beacon-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #EA6020;
    animation: guruBeaconPulse 2.1s infinite ease-in-out;
    margin-right: 7px;
    vertical-align: middle;
}

/* ── OmniAgent Pill Sidebar Navigation ─────────────────────────────────────── */
[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stVerticalBlock"] {
    gap: 0.25rem !important;
}
[data-testid="stSidebar"] .stButton button {
    justify-content: flex-start !important;
    text-align: left !important;
    border-radius: 999px !important;
    padding: 0.45rem 0.9rem !important;
    font-size: 0.84rem !important;
    font-weight: 500 !important;
    transition: all 0.2s cubic-bezier(0.22, 1, 0.36, 1) !important;
}
[data-testid="stSidebar"] .stButton button p {
    text-align: left !important;
    margin: 0 !important;
}
[data-testid="stSidebar"] .stButton button[kind="primary"],
[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {
    background: linear-gradient(95deg, #1A6AFF 0%, #1155CC 100%) !important;
    border: 1px solid rgba(26, 106, 255, 0.85) !important;
    color: #ffffff !important;
    font-weight: 700 !important;
    box-shadow: 0 6px 20px rgba(26, 106, 255, 0.36) !important;
}
[data-testid="stSidebar"] .stButton button[kind="primary"] *,
[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * {
    color: #ffffff !important;
}
[data-testid="stSidebar"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):hover {
    background: rgba(26, 106, 255, 0.14) !important;
    border-color: rgba(26, 106, 255, 0.55) !important;
    transform: translateX(3px);
}

/* ── Obsidian & Cobalt Editorial Hero Banner ───────────────────────────────── */
.guru-hero-banner {
    position: relative;
    border-radius: 24px;
    padding: 1.45rem 1.8rem;
    margin-bottom: 1.05rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 1rem;
    color: #ffffff;
    background-color: #080808;
    box-shadow: 0 18px 42px rgba(8, 8, 8, 0.22), 0 0 0 1px rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.14);
    background-size: cover;
    background-position: right center;
    background-repeat: no-repeat;
    overflow: hidden;
    transition: transform 0.25s ease, box-shadow 0.25s ease;
}
.guru-hero-banner:hover {
    box-shadow: 0 22px 48px rgba(8, 8, 8, 0.30), 0 0 28px rgba(26, 106, 255, 0.22);
}
.guru-hero-banner::after {
    content: "";
    position: absolute;
    top: 0; left: 0; width: 38%; height: 100%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.08), transparent);
    animation: guruSweep 10s ease-in-out infinite;
    pointer-events: none;
}
.guru-hero-banner > div {
    position: relative;
    z-index: 1;
}
.guru-hero-banner.theme-tech {
    background-color: #080808;
    border-color: rgba(26, 106, 255, 0.42);
    background-image: linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(15,23,42,0.86) 54%, rgba(26,106,255,0.34) 100%);
}
.guru-hero-banner.theme-fundamental {
    background-color: #080808;
    border-color: rgba(97, 135, 65, 0.45);
    background-image: linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(15,28,22,0.86) 54%, rgba(57,100,29,0.36) 100%);
}
.guru-hero-banner.theme-guru {
    background-color: #080808;
    border-color: rgba(50, 52, 172, 0.48);
    background-image: linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(22,20,48,0.86) 54%, rgba(50,52,172,0.38) 100%);
}
.guru-hero-banner.theme-etf {
    background-color: #080808;
    border-color: rgba(26, 106, 255, 0.42);
    background-image: linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(14,32,38,0.86) 54%, rgba(26,106,255,0.32) 100%);
}
.guru-hero-banner.theme-portfolio {
    background-color: #080808;
    border-color: rgba(255, 197, 93, 0.45);
    background-image: linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(26,24,18,0.86) 54%, rgba(234,96,32,0.30) 100%);
}
.guru-hero-banner.theme-cool {
    background-color: #080808;
    border-color: rgba(26, 106, 255, 0.50);
    background-image: linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(12,24,42,0.86) 54%, rgba(26,106,255,0.36) 100%);
}
.cool-concept-strip {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(215px, 1fr));
    gap: 0.78rem;
    margin: 0.45rem 0 0.9rem 0;
}
.cool-concept-card {
    background: linear-gradient(155deg, #080808 0%, #151620 100%);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-top: 2px solid #1A6AFF;
    border-radius: 20px;
    padding: 0.92rem 1.08rem;
    color: #ffffff;
    box-shadow: 0 10px 26px rgba(8, 8, 8, 0.14);
    transition: transform 0.22s ease, box-shadow 0.22s ease, border-color 0.22s ease;
}
.cool-concept-card:nth-child(2) {
    border-top-color: #EA6020;
}
.cool-concept-card:nth-child(3) {
    border-top-color: #10B981;
}
.cool-concept-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 16px 34px rgba(8, 8, 8, 0.24), 0 0 22px rgba(26, 106, 255, 0.16);
}
.cool-concept-card .cc-head {
    display: flex;
    align-items: center;
    gap: 0.52rem;
    margin-bottom: 0.24rem;
}
.cool-concept-card .cc-label {
    font-size: 0.68rem;
    text-transform: uppercase;
    letter-spacing: 0.09em;
    color: #FFC55D;
    font-weight: 700;
    margin-bottom: 0.08rem;
}
.cool-concept-card .cc-title {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 0.98rem;
    font-weight: 700;
    color: #ffffff;
    margin-bottom: 0.2rem;
}
.cool-concept-card .cc-desc {
    font-size: 0.76rem;
    color: rgba(229, 231, 235, 0.86);
    line-height: 1.4;
}
.cool-pick-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
    gap: 0.75rem;
    margin: 0.4rem 0 0.95rem 0;
}
.cool-pick-card {
    background: linear-gradient(145deg, #080808 0%, #111827 100%);
    border: 1px solid rgba(26, 106, 255, 0.36);
    border-top: 2px solid #10B981;
    border-radius: 20px;
    padding: 0.82rem 1rem;
    color: #ffffff;
    box-shadow: 0 8px 22px rgba(8, 8, 8, 0.16);
    transition: transform 0.2s ease, box-shadow 0.2s ease;
}
.cool-pick-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 14px 30px rgba(8, 8, 8, 0.25), 0 0 18px rgba(16, 185, 129, 0.22);
}
.cool-pick-card .pk-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.4rem;
}
.cool-pick-card .pk-sym {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.02rem;
    font-weight: 700;
    color: #ffffff;
}
.cool-pick-card .pk-diff {
    font-size: 0.74rem;
    font-weight: 700;
    color: #34d399;
    background: rgba(16, 185, 129, 0.16);
    border: 1px solid rgba(52, 211, 153, 0.38);
    padding: 0.12rem 0.5rem;
    border-radius: 999px;
}
.cool-pick-card .pk-meta {
    font-size: 0.74rem;
    color: rgba(229, 231, 235, 0.86);
    margin-top: 0.3rem;
    line-height: 1.42;
}
.guru-hero-banner .hero-crumb {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.11em;
    color: #FFC55D;
    font-weight: 700;
    margin-bottom: 0.25rem;
    display: flex;
    align-items: center;
}
.guru-hero-banner .hero-title {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.56rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0;
    line-height: 1.18;
    letter-spacing: -0.03em;
}
.guru-hero-banner .hero-sub {
    font-size: 0.86rem;
    color: rgba(229, 231, 235, 0.90);
    margin: 0.34rem 0 0 0;
}
.guru-hero-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
}
.guru-hero-pill {
    background: rgba(255, 255, 255, 0.08);
    backdrop-filter: blur(8px);
    border: 1px solid rgba(255, 255, 255, 0.20);
    color: #ffffff;
    padding: 0.28rem 0.78rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 600;
    white-space: nowrap;
    transition: transform 0.16s ease, border-color 0.16s ease;
}
.guru-hero-pill:hover {
    transform: translateY(-1px);
    border-color: #1A6AFF;
}

/* ── OmniAgent Bento Metric Cards ──────────────────────────────────────────── */
div[data-testid="stMetric"] {
    border-radius: 20px !important;
    border-top: 3px solid #1A6AFF !important;
    box-shadow: 0 4px 16px rgba(8, 8, 8, 0.06) !important;
    padding: 0.85rem 1.05rem !important;
    transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.2s ease !important;
}
div[data-testid="stMetric"]:hover {
    transform: translateY(-3px);
    box-shadow: 0 12px 26px rgba(26, 106, 255, 0.14) !important;
}
div[data-testid="stColumn"]:nth-child(4n+2) div[data-testid="stMetric"] {
    border-top-color: #EA6020 !important;
}
div[data-testid="stColumn"]:nth-child(4n+3) div[data-testid="stMetric"] {
    border-top-color: #080808 !important;
}
div[data-testid="stColumn"]:nth-child(4n+4) div[data-testid="stMetric"] {
    border-top-color: #059669 !important;
}
div[data-testid="stMetricValue"] {
    font-variant-numeric: tabular-nums !important;
    font-weight: 700 !important;
}

/* ── OmniAgent Architectural Pill Tabs & Containers ────────────────────────── */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.45rem !important;
    border-bottom: 1px solid rgba(194, 194, 194, 0.45) !important;
    padding-bottom: 0.42rem !important;
}
.stTabs [data-baseweb="tab"] {
    background: rgba(8, 8, 8, 0.04) !important;
    border-radius: 999px !important;
    padding: 0.46rem 1.02rem !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
    border: 1px solid rgba(194, 194, 194, 0.50) !important;
    transition: all 0.18s ease !important;
}
.stTabs [data-baseweb="tab"]:hover {
    background: rgba(26, 106, 255, 0.10) !important;
    color: #1A6AFF !important;
    border-color: rgba(26, 106, 255, 0.55) !important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] {
    background: #080808 !important;
    color: #ffffff !important;
    border-color: #1A6AFF !important;
    box-shadow: 0 4px 14px rgba(8, 8, 8, 0.18) !important;
}
.stTabs [data-baseweb="tab-highlight"] {
    display: none !important;
}

/* ── Electric Cobalt Full-Pill Primary Buttons & Bento Panels ──────────────── */
[data-testid="stMain"] .stButton button,
[data-testid="stMain"] [data-testid="stDownloadButton"] button,
[data-testid="stMain"] [data-testid="stLinkButton"] a,
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button {
    border-radius: 999px !important;
}
[data-testid="stMain"] .stButton button[kind="primary"],
[data-testid="stMain"] button[data-testid="stBaseButton-primary"],
[data-testid="stMain"] button[data-testid="stBaseButton-primaryFormSubmit"] {
    background: linear-gradient(135deg, #1A6AFF 0%, #1155CC 100%) !important;
    border: 1px solid #1A6AFF !important;
    color: #ffffff !important;
    font-weight: 700 !important;
    box-shadow: 0 6px 20px rgba(26, 106, 255, 0.30) !important;
    transition: all 0.18s ease !important;
}
[data-testid="stMain"] .stButton button[kind="primary"] *,
[data-testid="stMain"] button[data-testid="stBaseButton-primary"] *,
[data-testid="stMain"] button[data-testid="stBaseButton-primaryFormSubmit"] * {
    color: #ffffff !important;
}
[data-testid="stMain"] .stButton button[kind="primary"]:hover,
[data-testid="stMain"] button[data-testid="stBaseButton-primary"]:hover {
    filter: brightness(1.08);
    transform: translateY(-2px);
    box-shadow: 0 10px 26px rgba(26, 106, 255, 0.42) !important;
}
[data-testid="stMain"] [data-testid="stExpander"] {
    border-radius: 18px !important;
    transition: box-shadow 0.2s ease, border-color 0.2s ease !important;
}
[data-testid="stMain"] [data-testid="stExpander"]:hover {
    box-shadow: 0 6px 20px rgba(8, 8, 8, 0.08) !important;
}
.stDataFrame {
    border-radius: 18px !important;
    overflow: hidden !important;
    box-shadow: 0 6px 22px rgba(8, 8, 8, 0.06) !important;
}
</style>
"""


LIGHT_MODE_CSS = """
<style>
:root, [data-testid="stAppViewContainer"], .stApp {
    color-scheme: light !important;
    --background-color: #FFFFFF;
    --secondary-background-color: #F5F6F8;
    --text-color: #0F172A;
    --guru-bg: #FFFFFF;
    --guru-surface: #FFFFFF;
    --guru-surface-alt: #F8FAFC;
    --guru-fg: #0F172A;
    --guru-fg-secondary: #334155;
    --guru-fg-muted: #475569;
    --guru-border: rgba(15, 23, 42, 0.16);
    --guru-pos: #047857;
    --guru-pos-bg: rgba(5, 150, 105, 0.12);
    --guru-neg: #B91C1C;
    --guru-neg-bg: rgba(220, 38, 38, 0.11);
    --guru-warn: #B45309;
    --guru-info: #1D4ED8;
    --guru-purple: #6D28D9;
    --guru-orange: #C2410C;
    --guru-card-red-bg: #FEE2E2;
    --guru-card-red-fg: #991B1B;
    --guru-card-green-bg: #DCFCE7;
    --guru-card-green-fg: #166534;
}
[data-testid="stAppViewContainer"], .stApp {
    background-color: #FFFFFF !important;
    color: #0F172A !important;
    background-image: radial-gradient(rgba(15, 23, 42, 0.055) 1px, transparent 1px) !important;
    background-size: 22px 22px !important;
}
header[data-testid="stHeader"] {
    background: rgba(255, 255, 255, 0.92) !important;
    color: #0F172A !important;
}
[data-testid="stSidebar"], [data-testid="stSidebar"] > div:first-child {
    background-color: #F8FAFC !important;
    color: #0F172A !important;
    border-right: 1px solid #CBD5E1 !important;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] summary,
[data-testid="stSidebar"] span {
    color: #0F172A !important;
}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
    color: #475569 !important;
}
[data-testid="stSidebar"] .guru-sidebar-brand,
[data-testid="stSidebar"] .guru-sidebar-brand p,
[data-testid="stSidebar"] .guru-sidebar-brand span,
[data-testid="stSidebar"] .guru-sidebar-brand .brand-title {
    color: #FFFFFF !important;
}
[data-testid="stSidebar"] .guru-sidebar-brand .brand-sub {
    color: rgba(241, 245, 249, 0.88) !important;
}
[data-testid="stSidebar"] .guru-status-pill.pg {
    color: #047857 !important;
}
[data-testid="stSidebar"] .guru-status-pill.sqlite {
    color: #C2410C !important;
}
[data-testid="stSidebar"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]) {
    background-color: #FFFFFF !important;
    color: #0F172A !important;
    border: 1px solid #CBD5E1 !important;
}
[data-testid="stSidebar"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]) * {
    color: #0F172A !important;
}
[data-testid="stMain"] h1,
[data-testid="stMain"] h2,
[data-testid="stMain"] h3,
[data-testid="stMain"] h4,
[data-testid="stMain"] p,
[data-testid="stMain"] label,
[data-testid="stMain"] summary {
    color: #0F172A !important;
}
[data-testid="stMain"] [data-testid="stCaptionContainer"],
[data-testid="stMain"] [data-testid="stCaptionContainer"] * {
    color: #475569 !important;
}
[data-testid="stMain"] .guru-sec-title {
    color: #0F172A !important;
}
[data-testid="stMain"] .guru-sec-sub {
    color: #475569 !important;
}
[data-testid="stMain"] .omni-topbar,
[data-testid="stMain"] .omni-topbar .omni-brand-word,
[data-testid="stMain"] .guru-hero-banner,
[data-testid="stMain"] .guru-hero-banner .hero-title,
[data-testid="stMain"] .guru-hero-banner .guru-hero-pill,
[data-testid="stMain"] .cool-concept-card,
[data-testid="stMain"] .cool-concept-card .cc-title,
[data-testid="stMain"] .cool-pick-card,
[data-testid="stMain"] .cool-pick-card .pk-sym {
    color: #FFFFFF !important;
}
[data-testid="stMain"] .guru-hero-banner .hero-sub,
[data-testid="stMain"] .cool-concept-card .cc-desc,
[data-testid="stMain"] .cool-pick-card .pk-meta,
[data-testid="stMain"] .omni-top-pill {
    color: rgba(241, 245, 249, 0.92) !important;
}
[data-testid="stMain"] .guru-hero-banner .hero-crumb,
[data-testid="stMain"] .cool-concept-card .cc-label,
[data-testid="stMain"] .omni-top-pill.spark {
    color: #FFC55D !important;
}
[data-testid="stMain"] .omni-brand-tag {
    color: #93C5FD !important;
}
[data-testid="stMain"] .cool-pick-card .pk-diff {
    color: #34D399 !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"],
[data-testid="stSidebar"] [data-testid="stExpander"] details,
[data-testid="stMain"] [data-testid="stExpander"],
[data-testid="stMain"] [data-testid="stExpander"] details {
    background-color: #FFFFFF !important;
    border-color: #D4D6DC !important;
    color: #0F172A !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary,
[data-testid="stMain"] [data-testid="stExpander"] summary {
    background-color: #F8FAFC !important;
    color: #0F172A !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover,
[data-testid="stSidebar"] [data-testid="stExpander"] summary:focus-visible,
[data-testid="stMain"] [data-testid="stExpander"] summary:hover,
[data-testid="stMain"] [data-testid="stExpander"] summary:focus-visible {
    background-color: #EFF6FF !important;
    color: #0F172A !important;
}
[data-testid="stSidebar"] [data-testid="stExpanderDetails"],
[data-testid="stMain"] [data-testid="stExpanderDetails"] {
    background-color: #FFFFFF !important;
    border-top-color: #E2E8F0 !important;
}
[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stMetric"] {
    background-color: #FFFFFF !important;
    border-color: #D4D6DC !important;
    color: #0F172A !important;
}
div[data-testid="stMetricLabel"],
div[data-testid="stMetricLabel"] * {
    color: #475569 !important;
}
div[data-testid="stMetricValue"],
div[data-testid="stMetricValue"] * {
    color: #0F172A !important;
}
.stTabs [data-baseweb="tab"] {
    background: #F1F5F9 !important;
    color: #1E293B !important;
    border-color: #CBD5E1 !important;
}
.stTabs [data-baseweb="tab"] * {
    color: inherit !important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] {
    background: #080808 !important;
    color: #FFFFFF !important;
    border-color: #1A6AFF !important;
}
[data-testid="stMain"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]),
[data-testid="stMain"] [data-testid="stDownloadButton"] button,
[data-testid="stMain"] [data-testid="stLinkButton"] a,
[data-testid="stMain"] [data-testid="stButtonGroup"] button:not([aria-pressed="true"]),
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button {
    background-color: #F8FAFC !important;
    color: #0F172A !important;
    border: 1px solid #CBD5E1 !important;
}
[data-testid="stMain"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]) *,
[data-testid="stMain"] [data-testid="stDownloadButton"] button *,
[data-testid="stMain"] [data-testid="stLinkButton"] a *,
[data-testid="stMain"] [data-testid="stButtonGroup"] button:not([aria-pressed="true"]) *,
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button * {
    color: #0F172A !important;
}
[data-testid="stMain"] .stButton button:disabled,
[data-testid="stMain"] [data-testid="stDownloadButton"] button:disabled {
    background-color: #F1F5F9 !important;
    color: #64748B !important;
    border-color: #E2E8F0 !important;
    opacity: 0.85 !important;
}
[data-testid="stMain"] .stButton button:disabled *,
[data-testid="stMain"] [data-testid="stDownloadButton"] button:disabled * {
    color: #64748B !important;
}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] {
    background-color: #F8FAFC !important;
    color: #0F172A !important;
    border-color: #CBD5E1 !important;
}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] small,
[data-testid="stMain"] [data-testid="stFileUploaderDropzoneInstructions"] span {
    color: #475569 !important;
}
[data-testid="stMain"] input,
[data-testid="stMain"] textarea,
[data-testid="stMain"] [data-baseweb="input"],
[data-testid="stMain"] [data-baseweb="base-input"],
[data-testid="stMain"] [data-baseweb="textarea"],
[data-testid="stMain"] [data-baseweb="select"] > div {
    background-color: #FFFFFF !important;
    color: #0F172A !important;
    border-color: #CBD5E1 !important;
    -webkit-text-fill-color: #0F172A !important;
}
</style>
"""

DARK_MODE_CSS = """
<style>
:root, [data-testid="stAppViewContainer"], .stApp {
    color-scheme: dark !important;
    --background-color: #080808;
    --secondary-background-color: #12141C;
    --text-color: #F8FAFC;
    --guru-bg: #080808;
    --guru-surface: #12141C;
    --guru-surface-alt: #171C28;
    --guru-fg: #F8FAFC;
    --guru-fg-secondary: #E2E8F0;
    --guru-fg-muted: #CBD5E1;
    --guru-border: rgba(148, 163, 184, 0.28);
    --guru-pos: #34D399;
    --guru-pos-bg: rgba(16, 185, 129, 0.16);
    --guru-neg: #F87171;
    --guru-neg-bg: rgba(239, 68, 68, 0.16);
    --guru-warn: #FBBF24;
    --guru-info: #60A5FA;
    --guru-purple: #C4B5FD;
    --guru-orange: #FB923C;
    --guru-card-red-bg: rgba(239, 68, 68, 0.22);
    --guru-card-red-fg: #FCA5A5;
    --guru-card-green-bg: rgba(16, 185, 129, 0.22);
    --guru-card-green-fg: #6EE7B7;
}
[data-testid="stAppViewContainer"], .stApp {
    background-color: #080808 !important;
    color: #F8FAFC !important;
    background-image: radial-gradient(rgba(255, 255, 255, 0.065) 1px, transparent 1px) !important;
    background-size: 22px 22px !important;
}
header[data-testid="stHeader"] {
    background: rgba(8, 8, 8, 0.90) !important;
    color: #F8FAFC !important;
}
header[data-testid="stHeader"] * {
    color: #F8FAFC !important;
}
[data-testid="stSidebar"],
[data-testid="stSidebar"] > div:first-child {
    background-color: #0D0E14 !important;
    color: #F8FAFC !important;
    border-right: 1px solid #262A36 !important;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] summary {
    color: #F1F5F9 !important;
}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
    color: #CBD5E1 !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary svg {
    fill: #E2E8F0 !important;
    color: #E2E8F0 !important;
}
[data-testid="stSidebar"] .guru-sidebar-brand,
[data-testid="stSidebar"] .guru-sidebar-brand p,
[data-testid="stSidebar"] .guru-sidebar-brand span,
[data-testid="stSidebar"] .guru-sidebar-brand .brand-title {
    color: #FFFFFF !important;
}
[data-testid="stSidebar"] .guru-sidebar-brand .brand-sub {
    color: rgba(241, 245, 249, 0.88) !important;
}
[data-testid="stSidebar"] .guru-status-pill.pg {
    color: #34D399 !important;
}
[data-testid="stSidebar"] .guru-status-pill.sqlite {
    color: #FB923C !important;
}
[data-testid="stSidebar"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]) {
    background-color: #161B26 !important;
    color: #F8FAFC !important;
    border: 1px solid rgba(148, 163, 184, 0.28) !important;
}
[data-testid="stSidebar"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]) * {
    color: #F8FAFC !important;
}
[data-testid="stMain"] [data-testid="stMarkdownContainer"] {
    color: #F8FAFC;
}
[data-testid="stMain"] h1,
[data-testid="stMain"] h2,
[data-testid="stMain"] h3,
[data-testid="stMain"] h4,
[data-testid="stMain"] p,
[data-testid="stMain"] label,
[data-testid="stMain"] summary {
    color: #F8FAFC !important;
}
[data-testid="stMain"] li,
[data-testid="stMain"] td,
[data-testid="stMain"] th {
    color: #F1F5F9;
}
[data-testid="stMain"] strong:not([style*="color"]),
[data-testid="stMain"] b:not([style*="color"]) {
    color: #FFFFFF !important;
}
[data-testid="stMain"] [data-testid="stRadio"] p,
[data-testid="stMain"] [data-testid="stCheckbox"] p,
[data-testid="stMain"] [data-testid="stToggle"] p {
    color: #F8FAFC !important;
}
[data-baseweb="tag"] {
    background-color: #1E3A8A !important;
    color: #FFFFFF !important;
    border: 1px solid rgba(96, 165, 250, 0.55) !important;
}
[data-baseweb="tag"] * {
    color: #FFFFFF !important;
}
[data-testid="stMain"] [data-testid="stMarkdownContainer"] a {
    color: #60A5FA !important;
}
[data-testid="stMain"] [data-testid="stMarkdownContainer"] code {
    background-color: #1E2536 !important;
    color: #93C5FD !important;
    border: 1px solid rgba(148, 163, 184, 0.24) !important;
}
[data-testid="stMain"] [data-testid="stCaptionContainer"],
[data-testid="stMain"] [data-testid="stCaptionContainer"] *,
[data-testid="stMain"] .guru-sec-sub {
    color: #CBD5E1 !important;
}
[data-testid="stMain"] .guru-sec-title {
    color: #FFFFFF !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"],
[data-testid="stSidebar"] [data-testid="stExpander"] details,
[data-testid="stMain"] [data-testid="stExpander"],
[data-testid="stMain"] [data-testid="stExpander"] details {
    background-color: #12141C !important;
    border-color: rgba(148, 163, 184, 0.24) !important;
    color: #F8FAFC !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary,
[data-testid="stMain"] [data-testid="stExpander"] summary {
    background-color: #171D2B !important;
    color: #F8FAFC !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover,
[data-testid="stSidebar"] [data-testid="stExpander"] summary:focus-visible,
[data-testid="stMain"] [data-testid="stExpander"] summary:hover,
[data-testid="stMain"] [data-testid="stExpander"] summary:focus-visible {
    background-color: #1F293D !important;
    color: #FFFFFF !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary *,
[data-testid="stMain"] [data-testid="stExpander"] summary * {
    color: #F8FAFC !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary svg,
[data-testid="stMain"] [data-testid="stExpander"] summary svg {
    fill: #E2E8F0 !important;
    color: #E2E8F0 !important;
}
[data-testid="stSidebar"] [data-testid="stExpanderDetails"],
[data-testid="stMain"] [data-testid="stExpanderDetails"] {
    background-color: #12141C !important;
    border-top-color: rgba(148, 163, 184, 0.20) !important;
}
[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stMetric"] {
    background-color: #12141C !important;
    border-color: rgba(148, 163, 184, 0.24) !important;
    color: #F8FAFC !important;
}
[data-baseweb="tooltip"],
[data-testid="stTooltipContent"] {
    background-color: #1E2536 !important;
    color: #F8FAFC !important;
    border: 1px solid rgba(148, 163, 184, 0.30) !important;
}
div[data-testid="stMetricLabel"],
div[data-testid="stMetricLabel"] * {
    color: #CBD5E1 !important;
}
div[data-testid="stMetricValue"],
div[data-testid="stMetricValue"] * {
    color: #FFFFFF !important;
}
div[data-testid="stColumn"]:nth-child(4n+3) div[data-testid="stMetric"] {
    border-top-color: #FFC55D !important;
}
[data-testid="stMain"] input,
[data-testid="stMain"] textarea,
[data-testid="stMain"] [data-baseweb="input"],
[data-testid="stMain"] [data-baseweb="base-input"],
[data-testid="stMain"] [data-baseweb="textarea"],
[data-testid="stMain"] [data-baseweb="select"] > div,
[data-testid="stMain"] [data-testid="stNumberInputContainer"],
[data-testid="stMain"] [data-testid="stDateInputField"] {
    background-color: #161B26 !important;
    color: #F8FAFC !important;
    border-color: rgba(148, 163, 184, 0.30) !important;
    -webkit-text-fill-color: #F8FAFC !important;
}
[data-testid="stMain"] input::placeholder,
[data-testid="stMain"] textarea::placeholder {
    color: #94A3B8 !important;
    -webkit-text-fill-color: #94A3B8 !important;
    opacity: 1 !important;
}
[data-testid="stMain"] [data-baseweb="select"] span,
[data-testid="stMain"] [data-baseweb="select"] svg,
[data-testid="stMain"] [data-testid="stNumberInputStepUp"],
[data-testid="stMain"] [data-testid="stNumberInputStepDown"] {
    background-color: transparent !important;
    color: #F8FAFC !important;
    fill: #E2E8F0 !important;
}
[data-testid="stMain"] [data-testid="stNumberInputStepUp"],
[data-testid="stMain"] [data-testid="stNumberInputStepDown"] {
    background-color: #1E2536 !important;
    border-color: rgba(148, 163, 184, 0.25) !important;
}
[data-baseweb="popover"],
[data-baseweb="menu"],
[role="listbox"],
[data-baseweb="calendar"] {
    background-color: #141925 !important;
    color: #F8FAFC !important;
    border: 1px solid rgba(148, 163, 184, 0.30) !important;
}
[data-baseweb="popover"] *,
[data-baseweb="menu"] *,
[role="listbox"] *,
[data-baseweb="calendar"] * {
    color: #F8FAFC !important;
}
[role="option"]:hover,
[role="option"][aria-selected="true"] {
    background-color: rgba(26, 106, 255, 0.28) !important;
    color: #FFFFFF !important;
}
.stTabs [data-baseweb="tab-list"] {
    border-bottom-color: rgba(148, 163, 184, 0.24) !important;
}
.stTabs [data-baseweb="tab"] {
    background: rgba(255, 255, 255, 0.08) !important;
    color: #E2E8F0 !important;
    border-color: rgba(148, 163, 184, 0.26) !important;
}
.stTabs [data-baseweb="tab"] * {
    color: inherit !important;
}
.stTabs [data-baseweb="tab"]:hover {
    background: rgba(26, 106, 255, 0.20) !important;
    color: #FFFFFF !important;
    border-color: rgba(96, 165, 250, 0.65) !important;
}
.stTabs [data-baseweb="tab"][aria-selected="true"] {
    background: #1A6AFF !important;
    color: #FFFFFF !important;
    border-color: #60A5FA !important;
    box-shadow: 0 4px 16px rgba(26, 106, 255, 0.38) !important;
}
[data-testid="stMain"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):not([data-testid="stBaseButton-primaryFormSubmit"]),
[data-testid="stMain"] [data-testid="stDownloadButton"] button,
[data-testid="stMain"] [data-testid="stLinkButton"] a,
[data-testid="stMain"] [data-testid="stButtonGroup"] button:not([aria-pressed="true"]),
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button {
    background-color: #181E2B !important;
    color: #F8FAFC !important;
    border: 1px solid rgba(148, 163, 184, 0.36) !important;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25) !important;
}
[data-testid="stMain"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]) *,
[data-testid="stMain"] [data-testid="stDownloadButton"] button *,
[data-testid="stMain"] [data-testid="stLinkButton"] a *,
[data-testid="stMain"] [data-testid="stButtonGroup"] button:not([aria-pressed="true"]) *,
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button * {
    color: #F8FAFC !important;
}
[data-testid="stMain"] .stButton button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):hover,
[data-testid="stMain"] [data-testid="stDownloadButton"] button:hover,
[data-testid="stMain"] [data-testid="stLinkButton"] a:hover,
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] button:hover {
    border-color: #60A5FA !important;
    background-color: rgba(26, 106, 255, 0.24) !important;
    color: #FFFFFF !important;
}
[data-testid="stMain"] .stButton button:disabled,
[data-testid="stMain"] [data-testid="stDownloadButton"] button:disabled {
    background-color: #111520 !important;
    color: #94A3B8 !important;
    border-color: rgba(148, 163, 184, 0.20) !important;
    opacity: 0.85 !important;
}
[data-testid="stMain"] .stButton button:disabled *,
[data-testid="stMain"] [data-testid="stDownloadButton"] button:disabled * {
    color: #94A3B8 !important;
}
[data-testid="stMain"] [data-testid="stButtonGroup"] button[aria-pressed="true"] {
    background: linear-gradient(135deg, #1A6AFF 0%, #1155CC 100%) !important;
    border-color: #60A5FA !important;
    color: #FFFFFF !important;
}
[data-testid="stMain"] [data-testid="stButtonGroup"] button[aria-pressed="true"] * {
    color: #FFFFFF !important;
}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] {
    background-color: #131824 !important;
    color: #F8FAFC !important;
    border-color: rgba(96, 165, 250, 0.48) !important;
}
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] span,
[data-testid="stMain"] [data-testid="stFileUploaderDropzone"] small,
[data-testid="stMain"] [data-testid="stFileUploaderDropzoneInstructions"] *,
[data-testid="stMain"] [data-testid="stFileUploader"] small {
    color: #CBD5E1 !important;
}
[data-testid="stMain"] [data-testid="stFileUploader"] svg {
    fill: #93C5FD !important;
    color: #93C5FD !important;
}
[data-testid="stMain"] [data-testid="stFileUploader"] [data-testid="stFileUploaderFileName"] {
    color: #F8FAFC !important;
}
[data-testid="stMain"] [data-testid="stAlert"] {
    background-color: rgba(26, 106, 255, 0.16) !important;
    border: 1px solid rgba(96, 165, 250, 0.42) !important;
    color: #F8FAFC !important;
}
[data-testid="stMain"] [data-testid="stAlert"] * {
    color: #F8FAFC !important;
}
.stDataFrame {
    border: 1px solid rgba(96, 165, 250, 0.34) !important;
}
</style>
"""


def inject_global_theme(theme_mode: str = "light") -> None:
    """Inject the dual-mode (Light/Dark) UI theme stylesheet into the active Streamlit page."""
    st.markdown(GLOBAL_UI_CSS, unsafe_allow_html=True)
    st.markdown(DARK_MODE_CSS if theme_mode == "dark" else LIGHT_MODE_CSS, unsafe_allow_html=True)
    # Default miniature Nano Banana jewel icons beside every tab label across the app
    strat_uri = _load_static_data_uri("icon_strategy.jpg")
    hold_uri = _load_static_data_uri("icon_holdings.jpg")
    if strat_uri or hold_uri:
        s_bg = strat_uri or hold_uri
        h_bg = hold_uri or strat_uri
        tab_css = (
            "<style>"
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]{'
            "display:inline-flex !important;align-items:center !important;gap:0.42rem !important;"
            "}"
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]::before{'
            'content:"";display:inline-block;width:20px;height:20px;min-width:20px;'
            "border-radius:6px;background-size:cover;background-position:center;"
            "box-shadow:0 2px 6px rgba(15,23,42,0.35),0 0 8px rgba(56,189,248,0.28);"
            f"background-image:url('{s_bg}');"
            "}"
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]:nth-of-type(even)::before{'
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
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]::before{'
            f"background-image:url('{hold_uri}') !important;"
            "}"
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]:first-of-type::before{'
            f"background-image:url('{strat_uri}') !important;"
            "}"
            "</style>"
        )
        st.markdown(css, unsafe_allow_html=True)
        return

    if odd_uri:
        css = (
            "<style>"
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]:nth-of-type(odd)::before{'
            f"background-image:url('{odd_uri}') !important;"
            "}"
            '[data-testid="stMain"] .stTabs [data-baseweb="tab"]:nth-of-type(even)::before{'
            f"background-image:url('{even_uri}') !important;"
            "}"
            "</style>"
        )
        st.markdown(css, unsafe_allow_html=True)


def render_omni_topbar(active_label: str, db_backend: str) -> None:
    """Render OmniAgent-inspired dark-obsidian pill top bar with channel & status tags."""
    emb = _load_static_data_uri("brand_emblem.jpg")
    logo = (
        f'<img src="{emb}" alt="" style="width:24px;height:24px;border-radius:50%;'
        'object-fit:cover;border:1px solid rgba(255,197,93,0.7);" />'
        if emb
        else '<span class="guru-beacon-dot" style="margin-right:2px;"></span>'
    )
    html = (
        '<div class="omni-topbar">'
        '<div class="omni-topbar-left">'
        f'{logo}<span class="omni-brand-word">OmniGURU Equity Agents</span>'
        '<span class="omni-brand-tag">AI-First NSE</span>'
        "</div>"
        '<div class="omni-topbar-pills">'
        f'<span class="omni-top-pill">{active_label}</span>'
        '<span class="omni-top-pill">NSE MCP · Quote API</span>'
        '<span class="omni-top-pill">Screener.in</span>'
        f'<span class="omni-top-pill spark">● {db_backend}</span>'
        "</div>"
        "</div>"
    )
    st.markdown(html, unsafe_allow_html=True)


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
        f'<div class="guru-sec-sub" style="font-size:0.78rem;color:var(--guru-fg-muted, #475569);margin-top:1px;">{subtitle}</div>'
        if subtitle
        else ""
    )
    html = (
        '<div style="display:flex;align-items:center;gap:0.6rem;margin:0.15rem 0 0.55rem 0;">'
        f"{img}"
        f'<div><div class="guru-sec-title" style="font-size:1.06rem;font-weight:800;line-height:1.2;">{title}</div>{sub_html}</div>'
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
            "theme-tech": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(15,23,42,0.85) 54%, rgba(26,106,255,0.28) 100%)",
            "theme-guru": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(24,20,52,0.85) 54%, rgba(50,52,172,0.32) 100%)",
            "theme-fundamental": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(14,28,22,0.86) 54%, rgba(57,100,29,0.30) 100%)",
            "theme-etf": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(14,32,38,0.86) 54%, rgba(26,106,255,0.26) 100%)",
            "theme-portfolio": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(24,22,16,0.86) 54%, rgba(234,96,32,0.26) 100%)",
            "theme-login": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(15,23,42,0.84) 54%, rgba(26,106,255,0.26) 100%)",
            "theme-cool": "linear-gradient(100deg, rgba(8,8,8,0.96) 0%, rgba(12,24,42,0.86) 54%, rgba(26,106,255,0.32) 100%)",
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


def _is_dark_mode() -> bool:
    for k, v in st.session_state.items():
        if str(k).startswith("ui_theme_mode::") and v == "dark":
            return True
    return st.session_state.get("ui_theme_mode") == "dark"


def _apply_echarts_theme(spec: dict, is_dark: bool) -> dict:
    """Apply crisp Light/Dark axis, legend, and zero-stroke typography to any ECharts spec."""
    out = dict(spec)
    if is_dark:
        fg = "#F8FAFC"
        muted = "#CBD5E1"
        axis_line = "rgba(255, 255, 255, 0.24)"
        split_line = "rgba(255, 255, 255, 0.08)"
        tip_bg = "#0F172A"
        tip_brd = "rgba(26, 106, 255, 0.55)"
        mark_fg = "#FFC55D"
        mark_ln = "rgba(255, 197, 93, 0.72)"
    else:
        fg = "#0F172A"
        muted = "#334155"
        axis_line = "rgba(15, 23, 42, 0.20)"
        split_line = "rgba(15, 23, 42, 0.07)"
        tip_bg = "#FFFFFF"
        tip_brd = "#CBD5E1"
        mark_fg = "#D97706"
        mark_ln = "rgba(217, 119, 6, 0.65)"

    out.setdefault("color", ["#1A6AFF", "#EA6020", "#10B981", "#FFC55D", "#A78BFA", "#38BDF8"])
    out["backgroundColor"] = "transparent"
    out["textStyle"] = {
        "color": fg,
        "fontFamily": "DM Sans, Inter, sans-serif",
        "textBorderWidth": 0,
        "textBorderColor": "transparent",
        **dict(out.get("textStyle") or {}),
    }

    if isinstance(out.get("title"), dict):
        t = dict(out["title"])
        t["textStyle"] = {
            "color": fg,
            "textBorderWidth": 0,
            "textBorderColor": "transparent",
            **dict(t.get("textStyle") or {}),
        }
        out["title"] = t

    if isinstance(out.get("legend"), dict):
        leg = dict(out["legend"])
        leg["textStyle"] = {
            "color": fg,
            "fontWeight": 600,
            "textBorderWidth": 0,
            "textBorderColor": "transparent",
            **dict(leg.get("textStyle") or {}),
        }
        out["legend"] = leg

    if isinstance(out.get("tooltip"), dict):
        tip = dict(out["tooltip"])
        tip.setdefault("backgroundColor", tip_bg)
        tip.setdefault("borderColor", tip_brd)
        tip["textStyle"] = {"color": fg, **dict(tip.get("textStyle") or {})}
        out["tooltip"] = tip

    def _style_axis(ax: dict) -> dict:
        ax_c = dict(ax)
        ax_c["axisLabel"] = {
            "color": muted,
            "fontWeight": 500,
            "textBorderWidth": 0,
            "textBorderColor": "transparent",
            **dict(ax_c.get("axisLabel") or {}),
        }
        al = dict(ax_c.get("axisLine") or {})
        al["lineStyle"] = {"color": axis_line, **dict(al.get("lineStyle") or {})}
        ax_c["axisLine"] = al
        sl = dict(ax_c.get("splitLine") or {})
        sl["lineStyle"] = {"color": split_line, **dict(sl.get("lineStyle") or {})}
        ax_c["splitLine"] = sl
        ax_c["nameTextStyle"] = {
            "color": muted,
            "textBorderWidth": 0,
            "textBorderColor": "transparent",
            **dict(ax_c.get("nameTextStyle") or {}),
        }
        return ax_c

    for ax_key in ("xAxis", "yAxis"):
        val = out.get(ax_key)
        if isinstance(val, dict):
            out[ax_key] = _style_axis(val)
        elif isinstance(val, list):
            out[ax_key] = [_style_axis(x) if isinstance(x, dict) else x for x in val]

    if isinstance(out.get("series"), list):
        new_series = []
        for ser in out["series"]:
            if not isinstance(ser, dict):
                new_series.append(ser)
                continue
            sc = dict(ser)
            if isinstance(sc.get("label"), dict):
                sc["label"] = {
                    "color": fg,
                    "textBorderWidth": 0,
                    "textBorderColor": "transparent",
                    **sc["label"],
                }
            if isinstance(sc.get("markLine"), dict):
                ml = dict(sc["markLine"])
                ml["label"] = {
                    "color": mark_fg,
                    "fontWeight": 700,
                    "textBorderWidth": 0,
                    "textBorderColor": "transparent",
                    **dict(ml.get("label") or {}),
                }
                ml["lineStyle"] = {
                    "color": mark_ln,
                    "type": "dashed",
                    **dict(ml.get("lineStyle") or {}),
                }
                sc["markLine"] = ml
            new_series.append(sc)
        out["series"] = new_series

    return out


def install_themed_echarts() -> None:
    """Install reload-safe wrapper on st.echarts_chart so charts look sharp in Dark and Light modes."""
    import inspect

    orig = getattr(st, "_guru_orig_echarts_chart", None)
    if orig is None:
        cur = st.echarts_chart
        if getattr(cur, "_guru_orig_fn", None) is not None:
            orig = cur._guru_orig_fn
        elif not getattr(cur, "_guru_themed", False):
            orig = cur
        elif getattr(cur, "__closure__", None):
            for cell in cur.__closure__:
                val = cell.cell_contents
                if callable(val) and not getattr(val, "_guru_themed", False):
                    orig = val
                    break
        if orig is None:
            return
        st._guru_orig_echarts_chart = orig  # type: ignore[attr-defined]

    if getattr(st.echarts_chart, "_guru_themed_ver", None) == _UI_THEME_BUILD:
        return

    try:
        accepted_params = set(inspect.signature(orig).parameters.keys())
    except Exception:
        accepted_params = {"spec", "theme", "renderer", "width", "height", "key", "on_select", "selection_mode", "alt"}

    def _themed_echarts_chart(spec, *args, **kwargs):
        styled = _apply_echarts_theme(spec, _is_dark_mode()) if isinstance(spec, dict) else spec
        call_kwargs = dict(kwargs)
        if "theme" in accepted_params:
            call_kwargs["theme"] = None
        if "renderer" in accepted_params:
            call_kwargs.setdefault("renderer", "svg")
        if accepted_params:
            call_kwargs = {k: v for k, v in call_kwargs.items() if k in accepted_params}
        return orig(styled, *args, **kwargs if not accepted_params else call_kwargs)

    _themed_echarts_chart._guru_themed = True  # type: ignore[attr-defined]
    _themed_echarts_chart._guru_themed_ver = _UI_THEME_BUILD  # type: ignore[attr-defined]
    _themed_echarts_chart._guru_orig_fn = orig  # type: ignore[attr-defined]
    st.echarts_chart = _themed_echarts_chart
