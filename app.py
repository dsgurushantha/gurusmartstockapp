"""Streamlit entry point with authentication, Current Strategies nav, and Admin panel."""

from __future__ import annotations

import importlib
import sys

import streamlit as st


def _refresh_stale_submodules() -> None:
    """Reload cached nifty_rsi submodules if Streamlit Cloud hot-pulled new code in-process."""
    checks = (
        ("nifty_rsi.storage", "upsert_access_grant", None),
        ("nifty_rsi.access_control", "issue_otp", None),
        ("nifty_rsi.auth", "logout_active_session", None),
        ("nifty_rsi.nse_mcp_client", "fetch_multi_ohlcv", None),
        ("nifty_rsi.strategy_engines", "compute_car_rating", None),
        ("nifty_rsi.ui_theme", "inject_view_tab_icons", ("_UI_THEME_BUILD", "2026-12-18-v5")),
        ("nifty_rsi.strategies", "render_strategy_page", None),
        ("nifty_rsi.fundamental_ui", "render_fundamental_page", None),
        ("nifty_rsi.guru_ui", "render_cool_cool_page", None),
    )
    needs_reload = False
    for mod_name, attr, ver_pair in checks:
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        if not hasattr(mod, attr):
            needs_reload = True
            break
        if ver_pair is not None and getattr(mod, ver_pair[0], None) != ver_pair[1]:
            needs_reload = True
            break
    if needs_reload:
        for mod_name, _, _ in checks:
            mod = sys.modules.get(mod_name)
            if mod is not None:
                importlib.reload(mod)


_refresh_stale_submodules()

from nifty_rsi import storage
from nifty_rsi import ui_theme as _ui_theme
from nifty_rsi.auth import logout_active_session, require_user
from nifty_rsi.fundamental_ui import FUNDAMENTAL_STRATEGY, render_fundamental_page
from nifty_rsi.guru_ui import GURU_NAV_BY_KEY, GURU_NAV_ITEMS, GURU_PAGE_RENDERERS
from nifty_rsi.strategies import (
    STRATEGIES,
    STRATEGY_BY_KEY,
    render_admin_page,
    render_strategy_page,
)

if not hasattr(_ui_theme, "inject_view_tab_icons"):
    importlib.reload(_ui_theme)
inject_global_theme = _ui_theme.inject_global_theme
inject_view_tab_icons = getattr(_ui_theme, "inject_view_tab_icons", lambda *_a, **_kw: None)
install_themed_echarts = getattr(_ui_theme, "install_themed_echarts", lambda: None)
render_hero_banner = _ui_theme.render_hero_banner
render_omni_topbar = getattr(_ui_theme, "render_omni_topbar", lambda *_a, **_kw: None)
render_sidebar_brand = _ui_theme.render_sidebar_brand
from nifty_rsi.table_pinning import install_pinned_dataframe, install_stale_notice

st.set_page_config(
    page_title="GURU Smart Stock App",
    page_icon=":material/candlestick_chart:",
    layout="wide",
)

install_pinned_dataframe()
install_stale_notice()
install_themed_echarts()


@st.cache_resource(show_spinner=False)
def _warm_db() -> bool:
    storage.init_db()
    return True


_warm_db()
current_user = require_user()

theme_state_key = f"ui_theme_mode::{current_user.user_id}"
if theme_state_key not in st.session_state:
    saved_theme = storage.load_user_plan("ui_theme_mode", user_id=current_user.user_id)
    st.session_state[theme_state_key] = (
        str(saved_theme.get("mode", "light")).lower()
        if isinstance(saved_theme, dict) and saved_theme.get("mode") in ("light", "dark")
        else "light"
    )


def _toggle_ui_theme() -> None:
    cur = st.session_state.get(theme_state_key, "light")
    nxt = "dark" if cur == "light" else "light"
    st.session_state[theme_state_key] = nxt
    storage.save_user_plan("ui_theme_mode", {"mode": nxt}, user_id=current_user.user_id)


theme_mode: str = st.session_state[theme_state_key]
inject_global_theme(theme_mode)

ordered_views = [s.key for s in STRATEGIES] + [FUNDAMENTAL_STRATEGY.key] + [i.key for i in GURU_NAV_ITEMS]
allowed_views = [k for k in ordered_views if current_user.can_access(k)]

if "active_view" not in st.session_state:
    st.session_state.active_view = allowed_views[0] if allowed_views else ("admin" if current_user.is_admin else "")
else:
    cur_view = str(st.session_state.active_view or "")
    if cur_view == "admin" and not current_user.is_admin:
        st.session_state.active_view = allowed_views[0] if allowed_views else ""
    elif cur_view != "admin" and not current_user.can_access(cur_view):
        st.session_state.active_view = allowed_views[0] if allowed_views else ("admin" if current_user.is_admin else "")

allowed_rsi_strats = [s for s in STRATEGIES if current_user.can_access(s.key)]
allowed_fund = current_user.can_access(FUNDAMENTAL_STRATEGY.key)
allowed_current_guru = [i for i in GURU_NAV_ITEMS if i.group == "current" and current_user.can_access(i.key)]
allowed_strat_items = [i for i in GURU_NAV_ITEMS if i.group == "strategies" and current_user.can_access(i.key)]
allowed_port_items = [i for i in GURU_NAV_ITEMS if i.group == "portfolio" and current_user.can_access(i.key)]

with st.sidebar:
    render_sidebar_brand(storage.get_backend_name())
    sb_theme_lbl = "☀️ Switch to Light Mode" if theme_mode == "dark" else "🌙 Switch to Dark Mode"
    if st.button(sb_theme_lbl, key="sidebar_theme_toggle", width="stretch"):
        _toggle_ui_theme()
        st.rerun()
    if allowed_rsi_strats or allowed_fund or allowed_current_guru:
        with st.expander("Current Strategies", expanded=True):
            if allowed_rsi_strats:
                with st.expander("RSI & EMA tracker", expanded=True):
                    for strategy in allowed_rsi_strats:
                        is_active = st.session_state.active_view == strategy.key
                        if st.button(
                            strategy.title,
                            key=f"nav_{strategy.key}",
                            icon=":material/candlestick_chart:",
                            type="primary" if is_active else "secondary",
                            width="stretch",
                        ):
                            if not is_active:
                                st.session_state.active_view = strategy.key
                                st.rerun()

            if allowed_fund:
                with st.expander("Fundamental Scanner", expanded=True):
                    is_fund = st.session_state.active_view == FUNDAMENTAL_STRATEGY.key
                    if st.button(
                        FUNDAMENTAL_STRATEGY.title,
                        key=f"nav_{FUNDAMENTAL_STRATEGY.key}",
                        icon=":material/analytics:",
                        type="primary" if is_fund else "secondary",
                        width="stretch",
                    ):
                        if not is_fund:
                            st.session_state.active_view = FUNDAMENTAL_STRATEGY.key
                            st.rerun()

            for item in allowed_current_guru:
                is_active = st.session_state.active_view == item.key
                if st.button(
                    item.title,
                    key=f"nav_{item.key}",
                    icon=item.icon,
                    type="primary" if is_active else "secondary",
                    width="stretch",
                ):
                    if not is_active:
                        st.session_state.active_view = item.key
                        st.rerun()

    if allowed_strat_items:
        strat_keys = {i.key for i in allowed_strat_items}
        with st.expander("Strategies", expanded=st.session_state.active_view in strat_keys):
            for item in allowed_strat_items:
                is_active = st.session_state.active_view == item.key
                if st.button(
                    item.title,
                    key=f"nav_{item.key}",
                    icon=item.icon,
                    type="primary" if is_active else "secondary",
                    width="stretch",
                ):
                    if not is_active:
                        st.session_state.active_view = item.key
                        st.rerun()

    if allowed_port_items:
        port_keys = {i.key for i in allowed_port_items}
        with st.expander("Portfolio", expanded=st.session_state.active_view in port_keys):
            for item in allowed_port_items:
                is_active = st.session_state.active_view == item.key
                if st.button(
                    item.title,
                    key=f"nav_{item.key}",
                    icon=item.icon,
                    type="primary" if is_active else "secondary",
                    width="stretch",
                ):
                    if not is_active:
                        st.session_state.active_view = item.key
                        st.rerun()

    if current_user.is_admin:
        is_admin_view = st.session_state.active_view == "admin"
        if st.button(
            "Admin Overview",
            key="nav_admin",
            icon=":material/admin_panel_settings:",
            type="primary" if is_admin_view else "secondary",
            width="stretch",
        ):
            if not is_admin_view:
                st.session_state.active_view = "admin"
                st.rerun()

    @st.cache_data(ttl=60, show_spinner=False)
    def _sidebar_scans(uid: str) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
        rsi_snaps = storage.list_snapshots(user_id=uid)[:8]
        fund_snaps = storage.list_fundamental_scans(strategy="Fundamental Scanner", user_id=uid, limit=8)
        return rsi_snaps, fund_snaps

    if allowed_rsi_strats or allowed_fund:
        with st.expander("📂 My Saved Scans", expanded=False):
            rsi_snaps, fund_snaps = _sidebar_scans(current_user.user_id)
            visible_rsi = [
                s
                for s in rsi_snaps
                if any(
                    st_cfg.title == str(s.get("profile") or "")
                    for st_cfg in allowed_rsi_strats
                )
                or (not s.get("profile") and allowed_rsi_strats)
            ]
            visible_fund = fund_snaps if allowed_fund else []
            if not visible_rsi and not visible_fund:
                st.caption("No saved scans yet.")
            for snap in visible_rsi:
                c1, c2 = st.columns([4, 1])
                lbl = f"📈 {str(snap['name'])[:20]} ({snap['stock_count']})"
                if c1.button(lbl, key=f"sb_load_rsi_{snap['id']}", width="stretch"):
                    loaded = storage.load_snapshot(int(snap["id"]), user_id=current_user.user_id)
                    if loaded:
                        from nifty_rsi import file_parser, strategies as _strats

                        prof = str(loaded.get("profile") or "")
                        target_strat = next(
                            (s for s in allowed_rsi_strats if s.title == prof),
                            allowed_rsi_strats[0],
                        )
                        bucket = _strats._ensure_strategy_state(target_strat, current_user)
                        res_list = _strats.sort_results_default(loaded["results"])
                        bucket["results"] = res_list
                        bucket["parsed_stocks"] = [
                            file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
                            for r in res_list
                        ]
                        bucket["source_filename"] = loaded.get("source_filename")
                        bucket["last_trading_date"] = loaded.get("last_trading_date")
                        bucket["status_label"] = f"Loaded '{loaded['name']}' ({len(res_list)} stocks)"
                        st.session_state.active_view = target_strat.key
                        st.rerun()
                if c2.button("🗑", key=f"sb_del_rsi_{snap['id']}", help="Delete scan"):
                    storage.delete_snapshot(int(snap["id"]), user_id=current_user.user_id)
                    st.cache_data.clear()
                    st.rerun()
            for fsnap in visible_fund:
                c1, c2 = st.columns([4, 1])
                lbl = f"💎 {str(fsnap['name'])[:20]} ({fsnap['stock_count']})"
                if c1.button(lbl, key=f"sb_load_fund_{fsnap['id']}", width="stretch"):
                    loaded = storage.load_fundamental_scan_by_id(int(fsnap["id"]), user_id=current_user.user_id)
                    if loaded:
                        from nifty_rsi import file_parser, fundamental_ui as _fui
                        from nifty_rsi.fundamental_models import StockData

                        froot = _fui._ensure_fundamental_state(current_user)
                        rows_obj = []
                        for r in loaded.get("rows") or []:
                            if isinstance(r, dict):
                                try:
                                    rows_obj.append(StockData(**r))
                                except Exception:
                                    pass
                        froot["results"] = rows_obj
                        froot["parsed_stocks"] = [
                            file_parser.StockInput(symbol=r.symbol, company_name=r.company_name)
                            for r in rows_obj
                        ]
                        froot["source_filename"] = loaded.get("source_filename")
                        froot["status_label"] = f"Loaded '{loaded['name']}' ({len(rows_obj)} stocks)"
                        st.session_state.active_view = FUNDAMENTAL_STRATEGY.key
                        st.rerun()
                if c2.button("🗑", key=f"sb_del_fund_{fsnap['id']}", help="Delete scan"):
                    storage.delete_fundamental_scan(int(fsnap["id"]), user_id=current_user.user_id)
                    st.cache_data.clear()
                    st.rerun()

    st.divider()
    st.caption(f"Signed in as **{current_user.display_name}**")
    if current_user.remaining_days is not None and not current_user.is_admin:
        st.caption(
            f"⏳ Access: **{current_user.duration_label}** · **{current_user.remaining_days} day(s) left**"
        )
    if current_user.oidc_enabled:
        if st.button("Log out", key="oidc_logout_btn", icon=":material/logout:", width="stretch"):
            logout_active_session(current_user)
    else:
        if st.button(
            "🔐 OTP Login / Switch User",
            key="switch_to_otp_login_btn",
            width="stretch",
        ):
            logout_active_session(current_user)

active_view = st.session_state.active_view
if not active_view:
    st.error("No pages are currently assigned to your account. Contact Admin to grant page access.")
    if st.button("Log out", key="no_pages_logout_btn", icon=":material/logout:"):
        logout_active_session(current_user)
    st.stop()
stale_css_slot = st.empty()
slot_0 = st.empty()
slot_1 = st.empty()

last_view = st.session_state.get("_last_rendered_view")
active_slot_idx = int(st.session_state.get("_active_slot_idx", 0))
view_changed = last_view != active_view

if view_changed:
    stale_css_slot.markdown(
        "<style>[data-testid='stMain'] [data-stale='true']{display:none!important;}</style>",
        unsafe_allow_html=True,
    )
    active_slot_idx = 1 - active_slot_idx
    st.session_state["_active_slot_idx"] = active_slot_idx
    st.session_state["_last_rendered_view"] = active_view
    # Wipe the old page's slot and keep it empty so zero faded widgets remain.
    (slot_1 if active_slot_idx == 0 else slot_0).empty()
else:
    stale_css_slot.empty()
    (slot_1 if active_slot_idx == 0 else slot_0).empty()

def _render_active_banner(view_key: str) -> None:
    if view_key == "admin":
        render_hero_banner(
            "Admin Overview",
            "Inspect database backend, OIDC session state, and per-user persisted workspace totals.",
            ["Admin", storage.get_backend_name(), "Multi-User"],
            category="ADMINISTRATION",
            theme="theme-login",
        )
    elif view_key == FUNDAMENTAL_STRATEGY.key:
        render_hero_banner(
            FUNDAMENTAL_STRATEGY.title,
            "Live/latest official NSE prices & 52W ranges paired with Screener.in fundamental ratios and LTVI/Marking.",
            ["NSE MCP", "NSE Quote API", "Screener.in"],
            category="FUNDAMENTALS",
            theme="theme-fundamental",
        )
    elif view_key in GURU_NAV_BY_KEY:
        nav = GURU_NAV_BY_KEY[view_key]
        if nav.group == "portfolio":
            theme, cat, badges = "theme-portfolio", "PORTFOLIO & HOLDINGS", ["Holdings", "NSE Live P&L", "Persisted"]
        elif view_key == "cool_cool":
            theme, cat, badges = "theme-cool", "CURRENT STRATEGIES · TRIPLE DMA & CAR", ["50/100/200 DMA", "CAR Rating", "Holdings"]
        elif view_key in ("etf_strategy", "reverse_db", "etf_shop"):
            theme, cat, badges = "theme-etf", "ETF STRATEGIES", ["NSE MCP", "20/124 DMA", "SRTV"]
        elif view_key in ("ltha", "valuation_stocks", "guru_smart_business", "base_price_screener"):
            theme, cat, badges = "theme-fundamental", "LONG-TERM & VALUATION", ["Screener.in", "LTVI", "NSE 52W"]
        elif nav.group == "current" or view_key in ("bullish_candle", "heikin_ashi", "general_strategy", "turtle_trading"):
            theme, cat, badges = "theme-guru", "QUANT & BREAKOUT", ["NSE MCP", "NSE 52W", "Holdings"]
        else:
            theme, cat, badges = "theme-tech", "STRATEGY SCANNER", ["NSE MCP", "NSE Official", "Holdings"]
        render_hero_banner(nav.title, nav.description, badges, category=cat, theme=theme)
    else:
        strat = STRATEGY_BY_KEY.get(view_key, STRATEGIES[0])
        render_hero_banner(
            strat.title,
            strat.description,
            ["NSE MCP", "RSI (14)", "EMA 10 / 20"],
            category="RSI & EMA TRACKER",
            theme="theme-tech",
        )


target_slot = slot_0 if active_slot_idx == 0 else slot_1
with target_slot.container(key=f"view_root_{active_view}"):
    inject_view_tab_icons(active_view)
    view_title = (
        "Admin Overview"
        if active_view == "admin"
        else (
            FUNDAMENTAL_STRATEGY.title
            if active_view == FUNDAMENTAL_STRATEGY.key
            else (
                GURU_NAV_BY_KEY[active_view].title
                if active_view in GURU_NAV_BY_KEY
                else STRATEGY_BY_KEY.get(active_view, STRATEGIES[0]).title
            )
        )
    )
    c_bar, c_theme = st.columns([5.2, 1.15], vertical_alignment="center")
    with c_bar:
        render_omni_topbar(view_title, storage.get_backend_name())
    with c_theme:
        top_theme_lbl = "☀️ Light" if theme_mode == "dark" else "🌙 Dark"
        if st.button(
            top_theme_lbl,
            key="main_theme_toggle",
            width="stretch",
            help="Toggle between Light and Dark theme modes",
        ):
            _toggle_ui_theme()
            st.rerun()
    _render_active_banner(active_view)

    quick_items = [
        (q_key, q_lbl, q_icon)
        for q_key, q_lbl, q_icon in (
            ("cool_cool", "Cool Cool Agent", ":material/ac_unit:"),
            ("nifty50", "RSI & EMA Agent", ":material/bolt:"),
            ("nicolas_darvas", "Magic BOX Agent", ":material/inventory_2:"),
            (FUNDAMENTAL_STRATEGY.key, "Fundamental Agent", ":material/analytics:"),
            ("my_holdings", "Holdings Vault", ":material/account_balance_wallet:"),
        )
        if current_user.can_access(q_key)
    ]
    if quick_items:
        # Compact OmniAgent-style autonomous strategy agent quick-switcher
        st.markdown(
            '<div class="omni-section-kicker">Experience AI-First GURU Strategy Agents · Quick Switch</div>',
            unsafe_allow_html=True,
        )
        with st.container(horizontal=True, vertical_alignment="center"):
            for q_key, q_lbl, q_icon in quick_items:
                if st.button(
                    q_lbl,
                    key=f"omni_quick_{q_key}",
                    icon=q_icon,
                    type="primary" if active_view == q_key else "secondary",
                ):
                    if active_view != q_key:
                        st.session_state.active_view = q_key
                        st.rerun()
    if active_view == "admin" and current_user.is_admin:
        render_admin_page(current_user)
    elif not current_user.can_access(active_view):
        st.error("You do not have permission to view this page.")
    elif active_view == FUNDAMENTAL_STRATEGY.key:
        render_fundamental_page(current_user)
    elif active_view in GURU_PAGE_RENDERERS:
        GURU_PAGE_RENDERERS[active_view](current_user)
    else:
        active_strategy = STRATEGY_BY_KEY.get(active_view, STRATEGIES[0])
        render_strategy_page(active_strategy, current_user)
