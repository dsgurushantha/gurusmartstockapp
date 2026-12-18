"""Strategy definitions and shared Screener, Holdings, and Admin UI renderers."""

from __future__ import annotations

import io
import os
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import pandas as pd
import streamlit as st

from nifty_rsi import access_control, file_parser, nse_client, storage
from nifty_rsi.auth import CurrentUser
from nifty_rsi.ui_theme import (
    _price_highlight_style,
    _rsi_cell_style,
    render_admin_activity_chart,
    render_portfolio_charts,
    render_rsi_pulse_charts,
    render_section_emblem_header,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"
TABLE_COLUMNS = [
    "symbol",
    "company name",
    "current price",
    "RSI",
    "EMA10",
    "EMA20",
    "Alert",
]
RSI_PERIOD = 14


@dataclass(frozen=True)
class StrategyConfig:
    """Configuration for an RSI & EMA tracker strategy."""

    key: str
    title: str
    sample_filename: str
    description: str

    @property
    def sample_path(self) -> Path:
        return SAMPLE_DIR / self.sample_filename

    @property
    def holdings_title(self) -> str:
        return f"{self.title} Holdings"


STRATEGIES: tuple[StrategyConfig, ...] = (
    StrategyConfig(
        key="nifty50",
        title="NIFTY50 RSI & EMA",
        sample_filename="nifty50_stocks.csv",
        description="Track NIFTY 50 stocks with live NSE RSI (14), EMA 10, EMA 20, and crossover alerts.",
    ),
    StrategyConfig(
        key="niftynext50",
        title="NIFTYNEXT50 RSI & EMA",
        sample_filename="niftynext50_stocks.csv",
        description="Track NIFTY Next 50 stocks with live NSE RSI (14), EMA 10, EMA 20, and crossover alerts.",
    ),
    StrategyConfig(
        key="niftylargecap250",
        title="NIFTYLargeCap250 RSI & EMA",
        sample_filename="niftylargemidcap250_stocks.csv",
        description="Track NIFTY LargeMidcap 250 stocks with live NSE RSI (14), EMA 10, EMA 20, and crossover alerts.",
    ),
)

STRATEGY_BY_KEY: dict[str, StrategyConfig] = {s.key: s for s in STRATEGIES}


def sort_results_default(
    results: list[nse_client.StockQuoteResult],
) -> list[nse_client.StockQuoteResult]:
    """Sort results ascending by RSI (None last) and then Alert."""
    return sorted(
        results,
        key=lambda r: (
            r.rsi is None,
            r.rsi if r.rsi is not None else float("inf"),
            r.alert or "NONE",
            r.symbol,
        ),
    )


def build_external_links(symbol: str) -> dict[str, str]:
    """Build NSE Chart, TradingView, and Screener.in URLs for an NSE symbol."""
    clean = symbol.strip().upper()
    nse_encoded = quote(clean, safe="")
    tv_symbol = quote(clean.replace("-", "_").replace("&", "_"), safe="")
    return {
        "nse": f"https://www.nseindia.in/get-quotes/equity?symbol={nse_encoded}",
        "tradingview": f"https://www.tradingview.com/chart/?symbol=NSE%3A{tv_symbol}",
        "screener": f"https://www.screener.in/company/{nse_encoded}/",
    }


def extract_last_trading_date(
    results: list[nse_client.StockQuoteResult],
) -> str | None:
    """Return the most recent NSE bar date across fetched stock histories."""
    latest: str | None = None
    for res in results:
        if res.history:
            bar_date = str(res.history[-1].get("date") or "")
            if bar_date and (latest is None or bar_date > latest):
                latest = bar_date
    return latest


def _results_to_dataframe(results: list[nse_client.StockQuoteResult]) -> pd.DataFrame:
    if not results:
        return pd.DataFrame(columns=TABLE_COLUMNS)
    rows = [
        {
            "symbol": r.symbol,
            "company name": r.company_name,
            "current price": r.current_price,
            "RSI": r.rsi,
            "EMA10": r.ema10,
            "EMA20": r.ema20,
            "Alert": r.alert or "NONE",
        }
        for r in results
    ]
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def _style_alert_column(val: object) -> str:
    text = str(val)
    if "Bullish" in text:
        return "color: #059669; font-weight: 600;"
    if "Bearish" in text:
        return "color: #DC2626; font-weight: 600;"
    return "color: #64748B;"


def _to_excel_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="RSI_EMA")
    return buf.getvalue()


def _filter_results(
    results: list[nse_client.StockQuoteResult], query: str, signal_filter: str | None
) -> list[nse_client.StockQuoteResult]:
    filtered = results
    q = query.strip().lower()
    if q:
        filtered = [
            r
            for r in filtered
            if q in r.symbol.lower() or q in r.company_name.lower()
        ]

    if signal_filter == "EMA Crossovers Only":
        filtered = [r for r in filtered if r.alert in ("▲ Bullish", "▼ Bearish")]
    elif signal_filter == "Overbought (RSI >= 70)":
        filtered = [r for r in filtered if r.rsi is not None and r.rsi >= 70.0]
    elif signal_filter == "Oversold (RSI <= 30)":
        filtered = [r for r in filtered if r.rsi is not None and r.rsi <= 30.0]
    elif signal_filter == "Bullish (EMA10 > EMA20)":
        filtered = [
            r
            for r in filtered
            if r.ema10 is not None and r.ema20 is not None and r.ema10 > r.ema20
        ]
    elif signal_filter == "Bearish (EMA10 < EMA20)":
        filtered = [
            r
            for r in filtered
            if r.ema10 is not None and r.ema20 is not None and r.ema10 < r.ema20
        ]
    return sort_results_default(filtered)


def _db_cache_scope() -> str:
    url = storage.get_database_url()
    return f"pg:{hash(url)}" if url else f"sqlite:{storage.DEFAULT_DB_PATH}"


@st.cache_data(ttl=60, show_spinner=False)
def _cached_list_snapshots(
    profile: str, user_id: str, _scope: str
) -> list[dict[str, object]]:
    return storage.list_snapshots(profile=profile, user_id=user_id)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_list_holding_buys(
    strategy_title: str, user_id: str, _scope: str
) -> list[dict[str, object]]:
    return storage.list_holding_buys(strategy_title, user_id=user_id)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_list_holding_sells(
    strategy_title: str, user_id: str, _scope: str
) -> list[dict[str, object]]:
    return storage.list_holding_sells(strategy_title, user_id=user_id)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_sample_lookup(sample_path_str: str) -> dict[str, str]:
    path = Path(sample_path_str)
    if not path.exists():
        return {}
    lookup: dict[str, str] = {}
    try:
        for item in file_parser.parse_uploaded_file(path.name, path.read_bytes()):
            if item.company_name:
                lookup[item.symbol] = item.company_name
    except Exception:
        pass
    return lookup


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_nse_company_name(symbol: str) -> str:
    """Resolve an NSE equity company name via NSE API (cached for 1 hour)."""
    clean = symbol.strip().upper()
    if not clean:
        return ""
    try:
        return nse_client.NSEClient(timeout=(3, 5), max_retries=1).lookup_company_name(clean) or ""
    except Exception:
        return ""


def _resolve_company_name(
    symbol: str, lookup: dict[str, tuple[str, float | None]]
) -> str:
    clean = symbol.strip().upper()
    if not clean:
        return ""
    local_match = lookup.get(clean, ("", None))[0]
    if local_match:
        return local_match
    for strat in STRATEGIES:
        comp = _cached_sample_lookup(str(strat.sample_path)).get(clean, "")
        if comp:
            return comp
    return _cached_nse_company_name(clean)


def _invalidate_db_caches() -> None:
    _cached_list_snapshots.clear()
    _cached_list_holding_buys.clear()
    _cached_list_holding_sells.clear()


def _ensure_strategy_state(
    strategy: StrategyConfig, user: CurrentUser
) -> dict[str, object]:
    state_map: dict[str, dict[str, object]] = st.session_state.setdefault(
        "strategy_states", {}
    )
    state_key = f"{user.user_id}::{strategy.key}"
    if state_key not in state_map:
        watchlist, snapshot = storage.load_strategy_bootstrap(
            strategy.title, user_id=user.user_id
        )

        results: list[nse_client.StockQuoteResult] = []
        parsed: list[file_parser.StockInput] = []
        source_filename: str | None = None
        last_trading_date: str | None = None
        status_label = "No uploaded symbol list yet"

        if snapshot is not None:
            results = sort_results_default(snapshot["results"])  # type: ignore[arg-type]
            parsed = [
                file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
                for r in results
            ]
            source_filename = snapshot.get("source_filename")  # type: ignore[assignment]
            last_trading_date = (
                snapshot.get("last_trading_date")  # type: ignore[assignment]
                or extract_last_trading_date(results)
            )
            ltd_text = f" · Last trading day: {last_trading_date}" if last_trading_date else ""
            status_label = (
                f"Restored '{snapshot['name']}'{ltd_text} (saved {snapshot['created_at']})"
            )

        # Saved uploaded watchlist takes precedence for queued symbols so uploaded Excel/CSV stays persisted
        if watchlist is not None:
            parsed = watchlist["stocks"]  # type: ignore[assignment]
            source_filename = watchlist.get("source_filename")  # type: ignore[assignment]
            if not results:
                status_label = (
                    f"Restored symbol list from '{source_filename or 'saved watchlist'}' ({len(parsed)} symbols)"
                )

        state_map[state_key] = {
            "parsed_stocks": parsed,
            "results": results,
            "source_filename": source_filename,
            "last_upload_token": None,
            "last_trading_date": last_trading_date,
            "status_label": status_label,
        }
    return state_map[state_key]


def _run_nse_fetch_and_persist(
    strategy: StrategyConfig,
    s_state: dict[str, object],
    user: CurrentUser,
) -> None:
    """Fetch latest NSE data for queued stocks and auto-persist snapshot."""
    parsed_stocks: list[file_parser.StockInput] = s_state["parsed_stocks"]  # type: ignore[assignment]
    if not parsed_stocks:
        st.warning("No stock symbols queued. Upload a CSV/XLSX/TXT file or load a sample first.")
        return

    progress_bar = st.progress(0, text="Connecting to NSE India charting API...")
    client = nse_client.NSEClient()

    def _on_progress(
        completed: int, total: int, result: nse_client.StockQuoteResult
    ) -> None:
        pct = int((completed / total) * 100)
        msg = (
            f"Retrying {result.symbol} ({completed}/{total})..."
            if total < len(parsed_stocks)
            else f"Fetched {result.symbol} ({completed}/{total})..."
        )
        progress_bar.progress(pct, text=msg)

    fetched = sort_results_default(
        client.fetch_batch(
            parsed_stocks,
            rsi_period=RSI_PERIOD,
            max_workers=8,
            progress_callback=_on_progress,
        )
    )
    progress_bar.empty()

    last_trading_date = extract_last_trading_date(fetched)
    auto_name = (
        f"Latest ({last_trading_date})"
        if last_trading_date
        else f"Latest ({datetime.now().strftime('%d %b %Y %H:%M')})"
    )
    storage.save_snapshot(
        results=fetched,
        profile=strategy.title,
        name=auto_name,
        source_filename=s_state.get("source_filename"),  # type: ignore[arg-type]
        rsi_period=RSI_PERIOD,
        last_trading_date=last_trading_date,
        user_id=user.user_id,
    )
    _invalidate_db_caches()

    s_state["results"] = fetched
    s_state["last_trading_date"] = last_trading_date
    ltd_part = f"Last trading day: {last_trading_date} · " if last_trading_date else ""
    s_state["status_label"] = (
        f"Synced from NSE ({ltd_part}auto-saved at {datetime.now().strftime('%d %b %Y %H:%M:%S')})"
    )

    ok_count = sum(1 for r in fetched if r.error is None)
    err_count = len(fetched) - ok_count
    if err_count == 0:
        st.success(
            f"Refreshed and saved {ok_count} stocks from NSE ({ltd_part.rstrip(' · ')})."
        )
    else:
        st.warning(
            f"Refreshed {ok_count} stocks; {err_count} symbol(s) returned errors."
        )


def render_screener_tab(strategy: StrategyConfig, user: CurrentUser) -> None:
    """Render the stock upload, NSE fetch/refresh, sorted table, external links, and charts."""
    s_state = _ensure_strategy_state(strategy, user)
    k = strategy.key

    st.caption(f"{strategy.description} · {s_state['status_label']}")

    # Upload & Fetch Controls
    with st.container(border=True):
        render_section_emblem_header(
            "Stock list upload & NSE refresh",
            f"Uploaded CSV/XLSX/TXT or sample presets stay saved permanently for {strategy.title}.",
            icon_file="icon_rsi.jpg",
        )
        uploaded_file = st.file_uploader(
            f"Upload {strategy.title} stocks file (CSV, XLSX, or TXT)",
            type=["csv", "xlsx", "xls", "txt"],
            key=f"uploader_{k}",
            help="Uploaded symbols are saved permanently to your account so you can refresh anytime without re-uploading.",
        )

        if uploaded_file is not None:
            upload_token = (uploaded_file.name, uploaded_file.size)
            if upload_token != s_state["last_upload_token"]:
                try:
                    parsed = file_parser.parse_uploaded_file(
                        uploaded_file.name, uploaded_file.getvalue()
                    )
                    storage.save_watchlist(
                        strategy=strategy.title,
                        stocks=parsed,
                        source_filename=uploaded_file.name,
                        user_id=user.user_id,
                    )
                    s_state["parsed_stocks"] = parsed
                    s_state["source_filename"] = uploaded_file.name
                    s_state["last_upload_token"] = upload_token
                    st.success(
                        f"Saved {len(parsed)} symbol(s) from '{uploaded_file.name}'. Click 'Fetch & Save from NSE' to pull latest trading-day data."
                    )
                except ValueError as err:
                    st.error(str(err))

        parsed_stocks: list[file_parser.StockInput] = s_state["parsed_stocks"]  # type: ignore[assignment]
        with st.container(horizontal=True, vertical_alignment="center"):
            fetch_clicked = st.button(
                "Fetch & Save from NSE",
                type="primary",
                icon=":material/sync:",
                key=f"fetch_nse_btn_{k}",
                disabled=len(parsed_stocks) == 0,
            )
            load_sample_clicked = st.button(
                f"Load sample ({strategy.title.split()[0]})",
                icon=":material/dataset:",
                key=f"load_sample_btn_{k}",
            )
            if parsed_stocks:
                preview_syms = ", ".join(s.symbol for s in parsed_stocks[:6])
                suffix = (
                    f" (+{len(parsed_stocks) - 6} more)"
                    if len(parsed_stocks) > 6
                    else ""
                )
                src_name = s_state.get("source_filename") or "saved watchlist"
                st.caption(
                    f"Saved list ({src_name}, {len(parsed_stocks)} symbols): {preview_syms}{suffix}"
                )
            else:
                st.caption(
                    "Upload a CSV, XLSX, or TXT file, or click Load sample."
                )

        if load_sample_clicked:
            if strategy.sample_path.exists():
                sample_stocks = file_parser.parse_uploaded_file(
                    strategy.sample_path.name, strategy.sample_path.read_bytes()
                )
                storage.save_watchlist(
                    strategy=strategy.title,
                    stocks=sample_stocks,
                    source_filename=strategy.sample_path.name,
                    user_id=user.user_id,
                )
                s_state["parsed_stocks"] = sample_stocks
                s_state["source_filename"] = strategy.sample_path.name
                s_state["last_upload_token"] = None
                st.rerun()
            else:
                st.error(f"Sample file not found: {strategy.sample_filename}")

        if fetch_clicked:
            _run_nse_fetch_and_persist(strategy, s_state, user)

    all_results: list[nse_client.StockQuoteResult] = s_state["results"]  # type: ignore[assignment]

    if not all_results:
        st.info(
            f"Upload a CSV, XLSX, or TXT file (or click 'Load sample ({strategy.title.split()[0]})') and click 'Fetch & Save from NSE'.",
            title=f"Ready to fetch {strategy.title}",
        )
        return

    # Refresh, Save Named Snapshot, History & Export Card
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="bottom"):
            refresh_btn_clicked = st.button(
                "Refresh Latest (NSE)",
                icon=":material/refresh:",
                key=f"refresh_screener_btn_{k}",
                disabled=len(parsed_stocks) == 0,
                help="Re-fetch your persisted symbol list from NSE based on the last trading day and save.",
            )
            snapshot_name = st.text_input(
                "Archive snapshot name",
                placeholder=f"Snapshot {datetime.now().strftime('%d %b %Y %H:%M')}",
                key=f"snapshot_name_input_{k}",
            )
            if st.button(
                "Save Snapshot",
                icon=":material/save:",
                key=f"save_snapshot_btn_{k}",
            ):
                saved_id = storage.save_snapshot(
                    results=all_results,
                    profile=strategy.title,
                    name=snapshot_name,
                    source_filename=s_state.get("source_filename"),  # type: ignore[arg-type]
                    rsi_period=RSI_PERIOD,
                    last_trading_date=s_state.get("last_trading_date"),  # type: ignore[arg-type]
                    user_id=user.user_id,
                )
                _invalidate_db_caches()
                s_state["status_label"] = (
                    f"Saved snapshot #{saved_id} at {datetime.now().strftime('%d %b %Y %H:%M:%S')}"
                )
                st.success(f"Archived snapshot #{saved_id} for '{strategy.title}'.")

            export_df = _results_to_dataframe(all_results)
            st.download_button(
                "Export CSV",
                data=export_df.to_csv(index=False).encode("utf-8"),
                file_name=f"{k}_rsi_ema.csv",
                mime="text/csv",
                icon=":material/download:",
                key=f"export_csv_btn_{k}",
            )
            st.download_button(
                "Export XLSX",
                data=_to_excel_bytes(export_df),
                file_name=f"{k}_rsi_ema.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                icon=":material/table_view:",
                key=f"export_xlsx_btn_{k}",
            )

        if refresh_btn_clicked:
            _run_nse_fetch_and_persist(strategy, s_state, user)
            all_results = s_state["results"]  # type: ignore[assignment]

        saved_snapshots = _cached_list_snapshots(
            strategy.title, user.user_id, _db_cache_scope()
        )
        if saved_snapshots:
            hist_exp = st.expander(
                f"Saved snapshots ({len(saved_snapshots)})",
                icon=":material/history:",
                on_change="rerun",
            )
            if hist_exp.open:
                with hist_exp:
                    snap_labels = {
                        int(s["id"]): (
                            f"{s['name']} ({s['stock_count']} stocks"
                            + (f", LTD {s['last_trading_date']}" if s.get("last_trading_date") else "")
                            + f") — {s['created_at']}"
                        )
                        for s in saved_snapshots
                    }
                    with st.container(horizontal=True, vertical_alignment="bottom"):
                        chosen_id = st.selectbox(
                            "Select saved snapshot",
                            options=list(snap_labels.keys()),
                            format_func=lambda sid: snap_labels[sid],
                            key=f"saved_snap_select_{k}",
                        )
                        if st.button(
                            "Load",
                            key=f"load_snap_btn_{k}",
                            icon=":material/history:",
                        ):
                            loaded = storage.load_snapshot(int(chosen_id))
                            if loaded is not None:
                                loaded_res = sort_results_default(loaded["results"])  # type: ignore[arg-type]
                                s_state["results"] = loaded_res
                                s_state["parsed_stocks"] = [
                                    file_parser.StockInput(
                                        symbol=r.symbol, company_name=r.company_name
                                    )
                                    for r in loaded_res
                                ]
                                s_state["source_filename"] = loaded.get("source_filename")
                                s_state["last_trading_date"] = loaded.get("last_trading_date")
                                s_state["status_label"] = (
                                    f"Loaded snapshot '{loaded['name']}' ({loaded['created_at']})"
                                )
                                st.rerun()
                        if st.button(
                            "Delete",
                            key=f"delete_snap_btn_{k}",
                            icon=":material/delete:",
                        ):
                            storage.delete_snapshot(int(chosen_id))
                            _invalidate_db_caches()
                            st.toast("Snapshot deleted.", icon=":material/delete:")
                            st.rerun()

    # KPI Summary Row
    valid_rsi = [r.rsi for r in all_results if r.rsi is not None]
    avg_rsi = round(sum(valid_rsi) / len(valid_rsi), 2) if valid_rsi else None
    overbought_count = sum(1 for v in valid_rsi if v >= 70.0)
    oversold_count = sum(1 for v in valid_rsi if v <= 30.0)
    bullish_ema_count = sum(
        1
        for r in all_results
        if r.ema10 is not None and r.ema20 is not None and r.ema10 > r.ema20
    )
    valid_quotes_count = sum(1 for r in all_results if r.current_price is not None)
    avg_rsi_label = (
        "Overbought zone"
        if avg_rsi is not None and avg_rsi >= 70
        else "Oversold zone"
        if avg_rsi is not None and avg_rsi <= 30
        else "Neutral zone"
        if avg_rsi is not None
        else "Unavailable"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Stocks loaded",
        f"{valid_quotes_count}/{len(all_results)}",
        f"LTD: {s_state.get('last_trading_date') or 'N/A'}",
        border=True,
        height="stretch",
    )
    k2.metric(
        f"Average RSI ({RSI_PERIOD})",
        f"{avg_rsi:.2f}" if avg_rsi is not None else "N/A",
        avg_rsi_label,
        border=True,
        height="stretch",
    )
    k3.metric(
        "Overbought / Oversold",
        f"{overbought_count} / {oversold_count}",
        "RSI >= 70 / RSI <= 30",
        border=True,
        height="stretch",
    )
    k4.metric(
        "Bullish EMA10 > EMA20",
        f"{bullish_ema_count}/{len(all_results)}",
        f"{(bullish_ema_count / len(all_results) * 100):.1f}% bullish",
        border=True,
        height="stretch",
    )

    # Main Table Card with top-of-table navigation buttons
    with st.container(border=True):
        st.subheader(f"{strategy.title} technical indicators", anchor=False)
        with st.container(horizontal=True, vertical_alignment="center"):
            search_query = st.text_input(
                "Filter stocks by symbol or company name",
                type="search",
                placeholder="Search symbol or company...",
                label_visibility="collapsed",
                key=f"table_search_input_{k}",
            )
            signal_filter = st.segmented_control(
                "Signal filter",
                [
                    "All",
                    "EMA Crossovers Only",
                    "Overbought (RSI >= 70)",
                    "Oversold (RSI <= 30)",
                    "Bullish (EMA10 > EMA20)",
                    "Bearish (EMA10 < EMA20)",
                ],
                default="All",
                label_visibility="collapsed",
                key=f"signal_filter_{k}",
            )

        filtered_results = _filter_results(all_results, search_query, signal_filter)
        display_df = _results_to_dataframe(filtered_results)
        render_rsi_pulse_charts(display_df, k)
        styled_display = (
            display_df.style
            .map(_style_alert_column, subset=["Alert"])
            .map(_rsi_cell_style, subset=["RSI"])
            .map(_price_highlight_style, subset=["current price"])
        )

        # Reserved container directly on top of the table for NSE Chart, TradingView, Screener.in buttons
        links_slot = st.container()

        table_event = st.dataframe(
            styled_display,
            column_config={
                "symbol": st.column_config.TextColumn("symbol", pinned=True),
                "company name": st.column_config.TextColumn("company name", pinned=True),
                "current price": st.column_config.NumberColumn(
                    "current price", format="₹%.2f", pinned=True
                ),
                "RSI": st.column_config.NumberColumn("RSI", format="%.2f"),
                "EMA10": st.column_config.NumberColumn("EMA10", format="%.2f"),
                "EMA20": st.column_config.NumberColumn("EMA20", format="%.2f"),
                "Alert": st.column_config.TextColumn(
                    "Alert",
                    help="Bullish or Bearish only when EMA10 crosses EMA20 on the current candle; otherwise NONE.",
                ),
            },
            hide_index=True,
            key=f"table_{k}",
            on_select="rerun",
            selection_mode="single-row",
            alt=f"{strategy.title} table sorted ascending by RSI and Alert showing symbol, company name, current price, RSI, EMA10, EMA20, and Alert",
        )

        selected_rows = table_event.selection.rows if table_event else []
        selected_stock: nse_client.StockQuoteResult | None = None
        if selected_rows and filtered_results:
            idx = selected_rows[0]
            if 0 <= idx < len(filtered_results):
                selected_stock = filtered_results[idx]

        with links_slot:
            if selected_stock is not None:
                urls = build_external_links(selected_stock.symbol)
                st.caption(
                    f"Selected: **{selected_stock.symbol}** — {selected_stock.company_name}"
                )
                c_nse, c_tv, c_scr = st.columns(3)
                c_nse.link_button(
                    "NSE Chart",
                    url=urls["nse"],
                    icon=":material/show_chart:",
                    type="primary",
                    width="stretch",
                )
                c_tv.link_button(
                    "TradingView",
                    url=urls["tradingview"],
                    icon=":material/candlestick_chart:",
                    width="stretch",
                )
                c_scr.link_button(
                    "Screener.in",
                    url=urls["screener"],
                    icon=":material/search:",
                    width="stretch",
                )
            else:
                st.caption(
                    "Select a stock row in the table below to open NSE Chart, TradingView, or Screener.in."
                )
                c_nse, c_tv, c_scr = st.columns(3)
                c_nse.button(
                    "NSE Chart",
                    icon=":material/show_chart:",
                    type="primary",
                    width="stretch",
                    disabled=True,
                    key=f"disabled_nse_{k}",
                )
                c_tv.button(
                    "TradingView",
                    icon=":material/candlestick_chart:",
                    width="stretch",
                    disabled=True,
                    key=f"disabled_tv_{k}",
                )
                c_scr.button(
                    "Screener.in",
                    icon=":material/search:",
                    width="stretch",
                    disabled=True,
                    key=f"disabled_scr_{k}",
                )

        failed_items = [r for r in all_results if r.error]
        if failed_items:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.warning(
                    f"{len(failed_items)} symbol(s) could not be fetched cleanly from NSE."
                )
                if st.button(
                    "Retry failed stocks",
                    icon=":material/refresh:",
                    key=f"retry_failed_btn_{k}",
                    type="secondary",
                ):
                    failed_inputs = [
                        file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
                        for r in failed_items
                    ]
                    retry_bar = st.progress(
                        0, text=f"Retrying {len(failed_inputs)} failed symbol(s)..."
                    )
                    retry_client = nse_client.NSEClient(
                        timeout=(8, 15), max_retries=3, rotate_every=5
                    )

                    def _on_retry_progress(
                        completed: int,
                        total: int,
                        result: nse_client.StockQuoteResult,
                    ) -> None:
                        retry_bar.progress(
                            int((completed / total) * 100),
                            text=f"Retrying {result.symbol} ({completed}/{total})...",
                        )

                    retried = retry_client.fetch_batch(
                        failed_inputs,
                        rsi_period=RSI_PERIOD,
                        max_workers=3,
                        progress_callback=_on_retry_progress,
                    )
                    retry_bar.empty()
                    by_sym = {r.symbol: r for r in retried}
                    updated = sort_results_default(
                        [by_sym.get(r.symbol, r) for r in all_results]
                    )
                    last_trading_date = extract_last_trading_date(updated)
                    storage.save_snapshot(
                        results=updated,
                        profile=strategy.title,
                        name=(
                            f"Latest ({last_trading_date})"
                            if last_trading_date
                            else "Latest"
                        ),
                        source_filename=s_state.get("source_filename"),  # type: ignore[arg-type]
                        rsi_period=RSI_PERIOD,
                        last_trading_date=last_trading_date,
                        user_id=user.user_id,
                    )
                    _invalidate_db_caches()
                    s_state["results"] = updated
                    s_state["last_trading_date"] = last_trading_date
                    s_state["status_label"] = (
                        f"Retried failed stocks at {datetime.now().strftime('%d %b %Y %H:%M:%S')}"
                    )
                    st.rerun()

            err_exp = st.expander(
                f"Fetch errors ({len(failed_items)} symbol(s))",
                on_change="rerun",
            )
            if err_exp.open:
                with err_exp:
                    st.dataframe(
                        pd.DataFrame(
                            [{"symbol": r.symbol, "error": r.error} for r in failed_items]
                        ),
                        hide_index=True,
                        alt="Symbols that failed to fetch from the NSE API",
                    )

    # Interactive Chart for Selected Stock (or first available row)
    chart_stock = selected_stock or next(
        (r for r in filtered_results if r.history), None
    )
    if chart_stock and chart_stock.history:
        hist_df = pd.DataFrame(chart_stock.history)
        with st.container(border=True):
            st.subheader(
                f"{chart_stock.symbol} — {chart_stock.company_name}",
                anchor=False,
            )
            st.caption(
                "Select any row in the table above to inspect its daily closing price, EMA 10, EMA 20, and RSI trend."
            )
            c_price, c_rsi = st.columns(2)
            with c_price:
                st.markdown("**Price vs EMA10 & EMA20**")
                price_source = hist_df[["date", "close", "ema10", "ema20"]]
                st.echarts_chart(
                    {
                        "tooltip": {"trigger": "axis"},
                        "legend": {"data": ["Close", "EMA10", "EMA20"]},
                        "dataset": {"source": price_source},
                        "xAxis": {"type": "category"},
                        "yAxis": {"type": "value", "scale": True},
                        "dataZoom": [{"type": "inside"}],
                        "series": [
                            {
                                "name": "Close",
                                "type": "line",
                                "smooth": True,
                                "areaStyle": {"opacity": 0.14},
                                "encode": {"x": "date", "y": "close"},
                                "showSymbol": False,
                            },
                            {
                                "name": "EMA10",
                                "type": "line",
                                "smooth": True,
                                "encode": {"x": "date", "y": "ema10"},
                                "showSymbol": False,
                            },
                            {
                                "name": "EMA20",
                                "type": "line",
                                "smooth": True,
                                "encode": {"x": "date", "y": "ema20"},
                                "showSymbol": False,
                            },
                        ],
                    },
                    height=300,
                    alt=f"Daily close price with EMA10 and EMA20 for {chart_stock.symbol}",
                )
            with c_rsi:
                st.markdown(f"**RSI ({RSI_PERIOD})**")
                rsi_source = hist_df[["date", "rsi"]]
                st.echarts_chart(
                    {
                        "tooltip": {"trigger": "axis"},
                        "dataset": {"source": rsi_source},
                        "xAxis": {"type": "category"},
                        "yAxis": {"type": "value", "min": 0, "max": 100},
                        "dataZoom": [{"type": "inside"}],
                        "series": [
                            {
                                "name": "RSI",
                                "type": "line",
                                "smooth": True,
                                "areaStyle": {"opacity": 0.16},
                                "encode": {"x": "date", "y": "rsi"},
                                "showSymbol": False,
                                "markLine": {
                                    "silent": True,
                                    "data": [{"yAxis": 70}, {"yAxis": 30}],
                                },
                            }
                        ],
                    },
                    height=300,
                    alt=f"Daily RSI trend with 70 and 30 thresholds for {chart_stock.symbol}",
                )


def _build_symbol_lookup(
    strategy: StrategyConfig, user: CurrentUser
) -> dict[str, tuple[str, float | None]]:
    """Build symbol -> (company_name, current_price) lookup from screener & sample CSV."""
    lookup: dict[str, tuple[str, float | None]] = {
        sym: (comp, None)
        for sym, comp in _cached_sample_lookup(str(strategy.sample_path)).items()
    }

    s_state = _ensure_strategy_state(strategy, user)
    for res in s_state.get("results", []):  # type: ignore[attr-defined]
        lookup[res.symbol] = (res.company_name, res.current_price)

    # Also incorporate cached Fundamental Scanner results when available.
    fund_results = (
        st.session_state.get("fundamental_scanner_state", {})
        .get(user.user_id, {})
        .get("results", [])
    )
    for item in fund_results:
        sym = getattr(item, "symbol", None)
        if sym:
            lookup[sym] = (getattr(item, "company_name", sym), getattr(item, "current_price", None))

    # Also incorporate cached GURU strategy scan results and known ETF/REIT names.
    from nifty_rsi.strategy_engines import ETF_UNDERLYING_MAP, REIT_INVIT_NAMES

    for sym, comp in ETF_UNDERLYING_MAP.items():
        lookup.setdefault(sym, (comp, None))
    for sym, comp in REIT_INVIT_NAMES.items():
        lookup.setdefault(sym, (comp, None))

    guru_cache = (
        st.session_state.get("guru_scanner_state", {}).get(user.user_id, {})
    )
    if isinstance(guru_cache, dict):
        for bucket in guru_cache.values():
            if isinstance(bucket, dict):
                for row in bucket.get("results", []):
                    if isinstance(row, dict) and row.get("symbol") and not row.get("error"):
                        sym = str(row["symbol"])
                        cname = str(row.get("company_name") or row.get("underlying") or sym)
                        px = row.get("current_price") or row.get("cmp")
                        if px is not None:
                            try:
                                px = float(px)
                            except (TypeError, ValueError):
                                px = None
                        lookup[sym] = (cname, px)
    return lookup


MIN_SELL_PROFIT = 1000.0
SIGNAL_THRESHOLD_PCT = 3.14


def sell_gate(pnl: float | None) -> tuple[bool, str]:
    """Return (enabled, tooltip) gating quick Sell until Virtual P&L >= ₹1,000."""
    if pnl is None:
        return False, f"Sell unlocks at ₹{MIN_SELL_PROFIT:,.0f} profit — refresh prices first."
    if pnl >= MIN_SELL_PROFIT:
        return True, "Sell to book profit"
    return (
        False,
        f"Sell unlocks at ₹{MIN_SELL_PROFIT:,.0f} profit (current Virtual P&L: ₹{pnl:+,.2f}).",
    )


def compute_qty_to_sell(
    virtual_pnl: float | None, live_price: float | None, net_qty: float
) -> int:
    """Compute integer shares to sell to harvest profit while preserving base investment."""
    if (
        virtual_pnl is None
        or live_price is None
        or live_price <= 0
        or net_qty <= 0
        or virtual_pnl <= 0
    ):
        return 0
    return int(virtual_pnl / live_price)


def compute_portfolio_snapshot(
    buys: list[dict[str, object]],
    sells: list[dict[str, object]],
    live_prices: dict[str, float],
) -> dict[str, object]:
    """Aggregate locked Base Investment, Net Qty, Virtual P&L, and Gross Booked Profit.

    Base Investment stays locked at original gross BUY cost even after partial SELLs.
    """
    sym_buys: dict[str, list[dict[str, object]]] = defaultdict(list)
    sym_sells: dict[str, list[dict[str, object]]] = defaultdict(list)
    for b in buys:
        sym_buys[str(b["symbol"]).upper()].append(b)
    for s in sells:
        sym_sells[str(s["symbol"]).upper()].append(s)

    per_symbol: dict[str, dict[str, object]] = {}
    base_investment = 0.0
    total_buy_qty = 0.0
    total_sold_qty = 0.0
    cur_val_open = 0.0
    priced_open_symbols = 0
    open_lot_count = 0
    any_qty_to_sell = False

    for sym, lots in sym_buys.items():
        lots_sorted = sorted(lots, key=lambda x: (str(x.get("buy_date") or ""), int(x["id"])))
        buy_cost = sum(float(x["buy_price"]) * float(x["buy_qty"]) for x in lots_sorted)
        buy_qty_sym = sum(float(x["buy_qty"]) for x in lots_sorted)
        sells_sym = sym_sells.get(sym, [])
        sold_qty_sym = sum(float(x["sell_qty"]) for x in sells_sym)
        net_qty_sym = max(0.0, buy_qty_sym - sold_qty_sym)
        avg_buy_price = (buy_cost / buy_qty_sym) if buy_qty_sym > 0 else 0.0
        booked_proceeds_sym = sum(
            float(x["sell_price"]) * float(x["sell_qty"]) for x in sells_sym
        )
        realized_gain_sym = sum(
            (float(x["sell_price"]) - float(x.get("buy_price") or 0.0)) * float(x["sell_qty"])
            for x in sells_sym
        )
        live = live_prices.get(sym)
        cur_val_sym = (live * net_qty_sym) if (live is not None and live > 0 and net_qty_sym > 1e-9) else None
        pnl_sym = (cur_val_sym - buy_cost) if cur_val_sym is not None else None
        pnl_pct_sym = (pnl_sym / buy_cost * 100.0) if (pnl_sym is not None and buy_cost > 0) else None
        qty_sell = compute_qty_to_sell(pnl_sym, live, net_qty_sym)

        open_lots_sym = [x for x in lots_sorted if float(x["remaining_qty"]) > 1e-9]
        if net_qty_sym > 1e-9:
            open_lot_count += max(1, len(open_lots_sym))
        if cur_val_sym is not None:
            cur_val_open += cur_val_sym
            priced_open_symbols += 1
        if qty_sell > 0:
            any_qty_to_sell = True

        base_investment += buy_cost
        total_buy_qty += buy_qty_sym
        total_sold_qty += sold_qty_sym

        earliest_date = next((str(x.get("buy_date") or "") for x in lots_sorted if x.get("buy_date")), "")
        company = next((str(x.get("company_name") or "") for x in lots_sorted if x.get("company_name")), sym)
        fifo_id = int(open_lots_sym[0]["id"]) if open_lots_sym else int(lots_sorted[0]["id"])

        per_symbol[sym] = {
            "symbol": sym,
            "company_name": company or sym,
            "lots": lots_sorted,
            "lot_count": len(lots_sorted),
            "fifo_buy_id": fifo_id,
            "earliest_date": earliest_date,
            "buy_cost": buy_cost,
            "buy_qty": buy_qty_sym,
            "sold_qty": sold_qty_sym,
            "net_qty": net_qty_sym,
            "avg_buy_price": avg_buy_price,
            "live_price": live,
            "current_value": cur_val_sym,
            "virtual_pnl": pnl_sym,
            "virtual_pnl_pct": pnl_pct_sym,
            "qty_to_sell": qty_sell,
            "booked_proceeds": booked_proceeds_sym,
            "realized_gain": realized_gain_sym,
        }

    net_qty_total = max(0.0, total_buy_qty - total_sold_qty)
    booked_profit = sum(float(s["sell_price"]) * float(s["sell_qty"]) for s in sells)
    realized_gain = sum(
        (float(s["sell_price"]) - float(s.get("buy_price") or 0.0)) * float(s["sell_qty"])
        for s in sells
    )
    has_prices = priced_open_symbols > 0
    virtual_pnl = (cur_val_open - base_investment) if has_prices else 0.0
    virtual_pnl_pct = (
        (virtual_pnl / base_investment * 100.0)
        if (has_prices and base_investment > 0)
        else 0.0
    )

    return {
        "per_symbol": per_symbol,
        "buy_count": len(buys),
        "sell_count": len(sells),
        "open_lot_count": open_lot_count,
        "open_symbol_count": sum(1 for v in per_symbol.values() if float(v["net_qty"]) > 1e-9),
        "total_buy_qty": total_buy_qty,
        "sold_qty": total_sold_qty,
        "net_qty": net_qty_total,
        "base_investment": base_investment,
        "current_value": cur_val_open,
        "has_prices": has_prices,
        "priced_open_symbols": priced_open_symbols,
        "virtual_pnl": virtual_pnl,
        "virtual_pnl_pct": virtual_pnl_pct,
        "booked_profit": booked_profit,
        "realized_gain": realized_gain,
        "any_qty_to_sell": any_qty_to_sell,
    }


def _portfolio_banner_html(strategy_title: str, snap: dict[str, object]) -> str:
    has_prices = bool(snap["has_prices"])
    virt_pnl = float(snap["virtual_pnl"])
    virt_pct = float(snap["virtual_pnl_pct"])
    base_inv = float(snap["base_investment"])
    cur_val = float(snap["current_value"])
    open_sym_cnt = int(snap["open_symbol_count"])
    priced_cnt = int(snap["priced_open_symbols"])

    if has_prices:
        pos = virt_pnl >= 0
        brd = "var(--guru-pos, #16a34a)" if pos else "var(--guru-neg, #dc2626)"
        bg = "var(--guru-pos-bg, rgba(22, 163, 74, 0.12))" if pos else "var(--guru-neg-bg, rgba(220, 38, 38, 0.12))"
        txt = "var(--guru-pos, #15803d)" if pos else "var(--guru-neg, #dc2626)"
        pnl_str = f"₹{virt_pnl:+,.2f} &nbsp; ({virt_pct:+.2f}%)"
        price_note = f"{priced_cnt} of {open_sym_cnt} open symbol(s) priced"
        cur_str = f"₹{cur_val:,.2f}"
    else:
        brd = "var(--guru-fg-muted, #64748b)"
        bg = "rgba(100, 116, 139, 0.12)"
        txt = "var(--guru-fg-muted, #64748b)"
        pnl_str = "—"
        price_note = "Click Refresh Now to load live NSE prices"
        cur_str = "—"

    return (
        f'<div style="background:{bg};border:2px solid {brd};border-radius:12px;'
        f'padding:0.95rem 1.35rem;margin-bottom:0.9rem;'
        f'display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.75rem;">'
        f'<div>'
        f'<div style="font-size:0.78rem;font-weight:800;color:{brd};text-transform:uppercase;letter-spacing:0.06em;">'
        f'💼 {strategy_title} PORTFOLIO</div>'
        f'<div style="font-size:0.76rem;opacity:0.78;margin-top:3px;">'
        f'{open_sym_cnt} open symbol(s) · {snap["buy_count"]} BUY rows · {snap["sell_count"]} SELL txns</div>'
        f'</div>'
        f'<div style="text-align:center;">'
        f'<div style="font-size:0.75rem;opacity:0.72;">Base Investment (Locked)</div>'
        f'<div style="font-size:1.12rem;font-weight:800;">₹{base_inv:,.2f}</div>'
        f'</div>'
        f'<div style="text-align:center;">'
        f'<div style="font-size:0.75rem;opacity:0.72;">Current Value</div>'
        f'<div style="font-size:1.12rem;font-weight:800;">{cur_str}</div>'
        f'</div>'
        f'<div style="text-align:right;">'
        f'<div style="font-size:0.75rem;opacity:0.72;">Virtual P&amp;L · {price_note}</div>'
        f'<div style="font-size:1.45rem;font-weight:900;color:{txt};">{pnl_str}</div>'
        f'</div></div>'
    )


def _portfolio_kpi_strip_html(snap: dict[str, object]) -> str:
    has_prices = bool(snap["has_prices"])
    virt_pnl = float(snap["virtual_pnl"])
    virt_pct = float(snap["virtual_pnl_pct"])
    base_inv = float(snap["base_investment"])
    booked = float(snap["booked_profit"])
    net_qty = float(snap["net_qty"])
    sold_qty = float(snap["sold_qty"])

    vpnl_c = "var(--guru-pos, #16a34a)" if virt_pnl >= 0 else "var(--guru-neg, #dc2626)"
    vpnl_str = f"₹{virt_pnl:+,.2f}" if has_prices else "—"
    vpnl_sub = f"{virt_pct:+.2f}%" if has_prices else "Awaiting price"
    bkd_str = f"₹{booked:+,.2f}" if int(snap["sell_count"]) > 0 else "₹0.00"

    def _std_card(label: str, val: str, vc: str = "inherit", sub: str = "") -> str:
        sub_h = f'<div style="font-size:0.68rem;opacity:0.72;margin-top:3px;">{sub}</div>' if sub else ""
        return (
            '<div style="background:var(--secondary-background-color,rgba(148,163,184,0.10));'
            'border:1px solid rgba(148,163,184,0.28);border-radius:12px;'
            'padding:0.8rem 0.9rem;text-align:center;flex:1;min-width:110px;">'
            f'<div style="font-size:0.65rem;font-weight:700;text-transform:uppercase;'
            f'letter-spacing:0.06em;opacity:0.72;margin-bottom:4px;">{label}</div>'
            f'<div style="font-size:1.35rem;font-weight:800;color:{vc};line-height:1.15;">{val}</div>'
            f'{sub_h}</div>'
        )

    base_card = (
        '<div style="background:linear-gradient(135deg,#FFD700,#FACC15);'
        'border-radius:12px;padding:0.8rem 1rem;text-align:center;flex:1.4;min-width:150px;'
        'box-shadow:0 4px 18px rgba(234,179,8,0.35);">'
        '<div style="font-size:0.65rem;font-weight:800;text-transform:uppercase;'
        'letter-spacing:0.06em;color:rgba(0,0,0,0.65);margin-bottom:4px;">💼 Base Investment</div>'
        f'<div style="font-size:1.38rem;font-weight:900;color:#111827;line-height:1.15;">₹{base_inv:,.0f}</div>'
        '<div style="font-size:0.65rem;color:rgba(0,0,0,0.62);margin-top:3px;">Stays locked after profit booking</div>'
        '</div>'
    )
    booked_card = (
        '<div style="background:linear-gradient(135deg,#1d4ed8,#3b82f6);'
        'border-radius:12px;padding:0.8rem 1rem;text-align:center;flex:1.4;min-width:150px;'
        'box-shadow:0 4px 18px rgba(29,78,216,0.30);">'
        '<div style="font-size:0.65rem;font-weight:800;text-transform:uppercase;'
        'letter-spacing:0.06em;color:rgba(255,255,255,0.82);margin-bottom:4px;">💰 Booked Profit</div>'
        f'<div style="font-size:1.38rem;font-weight:900;color:#ffffff;line-height:1.15;">{bkd_str}</div>'
        '<div style="font-size:0.65rem;color:rgba(255,255,255,0.78);margin-top:3px;">Gross proceeds realized</div>'
        '</div>'
    )
    alert_card = ""
    if bool(snap["any_qty_to_sell"]):
        alert_card = (
            '<div style="background:linear-gradient(135deg,#ea580c,#f97316);'
            'border-radius:12px;padding:0.8rem 1rem;text-align:center;flex:1.5;min-width:160px;'
            'box-shadow:0 4px 18px rgba(234,88,12,0.35);">'
            '<div style="font-size:0.65rem;font-weight:800;text-transform:uppercase;'
            'letter-spacing:0.06em;color:rgba(255,255,255,0.85);margin-bottom:4px;">🚀 Profit Alert</div>'
            f'<div style="font-size:1.38rem;font-weight:900;color:#ffffff;line-height:1.15;">₹{virt_pnl:+,.0f}</div>'
            '<div style="font-size:0.65rem;color:rgba(255,255,255,0.86);margin-top:3px;">Consider booking shares</div>'
            '</div>'
        )

    return (
        '<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:stretch;margin-bottom:0.9rem;">'
        + _std_card("BUY Rows", str(snap["buy_count"]))
        + _std_card("SELL Txns", str(snap["sell_count"]))
        + _std_card("Net Qty", f"{net_qty:,.4g} Units", sub=f"Sold Qty: {sold_qty:,.4g} Units")
        + base_card
        + _std_card("Virtual P&amp;L", vpnl_str, vc=vpnl_c, sub=vpnl_sub)
        + booked_card
        + alert_card
        + "</div>"
    )


def _sell_summary_card_html(sells: list[dict[str, object]], total_booked: float) -> str:
    """Per-symbol SELL proceeds summary with expandable cost-vs-proceeds ledger."""
    if not sells:
        return ""
    groups: dict[str, dict[str, object]] = defaultdict(
        lambda: {"entries": [], "company": "", "proceeds": 0.0, "invest": 0.0}
    )
    for s in sells:
        sym = str(s["symbol"]).upper()
        sp = float(s.get("sell_price") or 0.0)
        sq = float(s.get("sell_qty") or 0.0)
        bp = float(s.get("buy_price") or 0.0)
        g = groups[sym]
        g["entries"].append(s)  # type: ignore[attr-defined]
        g["company"] = g["company"] or str(s.get("company_name") or sym)
        g["proceeds"] = float(g["proceeds"]) + sp * sq
        g["invest"] = float(g["invest"]) + bp * sq

    pos = total_booked >= 0
    brd = "var(--guru-pos, #16a34a)" if pos else "var(--guru-neg, #dc2626)"
    brd_fade = "rgba(22, 163, 74, 0.28)" if pos else "rgba(220, 38, 38, 0.28)"
    bg = "var(--guru-pos-bg, rgba(22, 163, 74, 0.12))" if pos else "var(--guru-neg-bg, rgba(220, 38, 38, 0.12))"
    txt = "var(--guru-pos, #15803d)" if pos else "var(--guru-neg, #dc2626)"
    icon = "✅" if pos else "❌"

    sym_lines = []
    for sym, g in groups.items():
        entries = g["entries"]  # type: ignore[assignment]
        proceeds = float(g["proceeds"])
        invest = float(g["invest"])
        gain_pct = ((proceeds - invest) / invest * 100.0) if invest > 0 else 0.0
        txn_detail = " · ".join(
            f"₹{float(h['sell_price']):,.2f}×{float(h['sell_qty']):,.4g}=₹{float(h['sell_price'])*float(h['sell_qty']):,.2f} "
            f"(Gain ₹{(float(h['sell_price'])-float(h.get('buy_price') or 0))*float(h['sell_qty']):+,.2f})"
            for h in entries
        )
        sym_lines.append(
            f'<div style="margin-bottom:4px;">'
            f'<span style="font-weight:700;color:{brd};">{sym}</span> '
            f'<span style="opacity:0.84;font-size:0.78rem;">{g["company"]}</span> · '
            f'<span style="color:{txt};font-weight:700;">₹{proceeds:+,.2f} ({gain_pct:+.1f}%)</span> · '
            f'<span style="font-size:0.76rem;opacity:0.84;">{txn_detail}</span></div>'
        )

    total_cost = sum(float(g["invest"]) for g in groups.values())
    pct_total = ((total_booked - total_cost) / total_cost * 100.0) if total_cost > 0 else 0.0

    detail_rows = []
    for s in sells:
        bp = float(s.get("buy_price") or 0.0)
        sp = float(s.get("sell_price") or 0.0)
        sq = float(s.get("sell_qty") or 0.0)
        ppu = sp - bp
        gain_amt = ppu * sq
        gain_pct_r = (ppu / bp * 100.0) if bp > 0 else 0.0
        g_clr = "var(--guru-pos, #16a34a)" if gain_amt >= 0 else "var(--guru-neg, #dc2626)"
        td = f'style="padding:5px 8px;font-size:0.76rem;border-bottom:1px solid {brd_fade};white-space:nowrap;"'
        detail_rows.append(
            f"<tr><td {td}><b>{s['symbol']}</b></td>"
            f"<td {td}>{s.get('sell_date', '—')}</td>"
            f"<td {td}>₹{bp:,.2f}</td><td {td}>₹{sp:,.2f}</td>"
            f"<td {td}><span style='color:{g_clr};font-weight:600;'>₹{ppu:+,.2f}</span></td>"
            f"<td {td}>{sq:,.4g}</td>"
            f"<td {td}><b>₹{sp*sq:,.2f}</b></td>"
            f"<td {td}><span style='color:{g_clr};'>₹{gain_amt:+,.2f}</span></td>"
            f"<td {td}><span style='color:{g_clr};'>{gain_pct_r:+.2f}%</span></td></tr>"
        )

    th = f'style="padding:5px 8px;text-align:left;font-size:0.72rem;font-weight:700;opacity:0.86;border-bottom:1px solid {brd_fade};white-space:nowrap;"'
    return (
        f'<div style="background:{bg};border:1.5px solid {brd};border-radius:12px;padding:1rem 1.2rem;margin-bottom:0.6rem;">'
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;">'
        f'<div><div style="font-size:0.76rem;font-weight:800;color:{brd};text-transform:uppercase;">{icon} Total Booked Proceeds</div>'
        f'<div style="font-size:0.8rem;opacity:0.84;">{len(sells)} SELL txn(s) · {len(groups)} symbol(s)</div></div>'
        f'<div style="text-align:right;"><div style="font-size:1.5rem;font-weight:900;color:{txt};">₹{total_booked:+,.2f}</div>'
        f'<div style="font-size:0.76rem;opacity:0.84;">{pct_total:+.2f}% on sold cost (net gain ₹{total_booked - total_cost:+,.2f})</div></div></div>'
        f'<div style="margin-top:0.7rem;padding-top:0.6rem;border-top:1px solid {brd_fade};font-size:0.78rem;line-height:1.6;">'
        + "".join(sym_lines)
        + f'<details style="margin-top:0.65rem;padding-top:0.5rem;border-top:1px solid {brd_fade};">'
        f'<summary style="cursor:pointer;font-size:0.78rem;font-weight:700;">📋 View {len(sells)} transaction detail(s)</summary>'
        f'<div style="margin-top:0.5rem;overflow-x:auto;"><table style="width:100%;border-collapse:collapse;min-width:520px;">'
        f'<thead><tr><th {th}>Symbol</th><th {th}>Sell Date</th><th {th}>Buy Price</th><th {th}>Sell Price</th>'
        f'<th {th}>Gain/Unit</th><th {th}>Qty</th><th {th}>Booked (₹)</th><th {th}>Net Gain (₹)</th><th {th}>Gain %</th></tr></thead>'
        f'<tbody>{"".join(detail_rows)}</tbody></table></div></details></div></div>'
    )


def _signal_holding_card_html(stat: dict[str, object]) -> str:
    sym = str(stat["symbol"])
    name = str(stat["company_name"] or sym)
    pnl = stat["virtual_pnl"]
    pct = stat["virtual_pnl_pct"]
    live = stat["live_price"]
    net_qty = float(stat["net_qty"])
    avg_bp = float(stat["avg_buy_price"])
    base_cost = float(stat["buy_cost"])
    lots_cnt = int(stat["lot_count"])
    earliest = str(stat.get("earliest_date") or "")

    above = pct is not None and float(pct) > SIGNAL_THRESHOLD_PCT
    neg = pnl is not None and float(pnl) < 0
    if above:
        brd, brd_fade, bg, txt, sig = "var(--guru-neg, #dc2626)", "rgba(220,38,38,0.32)", "var(--guru-neg-bg, rgba(220,38,38,0.12))", "var(--guru-neg, #dc2626)", "🔴 Book Profit"
    elif neg:
        brd, brd_fade, bg, txt, sig = "var(--guru-neg, #dc2626)", "rgba(220,38,38,0.32)", "var(--guru-neg-bg, rgba(220,38,38,0.12))", "var(--guru-neg, #dc2626)", "🟢 Averaging Zone"
    elif pnl is not None:
        brd, brd_fade, bg, txt, sig = "var(--guru-pos, #16a34a)", "rgba(22,163,74,0.32)", "var(--guru-pos-bg, rgba(22,163,74,0.12))", "var(--guru-pos, #15803d)", "🟢 Averaging Zone"
    else:
        brd, brd_fade, bg, txt, sig = "var(--guru-fg-muted, #64748b)", "rgba(100,116,139,0.28)", "rgba(100,116,139,0.12)", "var(--guru-fg-muted, #64748b)", "⏳ Awaiting Price"

    pnl_str = f"₹{float(pnl):+,.2f} ({float(pct):+.2f}%)" if (pnl is not None and pct is not None) else "Live price needed"
    price_str = f"₹{float(live):,.2f}" if live else "—"
    return (
        f'<div style="background:{bg};border:1.5px solid {brd};border-radius:10px;padding:0.85rem 1rem;margin-bottom:0.6rem;">'
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.5rem;">'
        f'<div><div style="font-size:1.15rem;font-weight:800;color:{brd};">{sym} '
        f'<span style="font-size:0.65rem;padding:1px 6px;border-radius:4px;border:1px solid {brd};">{lots_cnt} lot(s)</span></div>'
        f'<div style="font-size:0.8rem;opacity:0.86;">{name}</div>'
        f'<div style="font-size:0.75rem;opacity:0.84;margin-top:2px;">Avg ₹{avg_bp:,.2f} · Net {net_qty:,.4g} · Base ₹{base_cost:,.2f} · Since {earliest or "—"}</div></div>'
        f'<div style="text-align:right;"><div style="font-size:1rem;font-weight:800;color:{txt};">{pnl_str}</div>'
        f'<div style="font-size:0.78rem;opacity:0.86;">{sig} · Open @ {price_str}</div></div></div>'
        f'<div style="display:flex;gap:0.5rem;margin-top:0.6rem;padding-top:0.5rem;border-top:1px solid {brd_fade};">'
        f'<a href="https://www.tradingview.com/chart/?symbol=NSE:{quote(sym)}" target="_blank" '
        f'style="font-size:0.76rem;font-weight:700;color:{brd};border:1px solid {brd};border-radius:6px;padding:0.2rem 0.65rem;text-decoration:none;">📈 TradingView</a>'
        f'<a href="https://www.nseindia.in/get-quotes/equity?symbol={quote(sym)}" target="_blank" '
        f'style="font-size:0.76rem;font-weight:700;color:{brd};border:1px solid {brd};border-radius:6px;padding:0.2rem 0.65rem;text-decoration:none;">🏛️ NSE</a>'
        f'</div></div>'
    )


def _auto_fetch_holdings_prices(open_syms: list[str], strat_price_info: dict[str, object]) -> None:
    """Fetch live NSE prices for open BUY symbols when missing or stale (>15 min)."""
    if not open_syms or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    live_prices: dict[str, float] = strat_price_info["prices"]  # type: ignore[assignment]
    fetched_at = strat_price_info.get("fetched_at")
    missing = [s for s in open_syms if s not in live_prices]
    stale = fetched_at is None or (time.time() - float(fetched_at)) > 900.0
    if not (missing or stale):
        return
    with st.spinner("Fetching live NSE prices for open positions..."):
        _refresh_holdings_prices_now(open_syms, strat_price_info)


def _refresh_holdings_prices_now(open_syms: list[str], strat_price_info: dict[str, object]) -> None:
    live_prices: dict[str, float] = strat_price_info["prices"]  # type: ignore[assignment]
    client = nse_client.NSEClient()
    fetched = client.fetch_batch(
        [file_parser.StockInput(symbol=s) for s in open_syms],
        rsi_period=RSI_PERIOD,
        max_workers=8,
    )
    for res in fetched:
        if res.current_price is not None:
            live_prices[res.symbol] = float(res.current_price)
    still_missing = [s for s in open_syms if s not in live_prices]
    if still_missing:
        try:
            from nifty_rsi import nse_mcp_client

            extra = nse_mcp_client.fetch_official_52w_reit(still_missing, workers=4, pauses=(0,))
            for sym, q in extra.items():
                if q.get("current_price") is not None:
                    live_prices[sym] = float(q["current_price"])
        except Exception:
            pass
    strat_price_info["fetched_at"] = time.time()
    strat_price_info["last_trading_date"] = extract_last_trading_date(fetched)


def render_holdings_tab(
    strategy: StrategyConfig,
    user: CurrentUser,
    after_open_positions_fn: Callable[[list[dict[str, object]]], None] | None = None,
) -> None:
    """Render the persistent Holdings portfolio tracker (locked Base Investment & profit booking)."""
    k = strategy.key
    render_section_emblem_header(
        strategy.holdings_title,
        f"Track your {strategy.title} positions — Base Investment stays locked at gross BUY cost while you harvest profits.",
        icon_file="icon_holdings.jpg",
    )

    scope = _db_cache_scope()
    buys = _cached_list_holding_buys(strategy.title, user.user_id, scope)
    sells = _cached_list_holding_sells(strategy.title, user.user_id, scope)
    lookup = _build_symbol_lookup(strategy, user)

    prices_cache: dict[str, dict[str, object]] = st.session_state.setdefault(
        "holdings_live_prices", {}
    )
    strat_price_info = prices_cache.setdefault(
        f"{user.user_id}::{k}", {"prices": {}, "fetched_at": None, "last_trading_date": None}
    )
    live_prices: dict[str, float] = strat_price_info["prices"]  # type: ignore[assignment]
    for sym, (_, price) in lookup.items():
        if sym not in live_prices and price is not None:
            live_prices[sym] = float(price)

    open_buys = [b for b in buys if float(b["remaining_qty"]) > 1e-9]
    open_syms = sorted({str(b["symbol"]).upper() for b in open_buys})
    _auto_fetch_holdings_prices(open_syms, strat_price_info)

    snap = compute_portfolio_snapshot(buys, sells, live_prices)
    per_symbol: dict[str, dict[str, object]] = snap["per_symbol"]  # type: ignore[assignment]

    if buys or sells:
        st.markdown(_portfolio_banner_html(strategy.title, snap), unsafe_allow_html=True)
        st.markdown(_portfolio_kpi_strip_html(snap), unsafe_allow_html=True)
        render_portfolio_charts(per_symbol, k)

        with st.container(horizontal=True, vertical_alignment="center"):
            refresh_clicked = st.button(
                "Refresh Now",
                icon=":material/refresh:",
                key=f"refresh_holdings_btn_{k}",
                disabled=len(open_syms) == 0,
            )
            fetched_at = strat_price_info.get("fetched_at")
            ltd = strat_price_info.get("last_trading_date")
            if fetched_at and open_syms:
                elapsed = max(0, int(time.time() - float(fetched_at)))
                syms_preview = ", ".join(open_syms[:6]) + (
                    f" (+{len(open_syms) - 6} more)" if len(open_syms) > 6 else ""
                )
                ltd_info = f" (LTD: {ltd})" if ltd else ""
                st.caption(
                    f"Prices fetched {elapsed}s ago{ltd_info} — {syms_preview}. Click Refresh Now for the latest."
                )
            elif open_syms:
                st.caption("Click Refresh Now to fetch latest NSE prices for open positions.")

        if refresh_clicked and open_syms:
            with st.spinner("Refreshing live NSE prices..."):
                for sym in open_syms:
                    live_prices.pop(sym, None)
                _refresh_holdings_prices_now(open_syms, strat_price_info)
            st.rerun()
    else:
        st.markdown(_portfolio_kpi_strip_html(snap), unsafe_allow_html=True)

    # ── Add New BUY Expander (preserves buy_symbol_*, buy_company_*, buy_price_*, buy_qty_*, save_buy_btn_*)
    quick_sell_sym_key = f"quick_sell_sym_{k}"
    edit_buy_id_key = f"edit_buy_id_{k}"
    edit_sell_id_key = f"edit_sell_id_{k}"
    buy_expanded = not buys or bool(st.session_state.get(f"buy_symbol_{k}", "").strip())
    with st.expander("Add New BUY", icon=":material/add:", expanded=buy_expanded):
        st.info(
            "Your data is permanently saved to your account — it stays until you delete it. Click Save BUY when ready."
        )
        col_left, col_right = st.columns(2)
        with col_left:
            st.session_state.setdefault(f"buy_company_{k}", "")
            buy_symbol_raw = st.text_input(
                "Symbol *",
                placeholder="e.g. RELIANCE",
                key=f"buy_symbol_{k}",
            )
            clean_sym = buy_symbol_raw.strip().upper()
            last_sym_key = f"_last_autofilled_sym_{k}"
            if clean_sym != st.session_state.get(last_sym_key, ""):
                resolved_comp = _resolve_company_name(clean_sym, lookup) if clean_sym else ""
                st.session_state[f"buy_company_{k}"] = resolved_comp
                st.session_state[last_sym_key] = clean_sym

            buy_company = st.text_input(
                "Company Name",
                placeholder="Auto-filled when symbol is entered · editable",
                key=f"buy_company_{k}",
            )
            buy_date = st.date_input("Buy Date *", value=date.today(), key=f"buy_date_{k}")
        with col_right:
            buy_price = st.number_input(
                "Buy Price (₹) *", min_value=0.0, value=0.0, step=1.0, format="%.4f", key=f"buy_price_{k}"
            )
            buy_qty = st.number_input(
                "Buy Qty *", min_value=0.0, value=0.0, step=1.0, format="%.4f", key=f"buy_qty_{k}"
            )
            buy_notes = st.text_input("Notes", placeholder="Optional entry rationale", key=f"buy_notes_{k}")

        if st.button("Save BUY", type="primary", icon=":material/save:", key=f"save_buy_btn_{k}"):
            try:
                storage.add_holding_buy(
                    strategy=strategy.title,
                    symbol=clean_sym,
                    company_name=buy_company or _resolve_company_name(clean_sym, lookup) or clean_sym,
                    buy_price=float(buy_price),
                    buy_qty=float(buy_qty),
                    buy_date=buy_date.isoformat(),
                    notes=buy_notes,
                    user_id=user.user_id,
                )
                _invalidate_db_caches()
                st.success(f"Saved BUY entry for {clean_sym}.")
                st.rerun()
            except ValueError as err:
                st.error(str(err))

    # ── Quick Profit-Booking SELL Form (when triggered from Open Positions)
    active_sell_sym = st.session_state.get(quick_sell_sym_key)
    if active_sell_sym and active_sell_sym in per_symbol and float(per_symbol[active_sell_sym]["net_qty"]) > 1e-9:
        st_sym = per_symbol[active_sell_sym]
        with st.container(border=True):
            st.markdown(f"### 📤 Record Profit-Booking SELL — **{active_sell_sym}**")
            st.caption(
                f"Net position: **{float(st_sym['net_qty']):,.4g} units** · "
                f"Avg buy price: ₹{float(st_sym['avg_buy_price']):,.2f} · "
                f"Locked Base Investment: ₹{float(st_sym['buy_cost']):,.2f}"
            )
            q1, q2 = st.columns(2)
            with q1:
                qs_qty = st.number_input(
                    "Sell Qty *", min_value=0.0, format="%.4f", key=f"qs_qty_{k}_{active_sell_sym}"
                )
                qs_price = st.number_input(
                    "Sell Price (₹) *", min_value=0.0, format="%.4f", key=f"qs_price_{k}_{active_sell_sym}"
                )
            with q2:
                qs_date = st.date_input("Sell Date *", value=date.today(), key=f"qs_date_{k}_{active_sell_sym}")
                qs_notes = st.text_input("Sell Notes", placeholder="Profit booking", key=f"qs_notes_{k}_{active_sell_sym}")
            b1, b2 = st.columns(2)
            if b1.button("Confirm Profit Book SELL", type="primary", width="stretch", key=f"qs_confirm_{k}"):
                try:
                    storage.add_holding_sell_fifo(
                        strategy=strategy.title,
                        symbol=str(active_sell_sym),
                        sell_price=float(qs_price),
                        sell_qty=float(qs_qty),
                        sell_date=qs_date.isoformat(),
                        notes=qs_notes,
                        user_id=user.user_id,
                    )
                    _invalidate_db_caches()
                    st.session_state.pop(quick_sell_sym_key, None)
                    st.success(f"Recorded FIFO SELL of {qs_qty:,.4g} {active_sell_sym} @ ₹{qs_price:,.2f}.")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))
            if b2.button("Cancel", width="stretch", key=f"qs_cancel_{k}"):
                st.session_state.pop(quick_sell_sym_key, None)
                st.rerun()

    # ── Edit BUY / Edit SELL Forms (when triggered from All Transactions)
    edit_buy_id = st.session_state.get(edit_buy_id_key)
    if edit_buy_id is not None:
        eb = next((b for b in buys if int(b["id"]) == int(edit_buy_id)), None)
        if eb is not None:
            with st.expander(f"✏️ Edit BUY #{eb['id']} — {eb['symbol']}", expanded=True):
                ec1, ec2 = st.columns(2)
                e_sym = ec1.text_input("Symbol *", value=str(eb["symbol"]), key=f"eb_sym_{k}_{eb['id']}")
                e_comp = ec1.text_input("Company", value=str(eb.get("company_name") or ""), key=f"eb_comp_{k}_{eb['id']}")
                e_date = ec1.date_input(
                    "Buy Date *", value=date.fromisoformat(str(eb["buy_date"])), key=f"eb_date_{k}_{eb['id']}"
                )
                e_price = ec2.number_input(
                    "Buy Price (₹) *", min_value=0.0, value=float(eb["buy_price"]), format="%.4f", key=f"eb_px_{k}_{eb['id']}"
                )
                e_qty = ec2.number_input(
                    "Buy Qty *", min_value=0.0, value=float(eb["buy_qty"]), format="%.4f", key=f"eb_qty_{k}_{eb['id']}"
                )
                e_notes = ec2.text_input("Notes", value=str(eb.get("notes") or ""), key=f"eb_notes_{k}_{eb['id']}")
                eb1, eb2 = st.columns(2)
                if eb1.button("Save Changes", type="primary", width="stretch", key=f"eb_save_{k}"):
                    try:
                        storage.update_holding_buy(
                            buy_id=int(eb["id"]),
                            symbol=e_sym,
                            company_name=e_comp,
                            buy_price=float(e_price),
                            buy_qty=float(e_qty),
                            buy_date=e_date.isoformat(),
                            notes=e_notes,
                            user_id=user.user_id,
                        )
                        _invalidate_db_caches()
                        st.session_state.pop(edit_buy_id_key, None)
                        st.success(f"Updated BUY #{eb['id']}.")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
                if eb2.button("Cancel Edit", width="stretch", key=f"eb_cancel_{k}"):
                    st.session_state.pop(edit_buy_id_key, None)
                    st.rerun()

    edit_sell_id = st.session_state.get(edit_sell_id_key)
    if edit_sell_id is not None:
        es = next((s for s in sells if int(s["id"]) == int(edit_sell_id)), None)
        if es is not None:
            with st.expander(f"✏️ Edit SELL #{es['id']} — {es['symbol']}", expanded=True):
                es1, es2 = st.columns(2)
                es_qty = es1.number_input(
                    "Sell Qty *", min_value=0.0, value=float(es["sell_qty"]), format="%.4f", key=f"es_qty_{k}_{es['id']}"
                )
                es_px = es1.number_input(
                    "Sell Price (₹) *", min_value=0.0, value=float(es["sell_price"]), format="%.4f", key=f"es_px_{k}_{es['id']}"
                )
                es_date = es2.date_input(
                    "Sell Date *", value=date.fromisoformat(str(es["sell_date"])), key=f"es_date_{k}_{es['id']}"
                )
                es_notes = es2.text_input("Notes", value=str(es.get("notes") or ""), key=f"es_notes_{k}_{es['id']}")
                esb1, esb2 = st.columns(2)
                if esb1.button("Save SELL Changes", type="primary", width="stretch", key=f"es_save_{k}"):
                    try:
                        storage.update_holding_sell(
                            sell_id=int(es["id"]),
                            sell_price=float(es_px),
                            sell_qty=float(es_qty),
                            sell_date=es_date.isoformat(),
                            notes=es_notes,
                            user_id=user.user_id,
                        )
                        _invalidate_db_caches()
                        st.session_state.pop(edit_sell_id_key, None)
                        st.success(f"Updated SELL #{es['id']}.")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
                if esb2.button("Cancel SELL Edit", width="stretch", key=f"es_cancel_{k}"):
                    st.session_state.pop(edit_sell_id_key, None)
                    st.rerun()

    # ── Grouped Open Positions Cards (with Qty to Sell to Book Profit + Profit-Gated Sell)
    open_sym_stats = [v for v in per_symbol.values() if float(v["net_qty"]) > 1e-9]
    if open_sym_stats:
        with st.expander(f"📂 Open Positions ({len(open_sym_stats)} symbol(s))", expanded=True):
            for st_sym in open_sym_stats:
                sym = str(st_sym["symbol"])
                company = str(st_sym["company_name"])
                lot_cnt = int(st_sym["lot_count"])
                avg_bp = float(st_sym["avg_buy_price"])
                net_q = float(st_sym["net_qty"])
                base_c = float(st_sym["buy_cost"])
                live = st_sym["live_price"]
                cur_v = st_sym["current_value"]
                pnl = st_sym["virtual_pnl"]
                pnl_pct = st_sym["virtual_pnl_pct"]
                q_sell = int(st_sym["qty_to_sell"])

                cur_px_str = f"₹{float(live):,.2f}" if live is not None else "—"
                cur_val_str = f"₹{float(cur_v):,.2f}" if cur_v is not None else "—"
                if pnl is not None and pnl_pct is not None:
                    pos = float(pnl) >= 0
                    p_fg = "var(--guru-pos, #15803d)" if pos else "var(--guru-neg, #dc2626)"
                    p_bg = "var(--guru-pos-bg, rgba(22,163,74,0.14))" if pos else "var(--guru-neg-bg, rgba(220,38,38,0.14))"
                    pnl_html = f"<span style='font-weight:800;color:{p_fg};background:{p_bg};padding:2px 6px;border-radius:4px;'>₹{float(pnl):+,.2f} ({float(pnl_pct):+.2f}%)</span>"
                else:
                    pnl_html = "<span style='opacity:0.82;'>⏳ Refresh for P&L</span>"

                if q_sell > 0 and live is not None:
                    rem_after = max(0.0, net_q - q_sell)
                    q_label = f"Sell All ({int(net_q)})" if q_sell >= net_q else f"{q_sell}"
                    q_sub = "Full profit locked" if q_sell >= net_q else f"({rem_after:,.4g} remain after)"
                    q_clr = "var(--guru-purple, #7c3aed)"
                elif live is not None:
                    q_label, q_sub, q_clr = "—", "Not in profit", "var(--guru-neg, #dc2626)"
                else:
                    q_label, q_sub, q_clr = "—", "Refresh for price", "var(--guru-fg-muted, #64748b)"

                c1, c2, c3, c4, c5, c6, c7, c8, c9 = st.columns([2, 1.5, 1.5, 1, 1.7, 1.7, 2, 1.8, 1])
                c1.markdown(f"**{sym}**  \n<small>{company} · {lot_cnt} lot(s)</small>", unsafe_allow_html=True)
                c2.markdown(f"<small>Avg Price</small><br><b>₹{avg_bp:,.2f}</b>", unsafe_allow_html=True)
                c3.markdown(f"<small>Current Price</small><br><b>{cur_px_str}</b>", unsafe_allow_html=True)
                c4.markdown(f"<small>Net Qty</small><br><b>{net_q:,.4g}</b>", unsafe_allow_html=True)
                c5.markdown(f"<small>Base Inv</small><br><b>₹{base_c:,.2f}</b>", unsafe_allow_html=True)
                c6.markdown(f"<small>Current Val</small><br><b>{cur_val_str}</b>", unsafe_allow_html=True)
                c7.markdown(f"<small>Virtual P&amp;L</small><br>{pnl_html}", unsafe_allow_html=True)
                c8.markdown(
                    f"<small>Qty to Sell to Book Profit</small><br>"
                    f"<b style='color:{q_clr};font-size:1rem;'>{q_label}</b> <small>{q_sub}</small>",
                    unsafe_allow_html=True,
                )
                ok_sell, help_sell = sell_gate(float(pnl) if pnl is not None else None)
                with c9:
                    if st.button(
                        "📤 Sell",
                        key=f"op_sell_{sym}_{k}",
                        type="primary" if (ok_sell and q_sell > 0) else "secondary",
                        disabled=not ok_sell,
                        help=help_sell,
                        width="stretch",
                    ):
                        st.session_state[quick_sell_sym_key] = sym
                        if q_sell > 0:
                            st.session_state[f"qs_qty_{k}_{sym}"] = float(min(q_sell, int(net_q)) or q_sell)
                        elif net_q > 0:
                            st.session_state[f"qs_qty_{k}_{sym}"] = float(net_q)
                        if live is not None and float(live) > 0:
                            st.session_state[f"qs_price_{k}_{sym}"] = float(live)
                        st.rerun()
                st.divider()

    if after_open_positions_fn is not None:
        after_open_positions_fn(open_buys)

    # ── Manual Record SELL Transaction Expander
    if open_buys:
        with st.expander("Record SELL Transaction", icon=":material/sell:"):
            buy_options = {
                int(b["id"]): (
                    f"#{b['id']} · {b['symbol']} — Rem: {float(b['remaining_qty']):g} units "
                    f"@ ₹{float(b['buy_price']):.2f} ({b['buy_date']})"
                )
                for b in open_buys
            }
            s_col1, s_col2 = st.columns(2)
            with s_col1:
                chosen_buy_id = st.selectbox(
                    "Select Open BUY Position *",
                    options=list(buy_options.keys()),
                    format_func=lambda bid: buy_options[bid],
                    key=f"sell_buy_id_{k}",
                )
                selected_buy = next(b for b in open_buys if int(b["id"]) == int(chosen_buy_id))
                sell_date = st.date_input("Sell Date *", value=date.today(), key=f"sell_date_{k}")
            with s_col2:
                sell_price = st.number_input(
                    "Sell Price (₹) *",
                    min_value=0.0,
                    value=float(live_prices.get(str(selected_buy["symbol"]).upper(), 0.0)),
                    step=1.0,
                    format="%.4f",
                    key=f"sell_price_{k}",
                )
                sell_qty = st.number_input(
                    "Sell Qty *",
                    min_value=0.0,
                    max_value=float(selected_buy["remaining_qty"]),
                    value=float(selected_buy["remaining_qty"]),
                    step=1.0,
                    format="%.4f",
                    key=f"sell_qty_{k}",
                )
            sell_notes = st.text_input("Sell Notes", placeholder="Optional exit note", key=f"sell_notes_{k}")
            if st.button("Save SELL", type="primary", icon=":material/check:", key=f"save_sell_btn_{k}"):
                try:
                    storage.add_holding_sell(
                        buy_id=int(chosen_buy_id),
                        sell_price=float(sell_price),
                        sell_qty=float(sell_qty),
                        sell_date=sell_date.isoformat(),
                        notes=sell_notes,
                        user_id=user.user_id,
                    )
                    _invalidate_db_caches()
                    st.success(f"Recorded SELL transaction for {selected_buy['symbol']}.")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))

    # ── All Transactions Ledger + Edit / Delete / Export
    if buys or sells:
        with st.expander("📋 All Transactions & Manage Entries", expanded=False):
            ledger_rows = []
            for b in buys:
                sym = str(b["symbol"]).upper()
                ss = per_symbol[sym]
                live = ss["live_price"]
                b_px = float(b["buy_price"])
                b_qty = float(b["buy_qty"])
                rem = float(b["remaining_qty"])
                lot_pnl = ((float(live) - b_px) * b_qty) if live is not None else None
                lot_pct = ((lot_pnl / (b_px * b_qty)) * 100.0) if (lot_pnl is not None and b_px * b_qty > 0) else None
                ledger_rows.append(
                    {
                        "_id": int(b["id"]),
                        "Txn": "BUY",
                        "Symbol": sym,
                        "Company": str(b.get("company_name") or sym),
                        "Buy Date": str(b["buy_date"]),
                        "Buy Price (₹)": b_px,
                        "Qty": b_qty,
                        "Invested (₹)": round(b_px * b_qty, 2),
                        "Remaining": rem,
                        "Base Inv (₹)": round(float(ss["buy_cost"]), 2),
                        "Avg Price (₹)": round(float(ss["avg_buy_price"]), 2),
                        "Net Qty": float(ss["net_qty"]),
                        "Current Price": float(live) if live is not None else None,
                        "Cur Value (₹)": round(float(ss["current_value"]), 2) if ss["current_value"] is not None else None,
                        "P&L (₹)": round(lot_pnl, 2) if lot_pnl is not None else None,
                        "P&L %": round(lot_pct, 2) if lot_pct is not None else None,
                        "Booked Proceeds (₹)": None,
                        "Total Booked (₹)": round(float(ss["booked_proceeds"]), 2),
                        "Sell Date": "—",
                        "Sell Price (₹)": None,
                        "Sell Qty": None,
                        "Notes": str(b.get("notes") or ""),
                    }
                )
            for s in sells:
                sym = str(s["symbol"]).upper()
                ss = per_symbol.get(sym, {})
                sp = float(s["sell_price"])
                sq = float(s["sell_qty"])
                bp = float(s.get("buy_price") or 0.0)
                pct_s = ((sp - bp) / bp * 100.0) if bp > 0 else None
                ledger_rows.append(
                    {
                        "_id": int(s["id"]),
                        "Txn": "SELL",
                        "Symbol": sym,
                        "Company": str(s.get("company_name") or sym),
                        "Buy Date": str(s.get("buy_date") or "—"),
                        "Buy Price (₹)": bp,
                        "Qty": None,
                        "Invested (₹)": None,
                        "Remaining": None,
                        "Base Inv (₹)": round(float(ss.get("buy_cost", 0.0)), 2),
                        "Avg Price (₹)": round(float(ss.get("avg_buy_price", 0.0)), 2),
                        "Net Qty": float(ss.get("net_qty", 0.0)),
                        "Current Price": sp,
                        "Cur Value (₹)": None,
                        "P&L (₹)": None,
                        "P&L %": round(pct_s, 2) if pct_s is not None else None,
                        "Booked Proceeds (₹)": round(sp * sq, 2),
                        "Total Booked (₹)": round(float(ss.get("booked_proceeds", 0.0)), 2),
                        "Sell Date": str(s["sell_date"]),
                        "Sell Price (₹)": sp,
                        "Sell Qty": sq,
                        "Notes": str(s.get("notes") or ""),
                    }
                )

            all_df = pd.DataFrame(ledger_rows)
            disp_df = all_df.drop(columns=["_id"])
            evt = st.dataframe(
                disp_df,
                hide_index=True,
                width="stretch",
                on_select="rerun",
                selection_mode="multi-row",
                column_config={
                    "Buy Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                    "Invested (₹)": st.column_config.NumberColumn(format="₹%,.2f"),
                    "Base Inv (₹)": st.column_config.NumberColumn(format="₹%,.2f"),
                    "Avg Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                    "Current Price": st.column_config.NumberColumn(format="₹%.2f"),
                    "Cur Value (₹)": st.column_config.NumberColumn(format="₹%,.2f"),
                    "P&L (₹)": st.column_config.NumberColumn(format="₹%+,.2f"),
                    "P&L %": st.column_config.NumberColumn(format="%+.2f%%"),
                    "Booked Proceeds (₹)": st.column_config.NumberColumn(format="₹%,.2f"),
                    "Total Booked (₹)": st.column_config.NumberColumn(format="₹%,.2f"),
                    "Sell Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                },
                key=f"holdings_ledger_{k}",
                alt=f"{strategy.title} complete BUY and SELL transactions ledger",
            )
            sel_idx = evt.selection.rows if evt and getattr(evt, "selection", None) else []
            if len(sel_idx) == 1:
                chosen = all_df.iloc[sel_idx[0]]
                rid = int(chosen["_id"])
                rtxn = str(chosen["Txn"])
                rsym = str(chosen["Symbol"])
                b1, b2, _ = st.columns([1, 1, 3])
                if b1.button(f"✏️ Edit {rtxn}", key=f"edit_row_btn_{k}", width="stretch"):
                    if rtxn == "BUY":
                        st.session_state[edit_buy_id_key] = rid
                        st.session_state.pop(edit_sell_id_key, None)
                    else:
                        st.session_state[edit_sell_id_key] = rid
                        st.session_state.pop(edit_buy_id_key, None)
                    st.rerun()
                if b2.button(f"🗑 Delete {rtxn}", key=f"del_row_btn_{k}", width="stretch"):
                    if rtxn == "BUY":
                        storage.delete_holding_buy(rid, user_id=user.user_id)
                    else:
                        storage.delete_holding_sell(rid, user_id=user.user_id)
                    _invalidate_db_caches()
                    st.toast(f"Deleted {rtxn} #{rid} ({rsym}).")
                    st.rerun()
            elif len(sel_idx) > 1:
                if st.button(f"🗑 Delete Selected ({len(sel_idx)})", key=f"del_multi_btn_{k}"):
                    for idx in sel_idx:
                        chosen = all_df.iloc[idx]
                        rid = int(chosen["_id"])
                        if chosen["Txn"] == "BUY":
                            storage.delete_holding_buy(rid, user_id=user.user_id)
                        else:
                            storage.delete_holding_sell(rid, user_id=user.user_id)
                    _invalidate_db_caches()
                    st.rerun()

            ec1, ec2 = st.columns(2)
            ts_slug = datetime.now().strftime("%Y%m%d_%H%M")
            ec1.download_button(
                "📥 Download CSV",
                data=disp_df.to_csv(index=False).encode("utf-8"),
                file_name=f"holdings_{k}_{ts_slug}.csv",
                mime="text/csv",
                key=f"holdings_csv_{k}",
            )
            ec2.download_button(
                "📥 Download Excel",
                data=_to_excel_bytes(disp_df),
                file_name=f"holdings_{k}_{ts_slug}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"holdings_xlsx_{k}",
            )

    # ── Signal Sections (Book Profit >3.14%, Averaging Zone <=3.14%, Sell Summary Card)
    if buys or sells:
        open_above = sorted(
            [
                v
                for v in open_sym_stats
                if v["virtual_pnl_pct"] is not None and float(v["virtual_pnl_pct"]) > SIGNAL_THRESHOLD_PCT
            ],
            key=lambda x: float(x["virtual_pnl_pct"] or 0.0),
            reverse=True,
        )
        open_below = sorted(
            [
                v
                for v in open_sym_stats
                if v["virtual_pnl_pct"] is not None and float(v["virtual_pnl_pct"]) <= SIGNAL_THRESHOLD_PCT
            ],
            key=lambda x: float(x["virtual_pnl_pct"] or 0.0),
        )
        no_price = [v for v in open_sym_stats if v["virtual_pnl_pct"] is None]

        if open_above:
            with st.expander(
                f"🔴 Virtual P&L > {SIGNAL_THRESHOLD_PCT}% — Book Profit Candidates ({len(open_above)})",
                expanded=True,
            ):
                cols = st.columns(min(3, len(open_above)))
                for i, stat in enumerate(open_above):
                    cols[i % 3].markdown(_signal_holding_card_html(stat), unsafe_allow_html=True)

        if open_below:
            with st.expander(
                f"🟢 Virtual P&L ≤ {SIGNAL_THRESHOLD_PCT}% — Averaging Zone ({len(open_below)})",
                expanded=False,
            ):
                cols = st.columns(min(3, len(open_below)))
                for i, stat in enumerate(open_below):
                    cols[i % 3].markdown(_signal_holding_card_html(stat), unsafe_allow_html=True)

        if sells:
            total_bkd = float(snap["booked_profit"])
            with st.expander(
                f"✅ Realized Profit — SELL Transactions ({len(sells)}) · Booked ₹{total_bkd:+,.2f}",
                expanded=False,
            ):
                st.markdown(_sell_summary_card_html(sells, total_bkd), unsafe_allow_html=True)

        if no_price:
            with st.expander(f"⏳ Live Price Needed — Open Positions ({len(no_price)})", expanded=False):
                st.caption("Click Refresh Now above to load live NSE prices for these positions.")
                for stat in no_price:
                    st.markdown(
                        f"**{stat['symbol']}** — {stat['company_name']} · "
                        f"Avg ₹{float(stat['avg_buy_price']):,.2f} × {float(stat['net_qty']):,.4g} "
                        f"= Base ₹{float(stat['buy_cost']):,.2f}"
                    )


def render_strategy_page(strategy: StrategyConfig, user: CurrentUser) -> None:
    """Render a strategy's Screener and Holdings tabs."""
    tab_screener, tab_holdings = st.tabs([strategy.title, strategy.holdings_title])
    with tab_screener:
        render_screener_tab(strategy, user)
    with tab_holdings:
        render_holdings_tab(strategy, user)


def render_admin_page(user: CurrentUser) -> None:
    """Render Admin Overview: access/OTP permissions, DB backend, and per-user data summary."""
    st.caption(f"Signed in as **{user.display_name}** (`{user.user_id}`)")

    backend = storage.get_backend_name()
    auth_label = (
        "Email/Mobile OTP + OIDC" if user.auth_method != "local_admin" else "Local Admin Mode"
    )

    c1, c2 = st.columns(2)
    c1.metric(
        "Database backend",
        backend,
        "Cloud PostgreSQL active" if backend == "PostgreSQL" else "Local SQLite (data/nifty_rsi.db)",
        border=True,
        height="stretch",
    )
    c2.metric(
        "Authentication mode",
        auth_label,
        "Email & Mobile OTP + Page/Expiry control active",
        border=True,
        height="stretch",
    )

    # ── User Access, Duration Plans & Page Permissions Manager ─────────────
    with st.container(border=True):
        render_section_emblem_header(
            "User Access & Page Permissions (Email / Mobile OTP)",
            "Grant time-limited access (15 Days, Monthly, Quarterly, Half Yearly, Yearly, or Custom Days) and choose allowed pages.",
            icon_file="icon_strategy.jpg",
        )

        plan_keys = list(access_control.DURATION_PLANS.keys())
        plan_labels = {k: v[0] for k, v in access_control.DURATION_PLANS.items()}
        all_page_keys = list(access_control.ALL_PAGE_KEYS)

        g1, g2, g3 = st.columns([1.2, 1.2, 1.0])
        grant_email = g1.text_input(
            "Email ID (optional if mobile given)",
            placeholder="e.g. investor@example.com",
            key="admin_grant_email",
        )
        grant_mobile = g2.text_input(
            "Mobile Number (optional if email given)",
            placeholder="e.g. 9876543210 or +919876543210",
            key="admin_grant_mobile",
        )
        grant_name = g3.text_input(
            "Display Name",
            placeholder="Optional name",
            key="admin_grant_name",
        )

        d1, d2, d3 = st.columns([1.3, 1.0, 1.2])
        selected_plan = d1.selectbox(
            "Access Validity Plan",
            options=plan_keys,
            format_func=lambda k: plan_labels[k],
            key="admin_grant_plan",
        )
        custom_days = d2.number_input(
            "Custom Days (1–3650)",
            min_value=1,
            max_value=3650,
            value=45,
            step=1,
            disabled=(selected_plan != "custom"),
            key="admin_grant_custom_days",
        )
        page_scope = d3.radio(
            "Page Access Mode",
            options=["All Pages", "Specific Pages Only"],
            horizontal=True,
            key="admin_grant_page_scope",
        )

        chosen_pages: list[str] = ["*"]
        if page_scope == "Specific Pages Only":
            preset_choice = st.selectbox(
                "Quick Page Bundle",
                options=list(access_control.PAGE_PRESETS.keys()),
                index=2,
                key="admin_grant_page_preset",
            )
            default_bundle = (
                all_page_keys
                if preset_choice == "All Pages"
                else [p for p in access_control.PAGE_PRESETS[preset_choice] if p in access_control.PAGE_TITLE_BY_KEY]
            )
            chosen_pages = st.multiselect(
                "Allowed Pages for This User",
                options=all_page_keys,
                default=default_bundle,
                format_func=lambda pk: f"{access_control.PAGE_TITLE_BY_KEY.get(pk, pk)} ({pk})",
                key="admin_grant_pages",
            )

        o1, o2, o3 = st.columns([1.2, 2.0, 1.3], vertical_alignment="bottom")
        grant_is_admin = o1.checkbox(
            "Grant Admin role", value=False, key="admin_grant_is_admin"
        )
        grant_notes = o2.text_input(
            "Notes (optional)", placeholder="Plan / reference note", key="admin_grant_notes"
        )
        if o3.button(
            "Grant / Update Access",
            type="primary",
            icon=":material/person_add:",
            key="admin_grant_submit_btn",
            width="stretch",
        ):
            try:
                saved = access_control.grant_access(
                    email=grant_email,
                    mobile=grant_mobile,
                    display_name=grant_name,
                    duration_plan=selected_plan,
                    custom_days=int(custom_days) if selected_plan == "custom" else None,
                    allowed_pages=["*"] if page_scope == "All Pages" else chosen_pages,
                    is_admin=bool(grant_is_admin),
                    granted_by=user.user_id,
                    notes=grant_notes,
                )
                st.success(
                    f"Access granted for **{saved['identifier']}** · Plan: **{saved['duration_label']}** "
                    f"(expires `{str(saved['expires_at'])[:10]}`) · "
                    f"Pages: **{access_control.summarize_allowed_pages(list(saved['allowed_pages']))}**. "
                    "They can now sign in with Mobile or Email OTP (OTP shows on-screen)."
                )
            except ValueError as exc:
                st.error(str(exc))

        st.divider()
        grants = access_control.list_grants_with_status()
        if grants:
            st.markdown(f"**Granted Users ({len(grants)})**")
            grant_rows = [
                {
                    "ID": g["id"],
                    "Status": (
                        "🟢 Active"
                        if g["status"] == "active"
                        else ("🔴 Expired" if g["status"] == "expired" else "⛔ Revoked")
                    ),
                    "Identifier": g["identifier"],
                    "Email": g.get("email") or "—",
                    "Mobile": g.get("mobile") or "—",
                    "Name": g["display_name"],
                    "Role": "Admin" if g.get("is_admin") else "Member",
                    "Plan": g["duration_label"],
                    "Days Left": int(g["remaining_days"] or 0),
                    "Expires": str(g.get("expires_at") or "")[:16].replace("T", " "),
                    "Allowed Pages": g["pages_summary"],
                }
                for g in grants
            ]
            st.dataframe(
                pd.DataFrame(grant_rows),
                hide_index=True,
                alt="Admin-granted user accounts with duration plans and allowed pages",
            )

            grant_by_id = {int(g["id"]): g for g in grants}
            sel_gid = st.selectbox(
                "Manage Existing Grant",
                options=list(grant_by_id.keys()),
                format_func=lambda gid: (
                    f"#{gid} · {grant_by_id[gid]['identifier']} "
                    f"[{grant_by_id[gid]['status'].upper()} · {grant_by_id[gid]['duration_label']}]"
                ),
                key="admin_manage_grant_select",
            )
            sel_g = grant_by_id[int(sel_gid)]
            r1, r2, r3 = st.columns([1.2, 1.0, 2.0])
            renew_plan = r1.selectbox(
                "Renew / Change Plan",
                options=plan_keys,
                index=plan_keys.index(str(sel_g.get("duration_plan") or "15_days"))
                if str(sel_g.get("duration_plan") or "15_days") in plan_keys
                else 0,
                format_func=lambda k: plan_labels[k],
                key="admin_renew_plan",
            )
            renew_custom = r2.number_input(
                "Renew Custom Days",
                min_value=1,
                max_value=3650,
                value=max(1, int(sel_g.get("duration_days") or 30)),
                disabled=(renew_plan != "custom"),
                key="admin_renew_custom_days",
            )
            cur_pages = list(sel_g.get("allowed_pages") or ["*"])
            renew_all = r3.checkbox(
                "Allow All Pages",
                value=("*" in cur_pages),
                key=f"admin_renew_all_pages_{sel_gid}",
            )
            renew_pages = ["*"]
            if not renew_all:
                renew_pages = st.multiselect(
                    "Update Allowed Pages",
                    options=all_page_keys,
                    default=[p for p in cur_pages if p in access_control.PAGE_TITLE_BY_KEY],
                    format_func=lambda pk: f"{access_control.PAGE_TITLE_BY_KEY.get(pk, pk)} ({pk})",
                    key=f"admin_renew_pages_{sel_gid}",
                )

            b1, b2, b3 = st.columns(3)
            if b1.button(
                "Renew / Update Grant",
                type="primary",
                icon=":material/update:",
                key="admin_renew_grant_btn",
                width="stretch",
            ):
                try:
                    updated = access_control.renew_access_grant(
                        int(sel_gid),
                        duration_plan=renew_plan,
                        custom_days=int(renew_custom) if renew_plan == "custom" else None,
                        allowed_pages=["*"] if renew_all else renew_pages,
                    )
                    st.success(
                        f"Updated grant #{sel_gid}: **{updated['duration_label']}**, "
                        f"expires `{str(updated['expires_at'])[:10]}`."
                    )
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

            is_cur_active = bool(sel_g.get("is_active", True))
            toggle_lbl = "Disable Access" if is_cur_active else "Re-enable Access"
            if b2.button(
                toggle_lbl,
                key="admin_toggle_grant_btn",
                width="stretch",
            ):
                storage.set_access_grant_active(int(sel_gid), not is_cur_active)
                st.rerun()

            if b3.button(
                "Delete Grant",
                icon=":material/delete:",
                key="admin_delete_grant_btn",
                width="stretch",
            ):
                storage.delete_access_grant(int(sel_gid))
                st.rerun()
        else:
            st.info(
                "No additional user grants added yet. Add an Email ID or Mobile Number above to enable OTP access."
            )

        strict_oidc = access_control.is_oidc_allowlist_required()
        new_strict = st.toggle(
            "Require Admin Grant for Google OIDC users too (Email/Mobile OTP always requires Grant)",
            value=strict_oidc,
            key="admin_oidc_strict_toggle",
        )
        if new_strict != strict_oidc:
            access_control.set_oidc_allowlist_required(new_strict)
            st.rerun()

    with st.container(border=True):
        st.subheader("Per-user persisted data summary", anchor=False)
        users_summary = storage.list_all_users_summary()
        if users_summary:
            render_admin_activity_chart(users_summary)
            st.dataframe(
                pd.DataFrame(users_summary),
                hide_index=True,
                alt="Summary of saved watchlists, snapshots, BUY rows, and SELL transactions per user",
            )
        else:
            st.info("No user records stored yet.")

    with st.expander("Cloud deployment configuration (.streamlit/secrets.toml)", icon=":material/cloud_upload:"):
        st.markdown(
            "Configure `DATABASE_URL` (e.g. **Supabase** or **Neon** free PostgreSQL) and `[auth]` OIDC credentials in `.streamlit/secrets.toml` (or Streamlit Cloud / Hugging Face Secrets) using `.streamlit/secrets.toml.example` as a template."
        )
