"""Complete GURU Strategy Suite UI (Magic BOX, Peace Of Mind, ETF Strategy, Reverse BOX,
Bullish Candle, Heikin-Ashi, ETF SHOP, Technicals, Smart Business, LTHA, Valuation,
Post RD, Turtle Trading, Broker Portfolios & Paiso Ka Jungle).

All price / OHLCV / 52W data is sourced exclusively from official NSE endpoints
(NSE MCP, NSE Quote API, NSE Charting API) and fundamentals from Screener.in.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable
from urllib.parse import quote

import pandas as pd
import streamlit as st

from nifty_rsi import file_parser, nse_mcp_client, storage
from nifty_rsi.auth import CurrentUser
from nifty_rsi.fundamental_ui import render_fundamental_scanner_tab
from nifty_rsi.strategies import (
    SAMPLE_DIR,
    StrategyConfig,
    _db_cache_scope,
    _invalidate_db_caches,
    render_holdings_tab,
)
from nifty_rsi.ui_theme import (
    render_cool_cool_highlights,
    render_section_emblem_header,
    render_strategy_pulse_charts,
    style_scanner_dataframe,
)
from nifty_rsi.strategy_engines import (
    DEFAULT_BANKNIFTY_SYMBOLS,
    DEFAULT_ETF_SHOP_SYMBOLS,
    DEFAULT_GOLD_SILVER_ETFS,
    DEFAULT_REITS_INVITS,
    ETF_UNDERLYING_MAP,
    run_bullish_candle_scan,
    run_cool_cool_scan,
    run_darvas_scan,
    run_dma_scan,
    run_ema_scan,
    run_etf_dma_scan,
    run_etf_magic_sip_scan,
    run_etf_shop_scan,
    run_guru_buy_scan,
    run_heikin_ashi_scan,
    run_ll_eff_scan,
    run_ltha_scan,
    run_post_rd_scan,
    run_reit_invit_scan,
    run_rsi_screener_scan,
    run_smc_scan,
    run_turtle_scan,
    sort_by_zone_and_low_date,
    tension_free_plan,
    today_ist,
    top_etf_shop_lists,
    units_for,
)

_DARVAS_TABLE_COLS: list[str] = [
    "#",
    "symbol",
    "company_name",
    "current_price",
    "prev_close",
    "pct_change",
    "week52_low",
    "week52_low_date",
    "pct_above_52w_low",
    "week52_high",
    "week52_high_date",
    "pct_from_52w_high",
    "zone",
    "prev_week_high",
    "prev_week_high_date",
    "pct_from_prev_wk_high",
    "prev_week_high_rounded",
    "breakout",
    "ref_date",
    "w52_source",
]

_ETF_SHOP_TABLE_COLS: list[str] = [
    "#",
    "symbol",
    "underlying",
    "cmp",
    "prev_close",
    "pct_change",
    "week52_low",
    "week52_low_date",
    "pct_vs_low",
    "week52_high",
    "week52_high_date",
    "pct_from_high",
    "gtt_output",
    "dma20",
    "cmp_minus_dma20",
    "pct_vs_dma20",
    "dma124",
    "srtv",
    "cmp_minus_low",
    "ref_date",
    "source",
]

_COOL_COOL_TABLE_COLS: list[str] = [
    "symbol",
    "company_name",
    "current_price",
    "prev_close",
    "pct_change",
    "dma50",
    "dma100",
    "dma200",
    "diff_from_200_dma",
    "output",
    "car_rating",
    "car_buy_price",
    "car_buy_start_date",
    "prev_week_high",
    "prev_week_high_date",
    "pct_diff_prev_wk_high",
    "week52_low",
    "week52_low_date",
    "pct_above_52w_low",
    "week52_high_date",
    "week52_high",
    "pct_from_52w_high",
    "zone",
    "high_364_date",
    "ref_date",
    "source",
]


@st.cache_data(ttl=60, show_spinner=False)
def _cached_list_guru_snapshots(
    strategy: str, user_id: str, _scope: str
) -> list[dict[str, Any]]:
    return storage.list_fundamental_scans(strategy, user_id=user_id)


def _build_strategy_col_config(df: pd.DataFrame) -> dict[str, Any]:
    """Return illuminated, human-labeled column_config preserving dataframe column keys."""
    labels = {
        "#": st.column_config.NumberColumn("#", format="%d", width="small"),
        "symbol": st.column_config.TextColumn("Symbol", width="small", pinned=True),
        "company_name": st.column_config.TextColumn("Company", width="medium", pinned=True),
        "underlying": st.column_config.TextColumn("Underlying Asset", width="medium", pinned=True),
        "current_price": st.column_config.NumberColumn("Current Price (₹)", format="₹%.2f", pinned=True),
        "cmp": st.column_config.NumberColumn("CMP (₹)", format="₹%.2f", pinned=True),
        "prev_close": st.column_config.NumberColumn("Prev Close (₹)", format="₹%.2f"),
        "pct_change": st.column_config.NumberColumn("Change %", format="%+.2f%%"),
        "pct_prev_close_change": st.column_config.NumberColumn("Change %", format="%+.2f%%"),
        "week52_low": st.column_config.NumberColumn("52W Low (₹)", format="₹%.2f"),
        "week52_low_date": st.column_config.TextColumn("52W Low Date", width="small"),
        "pct_above_52w_low": st.column_config.NumberColumn("52W % from CMP", format="%+.2f%%"),
        "pct_vs_low": st.column_config.NumberColumn("% Above 52W Low", format="%+.2f%%"),
        "week52_high": st.column_config.NumberColumn("52W High (₹)", format="₹%.2f"),
        "week52_high_date": st.column_config.TextColumn("52W High Date", width="small"),
        "pct_from_52w_high": st.column_config.NumberColumn("% from 52W High", format="%+.2f%%"),
        "pct_from_high": st.column_config.NumberColumn("% From 52W High", format="%+.2f%%"),
        "zone": st.column_config.TextColumn("Zone", width="small"),
        "gtt_output": st.column_config.TextColumn("Zone", width="medium"),
        "prev_week_high": st.column_config.NumberColumn("Prev Wk High (₹)", format="₹%.2f"),
        "prev_week_high_date": st.column_config.TextColumn("Prev Wk High Date", width="small"),
        "pct_from_prev_wk_high": st.column_config.NumberColumn("% vs Prev Wk High", format="%+.2f%%"),
        "pct_diff_prev_wk_high": st.column_config.NumberColumn("% vs Prev Wk High", format="%+.2f%%"),
        "prev_week_high_rounded": st.column_config.NumberColumn("Prev Wk High ₹↑", format="₹%.0f"),
        "breakout": st.column_config.CheckboxColumn("Breakout"),
        "dma20": st.column_config.NumberColumn("20 DMA (₹)", format="₹%.2f"),
        "dma50": st.column_config.NumberColumn("50 DMA (₹)", format="₹%.2f"),
        "dma100": st.column_config.NumberColumn("100 DMA (₹)", format="₹%.2f"),
        "dma200": st.column_config.NumberColumn("200 DMA (₹)", format="₹%.2f"),
        "diff_from_200_dma": st.column_config.NumberColumn("Diff from 200 DMA %", format="%+.2f%%"),
        "output": st.column_config.TextColumn("Output", width="small"),
        "car_rating": st.column_config.TextColumn("CAR Rating", width="medium"),
        "car_buy_price": st.column_config.NumberColumn("CAR BUY Price (₹)", format="₹%.2f"),
        "car_buy_start_date": st.column_config.TextColumn("CAR BUY Start Date", width="small"),
        "yet_to_come_in": st.column_config.TextColumn("Yet to come in", width="small"),
        "high_364_date": st.column_config.TextColumn("364D High Date", width="small"),
        "cmp_minus_dma20": st.column_config.NumberColumn("CMP - 20 DMA", format="₹%+.2f"),
        "pct_vs_dma20": st.column_config.NumberColumn("% vs 20 DMA", format="%+.2f%%"),
        "dma124": st.column_config.NumberColumn("124 DMA (₹)", format="₹%.2f"),
        "srtv": st.column_config.NumberColumn("SRTV", format="%.4f"),
        "cmp_minus_low": st.column_config.NumberColumn("CMP - 52W Low", format="₹%+.2f"),
        "ref_date": st.column_config.TextColumn("Trading Day", width="small"),
        "w52_source": st.column_config.TextColumn("Source", width="small"),
        "source": st.column_config.TextColumn("Source", width="small"),
    }
    return {col: cfg for col, cfg in labels.items() if col in df.columns}


@dataclass(frozen=True)
class GuruNavItem:
    key: str
    title: str
    group: str  # "current" | "strategies" | "portfolio"
    icon: str
    description: str


GURU_NAV_ITEMS: tuple[GuruNavItem, ...] = (
    # ⭐ Current Strategies (from GURU-Fundamental-Scanner)
    GuruNavItem(
        key="nicolas_darvas",
        title="GURU Magic BOX Strategy",
        group="current",
        icon=":material/inventory_2:",
        description="GURU Magic BOX (NIFTY50, NIFTYNEXT50) + NSE REIT & InvIT Tracker + Holdings.",
    ),
    GuruNavItem(
        key="khazana",
        title="GURU Peace Of Mind Strategy",
        group="current",
        icon=":material/spa:",
        description="GURU POM NIFTY50, GURU POM BANKNIFTY, and Gold & Silver screeners with independent Holdings.",
    ),
    GuruNavItem(
        key="etf_strategy",
        title="GURU ETF Strategy",
        group="current",
        icon=":material/monitoring:",
        description="20DMA ETF SHOP Daily, ETF Magic SIP (124 DMA / SRTV), and Live NSE ETF feed.",
    ),
    GuruNavItem(
        key="reverse_db",
        title="GURU Reverse BOX Strategy",
        group="current",
        icon=":material/swap_horiz:",
        description="20-Day Moving Average ETF scan and dedicated Holdings book.",
    ),
    GuruNavItem(
        key="bullish_candle",
        title="GURU Bullish Candle Scanner",
        group="current",
        icon=":material/candlestick_chart:",
        description="Bullish Harami, Bullish Engulfing, and Piercing Line scanner with GTT sizing and per-pattern Holdings.",
    ),
    GuruNavItem(
        key="heikin_ashi",
        title="GURU Heikin Ashi Candle Scanner",
        group="current",
        icon=":material/trending_up:",
        description="Heikin-Ashi EMA7xEMA22 cross, HA Close above all EMAs, and Near EMA7 with Holdings.",
    ),
    GuruNavItem(
        key="etf_shop",
        title="GURU ETF SHOP",
        group="current",
        icon=":material/shopping_bag:",
        description="Complete ETF Shop dashboard with Today Buy top-5 lists (20 DMA, SRTV, 52W Low) and GTT units.",
    ),
    GuruNavItem(
        key="cool_cool",
        title="GURU COOL COOL STRATEGY",
        group="current",
        icon=":material/ac_unit:",
        description="50/100/200 DMA Bull Phase scanner + Cumulative Average Rule (CAR) Rating & GTT Trigger with Holdings.",
    ),
    # 📂 Additional Strategies
    GuruNavItem(
        key="general_strategy",
        title="General Strategy Screener",
        group="strategies",
        icon=":material/explore:",
        description="General Guru Magic Box & momentum breakout scanner with Holdings.",
    ),
    GuruNavItem(
        key="guru_smart_business",
        title="GURU SMART BUSINESS",
        group="strategies",
        icon=":material/storefront:",
        description="Daily Dukaan (20DMA), LL ETF, and EFF long-term mean-reversion screeners.",
    ),
    GuruNavItem(
        key="ltha",
        title="Long Term Holding Stocks Analysis",
        group="strategies",
        icon=":material/trending_up:",
        description="LTVI composite fundamental ranking via Screener.in + NSE MCP prices + Top 20 NSE 52W enrichment.",
    ),
    GuruNavItem(
        key="valuation_stocks",
        title="Valuation Stocks Analysis",
        group="strategies",
        icon=":material/balance:",
        description="Multi-factor Screener.in valuation comparison (P/E, P/B, EV/EBITDA, PEG, LTVI, Marking).",
    ),
    GuruNavItem(
        key="base_price_screener",
        title="Post RD Screener",
        group="strategies",
        icon=":material/straighten:",
        description="3-Year & 5-Year SMA distance and 52W Zone screener for stocks and ETFs.",
    ),
    GuruNavItem(
        key="rsi_screener",
        title="RSI Screener",
        group="strategies",
        icon=":material/speed:",
        description="RSI (14) + EMA 10/20 crossover scanner across custom equity/ETF lists.",
    ),
    GuruNavItem(
        key="technicals",
        title="Technicals",
        group="strategies",
        icon=":material/query_stats:",
        description="DMA Analysis, EMA Analysis, GURU BUY (7x EMA2), SMC Discount/FVG Zones, and ETF Technicals.",
    ),
    GuruNavItem(
        key="turtle_trading",
        title="Turtle Trading",
        group="strategies",
        icon=":material/bolt:",
        description="55-Day High breakout & 20-Day Low exit screener with GTT breakout trigger.",
    ),
    # 💼 Portfolio
    GuruNavItem(
        key="my_holdings",
        title="My Holdings",
        group="portfolio",
        icon=":material/work:",
        description="Unified portfolio overview across Equity, Gold & Silver, ETFs, and REITs & InvITs.",
    ),
    GuruNavItem(
        key="firstok_holdings",
        title="Firstok Holdings",
        group="portfolio",
        icon=":material/account_balance_wallet:",
        description="Firstok broker portfolio across Equity, Gold & Silver, ETFs, and REITs & InvITs.",
    ),
    GuruNavItem(
        key="definedge_holdings",
        title="Definedge Holdings",
        group="portfolio",
        icon=":material/account_balance_wallet:",
        description="Definedge broker portfolio across Equity, Gold & Silver, ETFs, and REITs & InvITs.",
    ),
    GuruNavItem(
        key="dhan_holdings",
        title="Dhan Holdings",
        group="portfolio",
        icon=":material/account_balance_wallet:",
        description="Dhan broker portfolio across Equity, Gold & Silver, ETFs, and REITs & InvITs.",
    ),
    GuruNavItem(
        key="zerodha_holdings",
        title="Zerodha Holdings",
        group="portfolio",
        icon=":material/account_balance_wallet:",
        description="Zerodha broker portfolio across Equity, Gold & Silver, ETFs, and REITs & InvITs.",
    ),
    GuruNavItem(
        key="paiso_ka_jungle",
        title="Firstock Paiso Ka Jungle",
        group="portfolio",
        icon=":material/park:",
        description="Track SIP & lump-sum PED buckets in index/thematic ETFs.",
    ),
)

GURU_NAV_BY_KEY: dict[str, GuruNavItem] = {item.key: item for item in GURU_NAV_ITEMS}

_PKJ_DEFAULT_PEDS: list[tuple[str, str]] = [
    ("pkj_sbi_nifty50", "SBI NIFTY50 PKP"),
    ("pkj_nippon_itbees", "NIPPON ITBEES PKP"),
]


# ── Shared Helpers ───────────────────────────────────────────────────────────────────────────


def _make_strategy_cfg(key: str, title: str, sample_filename: str = "nifty50_stocks.csv") -> StrategyConfig:
    return StrategyConfig(key=key, title=title, sample_filename=sample_filename, description=title)


@st.cache_data(ttl=3600, show_spinner=False)
def _load_sample_symbols(filename: str) -> list[file_parser.StockInput]:
    path = SAMPLE_DIR / filename
    if not path.exists():
        return []
    return file_parser.parse_uploaded_file(path.name, path.read_bytes())


def _default_inputs_for_preset(preset: str) -> list[file_parser.StockInput]:
    if preset == "nifty50":
        return _load_sample_symbols("nifty50_stocks.csv")
    if preset == "niftynext50":
        return _load_sample_symbols("niftynext50_stocks.csv")
    if preset == "niftylargecap250":
        return _load_sample_symbols("niftylargemidcap250_stocks.csv")
    if preset == "nifty100":
        return _load_sample_symbols("nifty100_cool_stocks.csv")
    if preset == "banknifty":
        return [file_parser.StockInput(s, s) for s in DEFAULT_BANKNIFTY_SYMBOLS]
    if preset == "gold_silver":
        return [file_parser.StockInput(s, s) for s in DEFAULT_GOLD_SILVER_ETFS]
    if preset == "etf_shop":
        return [file_parser.StockInput(s, ETF_UNDERLYING_MAP.get(s, s)) for s in DEFAULT_ETF_SHOP_SYMBOLS]
    if preset == "reits_invits":
        return [file_parser.StockInput(r["symbol"], r["name"]) for r in DEFAULT_REITS_INVITS]
    return [file_parser.StockInput(s, s) for s in ("RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK")]


def _parse_text_symbols(raw_text: str) -> list[file_parser.StockInput]:
    seen: set[str] = set()
    out: list[file_parser.StockInput] = []
    tokens = re.split(r"[\s,;]+", raw_text.strip())
    for tok in tokens:
        sym = file_parser.normalize_symbol(tok)
        if sym and sym not in seen:
            seen.add(sym)
            out.append(file_parser.StockInput(symbol=sym, company_name=sym))
    return out


def _ensure_guru_state(
    scan_key: str,
    user: CurrentUser,
    preset: str = "nifty50",
) -> dict[str, Any]:
    root = st.session_state.setdefault("guru_scanner_state", {})
    user_bucket = root.setdefault(user.user_id, {})
    if scan_key not in user_bucket:
        watchlist, latest = storage.load_guru_bootstrap(scan_key, user_id=user.user_id)

        stocks: list[file_parser.StockInput] = []
        source_filename: str | None = None
        if watchlist is not None:
            stocks = list(watchlist["stocks"])  # type: ignore[arg-type]
            source_filename = watchlist.get("source_filename")  # type: ignore[assignment]

        results: list[dict[str, Any]] = []
        status_label = ""
        if latest is not None:
            raw_rows = latest.get("rows") or []
            if isinstance(raw_rows, list):
                results = [r for r in raw_rows if isinstance(r, dict)]
            status_label = f"Restored '{latest['name']}' ({len(results)} items)"
            if not source_filename:
                source_filename = latest.get("source_filename")  # type: ignore[assignment]
            if not stocks and results:
                stocks = [
                    file_parser.StockInput(
                        symbol=str(r["symbol"]),
                        company_name=str(r.get("company_name") or r.get("underlying") or r["symbol"]),
                    )
                    for r in results
                    if r.get("symbol")
                ]

        if not stocks:
            stocks = _default_inputs_for_preset(preset)

        user_bucket[scan_key] = {
            "stocks": stocks,
            "source_filename": source_filename,
            "last_upload_token": None,
            "results": results,
            "status_label": status_label,
        }
    return user_bucket[scan_key]


def _render_links_bar(symbol: str | None, key_prefix: str) -> None:
    if symbol:
        clean = quote(symbol.strip().upper(), safe="")
        c1, c2, c3 = st.columns(3)
        c1.link_button(
            f"NSE Quote ({symbol})",
            url=f"https://www.nseindia.com/get-quotes/equity?symbol={clean}",
            icon=":material/show_chart:",
            type="primary",
            width="stretch",
        )
        c2.link_button(
            f"TradingView ({symbol})",
            url=f"https://in.tradingview.com/chart/?symbol=NSE%3A{clean}&interval=D",
            icon=":material/candlestick_chart:",
            width="stretch",
        )
        c3.link_button(
            f"Screener.in ({symbol})",
            url=f"https://www.screener.in/company/{clean}/consolidated/",
            icon=":material/search:",
            width="stretch",
        )
    else:
        st.caption("Select a row in the table to open NSE Quote, TradingView, or Screener.in.")


def _to_excel(df: pd.DataFrame, sheet_name: str = "Scan") -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name[:31])
    return buf.getvalue()


def _render_generic_scanner(
    scan_key: str,
    title: str,
    user: CurrentUser,
    runner: Callable[..., list[dict[str, Any]]],
    *,
    preset: str = "nifty50",
    preset_label: str = "Load Defaults",
    show_ref_date: bool = True,
    columns_order: list[str] | None = None,
    extra_filter_fn: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    runner_kwargs: dict[str, Any] | None = None,
    pre_table_fn: Callable[[list[dict[str, Any]]], None] | None = None,
    post_results_fn: Callable[[list[dict[str, Any]]], None] | None = None,
) -> None:
    """Reusable full-featured strategy scanner UI with persisted upload, snapshot archive & NSE backend."""
    state = _ensure_guru_state(scan_key, user, preset=preset)
    kw = dict(runner_kwargs or {})
    section_icon = (
        "icon_cool.jpg"
        if scan_key == "cool_cool"
        else ("icon_fundamental.jpg" if scan_key in ("ltha", "valuation_stocks", "post_rd") else "icon_strategy.jpg")
    )

    with st.container(border=True):
        render_section_emblem_header(
            "Stock list upload & NSE refresh",
            f"Uploaded CSV/XLSX/TXT or loaded presets are saved permanently to your account for {title}.",
            icon_file=section_icon,
        )
        tab_sym, tab_file = st.tabs(["Symbols & Preset", "Upload CSV / Excel / TXT"])
        with tab_sym:
            default_txt = ", ".join(s.symbol for s in state["stocks"])
            raw_syms = st.text_area(
                "NSE symbols",
                value=default_txt,
                height=78,
                placeholder="RELIANCE, TCS, INFY or one per line...",
                key=f"{scan_key}_sym_input",
            )
        with tab_file:
            uploaded = st.file_uploader(
                f"Upload {title} stocks file (CSV, XLSX, or TXT)",
                type=["csv", "xlsx", "xls", "txt"],
                key=f"{scan_key}_uploader",
                help="Uploaded symbols are saved permanently to your account so you can refresh anytime without re-uploading.",
            )
            if uploaded is not None:
                token = f"{uploaded.name}:{uploaded.size}"
                if token != state.get("last_upload_token"):
                    try:
                        parsed = file_parser.parse_uploaded_file(uploaded.name, uploaded.getvalue())
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        state["stocks"] = parsed
                        state["source_filename"] = uploaded.name
                        state["last_upload_token"] = token
                        storage.save_watchlist(
                            strategy=scan_key,
                            stocks=parsed,
                            source_filename=uploaded.name,
                            user_id=user.user_id,
                        )
                        st.success(
                            f"Saved {len(parsed)} symbol(s) from '{uploaded.name}'. Click 'Fetch & Save from NSE' to pull latest trading-day data."
                        )

        c_controls = st.container(horizontal=True, vertical_alignment="bottom")
        with c_controls:
            ref_d: date | None = None
            if show_ref_date:
                today = today_ist()
                ref_d = st.date_input(
                    "Reference date",
                    value=today,
                    max_value=today,
                    key=f"{scan_key}_ref_date",
                )
            run_clicked = st.button(
                "Fetch & Save from NSE",
                type="primary",
                icon=":material/sync:",
                key=f"{scan_key}_run_btn",
            )
            preset_clicked = st.button(
                preset_label,
                icon=":material/dataset:",
                key=f"{scan_key}_preset_btn",
            )

        if state["stocks"]:
            preview_syms = ", ".join(s.symbol for s in state["stocks"][:6])
            suffix = f" (+{len(state['stocks']) - 6} more)" if len(state["stocks"]) > 6 else ""
            src_name = state.get("source_filename") or f"preset_{preset}.csv"
            st.caption(f"Saved list ({src_name}, {len(state['stocks'])} symbols): {preview_syms}{suffix}")

        if preset_clicked:
            preset_stocks = _default_inputs_for_preset(preset)
            state["stocks"] = preset_stocks
            state["source_filename"] = f"preset_{preset}.csv"
            storage.save_watchlist(
                strategy=scan_key,
                stocks=preset_stocks,
                source_filename=state["source_filename"],
                user_id=user.user_id,
            )
            st.rerun()

        def _execute_and_persist_scan(stocks_to_scan: list[file_parser.StockInput]) -> None:
            if not stocks_to_scan:
                st.warning("Enter or upload at least one valid NSE symbol.")
                return
            storage.save_watchlist(
                strategy=scan_key,
                stocks=stocks_to_scan,
                source_filename=state.get("source_filename"),
                user_id=user.user_id,
            )
            with st.spinner(f"Fetching official NSE data for {len(stocks_to_scan)} symbol(s)..."):
                exec_kw = dict(kw)
                if show_ref_date and ref_d is not None:
                    exec_kw["ref_date"] = ref_d
                exec_kw.setdefault(
                    "name_hints",
                    {s.symbol: s.company_name for s in stocks_to_scan if s.company_name and s.company_name != s.symbol},
                )
                import inspect

                sig = inspect.signature(runner)
                accepted = {k: v for k, v in exec_kw.items() if k in sig.parameters}
                rows = runner([s.symbol for s in stocks_to_scan], **accepted)

            snap_id = storage.save_fundamental_scan(
                rows=rows,
                strategy=scan_key,
                name=f"{title} ({datetime.now().strftime('%d %b %H:%M')})",
                source_filename=state.get("source_filename"),
                user_id=user.user_id,
            )
            _invalidate_db_caches()
            state["results"] = rows
            state["status_label"] = (
                f"Saved scan #{snap_id} ({len(rows)} items) at {datetime.now().strftime('%d %b %Y %H:%M:%S')}"
            )
            st.rerun()

        if run_clicked:
            parsed = _parse_text_symbols(raw_syms)
            if not parsed:
                parsed = list(state["stocks"])
            else:
                existing_names = {s.symbol: s.company_name for s in state["stocks"]}
                parsed = [
                    file_parser.StockInput(s.symbol, existing_names.get(s.symbol, s.symbol))
                    for s in parsed
                ]
                state["stocks"] = parsed
            _execute_and_persist_scan(list(state["stocks"]))

    results: list[dict[str, Any]] = list(state.get("results") or [])
    if state.get("status_label"):
        st.caption(str(state["status_label"]))

    if not results:
        st.info(f"Click **Fetch & Save from NSE** to fetch live/latest NSE data for **{title}**.")
        return

    ok_rows = [r for r in results if not r.get("error")]
    err_rows = [r for r in results if r.get("error")]

    # Build export dataframe cleanly from valid rows first
    clean_base_rows = ok_rows if ok_rows else results
    hidden_internal = {"error", "car_yet_to_come_days", "yet_to_come_in"}
    df_all_base = pd.DataFrame(clean_base_rows)
    if columns_order and not df_all_base.empty:
        c_ord = [c for c in columns_order if c in df_all_base.columns]
        c_ext = [c for c in df_all_base.columns if c not in c_ord and c not in hidden_internal]
        export_full_df = df_all_base[c_ord + c_ext]
    elif not df_all_base.empty:
        export_full_df = df_all_base[[c for c in df_all_base.columns if c not in hidden_internal]]
    else:
        export_full_df = df_all_base

    # Refresh, Archive Named Snapshot, Saved Snapshots & Export Card (matching NIFTY50 RSI & EMA)
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="bottom"):
            refresh_btn_clicked = st.button(
                "Refresh Latest (NSE)",
                icon=":material/refresh:",
                key=f"{scan_key}_refresh_btn",
                disabled=len(state["stocks"]) == 0,
                help="Re-fetch your persisted symbol list from NSE based on the last trading day and save.",
            )
            snapshot_name = st.text_input(
                "Archive snapshot name",
                placeholder=f"Snapshot {datetime.now().strftime('%d %b %Y %H:%M')}",
                key=f"{scan_key}_snap_name",
            )
            save_snap_clicked = st.button(
                "Save Snapshot",
                icon=":material/save:",
                key=f"{scan_key}_save_snap_btn",
            )
            ts = datetime.now().strftime("%Y%m%d_%H%M")
            st.download_button(
                "Export CSV",
                data=export_full_df.to_csv(index=False).encode("utf-8"),
                file_name=f"{scan_key}_{ts}.csv",
                mime="text/csv",
                icon=":material/download:",
                key=f"{scan_key}_csv",
            )
            st.download_button(
                "Export XLSX",
                data=_to_excel(export_full_df, scan_key),
                file_name=f"{scan_key}_{ts}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                icon=":material/table_view:",
                key=f"{scan_key}_xlsx",
            )

        if refresh_btn_clicked:
            _execute_and_persist_scan(list(state["stocks"]))

        if save_snap_clicked:
            clean_name = snapshot_name.strip() or f"{title} ({datetime.now().strftime('%d %b %Y %H:%M')})"
            saved_id = storage.save_fundamental_scan(
                rows=results,
                strategy=scan_key,
                name=clean_name,
                source_filename=state.get("source_filename"),
                user_id=user.user_id,
            )
            _invalidate_db_caches()
            state["status_label"] = f"Archived snapshot #{saved_id} at {datetime.now().strftime('%d %b %Y %H:%M:%S')}"
            st.success(f"Archived snapshot #{saved_id} for '{title}'.")

        saved_snaps = _cached_list_guru_snapshots(scan_key, user.user_id, _db_cache_scope())
        if saved_snaps:
            hist_exp = st.expander(
                f"Saved snapshots ({len(saved_snaps)})",
                icon=":material/history:",
                on_change="rerun",
            )
            if hist_exp.open:
                with hist_exp:
                    snap_labels = {
                        int(s["id"]): f"{s['name']} ({s['stock_count']} items) — {s['created_at']}"
                        for s in saved_snaps
                    }
                    with st.container(horizontal=True, vertical_alignment="bottom"):
                        chosen_id = st.selectbox(
                            "Select saved snapshot",
                            options=list(snap_labels.keys()),
                            format_func=lambda sid: snap_labels[sid],
                            key=f"{scan_key}_saved_snap_sel",
                        )
                        if st.button("Load", key=f"{scan_key}_load_snap_btn", icon=":material/history:"):
                            loaded = storage.load_fundamental_scan_by_id(int(chosen_id))
                            if loaded is not None:
                                l_rows = [r for r in (loaded.get("rows") or []) if isinstance(r, dict)]
                                state["results"] = l_rows
                                if l_rows:
                                    state["stocks"] = [
                                        file_parser.StockInput(
                                            symbol=str(r["symbol"]),
                                            company_name=str(r.get("company_name") or r.get("underlying") or r["symbol"]),
                                        )
                                        for r in l_rows
                                        if r.get("symbol")
                                    ]
                                state["source_filename"] = loaded.get("source_filename") or state.get("source_filename")
                                state["status_label"] = f"Loaded snapshot '{loaded['name']}' ({loaded['created_at']})"
                                st.rerun()
                        if st.button("Delete", key=f"{scan_key}_del_snap_btn", icon=":material/delete:"):
                            storage.delete_fundamental_scan(int(chosen_id))
                            _invalidate_db_caches()
                            st.toast("Snapshot deleted.", icon=":material/delete:")
                            st.rerun()

    k1, k2, k3 = st.columns(3)
    k1.metric("Symbols Scanned", len(results), border=True, height="stretch")
    k2.metric("Loaded OK", len(ok_rows), border=True, height="stretch")
    dates = [str(r.get("ref_date") or "") for r in ok_rows if r.get("ref_date")]
    k3.metric("Trading Date", max(dates) if dates else "—", border=True, height="stretch")

    if pre_table_fn is not None and ok_rows:
        pre_table_fn(ok_rows)

    base_for_display = ok_rows if ok_rows else results
    if extra_filter_fn is not None:
        display_rows = extra_filter_fn(base_for_display)
    else:
        search_q = st.text_input(
            f"Search {title}",
            placeholder="Filter by symbol or name...",
            key=f"{scan_key}_search",
            label_visibility="collapsed",
        )
        clean_q = search_q.strip().lower()
        display_rows = (
            [
                r
                for r in base_for_display
                if clean_q in str(r.get("symbol", "")).lower()
                or clean_q in str(r.get("company_name") or r.get("underlying") or "").lower()
            ]
            if clean_q
            else base_for_display
        )

    if scan_key != "cool_cool" and any(
        any(k in r for k in ("zone", "gtt_output", "week52_low_date"))
        for r in display_rows
        if isinstance(r, dict)
    ):
        display_rows = sort_by_zone_and_low_date(display_rows)

    df = pd.DataFrame(display_rows)
    if df.empty:
        st.info("No rows match the current filter.")
    else:
        if "#" in (columns_order or []) and "#" not in df.columns:
            df.insert(0, "#", range(1, len(df) + 1))
        elif "#" in df.columns:
            df["#"] = range(1, len(df) + 1)

        if columns_order:
            cols = [c for c in columns_order if c in df.columns]
            extra = [c for c in df.columns if c not in cols and c not in hidden_internal]
            df_show = df[cols + extra]
        else:
            cols = [c for c in df.columns if c not in hidden_internal]
            df_show = df[cols]

        sel_state_key = f"{scan_key}_sel_sym"
        sel_sym = st.session_state.get(sel_state_key)
        if sel_sym and "symbol" in df_show.columns and sel_sym not in df_show["symbol"].tolist():
            sel_sym = None
        render_strategy_pulse_charts(df_show, scan_key, title)
        _render_links_bar(sel_sym, scan_key)

        evt = st.dataframe(
            style_scanner_dataframe(df_show),
            column_config=_build_strategy_col_config(df_show),
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key=f"{scan_key}_df",
            alt=f"{title} screener table powered by NSE MCP and NSE official APIs",
        )
        sel_rows = evt.selection.rows if evt and getattr(evt, "selection", None) else []
        if sel_rows and "symbol" in df_show.columns:
            picked = str(df_show.iloc[sel_rows[0]]["symbol"])
            if picked != st.session_state.get(sel_state_key):
                st.session_state[sel_state_key] = picked
                st.rerun()

    if post_results_fn is not None:
        post_results_fn(base_for_display)

    if err_rows:
        missing_syms = ", ".join(str(er.get("symbol")) for er in err_rows[:12])
        more_txt = f" (+{len(err_rows) - 12} more)" if len(err_rows) > 12 else ""
        st.caption(f"Skipped {len(err_rows)} symbol(s) without NSE quote data: {missing_syms}{more_txt}")


# ── Advanced Magic BOX Range (±2.75%) + Tension-Free Investment Plan ────────────────────────


def _render_advanced_box_and_plan(
    open_buys: list[dict[str, object]],
    scan_key: str,
    plan_key: str,
    user: CurrentUser,
    brand: str = "GURU Magic BOX",
) -> None:
    guru_cache = st.session_state.get("guru_scanner_state", {}).get(user.user_id, {})
    screener_rows = (guru_cache.get(scan_key) or {}).get("results") or []
    pwh_map = {str(d.get("symbol", "")): d.get("prev_week_high") for d in screener_rows if d.get("symbol")}
    cp_map = {str(d.get("symbol", "")): d.get("current_price") for d in screener_rows if d.get("symbol")}

    with st.expander(f"Advanced {brand} ±2.75% Range", expanded=True, icon=":material/grid_view:"):
        if not open_buys:
            st.info(f"Add a BUY position above to compute the ±2.75% {brand} accumulation range.")
        else:
            latest_by_sym: dict[str, dict[str, object]] = {}
            for row in open_buys:
                sym = str(row["symbol"])
                bdt = str(row.get("buy_date") or "")
                if sym not in latest_by_sym or bdt > str(latest_by_sym[sym].get("buy_date") or ""):
                    latest_by_sym[sym] = row

            range_rows = []
            for sym, row in latest_by_sym.items():
                bp = float(row.get("buy_price") or 0)
                if bp <= 0:
                    continue
                lo = round(bp * (1 - 0.0275), 2)
                hi = round(bp * (1 + 0.0275), 2)
                pwh = pwh_map.get(sym)
                cp = cp_map.get(sym)
                pct_pwh = round((cp - pwh) / pwh * 100, 2) if cp and pwh and pwh > 0 else None
                if pwh is not None:
                    acc = "Not Buy" if lo <= pwh <= hi else "Buy"
                else:
                    acc = "Run screener tab"
                range_rows.append(
                    {
                        "Symbol": sym,
                        "Company": row.get("company_name") or sym,
                        "Buy Price (₹)": bp,
                        "±2.75% Range": f"₹{lo:,.2f} — ₹{hi:,.2f}",
                        "Prev Wk High (₹)": pwh,
                        "% vs Prev Wk High": pct_pwh,
                        "Accumulate": acc,
                    }
                )
            if range_rows:
                st.dataframe(
                    style_scanner_dataframe(pd.DataFrame(range_rows)),
                    width="stretch",
                    hide_index=True,
                    alt=f"{brand} ±2.75% accumulation range analysis",
                )

    with st.expander("Tension-Free Investment Plan Calculator", expanded=False, icon=":material/calculate:"):
        saved = storage.load_user_plan(plan_key, user_id=user.user_id) or {}
        c1, c2, c3, c4 = st.columns(4)
        amt = c1.number_input(
            "Amount per stock (₹)",
            min_value=1000.0,
            value=float(saved.get("amount", 30000.0)),
            step=5000.0,
            key=f"{plan_key}_amt",
        )
        inst = c2.number_input(
            "Instruments",
            min_value=1,
            value=int(saved.get("instruments", 12)),
            step=1,
            key=f"{plan_key}_inst",
        )
        fpct = c3.number_input(
            "First Lump Sum %",
            min_value=0.0,
            max_value=100.0,
            value=float(saved.get("first_pct", 20.0)),
            step=5.0,
            key=f"{plan_key}_fpct",
        )
        sips = c4.number_input(
            "SIP Instalments",
            min_value=1,
            value=int(saved.get("sips", 15)),
            step=1,
            key=f"{plan_key}_sips",
        )
        plan = tension_free_plan(amt, int(inst), fpct, int(sips))
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Planned Capital", f"₹{plan['total_planned']:,.0f}", border=True)
        m2.metric("1st Tranche / Stock", f"₹{plan['first']:,.0f}", border=True)
        m3.metric("SIP / Stock / Tranche", f"₹{plan['sip']:,.0f}", border=True)
        m4.metric("Remaining / Stock", f"₹{plan['remaining']:,.0f}", border=True)

        b1, b2 = st.columns([1, 1])
        if b1.button("Save Plan", icon=":material/save:", key=f"{plan_key}_save"):
            storage.save_user_plan(
                plan_key,
                {"amount": amt, "instruments": int(inst), "first_pct": fpct, "sips": int(sips)},
                user_id=user.user_id,
            )
            st.success("Saved investment plan.")
        if b2.button("Reset Plan", icon=":material/restart_alt:", key=f"{plan_key}_del"):
            storage.delete_user_plan(plan_key, user_id=user.user_id)
            st.rerun()


# ── Current Strategies Page Renderers ────────────────────────────────────────────────────────


def render_magic_box_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        [
            "NIFTY50 Strategy",
            "NIFTY50 Holdings",
            "REIT & InvIT Strategy",
            "REIT & InvIT Holdings",
            "NIFTYNEXT50 Strategy",
            "NIFTYNEXT50 Holdings",
            "REIT & InvIT Reference",
        ],
        key="tabs_nicolas_darvas",
        on_change="rerun",
    )
    darvas_cols = [
        "symbol",
        "company_name",
        "current_price",
        "pct_change",
        "zone",
        "prev_week_high",
        "prev_week_high_rounded",
        "breakout",
        "week52_high",
        "week52_low",
        "pct_from_52w_high",
        "pct_above_52w_low",
        "ref_date",
        "w52_source",
    ]
    with tabs[0]:
        if tabs[0].open:
            _render_generic_scanner(
                "darvas",
                "NIFTY50 GURU Magic BOX",
                user,
                run_darvas_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
                columns_order=_DARVAS_TABLE_COLS,
            )
    with tabs[1]:
        if tabs[1].open:
            cfg = _make_strategy_cfg("darvas_equity", "NIFTY50 GURU Magic BOX", "nifty50_stocks.csv")
            render_holdings_tab(
                cfg,
                user,
                after_open_positions_fn=lambda rows: _render_advanced_box_and_plan(
                    rows, "darvas", "plan_darvas", user, "GURU Magic BOX"
                ),
            )
    with tabs[2]:
        if tabs[2].open:
            _render_generic_scanner(
                "reit_invit",
                "REIT & InvIT Strategy",
                user,
                run_reit_invit_scan,
                preset="reits_invits",
                preset_label="Load All REITs/InvITs",
                columns_order=_DARVAS_TABLE_COLS,
            )
    with tabs[3]:
        if tabs[3].open:
            render_holdings_tab(
                _make_strategy_cfg("reits_invits", "REITs & InvITs"), user
            )
    with tabs[4]:
        if tabs[4].open:
            _render_generic_scanner(
                "darvas_nn50",
                "NIFTYNEXT50 GURU Magic BOX",
                user,
                run_darvas_scan,
                preset="niftynext50",
                preset_label="Load NIFTYNEXT50",
                columns_order=_DARVAS_TABLE_COLS,
            )
    with tabs[5]:
        if tabs[5].open:
            cfg_nn = _make_strategy_cfg(
                "darvas_equity_nn50", "NIFTYNEXT50 GURU Magic BOX", "niftynext50_stocks.csv"
            )
            render_holdings_tab(
                cfg_nn,
                user,
                after_open_positions_fn=lambda rows: _render_advanced_box_and_plan(
                    rows, "darvas_nn50", "plan_darvas_nn50", user, "NIFTYNEXT50 Magic BOX"
                ),
            )
    with tabs[6]:
        if tabs[6].open:
            st.caption("Official NSE Quote API (`RR` / `IV` / `IL` series) reference universe for REITs & InvITs.")
            _render_generic_scanner(
                "reit_reference",
                "REIT & InvIT Reference",
                user,
                run_reit_invit_scan,
                preset="reits_invits",
                preset_label="Load Reference Universe",
                columns_order=_DARVAS_TABLE_COLS,
            )


def render_peace_of_mind_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        [
            "GURU POM NIFTY50",
            "GURU POM NIFTY50 Holdings",
            "GURU POM BANKNIFTY",
            "GURU POM BANKNIFTY Holdings",
            "Gold & Silver",
            "Gold & Silver Holdings",
        ],
        key="tabs_khazana",
        on_change="rerun",
    )
    specs = [
        (0, 1, "khazana", "GURU POM NIFTY50", "khazana_equity", "nifty50", "Load NIFTY50", "nifty50_stocks.csv"),
        (2, 3, "pom_banknifty", "GURU POM BANKNIFTY", "pom_banknifty_equity", "banknifty", "Load BANKNIFTY", "nifty50_stocks.csv"),
        (4, 5, "gold_silver", "Gold and Silver", "gold_silver_equity", "gold_silver", "Load Gold/Silver ETFs", "nifty50_stocks.csv"),
    ]
    for t_scan, t_hold, skey, slabel, hkey, preset, plabel, sample_fn in specs:
        with tabs[t_scan]:
            if tabs[t_scan].open:
                _render_generic_scanner(
                    skey,
                    slabel,
                    user,
                    run_darvas_scan,
                    preset=preset,
                    preset_label=plabel,
                    columns_order=_DARVAS_TABLE_COLS,
                )
        with tabs[t_hold]:
            if tabs[t_hold].open:
                cfg = _make_strategy_cfg(hkey, slabel, sample_fn)
                render_holdings_tab(
                    cfg,
                    user,
                    after_open_positions_fn=lambda rows, sk=skey, sl=slabel: _render_advanced_box_and_plan(
                        rows, sk, f"plan_{sk}", user, sl
                    ),
                )


def render_etf_strategy_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        [
            "20DMA ETF SHOP DAILY",
            "20 DMA ETF Holdings",
            "ETF magic SIP (124 DMA)",
            "ETF Magic Holdings",
            "ETF Live (NSE)",
        ],
        key="tabs_etf_strategy",
        on_change="rerun",
    )
    with tabs[0]:
        if tabs[0].open:
            _render_generic_scanner(
                "etf_dma",
                "20DMA ETF SHOP DAILY",
                user,
                run_etf_dma_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )
    with tabs[1]:
        if tabs[1].open:
            render_holdings_tab(_make_strategy_cfg("etf_20dma_equity", "20 DMA ETF"), user)
    with tabs[2]:
        if tabs[2].open:
            _render_generic_scanner(
                "etf_magic_sip",
                "ETF magic SIP",
                user,
                run_etf_magic_sip_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )
    with tabs[3]:
        if tabs[3].open:
            render_holdings_tab(_make_strategy_cfg("etf_magic_equity", "ETF Magic SIP"), user)
    with tabs[4]:
        if tabs[4].open:
            if st.button("Fetch Live NSE ETFs", type="primary", icon=":material/refresh:", key="fetch_live_etf_btn"):
                with st.spinner("Fetching official NSE `/api/etf` market watch..."):
                    payload = nse_mcp_client.fetch_nse_etf_live()
                    st.session_state["live_nse_etf_payload"] = payload
            payload = st.session_state.get("live_nse_etf_payload")
            if payload:
                if payload.get("error"):
                    st.error(payload["error"])
                else:
                    st.caption(f"Official NSE timestamp: {payload.get('timestamp') or 'Live'}")
                    rows = payload.get("rows") or []
                    clean_rows = [
                        {
                            "Symbol": r.get("symbol"),
                            "Underlying": r.get("assets"),
                            "LTP": r.get("ltP"),
                            "Change %": r.get("per"),
                            "Volume": r.get("qty"),
                            "52W High": r.get("wkHi"),
                            "52W Low": r.get("wkLo"),
                            "NAV": r.get("nav"),
                        }
                        for r in rows
                        if isinstance(r, dict)
                    ]
                    st.dataframe(
                        pd.DataFrame(clean_rows),
                        width="stretch",
                        hide_index=True,
                        alt="Live NSE ETF market feed",
                    )


def render_reverse_box_page(user: CurrentUser) -> None:
    tab_scan, tab_hold = st.tabs(
        ["GURU Reverse BOX Scan", "GURU Reverse BOX Holdings"],
        key="tabs_reverse_db",
        on_change="rerun",
    )
    with tab_scan:
        if tab_scan.open:
            _render_generic_scanner(
                "reverse_db",
                "GURU Reverse BOX (20 DMA)",
                user,
                run_etf_dma_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )
    with tab_hold:
        if tab_hold.open:
            render_holdings_tab(_make_strategy_cfg("reverse_db_equity", "GURU Reverse BOX"), user)


def render_bullish_candle_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        [
            "Bullish Candle Scanner",
            "Harami Holdings",
            "Engulfing Holdings",
            "Piercing Line Holdings",
        ],
        key="tabs_bullish_candle",
        on_change="rerun",
    )
    with tabs[0]:
        if tabs[0].open:
            gtt_amt = st.number_input(
                "GTT Allocation per Stock (₹)",
                min_value=1000.0,
                value=10000.0,
                step=1000.0,
                key="bc_gtt_amt",
            )

            def _bc_post(rows: list[dict[str, Any]]) -> None:
                matched = [r for r in rows if r.get("any_match")]
                if matched:
                    st.subheader(f"Matched Bullish Patterns ({len(matched)})", anchor=False)
                    out = []
                    for r in matched:
                        out.append(
                            {
                                "Symbol": r["symbol"],
                                "Company": r["company_name"],
                                "Price (₹)": r["current_price"],
                                "Patterns": r["patterns"],
                                "Body Ratio": r["body_ratio"],
                                "GTT Units": units_for(gtt_amt, r["current_price"]),
                            }
                        )
                    st.dataframe(
                        pd.DataFrame(out),
                        width="stretch",
                        hide_index=True,
                        alt="Stocks matching Bullish Harami, Bullish Engulfing, or Piercing Line",
                    )

            _render_generic_scanner(
                "bullish_candle",
                "Bullish Candle Scanner",
                user,
                run_bullish_candle_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
                post_results_fn=_bc_post,
            )
    for tab_idx, hkey, hlabel in (
        (1, "bullish_harami_equity", "Bullish Harami"),
        (2, "bullish_engulfing_equity", "Bullish Engulfing"),
        (3, "piercing_line_equity", "Piercing Line"),
    ):
        with tabs[tab_idx]:
            if tabs[tab_idx].open:
                render_holdings_tab(_make_strategy_cfg(hkey, hlabel), user)


def render_heikin_ashi_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        [
            "Heikin Ashi Scanner",
            "EMA7xEMA22 Holdings",
            "All EMAs Holdings",
            "Near EMA7 Holdings",
        ],
        key="tabs_heikin_ashi",
        on_change="rerun",
    )
    with tabs[0]:
        if tabs[0].open:
            gtt_amt = st.number_input(
                "GTT Allocation per Stock (₹)",
                min_value=1000.0,
                value=10000.0,
                step=1000.0,
                key="ha_gtt_amt",
            )

            def _ha_post(rows: list[dict[str, Any]]) -> None:
                hits = [r for r in rows if r.get("cross722") or r.get("crossall") or r.get("nearema7")]
                if hits:
                    st.subheader(f"Active Heikin-Ashi Setups ({len(hits)})", anchor=False)
                    out = [
                        {
                            "Symbol": r["symbol"],
                            "Price (₹)": r["current_price"],
                            "HA Close": r["ha_close"],
                            "EMA7 x EMA22": r["sig_7_22"],
                            "All EMAs": r["sig_all"],
                            "Near EMA7": r["sig_e7"],
                            "Gap %": r["gap_e7"],
                            "GTT Units": units_for(gtt_amt, r["current_price"]),
                        }
                        for r in hits
                    ]
                    st.dataframe(
                        pd.DataFrame(out),
                        width="stretch",
                        hide_index=True,
                        alt="Active Heikin-Ashi EMA signals with GTT units",
                    )

            _render_generic_scanner(
                "heikin_ashi",
                "Heikin Ashi EMA Scanner",
                user,
                run_heikin_ashi_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
                post_results_fn=_ha_post,
            )
    for tab_idx, hkey, hlabel in (
        (1, "ha_ema722_equity", "HA EMA7xEMA22 Cross"),
        (2, "ha_all_ema_equity", "HA Above All EMAs"),
        (3, "ha_ema7_equity", "HA Near EMA7"),
    ):
        with tabs[tab_idx]:
            if tabs[tab_idx].open:
                render_holdings_tab(_make_strategy_cfg(hkey, hlabel), user)


def render_etf_shop_page(user: CurrentUser) -> None:
    tab_shop, tab_hold = st.tabs(
        ["Today Buy Lists & All ETFs", "ETF SHOP Holdings"],
        key="tabs_etf_shop",
        on_change="rerun",
    )
    with tab_shop:
        if tab_shop.open:
            gtt_amt = st.number_input(
                "GTT Buy Budget per ETF (₹)",
                min_value=1000.0,
                value=10000.0,
                step=1000.0,
                key="etf_shop_gtt_amt",
            )

            def _etf_cards_html(top: dict[str, list[dict[str, Any]]]) -> str:
                def _zone_badge(z: str) -> str:
                    zl = z.lower()
                    if "green" in zl:
                        return f"<span style='background:var(--guru-card-green-bg,#dff3e7);color:var(--guru-card-green-fg,#15803d);padding:2px 8px;border-radius:999px;font-weight:700;font-size:0.74rem;'>{z}</span>"
                    if "red" in zl:
                        return f"<span style='background:var(--guru-card-red-bg,#fbe0e0);color:var(--guru-card-red-fg,#b91c1c);padding:2px 8px;border-radius:999px;font-weight:700;font-size:0.74rem;'>{z}</span>"
                    return f"<span>{z}</span>"

                def _card_block(title_txt: str, accent: str, border_rgba: str, head_bg: str, metric_hdr: str, items: list[dict[str, Any]], m_key: str, m_fmt: str) -> str:
                    rows_html = ""
                    for idx, r in enumerate(items, start=1):
                        val = r.get(m_key)
                        m_str = format(float(val), m_fmt) if val is not None else "—"
                        cmp_v = r.get("cmp")
                        cmp_str = f"₹{float(cmp_v):,.2f}" if cmp_v is not None else "—"
                        units_v = units_for(gtt_amt, cmp_v)
                        u_str = f"{units_v:g}" if units_v is not None else "—"
                        zone_str = str(r.get("gtt_output") or "—")
                        rows_html += (
                            f"<tr style='border-bottom:1px solid rgba(148,163,184,0.22);'>"
                            f"<td style='padding:6px 9px;font-weight:700;'>#{idx}</td>"
                            f"<td style='padding:6px 9px;text-align:right;font-weight:600;'>{m_str}</td>"
                            f"<td style='padding:6px 9px;font-weight:700;'>NSE:{r['symbol']}</td>"
                            f"<td style='padding:6px 9px;text-align:right;'>{cmp_str}</td>"
                            f"<td style='padding:6px 9px;'>{_zone_badge(zone_str)}</td>"
                            f"<td style='padding:6px 9px;text-align:right;font-weight:700;'>{u_str}</td></tr>"
                        )
                    if not items:
                        rows_html = "<tr><td colspan='6' style='padding:8px 10px;opacity:0.82;'>No qualifying ETFs yet.</td></tr>"
                    th = "style='padding:6px 9px;text-align:left;font-size:0.73rem;font-weight:700;opacity:0.9;border-bottom:1px solid rgba(148,163,184,0.3);'"
                    return (
                        f"<div style='border:1.5px solid {border_rgba};border-radius:12px;overflow:hidden;margin-bottom:0.85rem;'>"
                        f"<div style='background:{head_bg};color:{accent};font-weight:800;padding:7px 12px;font-size:0.88rem;'>{title_txt}</div>"
                        f"<div style='overflow-x:auto;'><table style='width:100%;border-collapse:collapse;font-size:0.82rem;'>"
                        f"<thead><tr><th {th}>Rank</th><th {th}>{metric_hdr}</th><th {th}>ETF Code</th>"
                        f"<th {th}>CMP</th><th {th}>Zone</th><th {th}>Units</th></tr></thead>"
                        f"<tbody>{rows_html}</tbody></table></div></div>"
                    )

                return (
                    _card_block("🛒 Today Buy — Most Below 20 DMA", "var(--guru-card-red-fg, #b4232f)", "rgba(220,38,38,0.42)", "var(--guru-card-red-bg, rgba(254,226,226,0.45))", "% vs 20 DMA", top["by_dma20"], "pct_vs_dma20", "+.2f")
                    + _card_block("🛒 Today Buy — Lowest SRTV (CMP ÷ 124 DMA)", "var(--guru-card-red-fg, #b4232f)", "rgba(220,38,38,0.42)", "var(--guru-card-red-bg, rgba(254,226,226,0.45))", "SRTV", top["by_srtv"], "srtv", ".4f")
                    + _card_block("🛒 Today Buy — Closest to 52-Week Low", "var(--guru-card-green-fg, #15803d)", "rgba(22,163,74,0.42)", "var(--guru-card-green-bg, rgba(220,252,231,0.45))", "% from 52W Low", top["by_low52"], "pct_vs_low", ".2f")
                )

            def _shop_post(rows: list[dict[str, Any]]) -> None:
                top = top_etf_shop_lists(rows, n=5)
                st.markdown(_etf_cards_html(top), unsafe_allow_html=True)

            _render_generic_scanner(
                "etf_shop",
                "GURU ETF SHOP",
                user,
                run_etf_shop_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
                columns_order=_ETF_SHOP_TABLE_COLS,
                post_results_fn=_shop_post,
            )
    with tab_hold:
        if tab_hold.open:
            render_holdings_tab(_make_strategy_cfg("etf_shop_equity", "GURU ETF SHOP"), user)


def render_cool_cool_page(user: CurrentUser) -> None:
    """GURU COOL COOL STRATEGY: 50/100/200 DMA Bull Phase + CAR Rating + Separate Qualified Table + Holdings."""
    from nifty_rsi.ui_theme import _load_static_data_uri

    def _icon_img(fname: str) -> str:
        u = _load_static_data_uri(fname)
        return (
            f'<img src="{u}" alt="" style="width:26px;height:26px;border-radius:7px;object-fit:cover;'
            'box-shadow:0 2px 8px rgba(0,0,0,0.45);flex-shrink:0;" />'
            if u
            else ""
        )

    concept_html = (
        '<div class="cool-concept-strip">'
        '<div class="cool-concept-card">'
        f'<div class="cc-head">{_icon_img("icon_strategy.jpg")}<div><div class="cc-label">1 · Triple DMA Stack</div><div class="cc-title">50 / 100 / 200 DMA</div></div></div>'
        '<div class="cc-desc">Price &gt; all 3 DMAs with 0.01% &lt; Δ200 DMA &lt; 10% identifies early <b>🟢 BULL PHASE</b> leaders.</div>'
        "</div>"
        '<div class="cool-concept-card">'
        f'<div class="cc-head">{_icon_img("icon_cool.jpg")}<div><div class="cc-label">2 · CAR Algorithm</div><div class="cc-title">Cumulative Average Rule</div></div></div>'
        '<div class="cc-desc">Cumulative closing average since 364-day High strictly rising for 10 sessions → <b>Buy/Average Out</b>.</div>'
        "</div>"
        '<div class="cool-concept-card">'
        f'<div class="cc-head">{_icon_img("icon_holdings.jpg")}<div><div class="cc-label">3 · 52W &amp; GTT Execution</div><div class="cc-title">CAR Qualified + 52W Range</div></div></div>'
        '<div class="cc-desc">Sorted by <b>Buy/Average Out</b> first &amp; <b>52W Low Date</b> descending via official NSE API / MCP data.</div>'
        "</div>"
        "</div>"
    )
    st.markdown(concept_html, unsafe_allow_html=True)

    cool_state = _ensure_guru_state("cool_cool", user, preset="nifty100")
    all_c_rows = list(cool_state.get("results") or [])
    c_rows_ok = [r for r in all_c_rows if not r.get("error")]
    if (
        c_rows_ok
        and any("car_yet_to_come_days" not in r for r in c_rows_ok)
        and not st.session_state.get("cool_cool_migrated_5d")
    ):
        st.session_state["cool_cool_migrated_5d"] = True
        syms_up = [str(r["symbol"]) for r in c_rows_ok if r.get("symbol")]
        if syms_up:
            with st.spinner("Upgrading saved COOL COOL snapshot with CAR BUY Price, Zone & Upcoming 5D forecast..."):
                fresh_rows = run_cool_cool_scan(
                    syms_up,
                    name_hints={
                        str(r["symbol"]): str(r.get("company_name") or r["symbol"])
                        for r in c_rows_ok
                        if r.get("symbol")
                    },
                )
            if fresh_rows:
                storage.save_fundamental_scan(
                    rows=fresh_rows,
                    strategy="cool_cool",
                    name=f"GURU COOL COOL STRATEGY ({datetime.now().strftime('%d %b %H:%M')})",
                    source_filename=cool_state.get("source_filename"),
                    user_id=user.user_id,
                )
                _invalidate_db_caches()
                cool_state["results"] = fresh_rows
                all_c_rows = fresh_rows
                c_rows_ok = [r for r in all_c_rows if not r.get("error")]

    if all_c_rows:
        err_cnt = sum(1 for r in all_c_rows if r.get("error"))
        qual_cnt = sum(1 for r in c_rows_ok if r.get("car_rating") == "Buy/Average Out")
        up_list = [
            r
            for r in c_rows_ok
            if r.get("car_yet_to_come_days") is not None and 1 <= int(r["car_yet_to_come_days"]) <= 5
        ]
        up_list.sort(key=lambda r: (int(r.get("car_yet_to_come_days") or 99), str(r.get("symbol") or "")))
        if up_list:
            parts = [f"{r['symbol']} ({r.get('yet_to_come_in') or str(r['car_yet_to_come_days']) + ' Days'})" for r in up_list]
            joined = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])}, and {parts[-1]}"
            up_detail = f"including {joined}."
        else:
            up_detail = "No stocks currently projected within the next 5 trading days."
        st.info(
            f"**Upcoming Stocks (Next 5 Days)** — `OK: {len(c_rows_ok)}`, `Err: {err_cnt}`, `Qual: {qual_cnt}`, `Up: {len(up_list)}` — {up_detail}",
            icon=":material/schedule:",
        )
    else:
        st.info(
            "**Upcoming Stocks (Next 5 Days)** — Click **Fetch & Save from NSE** below to scan your Nifty 100 watchlist and list stocks projected to trigger **Buy/Average Out** within 1–5 days.",
            icon=":material/schedule:",
        )

    t1, t2 = st.tabs(
        ["COOL COOL Strategy", "COOL COOL Holdings"],
        key="tabs_cool_cool_strategy",
        on_change="rerun",
    )

    def _with_zone(r: dict[str, Any]) -> dict[str, Any]:
        if r.get("zone"):
            return r
        lo_dt, hi_dt = r.get("week52_low_date"), r.get("week52_high_date")
        z = (
            "🟢 GREEN ZONE"
            if (lo_dt and hi_dt and str(lo_dt) > str(hi_dt))
            else ("🔴 RED ZONE" if (lo_dt and hi_dt) else "—")
        )
        return {**r, "zone": z}

    def _render_car_qualified_section(ok_rows: list[dict[str, Any]]) -> None:
        qual = [_with_zone(r) for r in ok_rows if r.get("car_rating") == "Buy/Average Out"]
        with st.container(border=True):
            render_section_emblem_header(
                f'CAR Qualified Stocks — "Buy/Average Out" ({len(qual)})',
                "Sorted with Buy/Average Out qualified picks and most recent 52W Low Date on top, paired with CAR Buy Start Date & 52W metrics.",
                icon_file="icon_cool.jpg",
            )
            if not qual:
                st.info('No stocks currently satisfy the 10-day rising "Buy/Average Out" CAR criterion.')
                return

            df_q = pd.DataFrame(qual)
            c_ord = [c for c in _COOL_COOL_TABLE_COLS if c in df_q.columns]
            df_q_show = df_q[c_ord]

            q_sel_key = "cool_cool_qual_sel_sym"
            q_sel = st.session_state.get(q_sel_key)
            if q_sel and q_sel not in df_q_show["symbol"].tolist():
                q_sel = None
            _render_links_bar(q_sel, "cool_cool_qual")

            evt_q = st.dataframe(
                style_scanner_dataframe(df_q_show),
                column_config=_build_strategy_col_config(df_q_show),
                width="stretch",
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key="cool_cool_qual_df",
                alt="Stocks qualified by Cumulative Average Rule Buy/Average Out sorted by 52W Low Date descending",
            )
            sel_q_rows = evt_q.selection.rows if evt_q and getattr(evt_q, "selection", None) else []
            if sel_q_rows:
                picked_q = str(df_q_show.iloc[sel_q_rows[0]]["symbol"])
                if picked_q != st.session_state.get(q_sel_key):
                    st.session_state[q_sel_key] = picked_q
                    st.rerun()

            ts_q = datetime.now().strftime("%Y%m%d_%H%M")
            with st.container(horizontal=True, vertical_alignment="center"):
                st.download_button(
                    "Export Qualified CSV",
                    data=df_q_show.to_csv(index=False).encode("utf-8"),
                    file_name=f"cool_cool_car_qualified_{ts_q}.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    key="cool_cool_qual_csv",
                )
                st.download_button(
                    "Export Qualified XLSX",
                    data=_to_excel(df_q_show, "CAR_Buy_Out"),
                    file_name=f"cool_cool_car_qualified_{ts_q}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    icon=":material/table_view:",
                    key="cool_cool_qual_xlsx",
                )

        upcoming = [
            _with_zone(r)
            for r in ok_rows
            if r.get("car_yet_to_come_days") is not None and 1 <= int(r["car_yet_to_come_days"]) <= 5
        ]
        upcoming.sort(
            key=lambda r: (
                int(r.get("car_yet_to_come_days") or 99),
                -date.fromisoformat(str(r["week52_low_date"])).toordinal()
                if r.get("week52_low_date")
                else 0,
                str(r.get("symbol") or ""),
            )
        )
        with st.container(border=True):
            render_section_emblem_header(
                f"Upcoming CAR Buy Date — Yet to Come Within Next 5 Days ({len(upcoming)})",
                "Stocks above their cumulative average curve projected to trigger 'Buy/Average Out' within 1 to 5 trading sessions if current price holds.",
                icon_file="icon_strategy.jpg",
            )
            if not upcoming:
                st.info("No stocks are currently projected to enter 'Buy/Average Out' within the next 5 trading days.")
            else:
                u1, u2, u3 = st.columns(3)
                fast_12 = sum(1 for r in upcoming if int(r.get("car_yet_to_come_days") or 99) <= 2)
                mid_35 = len(upcoming) - fast_12
                u1.metric("⏳ Upcoming (Next 5 Days)", len(upcoming), border=True)
                u2.metric("⚡ Imminent (1–2 Days)", fast_12, border=True)
                u3.metric("🔔 Watchlist (3–5 Days)", mid_35, border=True)
                df_up = pd.DataFrame(upcoming)
                # Put 'Yet to come in' prominently right after pct_change while keeping every other column intact
                up_cols = []
                for c in _COOL_COOL_TABLE_COLS:
                    up_cols.append(c)
                    if c == "pct_change":
                        up_cols.append("yet_to_come_in")
                df_up_show = df_up[[c for c in up_cols if c in df_up.columns]]

                up_sel_key = "cool_cool_upcoming_sel_sym"
                up_sel = st.session_state.get(up_sel_key)
                if up_sel and up_sel not in df_up_show["symbol"].tolist():
                    up_sel = None
                _render_links_bar(up_sel, "cool_cool_upcoming")

                evt_up = st.dataframe(
                    style_scanner_dataframe(df_up_show),
                    column_config=_build_strategy_col_config(df_up_show),
                    width="stretch",
                    hide_index=True,
                    on_select="rerun",
                    selection_mode="single-row",
                    key="cool_cool_upcoming_df",
                    alt="Stocks where CAR Buy Date is projected within the next 5 trading days",
                )
                sel_up_rows = evt_up.selection.rows if evt_up and getattr(evt_up, "selection", None) else []
                if sel_up_rows:
                    picked_up = str(df_up_show.iloc[sel_up_rows[0]]["symbol"])
                    if picked_up != st.session_state.get(up_sel_key):
                        st.session_state[up_sel_key] = picked_up
                        st.rerun()

                ts_up = datetime.now().strftime("%Y%m%d_%H%M")
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.download_button(
                        "Export Upcoming 5D CSV",
                        data=df_up_show.to_csv(index=False).encode("utf-8"),
                        file_name=f"cool_cool_upcoming_5d_{ts_up}.csv",
                        mime="text/csv",
                        icon=":material/download:",
                        key="cool_cool_up_csv",
                    )
                    st.download_button(
                        "Export Upcoming 5D XLSX",
                        data=_to_excel(df_up_show, "Upcoming_5D"),
                        file_name=f"cool_cool_upcoming_5d_{ts_up}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        icon=":material/table_view:",
                        key="cool_cool_up_xlsx",
                    )

    def _cool_filter(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        render_cool_cool_highlights(rows, "cool_cool")
        render_section_emblem_header(
            "Complete GURU COOL COOL Screener Table",
            "Sorted by CAR Buy/Average Out first, then 52-Week Low Date descending.",
            icon_file="icon_strategy.jpg",
        )
        c_search, c_filt = st.columns([1.2, 2.2])
        q = c_search.text_input(
            "Search COOL COOL",
            placeholder="Filter by symbol or company name...",
            key="cool_cool_search",
            label_visibility="collapsed",
        )
        mode = c_filt.segmented_control(
            "Signal filter",
            options=[
                "All",
                "🏆 Final List (Bull + CAR Buy)",
                "🟢 BULL PHASE",
                "💎 CAR Buy/Avg Out",
                "⏳ Short History",
                "🔴 BEAR PHASE",
            ],
            default="All",
            key="cool_cool_filter_mode",
            label_visibility="collapsed",
        )
        out = [_with_zone(r) for r in rows]
        if mode == "🏆 Final List (Bull + CAR Buy)":
            out = [
                r
                for r in out
                if "BULL" in str(r.get("output") or "") and r.get("car_rating") == "Buy/Average Out"
            ]
        elif mode == "🟢 BULL PHASE":
            out = [r for r in out if "BULL" in str(r.get("output") or "")]
        elif mode == "💎 CAR Buy/Avg Out":
            out = [r for r in out if r.get("car_rating") == "Buy/Average Out"]
        elif mode == "⏳ Short History":
            out = [r for r in out if r.get("car_rating") == "Short History"]
        elif mode == "🔴 BEAR PHASE":
            out = [r for r in out if "BEAR" in str(r.get("output") or "")]

        clean_q = q.strip().lower()
        if clean_q:
            out = [
                r
                for r in out
                if clean_q in str(r.get("symbol", "")).lower()
                or clean_q in str(r.get("company_name") or "").lower()
            ]
        return out

    with t1:
        if t1.open:
            _render_generic_scanner(
                "cool_cool",
                "GURU COOL COOL STRATEGY",
                user,
                run_cool_cool_scan,
                preset="nifty100",
                preset_label="Load NIFTY100",
                columns_order=_COOL_COOL_TABLE_COLS,
                pre_table_fn=_render_car_qualified_section,
                extra_filter_fn=_cool_filter,
            )
    with t2:
        if t2.open:
            render_holdings_tab(
                _make_strategy_cfg(
                    "cool_cool_equity",
                    "GURU COOL COOL STRATEGY",
                    sample_filename="nifty100_cool_stocks.csv",
                ),
                user,
            )


# ── 📂 Additional Strategies Renderers ───────────────────────────────────────────────────────


def render_general_strategy_page(user: CurrentUser) -> None:
    t1, t2 = st.tabs(
        ["Guru Magic Breakout", "General Strategy Holdings"],
        key="tabs_general_strategy",
        on_change="rerun",
    )
    with t1:
        if t1.open:
            _render_generic_scanner(
                "general_strategy",
                "General Guru Magic",
                user,
                run_darvas_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with t2:
        if t2.open:
            render_holdings_tab(_make_strategy_cfg("general_strategy_equity", "General Strategy"), user)


def render_smart_business_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        [
            "Daily Dukaan (20DMA)",
            "Daily Dukaan Holdings",
            "LL ETF (52W / 3Y / 5Y)",
            "LL ETF Holdings",
            "EFF (52W / 3Y / 5Y)",
            "EFF Holdings",
        ],
        key="tabs_guru_smart_business",
        on_change="rerun",
    )
    with tabs[0]:
        if tabs[0].open:
            _render_generic_scanner(
                "daily_dukaan",
                "Daily Dukaan",
                user,
                run_etf_dma_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with tabs[1]:
        if tabs[1].open:
            render_holdings_tab(_make_strategy_cfg("daily_dukaan_equity", "Daily Dukaan"), user)
    with tabs[2]:
        if tabs[2].open:
            _render_generic_scanner(
                "ll_etf",
                "LL ETF Statistical Screener",
                user,
                run_ll_eff_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )
    with tabs[3]:
        if tabs[3].open:
            render_holdings_tab(_make_strategy_cfg("ll_etf_equity", "LL ETF"), user)
    with tabs[4]:
        if tabs[4].open:
            _render_generic_scanner(
                "eff",
                "EFF Statistical Screener",
                user,
                run_ll_eff_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )
    with tabs[5]:
        if tabs[5].open:
            render_holdings_tab(_make_strategy_cfg("eff_equity", "EFF"), user)


def render_ltha_page(user: CurrentUser) -> None:
    t_ana, t_hold = st.tabs(
        ["LTHA LTVI Analysis", "LTHA Equity Holdings"],
        key="tabs_ltha",
        on_change="rerun",
    )
    with t_ana:
        if t_ana.open:
            with st.expander("Screener.in Credentials (Optional — unlocks Promoter Pledged %)", expanded=False):
                c1, c2 = st.columns(2)
                sc_user = c1.text_input("Screener Email/Username", key="ltha_sc_user")
                sc_pass = c2.text_input("Screener Password", type="password", key="ltha_sc_pass")
            enrich20 = st.checkbox(
                "Enrich Top 20 lowest LTVI stocks with official NSE 52W High/Low & Green/Red Zone",
                value=True,
                key="ltha_enrich20",
            )
            _render_generic_scanner(
                "ltha",
                "LTHA Fundamental Ranking",
                user,
                run_ltha_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
                show_ref_date=False,
                runner_kwargs={
                    "username": sc_user or None,
                    "password": sc_pass or None,
                    "enrich_top20": enrich20,
                },
                columns_order=[
                    "symbol",
                    "company_name",
                    "sector",
                    "current_price",
                    "ltvi",
                    "stock_pe",
                    "pb_ratio",
                    "pronw",
                    "pnsps",
                    "roce",
                    "roe",
                    "ronw",
                    "ev_ebitda",
                    "peg_ratio",
                    "marking",
                    "debt_equity",
                    "pledged_pct",
                    "high_52w",
                    "low_52w",
                    "zone",
                ],
            )
    with t_hold:
        if t_hold.open:
            render_holdings_tab(_make_strategy_cfg("ltha_equity", "LTHA Equity"), user)


def render_valuation_page(user: CurrentUser) -> None:
    t1, t2 = st.tabs(
        ["Valuation Analysis", "Valuation Holdings"],
        key="tabs_valuation_stocks",
        on_change="rerun",
    )
    with t1:
        if t1.open:
            render_fundamental_scanner_tab(user)
    with t2:
        if t2.open:
            render_holdings_tab(_make_strategy_cfg("valuation_equity", "Valuation Stocks"), user)


def render_post_rd_page(user: CurrentUser) -> None:
    t_stk, t_etf, t_hold = st.tabs(
        ["Post RD Stocks", "Post RD ETFs", "Post RD Holdings"],
        key="tabs_base_price_screener",
        on_change="rerun",
    )
    with t_stk:
        if t_stk.open:
            _render_generic_scanner(
                "bps_stocks",
                "Post RD Base Price (Stocks)",
                user,
                run_post_rd_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with t_etf:
        if t_etf.open:
            _render_generic_scanner(
                "bps_etfs",
                "Post RD Base Price (ETFs)",
                user,
                run_post_rd_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )
    with t_hold:
        if t_hold.open:
            render_holdings_tab(_make_strategy_cfg("post_rd_equity", "Post RD"), user)


def render_rsi_screener_page(user: CurrentUser) -> None:
    t1, t2 = st.tabs(
        ["RSI Screener", "RSI Screener Holdings"],
        key="tabs_rsi_screener",
        on_change="rerun",
    )
    with t1:
        if t1.open:
            rsi_len = st.number_input("RSI Period", min_value=5, max_value=50, value=14, key="guru_rsi_period")
            _render_generic_scanner(
                "rsi_screener",
                "RSI Screener",
                user,
                run_rsi_screener_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
                runner_kwargs={"rsi_period": int(rsi_len)},
            )
    with t2:
        if t2.open:
            render_holdings_tab(_make_strategy_cfg("rsi_screener_equity", "RSI Screener"), user)


def render_technicals_page(user: CurrentUser) -> None:
    tabs = st.tabs(
        ["DMA Analysis", "EMA Analysis", "GURU BUY", "Discounted Price (SMC)", "ETF Technicals"],
        key="tabs_technicals",
        on_change="rerun",
    )
    with tabs[0]:
        if tabs[0].open:
            _render_generic_scanner(
                "tech_dma",
                "DMA Analysis",
                user,
                run_dma_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with tabs[1]:
        if tabs[1].open:
            _render_generic_scanner(
                "tech_ema",
                "EMA Analysis",
                user,
                run_ema_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with tabs[2]:
        if tabs[2].open:
            _render_generic_scanner(
                "tech_guru_buy",
                "GURU BUY (7x EMA2)",
                user,
                run_guru_buy_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with tabs[3]:
        if tabs[3].open:
            swing_sz = st.slider(
                "SMC Swing Lookback Window",
                min_value=10,
                max_value=100,
                value=50,
                step=5,
                key="smc_swing_slider",
            )
            _render_generic_scanner(
                "tech_smc",
                "SMC Discounted Price & FVG",
                user,
                run_smc_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
                runner_kwargs={"swing_size": int(swing_sz)},
            )
    with tabs[4]:
        if tabs[4].open:
            _render_generic_scanner(
                "tech_etf",
                "ETF 20-DMA Analysis",
                user,
                run_etf_dma_scan,
                preset="etf_shop",
                preset_label="Load 30 ETFs",
            )


def render_turtle_trading_page(user: CurrentUser) -> None:
    t1, t2 = st.tabs(
        ["55D Breakout / 20D Low Scanner", "Turtle Trading Holdings"],
        key="tabs_turtle_trading",
        on_change="rerun",
    )
    with t1:
        if t1.open:
            _render_generic_scanner(
                "turtle_trading",
                "Turtle Trading 55D/20D",
                user,
                run_turtle_scan,
                preset="nifty50",
                preset_label="Load NIFTY50",
            )
    with t2:
        if t2.open:
            render_holdings_tab(_make_strategy_cfg("turtle_equity", "Turtle Trading"), user)


# ── 💼 Portfolio Renderers ───────────────────────────────────────────────────────────────────


def render_my_holdings_page(user: CurrentUser) -> None:
    all_buys = storage.list_all_holding_buys_for_user(user_id=user.user_id)
    all_sells = storage.list_all_holding_sells_for_user(user_id=user.user_id)

    total_invested = sum(float(b["buy_price"]) * float(b["buy_qty"]) for b in all_buys)
    booked_proceeds = sum(float(s["sell_price"]) * float(s["sell_qty"]) for s in all_sells)
    realized_gain = sum(float(s.get("booked_profit") or 0.0) for s in all_sells)

    with st.container(border=True):
        st.subheader("Unified Cross-Strategy Portfolio Summary", anchor=False)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total BUY Entries", len(all_buys), border=True)
        m2.metric("Total SELL Txns", len(all_sells), border=True)
        m3.metric("Locked Base Investment", f"₹{total_invested:,.2f}", border=True)
        m4.metric(
            "Booked Proceeds",
            f"₹{booked_proceeds:+,.2f}",
            f"Net Gain: ₹{realized_gain:+,.2f}",
            border=True,
        )

    asset_tabs = [
        ("equity", "Equity"),
        ("gold_silver", "Gold & Silver"),
        ("etf", "ETFs"),
        ("reits_invits", "REITs & InvITs"),
    ]
    tabs = st.tabs([lbl for _, lbl in asset_tabs], key="tabs_my_holdings", on_change="rerun")
    for (atype, lbl), tab in zip(asset_tabs, tabs):
        with tab:
            if tab.open:
                render_holdings_tab(_make_strategy_cfg(f"my_{atype}", f"My {lbl}"), user)


def render_broker_holdings_page(section_key: str, user: CurrentUser) -> None:
    nav_item = GURU_NAV_BY_KEY[section_key]
    prefix = section_key.replace("_holdings", "")
    asset_tabs = [
        (f"{prefix}_equity", "Equity"),
        (f"{prefix}_gold_silver", "Gold & Silver"),
        (f"{prefix}_etf", "ETFs"),
        (f"{prefix}_reits_invits", "REITs & InvITs"),
    ]
    tabs = st.tabs([lbl for _, lbl in asset_tabs], key=f"tabs_{section_key}", on_change="rerun")
    for (atype, lbl), tab in zip(asset_tabs, tabs):
        with tab:
            if tab.open:
                render_holdings_tab(_make_strategy_cfg(atype, f"{nav_item.title} - {lbl}"), user)


def render_paiso_ka_jungle_page(user: CurrentUser) -> None:
    st.caption("Track SIP & lump-sum PED buckets in index and sectoral ETFs.")

    plan_key = "pkj_peds"
    saved = storage.load_user_plan(plan_key, user_id=user.user_id)
    peds_raw = (saved or {}).get("peds")
    if isinstance(peds_raw, list) and peds_raw:
        peds = [(str(p["slug"]), str(p["label"])) for p in peds_raw if p.get("slug") and p.get("label")]
    else:
        peds = list(_PKJ_DEFAULT_PEDS)

    with st.expander("Manage PED Buckets", icon=":material/add_circle:", expanded=False):
        c1, c2 = st.columns([3, 1])
        new_label = c1.text_input("New PED Name", placeholder="e.g. GOLDBEES PKP", key="pkj_new_ped_label")
        if c2.button("Add PED", type="primary", key="pkj_add_ped_btn"):
            clean = new_label.strip()
            if clean:
                slug = "pkj_" + re.sub(r"[^a-z0-9]+", "_", clean.lower()).strip("_")
                if all(s != slug for s, _ in peds):
                    peds.append((slug, clean))
                    storage.save_user_plan(
                        plan_key,
                        {"peds": [{"slug": s, "label": l} for s, l in peds]},
                        user_id=user.user_id,
                    )
                    st.success(f"Added PED '{clean}'.")
                    st.rerun()

    tabs = st.tabs([label for _, label in peds], key="tabs_paiso_ka_jungle", on_change="rerun")
    for (slug, label), tab in zip(peds, tabs):
        with tab:
            if tab.open:
                render_holdings_tab(_make_strategy_cfg(slug, label), user)


GURU_PAGE_RENDERERS: dict[str, Callable[[CurrentUser], None]] = {
    "nicolas_darvas": render_magic_box_page,
    "khazana": render_peace_of_mind_page,
    "etf_strategy": render_etf_strategy_page,
    "reverse_db": render_reverse_box_page,
    "bullish_candle": render_bullish_candle_page,
    "heikin_ashi": render_heikin_ashi_page,
    "etf_shop": render_etf_shop_page,
    "cool_cool": render_cool_cool_page,
    "general_strategy": render_general_strategy_page,
    "guru_smart_business": render_smart_business_page,
    "ltha": render_ltha_page,
    "valuation_stocks": render_valuation_page,
    "base_price_screener": render_post_rd_page,
    "rsi_screener": render_rsi_screener_page,
    "technicals": render_technicals_page,
    "turtle_trading": render_turtle_trading_page,
    "my_holdings": render_my_holdings_page,
    "firstok_holdings": lambda u: render_broker_holdings_page("firstok_holdings", u),
    "definedge_holdings": lambda u: render_broker_holdings_page("definedge_holdings", u),
    "dhan_holdings": lambda u: render_broker_holdings_page("dhan_holdings", u),
    "zerodha_holdings": lambda u: render_broker_holdings_page("zerodha_holdings", u),
    "paiso_ka_jungle": render_paiso_ka_jungle_page,
}
