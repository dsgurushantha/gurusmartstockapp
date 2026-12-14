"""Fundamental Stock Scanner UI powered by NSE MCP / NSE Quote API and Screener.in."""

from __future__ import annotations

import io
from datetime import datetime
from urllib.parse import quote

import pandas as pd
import streamlit as st

from nifty_rsi import file_parser, storage
from nifty_rsi.auth import CurrentUser
from nifty_rsi.fundamental_aggregator import FundamentalAggregator
from nifty_rsi.fundamental_models import StockData
from nifty_rsi.strategies import StrategyConfig, _db_cache_scope, _invalidate_db_caches, render_holdings_tab
from nifty_rsi.ui_theme import render_fundamental_charts, render_section_emblem_header, style_scanner_dataframe

FUNDAMENTAL_STRATEGY = StrategyConfig(
    key="fundamental_scanner",
    title="Fundamental Scanner",
    sample_filename="nifty50_stocks.csv",
    description=(
        "Scan NSE stocks using official NSE MCP & NSE Quote API prices/52W ranges "
        "combined with Screener.in fundamentals and derived valuation metrics (LTVI, Marking, P/ROE, PRONW)."
    ),
)

DEFAULT_SAMPLE_SYMBOLS = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "WIPRO"]


def _parse_manual_symbols(raw_text: str) -> list[file_parser.StockInput]:
    """Parse comma, whitespace, semicolon, or newline separated NSE symbols."""
    seen: set[str] = set()
    stocks: list[file_parser.StockInput] = []
    normalized_text = (
        raw_text.replace(",", "\n").replace(";", "\n").replace("\t", "\n").replace(" ", "\n")
    )
    for token in normalized_text.splitlines():
        sym = file_parser.normalize_symbol(token)
        if sym and sym not in seen:
            seen.add(sym)
            stocks.append(file_parser.StockInput(symbol=sym, company_name=sym))
    return stocks


def _build_fundamental_links(symbol: str) -> dict[str, str]:
    clean = symbol.strip().upper()
    encoded = quote(clean, safe="")
    return {
        "nse": f"https://www.nseindia.com/get-quotes/equity?symbol={encoded}",
        "tradingview": f"https://in.tradingview.com/chart/?symbol=NSE%3A{encoded}",
        "screener": f"https://www.screener.in/company/{encoded}/consolidated/",
    }


def _ensure_fundamental_state(user: CurrentUser) -> dict[str, object]:
    root = st.session_state.setdefault("fundamental_scanner_state", {})
    if user.user_id not in root:
        watchlist, latest = storage.load_guru_bootstrap(
            FUNDAMENTAL_STRATEGY.title, user_id=user.user_id
        )

        parsed_stocks: list[file_parser.StockInput] = []
        source_filename: str | None = None
        if watchlist is not None:
            parsed_stocks = list(watchlist["stocks"])  # type: ignore[arg-type]
            source_filename = watchlist.get("source_filename")  # type: ignore[assignment]

        results: list[StockData] = []
        status_label = ""
        if latest is not None:
            raw_rows = latest.get("rows") or []
            for item in raw_rows:  # type: ignore[attr-defined]
                if isinstance(item, dict):
                    try:
                        results.append(StockData(**item))
                    except Exception:
                        pass
            status_label = f"Restored '{latest['name']}' ({len(results)} stocks)"
            if not source_filename:
                source_filename = latest.get("source_filename")  # type: ignore[assignment]
            if not parsed_stocks and results:
                parsed_stocks = [
                    file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
                    for r in results
                ]

        root[user.user_id] = {
            "parsed_stocks": parsed_stocks,
            "source_filename": source_filename,
            "last_upload_token": None,
            "results": results,
            "status_label": status_label,
        }
    return root[user.user_id]


def _run_fundamental_fetch(
    stocks: list[file_parser.StockInput],
    scan_name: str,
    source_filename: str | None,
    f_state: dict[str, object],
    user: CurrentUser,
) -> None:
    if not stocks:
        st.warning("Enter or upload at least one NSE stock symbol first.")
        return

    symbols = [s.symbol for s in stocks]
    progress_bar = st.progress(0, text="Fetching NSE MCP quotes & Screener.in fundamentals...")
    aggregator = FundamentalAggregator()

    def _on_progress(completed: int, total: int, result: StockData) -> None:
        progress_bar.progress(
            int((completed / total) * 100),
            text=f"Scanning {result.symbol} ({completed}/{total})...",
        )

    fetched = aggregator.fetch_batch(symbols, max_workers=5, progress_callback=_on_progress)
    progress_bar.empty()

    # Keep user input order
    by_sym = {item.symbol: item for item in fetched}
    ordered = [by_sym[sym] for sym in symbols if sym in by_sym]

    # Persist watchlist & snapshot
    updated_inputs = [
        file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
        for r in ordered
    ]
    storage.save_watchlist(
        strategy=FUNDAMENTAL_STRATEGY.title,
        stocks=updated_inputs,
        source_filename=source_filename,
        user_id=user.user_id,
    )
    snap_id = storage.save_fundamental_scan(
        rows=[r.model_dump(mode="json") for r in ordered],
        strategy=FUNDAMENTAL_STRATEGY.title,
        name=scan_name,
        source_filename=source_filename,
        user_id=user.user_id,
    )
    _invalidate_db_caches()

    f_state["parsed_stocks"] = updated_inputs
    f_state["source_filename"] = source_filename
    f_state["results"] = ordered
    f_state["status_label"] = (
        f"Saved scan #{snap_id} ({len(ordered)} stock(s)) at {datetime.now().strftime('%d %b %Y %H:%M:%S')}"
    )


def _fmt_val(val: float | None, prefix: str = "", suffix: str = "", decimals: int = 2) -> str:
    if val is None:
        return "—"
    if decimals == 0:
        return f"{prefix}{val:,.0f}{suffix}"
    return f"{prefix}{val:,.{decimals}f}{suffix}"


def _render_single_stock_card(s: StockData) -> None:
    if s.error and s.current_price is None and s.market_cap_cr is None:
        st.error(f"Could not fetch data for **{s.symbol}**: {s.error}")
        return

    links = _build_fundamental_links(s.symbol)
    chg_delta = f"{s.price_change_pct:+.2f}%" if s.price_change_pct is not None else None

    with st.container(border=True):
        top_left, top_right = st.columns([2.2, 1])
        with top_left:
            st.subheader(f"{s.company_name} ({s.symbol})", anchor=False)
            badges = [f"NSE: {s.nse_code or s.symbol}"]
            if s.bse_code:
                badges.append(f"BSE: {s.bse_code}")
            if s.sector:
                badges.append(f"Sector: {s.sector}")
            badges.append(f"Source: {s.data_source}")
            st.caption(" · ".join(badges))
        with top_right:
            st.metric(
                "NSE Price",
                _fmt_val(s.current_price, prefix="₹", decimals=2),
                delta=chg_delta,
            )
            if s.data_as_of:
                st.caption(f"As of {s.data_as_of}")

        c_nse, c_tv, c_scr = st.columns(3)
        c_nse.link_button(
            f"NSE Quote ({s.symbol})",
            url=links["nse"],
            icon=":material/show_chart:",
            width="stretch",
        )
        c_tv.link_button(
            f"TradingView ({s.symbol})",
            url=links["tradingview"],
            icon=":material/candlestick_chart:",
            width="stretch",
        )
        c_scr.link_button(
            f"Screener.in ({s.symbol})",
            url=links["screener"],
            icon=":material/search:",
            width="stretch",
        )

    high_low = (
        f"₹{s.high_52w:,.2f} / ₹{s.low_52w:,.2f}"
        if s.high_52w is not None and s.low_52w is not None
        else "—"
    )

    rows_of_metrics = [
        [
            ("Market Cap", s.market_cap or _fmt_val(s.market_cap_cr, prefix="₹", suffix=" Cr", decimals=0)),
            ("52W High / Low (NSE)", high_low),
            ("Stock P/E", _fmt_val(s.stock_pe)),
            ("P/B Ratio", _fmt_val(s.pb_ratio)),
        ],
        [
            ("Book Value", _fmt_val(s.book_value, prefix="₹")),
            ("Face Value", _fmt_val(s.face_value, prefix="₹")),
            ("EPS", _fmt_val(s.eps, prefix="₹")),
            ("Dividend Yield", _fmt_val(s.dividend_yield, suffix="%")),
        ],
        [
            ("ROCE %", _fmt_val(s.roce, suffix="%")),
            ("ROE %", _fmt_val(s.roe, suffix="%")),
            ("RONW %", _fmt_val(s.ronw, suffix="%")),
            ("P/ROE", _fmt_val(s.p_roe)),
        ],
        [
            ("NSPS", _fmt_val(s.nsps, prefix="₹")),
            ("PNSPS", _fmt_val(s.pnsps)),
            ("Price / Sales", _fmt_val(s.price_to_sales)),
            ("PRONW", _fmt_val(s.pronw)),
        ],
        [
            ("EV / EBITDA", _fmt_val(s.ev_ebitda, decimals=1)),
            ("PEG Ratio", _fmt_val(s.peg_ratio)),
            ("LTVI", _fmt_val(s.ltvi)),
            ("Marking", _fmt_val(s.marking)),
        ],
        [
            ("Debt", _fmt_val(s.debt, prefix="₹", suffix=" Cr", decimals=1)),
            ("Debt / Equity", _fmt_val(s.debt_equity)),
            ("Enterprise Value", _fmt_val(s.enterprise_value, prefix="₹", suffix=" Cr", decimals=1)),
            ("Promoter Pledged %", _fmt_val(s.promoter_pledging, suffix="%")),
        ],
        [
            ("Sales (TTM/Ann)", _fmt_val(s.sales_cr, prefix="₹", suffix=" Cr", decimals=1)),
            ("Operating Profit", _fmt_val(s.operating_profit, prefix="₹", suffix=" Cr", decimals=1)),
            ("Shares (Cr)", _fmt_val(s.num_shares_cr)),
            ("Qtr Profit Var %", _fmt_val(s.qtr_profit_var, suffix="%")),
        ],
    ]

    for row in rows_of_metrics:
        cols = st.columns(4)
        for col, (label, val_str) in zip(cols, row):
            col.metric(label, val_str, border=True, height="stretch")


def _stocks_to_dataframe(stock_list: list[StockData]) -> pd.DataFrame:
    rows = []
    for s in stock_list:
        chg = f"{s.price_change_pct:+.2f}%" if s.price_change_pct is not None else "—"
        cur_px = s.current_price
        prev_px = (
            round(cur_px / (1.0 + s.price_change_pct / 100.0), 2)
            if (cur_px is not None and s.price_change_pct is not None and (1.0 + s.price_change_pct / 100.0) > 0)
            else None
        )
        pct_lo = (
            round((cur_px - s.low_52w) / s.low_52w * 100.0, 2)
            if (cur_px is not None and s.low_52w and s.low_52w > 0)
            else None
        )
        pct_hi = (
            round((cur_px - s.high_52w) / s.high_52w * 100.0, 2)
            if (cur_px is not None and s.high_52w and s.high_52w > 0)
            else None
        )
        w_lo_dt = s.week52_low_date or "—"
        w_hi_dt = s.week52_high_date or "—"
        if s.week52_low_date and s.week52_high_date:
            zone = "🟢 Green" if str(s.week52_low_date) > str(s.week52_high_date) else "🔴 Red"
        else:
            zone = "—"
        zone_rank = 0 if "Green" in zone else (2 if "Red" in zone else 3)
        rows.append(
            {
                "_zone_rank": zone_rank,
                "_ld_sort": pd.to_datetime(s.week52_low_date, errors="coerce"),
                "Symbol": s.symbol,
                "Company": s.company_name,
                "Current Price (₹)": cur_px,
                "Prev Close (₹)": prev_px,
                "Change %": chg,
                "52W Low (₹)": s.low_52w,
                "52W Low Date": w_lo_dt,
                "% Above 52W Low": pct_lo,
                "52W High (₹)": s.high_52w,
                "52W High Date": w_hi_dt,
                "% From 52W High": pct_hi,
                "Zone": zone,
                "Market Cap": s.market_cap or "—",
                "Book Value (₹)": s.book_value,
                "ROCE %": s.roce,
                "ROE %": s.roe,
                "RONW %": s.ronw,
                "Stock P/E": s.stock_pe,
                "P/B": s.pb_ratio,
                "NSPS (₹)": s.nsps,
                "PNSPS": s.pnsps,
                "P/S": s.price_to_sales,
                "EV/EBITDA": s.ev_ebitda,
                "PEG": s.peg_ratio,
                "PRONW": s.pronw,
                "P/ROE": s.p_roe,
                "LTVI": s.ltvi,
                "Marking": s.marking,
                "Div Yield %": s.dividend_yield,
                "Face Value (₹)": s.face_value,
                "EPS (₹)": s.eps,
                "Pledged %": s.promoter_pledging,
                "Debt (Cr)": s.debt,
                "Enterprise Value (Cr)": s.enterprise_value,
                "Debt/Equity": s.debt_equity,
                "Oper. Profit (Cr)": s.operating_profit,
                "Sales (Cr)": s.sales_cr,
                "Shares (Cr)": s.num_shares_cr,
                "Qtr Profit Var %": s.qtr_profit_var,
                "Sector": s.sector or "—",
                "As of": s.data_as_of or "—",
                "Source": s.data_source,
                "Error": s.error,
            }
        )
    df_out = pd.DataFrame(rows)
    if not df_out.empty:
        df_out = (
            df_out.sort_values(
                ["_zone_rank", "_ld_sort"],
                ascending=[True, False],
                na_position="last",
                kind="mergesort",
            )
            .drop(columns=["_zone_rank", "_ld_sort"])
            .reset_index(drop=True)
        )
    return df_out


def _to_excel_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Fundamental_Scanner")
    return buf.getvalue()


def _filter_fundamental_results(
    results: list[StockData],
    query: str,
    filter_choice: str,
) -> list[StockData]:
    filtered = results
    clean_q = query.strip().lower()
    if clean_q:
        filtered = [
            r
            for r in filtered
            if clean_q in r.symbol.lower()
            or clean_q in r.company_name.lower()
            or (r.sector and clean_q in r.sector.lower())
        ]

    if filter_choice == "Value (LTVI <= 40)":
        filtered = [r for r in filtered if r.ltvi is not None and r.ltvi <= 40.0]
    elif filter_choice == "High ROCE (>= 15%)":
        filtered = [r for r in filtered if r.roce is not None and r.roce >= 15.0]
    elif filter_choice == "Low Debt (D/E <= 0.5)":
        filtered = [
            r for r in filtered if r.debt_equity is not None and r.debt_equity <= 0.5
        ]
    elif filter_choice == "Errors Only":
        filtered = [r for r in filtered if r.error]
    return filtered


def render_fundamental_scanner_tab(user: CurrentUser) -> None:
    """Render the Fundamental Stock Scanner workspace."""
    f_state = _ensure_fundamental_state(user)
    st.caption(FUNDAMENTAL_STRATEGY.description)

    with st.container(border=True):
        render_section_emblem_header(
            "Stock list upload & NSE + Screener refresh",
            "Uploaded files and scanned watchlists stay persisted for your next session.",
            icon_file="icon_fundamental.jpg",
        )
        mode_manual, mode_file = st.tabs(["Enter Symbols", "Upload File"])
        with mode_manual:
            default_txt = ", ".join(
                s.symbol for s in f_state.get("parsed_stocks", [])  # type: ignore[attr-defined]
            )
            txt = st.text_area(
                "NSE symbols",
                value=default_txt,
                placeholder="Single stock: TCS\nMultiple: RELIANCE, INFY, TCS\nOne per line also works",
                height=90,
                key="fund_manual_symbols_input",
            )
            with st.container(horizontal=True, vertical_alignment="center"):
                scan_manual = st.button(
                    "Scan (NSE + Screener)",
                    type="primary",
                    icon=":material/search:",
                    key="fund_scan_manual_btn",
                )
                sample_btn = st.button(
                    "Load Sample (NIFTY 5)",
                    icon=":material/dataset:",
                    key="fund_load_sample_btn",
                )
                st.caption(
                    "Single stock opens a detailed fundamental card; multiple symbols open a full comparison table."
                )

            if sample_btn:
                sample_inputs = [
                    file_parser.StockInput(symbol=s, company_name=s)
                    for s in DEFAULT_SAMPLE_SYMBOLS
                ]
                _run_fundamental_fetch(
                    sample_inputs,
                    f"Sample NIFTY 5 ({datetime.now().strftime('%d %b %H:%M')})",
                    "sample_nifty5.csv",
                    f_state,
                    user,
                )
                st.rerun()

            if scan_manual:
                parsed = _parse_manual_symbols(txt)
                if not parsed:
                    st.warning("Please enter at least one valid NSE symbol.")
                else:
                    _run_fundamental_fetch(
                        parsed,
                        f"Manual ({datetime.now().strftime('%d %b %H:%M')})",
                        f_state.get("source_filename"),  # type: ignore[arg-type]
                        f_state,
                        user,
                    )
                    st.rerun()

        with mode_file:
            uploaded = st.file_uploader(
                "Upload Fundamental Scanner stocks file (CSV, XLSX, or TXT)",
                type=["csv", "xlsx", "xls", "txt"],
                key="fund_uploader",
                help="CSV/Excel: include a 'symbol' column or list symbols in the first column. TXT: one symbol per line.",
            )
            if uploaded is not None:
                token = f"{uploaded.name}:{uploaded.size}"
                if token != f_state.get("last_upload_token"):
                    try:
                        parsed_up = file_parser.parse_uploaded_file(
                            uploaded.name, uploaded.getvalue()
                        )
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        f_state["parsed_stocks"] = parsed_up
                        f_state["source_filename"] = uploaded.name
                        f_state["last_upload_token"] = token
                        storage.save_watchlist(
                            strategy=FUNDAMENTAL_STRATEGY.title,
                            stocks=parsed_up,
                            source_filename=uploaded.name,
                            user_id=user.user_id,
                        )
                        st.success(
                            f"Saved {len(parsed_up)} symbol(s) from '{uploaded.name}'. Click 'Scan Uploaded File' to fetch data."
                        )

            with st.container(horizontal=True, vertical_alignment="center"):
                scan_file_btn = st.button(
                    "Scan Uploaded File",
                    type="primary",
                    icon=":material/upload_file:",
                    key="fund_scan_file_btn",
                    disabled=len(f_state.get("parsed_stocks", [])) == 0,  # type: ignore[arg-type]
                )
                sample_csv = pd.DataFrame({"symbol": DEFAULT_SAMPLE_SYMBOLS}).to_csv(index=False).encode()
                st.download_button(
                    "Download Sample CSV",
                    data=sample_csv,
                    file_name="fundamental_sample_stocks.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    key="fund_download_sample_csv",
                )
            if scan_file_btn:
                parsed_stocks = list(f_state.get("parsed_stocks", []))  # type: ignore[arg-type]
                _run_fundamental_fetch(
                    parsed_stocks,
                    str(f_state.get("source_filename") or "Uploaded File"),
                    f_state.get("source_filename"),  # type: ignore[arg-type]
                    f_state,
                    user,
                )
                st.rerun()

    results: list[StockData] = list(f_state.get("results", []))  # type: ignore[arg-type]
    if f_state.get("status_label"):
        st.caption(str(f_state["status_label"]))

    if not results:
        st.info(
            "Enter NSE symbols or upload a CSV/XLSX/TXT file and click Scan to view NSE + Screener.in fundamentals."
        )
        return

    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="bottom"):
            refresh_clicked = st.button(
                "Refresh Latest (NSE + Screener)",
                icon=":material/refresh:",
                key="fund_refresh_btn",
            )
            snap_name = st.text_input(
                "Snapshot name",
                placeholder=f"Fundamental {datetime.now().strftime('%d %b %Y %H:%M')}",
                key="fund_snapshot_name",
            )
            save_clicked = st.button(
                "Save Snapshot",
                icon=":material/save:",
                key="fund_save_btn",
            )
        if refresh_clicked:
            stocks_to_refresh = [
                file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
                for r in results
            ]
            _run_fundamental_fetch(
                stocks_to_refresh,
                f"Refreshed ({datetime.now().strftime('%d %b %H:%M')})",
                f_state.get("source_filename"),  # type: ignore[arg-type]
                f_state,
                user,
            )
            st.rerun()
        if save_clicked:
            snap_id = storage.save_fundamental_scan(
                rows=[r.model_dump(mode="json") for r in results],
                strategy=FUNDAMENTAL_STRATEGY.title,
                name=snap_name,
                source_filename=f_state.get("source_filename"),  # type: ignore[arg-type]
                user_id=user.user_id,
            )
            _invalidate_db_caches()
            st.success(f"Saved Fundamental Scanner snapshot #{snap_id}.")

        saved_fund_snaps = storage.list_fundamental_scans(FUNDAMENTAL_STRATEGY.title, user_id=user.user_id)
        if saved_fund_snaps:
            f_hist = st.expander(
                f"Saved snapshots ({len(saved_fund_snaps)})",
                icon=":material/history:",
                on_change="rerun",
            )
            if f_hist.open:
                with f_hist:
                    f_labels = {
                        int(s["id"]): f"{s['name']} ({s['stock_count']} stocks) — {s['created_at']}"
                        for s in saved_fund_snaps
                    }
                    with st.container(horizontal=True, vertical_alignment="bottom"):
                        chosen_fid = st.selectbox(
                            "Select saved snapshot",
                            options=list(f_labels.keys()),
                            format_func=lambda sid: f_labels[sid],
                            key="fund_saved_snap_sel",
                        )
                        if st.button("Load", key="fund_load_snap_btn", icon=":material/history:"):
                            loaded_f = storage.load_fundamental_scan_by_id(int(chosen_fid))
                            if loaded_f is not None:
                                loaded_models: list[StockData] = []
                                for item in (loaded_f.get("rows") or []):
                                    if isinstance(item, dict):
                                        try:
                                            loaded_models.append(StockData(**item))
                                        except Exception:
                                            pass
                                f_state["results"] = loaded_models
                                if loaded_models:
                                    f_state["parsed_stocks"] = [
                                        file_parser.StockInput(symbol=m.symbol, company_name=m.company_name)
                                        for m in loaded_models
                                    ]
                                f_state["source_filename"] = loaded_f.get("source_filename")
                                f_state["status_label"] = f"Loaded snapshot '{loaded_f['name']}' ({loaded_f['created_at']})"
                                st.rerun()
                        if st.button("Delete", key="fund_del_snap_btn", icon=":material/delete:"):
                            storage.delete_fundamental_scan(int(chosen_fid))
                            _invalidate_db_caches()
                            st.toast("Snapshot deleted.", icon=":material/delete:")
                            st.rerun()

    if len(results) == 1:
        _render_single_stock_card(results[0])
        return

    df_all = _stocks_to_dataframe(results)
    pe_vals = df_all["Stock P/E"].dropna()
    roce_vals = df_all["ROCE %"].dropna()
    retrieved = int(df_all["Current Price (₹)"].notna().sum())

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Stocks Scanned", len(df_all), border=True, height="stretch")
    m2.metric("Data Retrieved", retrieved, border=True, height="stretch")
    m3.metric("Avg Stock P/E", f"{pe_vals.mean():.1f}" if not pe_vals.empty else "—", border=True, height="stretch")
    m4.metric("Avg ROCE %", f"{roce_vals.mean():.1f}%" if not roce_vals.empty else "—", border=True, height="stretch")

    with st.container(border=True):
        f_col1, f_col2 = st.columns([1.4, 2.2])
        with f_col1:
            search_q = st.text_input(
                "Search fundamentals",
                placeholder="Search symbol, company, or sector...",
                label_visibility="collapsed",
                key="fund_table_search",
            )
        with f_col2:
            filter_choice = st.segmented_control(
                "Filter fundamentals",
                options=[
                    "All",
                    "Value (LTVI <= 40)",
                    "High ROCE (>= 15%)",
                    "Low Debt (D/E <= 0.5)",
                    "Errors Only",
                ],
                default="All",
                label_visibility="collapsed",
                key="fund_table_filter",
            ) or "All"

        filtered_results = _filter_fundamental_results(results, search_q, filter_choice)
        df_filtered = _stocks_to_dataframe(filtered_results)
        render_fundamental_charts(df_filtered, "fund")

        selected_sym: str | None = st.session_state.get("fund_selected_symbol")
        if selected_sym and selected_sym not in df_filtered["Symbol"].tolist():
            selected_sym = None

        c_nse, c_tv, c_scr = st.columns(3)
        if selected_sym:
            links = _build_fundamental_links(selected_sym)
            c_nse.link_button(
                f"NSE Chart ({selected_sym})",
                url=links["nse"],
                icon=":material/show_chart:",
                type="primary",
                width="stretch",
            )
            c_tv.link_button(
                f"TradingView ({selected_sym})",
                url=links["tradingview"],
                icon=":material/candlestick_chart:",
                width="stretch",
            )
            c_scr.link_button(
                f"Screener.in ({selected_sym})",
                url=links["screener"],
                icon=":material/search:",
                width="stretch",
            )
        else:
            st.caption("Select a stock row below to open NSE Quote, TradingView, or Screener.in.")
            c_nse.button(
                "NSE Chart",
                icon=":material/show_chart:",
                width="stretch",
                disabled=True,
                key="fund_disabled_nse",
            )
            c_tv.button(
                "TradingView",
                icon=":material/candlestick_chart:",
                width="stretch",
                disabled=True,
                key="fund_disabled_tv",
            )
            c_scr.button(
                "Screener.in",
                icon=":material/search:",
                width="stretch",
                disabled=True,
                key="fund_disabled_scr",
            )

        event = st.dataframe(
            style_scanner_dataframe(df_filtered),
            column_config={
                "Current Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "Prev Close (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "52W Low (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "% Above 52W Low": st.column_config.NumberColumn(format="%+.2f%%"),
                "52W High (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "% From 52W High": st.column_config.NumberColumn(format="%+.2f%%"),
                "Book Value (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "NSPS (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "EPS (₹)": st.column_config.NumberColumn(format="₹%.2f"),
            },
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="fund_results_dataframe",
            alt="Fundamental Scanner results combining official NSE MCP / Quote prices and Screener.in financial ratios",
        )
        sel_rows = event.selection.rows if event and getattr(event, "selection", None) else []
        if sel_rows:
            new_sym = str(df_filtered.iloc[sel_rows[0]]["Symbol"])
            if new_sym != st.session_state.get("fund_selected_symbol"):
                st.session_state["fund_selected_symbol"] = new_sym
                st.rerun()

        with st.container(horizontal=True, vertical_alignment="center"):
            ts_slug = datetime.now().strftime("%Y%m%d_%H%M")
            st.download_button(
                "Download CSV",
                data=df_filtered.to_csv(index=False).encode("utf-8"),
                file_name=f"fundamental_scan_{ts_slug}.csv",
                mime="text/csv",
                icon=":material/download:",
                key="fund_export_csv",
            )
            st.download_button(
                "Download Excel",
                data=_to_excel_bytes(df_filtered),
                file_name=f"fundamental_scan_{ts_slug}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                icon=":material/table_view:",
                key="fund_export_xlsx",
            )

        errored = [r for r in results if r.error]
        if errored:
            st.warning(f"{len(errored)} symbol(s) had errors during fetch.")


def render_fundamental_page(user: CurrentUser) -> None:
    """Render Fundamental Scanner and its parallel Holdings tab."""
    tab_scanner, tab_holdings = st.tabs(
        [FUNDAMENTAL_STRATEGY.title, FUNDAMENTAL_STRATEGY.holdings_title],
        key="tabs_fundamental_page",
        on_change="rerun",
    )
    with tab_scanner:
        if tab_scanner.open:
            render_fundamental_scanner_tab(user)
    with tab_holdings:
        if tab_holdings.open:
            render_holdings_tab(FUNDAMENTAL_STRATEGY, user)
