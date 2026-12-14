"""Strategy definitions and shared Screener, Holdings, and Admin UI renderers."""

from __future__ import annotations

import io
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import pandas as pd
import streamlit as st

from nifty_rsi import file_parser, nse_client, storage
from nifty_rsi.auth import CurrentUser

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
        with st.spinner(f"Loading {strategy.title}..."):
            watchlist = storage.load_watchlist(strategy.title, user_id=user.user_id)
            snapshot = storage.load_latest_snapshot(
                profile=strategy.title, user_id=user.user_id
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
        st.subheader("Stock list upload & NSE refresh", anchor=False)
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
        styled_display = display_df.style.map(_style_alert_column, subset=["Alert"])

        # Reserved container directly on top of the table for NSE Chart, TradingView, Screener.in buttons
        links_slot = st.container()

        table_event = st.dataframe(
            styled_display,
            column_config={
                "symbol": st.column_config.TextColumn("symbol", pinned=True),
                "company name": st.column_config.TextColumn("company name"),
                "current price": st.column_config.NumberColumn(
                    "current price", format="₹%.2f"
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
                        "series": [
                            {
                                "name": "Close",
                                "type": "line",
                                "encode": {"x": "date", "y": "close"},
                                "showSymbol": False,
                            },
                            {
                                "name": "EMA10",
                                "type": "line",
                                "encode": {"x": "date", "y": "ema10"},
                                "showSymbol": False,
                            },
                            {
                                "name": "EMA20",
                                "type": "line",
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
                        "series": [
                            {
                                "name": "RSI",
                                "type": "line",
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


def render_holdings_tab(
    strategy: StrategyConfig,
    user: CurrentUser,
    after_open_positions_fn: Callable[[list[dict[str, object]]], None] | None = None,
) -> None:
    """Render the persistent Holdings portfolio tracker (BUY entries + SELL txns)."""
    k = strategy.key
    st.caption(
        f"Track your {strategy.title} positions — add BUY entries and record SELL transactions based on the screener recommendations."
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
    sold_qty = sum(float(b["sold_qty"]) for b in buys)
    net_qty = sum(float(b["remaining_qty"]) for b in buys)
    base_investment = sum(
        float(b["buy_price"]) * float(b["remaining_qty"]) for b in open_buys
    )

    current_value = 0.0
    priced_positions = 0
    for b in open_buys:
        sym = str(b["symbol"])
        rem_qty = float(b["remaining_qty"])
        buy_px = float(b["buy_price"])
        cur_px = live_prices.get(sym)
        if cur_px is not None:
            current_value += cur_px * rem_qty
            priced_positions += 1
        else:
            current_value += buy_px * rem_qty

    virtual_pnl = current_value - base_investment
    virtual_pnl_pct = (
        (virtual_pnl / base_investment * 100.0) if base_investment > 0 else 0.0
    )
    booked_profit = sum(float(s["booked_profit"]) for s in sells)

    # Top Portfolio Summary Card
    with st.container(border=True):
        p_col1, p_col2, p_col3, p_col4 = st.columns([2, 1, 1, 1.3])
        with p_col1:
            st.markdown(f":material/work: **{strategy.title} PORTFOLIO**")
            st.caption(
                f"{len(open_buys)} open · {len(buys)} BUY rows · {len(sells)} SELL txns"
            )
        p_col2.metric("Base Investment", f"₹{base_investment:,.2f}")
        p_col3.metric("Current Value", f"₹{current_value:,.2f}")
        p_col4.metric(
            "Virtual P&L",
            f"₹{virtual_pnl:+,.2f} ({virtual_pnl_pct:+.2f}%)",
            f"{priced_positions} of {len(open_buys)} positions priced",
            delta_color="off",
        )

    # 6 KPI Metric Cards
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("BUY ROWS", f"{len(buys)}", border=True, height="stretch")
    m2.metric("SELL TXNS", f"{len(sells)}", border=True, height="stretch")
    m3.metric(
        "NET QTY",
        f"{net_qty:g} Units",
        f"Sold Qty: {sold_qty:g} Units",
        delta_color="off",
        border=True,
        height="stretch",
    )
    m4.metric(
        "BASE INVESTMENT",
        f"₹{base_investment:,.2f}",
        border=True,
        height="stretch",
    )
    m5.metric(
        "VIRTUAL P&L",
        f"₹{virtual_pnl:+,.2f}",
        f"{virtual_pnl_pct:+.2f}%",
        border=True,
        height="stretch",
    )
    m6.metric(
        "BOOKED PROFIT",
        f"₹{booked_profit:+,.2f}",
        border=True,
        height="stretch",
    )

    # Refresh Now Row
    with st.container(horizontal=True, vertical_alignment="center"):
        refresh_clicked = st.button(
            "Refresh Now",
            icon=":material/refresh:",
            key=f"refresh_holdings_btn_{k}",
            disabled=len(open_buys) == 0,
        )
        open_syms = sorted({str(b["symbol"]) for b in open_buys})
        fetched_at = strat_price_info.get("fetched_at")
        ltd = strat_price_info.get("last_trading_date")
        if fetched_at and open_syms:
            elapsed = max(0, int(time.time() - float(fetched_at)))
            syms_preview = ", ".join(open_syms[:6])
            if len(open_syms) > 6:
                syms_preview += f" (+{len(open_syms) - 6} more)"
            ltd_info = f" (LTD: {ltd})" if ltd else ""
            st.caption(
                f"Prices fetched {elapsed}s ago{ltd_info} — {syms_preview}. Click Refresh Now for the latest."
            )
        elif open_syms:
            st.caption("Click Refresh Now to fetch live NSE prices for open holdings.")
        else:
            st.caption("Add a BUY position below to begin tracking live holdings.")

    if refresh_clicked and open_syms:
        with st.spinner("Refreshing live NSE prices..."):
            client = nse_client.NSEClient()
            fetched = client.fetch_batch(
                [file_parser.StockInput(symbol=s) for s in open_syms],
                rsi_period=RSI_PERIOD,
                max_workers=8,
            )
            for res in fetched:
                if res.current_price is not None:
                    live_prices[res.symbol] = float(res.current_price)
            missing_syms = [s for s in open_syms if s not in live_prices]
            if missing_syms:
                try:
                    from nifty_rsi import nse_mcp_client

                    reit_quotes = nse_mcp_client.fetch_official_52w_reit(
                        missing_syms, workers=4, pauses=(0,)
                    )
                    for sym, q in reit_quotes.items():
                        if q.get("current_price") is not None:
                            live_prices[sym] = float(q["current_price"])
                except Exception:
                    pass
            strat_price_info["fetched_at"] = time.time()
            strat_price_info["last_trading_date"] = extract_last_trading_date(fetched)
        st.rerun()

    # Add New BUY Expander
    with st.expander("Add New BUY", icon=":material/add:", expanded=True):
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
            buy_date = st.date_input(
                "Buy Date *",
                value=date.today(),
                key=f"buy_date_{k}",
            )
        with col_right:
            buy_price = st.number_input(
                "Buy Price (₹) *",
                min_value=0.0,
                value=0.0,
                step=1.0,
                format="%.4f",
                key=f"buy_price_{k}",
            )
            buy_qty = st.number_input(
                "Buy Qty *",
                min_value=0.0,
                value=0.0,
                step=1.0,
                format="%.4f",
                key=f"buy_qty_{k}",
            )
            buy_notes = st.text_input(
                "Notes",
                placeholder="Optional entry rationale",
                key=f"buy_notes_{k}",
            )

        if st.button(
            "Save BUY",
            type="primary",
            icon=":material/save:",
            key=f"save_buy_btn_{k}",
        ):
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

    # Open BUY Positions Table
    if buys:
        with st.container(border=True):
            st.subheader("BUY Positions", anchor=False)
            pos_rows = []
            for b in buys:
                sym = str(b["symbol"])
                b_px = float(b["buy_price"])
                b_qty = float(b["buy_qty"])
                rem_qty = float(b["remaining_qty"])
                cur_px = live_prices.get(sym)
                base_val = b_px * rem_qty
                cur_val = (cur_px * rem_qty) if cur_px is not None else None
                v_pnl = (cur_val - base_val) if cur_val is not None else None
                v_pct = (
                    (v_pnl / base_val * 100.0)
                    if (v_pnl is not None and base_val > 0)
                    else None
                )
                pos_rows.append(
                    {
                        "ID": int(b["id"]),
                        "Symbol": sym,
                        "Company Name": b["company_name"] or sym,
                        "Buy Date": b["buy_date"],
                        "Buy Qty": b_qty,
                        "Remaining Qty": rem_qty,
                        "Buy Price": b_px,
                        "Current Price": cur_px,
                        "Base Investment": base_val,
                        "Current Value": cur_val,
                        "Virtual P&L": v_pnl,
                        "P&L %": v_pct,
                        "Notes": b["notes"] or "",
                    }
                )
            pos_df = pd.DataFrame(pos_rows)
            st.dataframe(
                pos_df,
                hide_index=True,
                column_config={
                    "Buy Price": st.column_config.NumberColumn(format="₹%.2f"),
                    "Current Price": st.column_config.NumberColumn(format="₹%.2f"),
                    "Base Investment": st.column_config.NumberColumn(format="₹%.2f"),
                    "Current Value": st.column_config.NumberColumn(format="₹%.2f"),
                    "Virtual P&L": st.column_config.NumberColumn(format="₹%.2f"),
                    "P&L %": st.column_config.NumberColumn(format="%.2f%%"),
                },
                alt=f"{strategy.title} holdings BUY positions table",
            )

    if after_open_positions_fn is not None:
        after_open_positions_fn(open_buys)

    # Record SELL Transaction Expander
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
                selected_buy = next(
                    b for b in open_buys if int(b["id"]) == int(chosen_buy_id)
                )
                sell_date = st.date_input(
                    "Sell Date *",
                    value=date.today(),
                    key=f"sell_date_{k}",
                )
            with s_col2:
                sell_price = st.number_input(
                    "Sell Price (₹) *",
                    min_value=0.0,
                    value=0.0,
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
            sell_notes = st.text_input(
                "Sell Notes",
                placeholder="Optional exit note",
                key=f"sell_notes_{k}",
            )
            if st.button(
                "Save SELL",
                type="primary",
                icon=":material/check:",
                key=f"save_sell_btn_{k}",
            ):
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

    # SELL History & Delete Management
    if sells or buys:
        with st.expander("SELL Transactions & Manage Entries", icon=":material/receipt_long:"):
            if sells:
                st.markdown("**Recorded SELL Transactions**")
                sell_df = pd.DataFrame(
                    [
                        {
                            "Sell ID": int(s["id"]),
                            "Buy ID": int(s["buy_id"]),
                            "Symbol": s["symbol"],
                            "Sell Date": s["sell_date"],
                            "Sell Qty": float(s["sell_qty"]),
                            "Buy Price": float(s["buy_price"]),
                            "Sell Price": float(s["sell_price"]),
                            "Booked Profit": float(s["booked_profit"]),
                            "Notes": s["notes"] or "",
                        }
                        for s in sells
                    ]
                )
                st.dataframe(
                    sell_df,
                    hide_index=True,
                    column_config={
                        "Buy Price": st.column_config.NumberColumn(format="₹%.2f"),
                        "Sell Price": st.column_config.NumberColumn(format="₹%.2f"),
                        "Booked Profit": st.column_config.NumberColumn(format="₹%.2f"),
                    },
                    alt=f"{strategy.title} recorded SELL transactions",
                )

            d1, d2 = st.columns(2)
            if buys:
                with d1:
                    del_buy_map = {
                        int(b["id"]): f"BUY #{b['id']} · {b['symbol']} ({b['buy_date']})"
                        for b in buys
                    }
                    del_buy_id = st.selectbox(
                        "Delete BUY entry",
                        options=list(del_buy_map.keys()),
                        format_func=lambda bid: del_buy_map[bid],
                        key=f"del_buy_sel_{k}",
                    )
                    if st.button(
                        "Delete BUY",
                        icon=":material/delete:",
                        key=f"del_buy_btn_{k}",
                    ):
                        storage.delete_holding_buy(int(del_buy_id), user_id=user.user_id)
                        _invalidate_db_caches()
                        st.toast("BUY entry deleted.", icon=":material/delete:")
                        st.rerun()
            if sells:
                with d2:
                    del_sell_map = {
                        int(s["id"]): f"SELL #{s['id']} · {s['symbol']} ({s['sell_date']})"
                        for s in sells
                    }
                    del_sell_id = st.selectbox(
                        "Delete SELL entry",
                        options=list(del_sell_map.keys()),
                        format_func=lambda sid: del_sell_map[sid],
                        key=f"del_sell_sel_{k}",
                    )
                    if st.button(
                        "Delete SELL",
                        icon=":material/delete:",
                        key=f"del_sell_btn_{k}",
                    ):
                        storage.delete_holding_sell(int(del_sell_id), user_id=user.user_id)
                        _invalidate_db_caches()
                        st.toast("SELL transaction deleted.", icon=":material/delete:")
                        st.rerun()


def render_strategy_page(strategy: StrategyConfig, user: CurrentUser) -> None:
    """Render a strategy's Screener and Holdings tabs."""
    st.title(strategy.title, anchor=False)
    tab_screener, tab_holdings = st.tabs([strategy.title, strategy.holdings_title])
    with tab_screener:
        render_screener_tab(strategy, user)
    with tab_holdings:
        render_holdings_tab(strategy, user)


def render_admin_page(user: CurrentUser) -> None:
    """Render Admin Overview showing DB backend, auth mode, and per-user data summary."""
    st.title("Admin Overview", anchor=False)
    st.caption(f"Signed in as **{user.display_name}** (`{user.user_id}`)")

    backend = storage.get_backend_name()
    auth_label = "OIDC Multi-User" if user.oidc_enabled else "Local Admin Mode"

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
        "Per-user OIDC login enabled" if user.oidc_enabled else "Add [auth] in secrets.toml for cloud login",
        border=True,
        height="stretch",
    )

    with st.container(border=True):
        st.subheader("Per-user persisted data summary", anchor=False)
        users_summary = storage.list_all_users_summary()
        if users_summary:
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
