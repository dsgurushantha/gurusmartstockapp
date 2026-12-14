"""Streamlit entry point with authentication, Current Strategies nav, and Admin panel."""

from __future__ import annotations

import streamlit as st

from nifty_rsi.auth import require_user
from nifty_rsi.fundamental_ui import FUNDAMENTAL_STRATEGY, render_fundamental_page
from nifty_rsi.guru_ui import GURU_NAV_ITEMS, GURU_PAGE_RENDERERS
from nifty_rsi import storage
from nifty_rsi.strategies import (
    STRATEGIES,
    STRATEGY_BY_KEY,
    render_admin_page,
    render_strategy_page,
)

st.set_page_config(
    page_title="GURU Smart Stock App",
    page_icon=":material/candlestick_chart:",
    layout="wide",
)


@st.cache_resource(show_spinner=False)
def _warm_db() -> bool:
    storage.init_db()
    return True


_warm_db()
current_user = require_user()

if "active_view" not in st.session_state:
    st.session_state.active_view = STRATEGIES[0].key

with st.sidebar:
    with st.expander("Current Strategies", expanded=True):
        with st.expander("RSI & EMA tracker", expanded=True):
            for strategy in STRATEGIES:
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

        for item in (i for i in GURU_NAV_ITEMS if i.group == "current"):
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

    strat_keys = {i.key for i in GURU_NAV_ITEMS if i.group == "strategies"}
    with st.expander("Strategies", expanded=st.session_state.active_view in strat_keys):
        for item in (i for i in GURU_NAV_ITEMS if i.group == "strategies"):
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

    port_keys = {i.key for i in GURU_NAV_ITEMS if i.group == "portfolio"}
    with st.expander("Portfolio", expanded=st.session_state.active_view in port_keys):
        for item in (i for i in GURU_NAV_ITEMS if i.group == "portfolio"):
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

    if current_user.oidc_enabled:
        st.divider()
        st.caption(f"Signed in as **{current_user.display_name}**")
        if st.button("Log out", key="oidc_logout_btn", icon=":material/logout:", width="stretch"):
            st.logout()

active_view = st.session_state.active_view
stale_css_slot = st.empty()
slot_0 = st.empty()
slot_1 = st.empty()

last_view = st.session_state.get("_last_rendered_view")
active_slot_idx = int(st.session_state.get("_active_slot_idx", 0))
view_changed = last_view != active_view

if view_changed:
    stale_css_slot.markdown(
        "<style>section[data-testid='stMain'] [data-stale='true']{display:none!important;}</style>",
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

target_slot = slot_0 if active_slot_idx == 0 else slot_1
with target_slot.container(key=f"view_root_{active_view}"):
    if active_view == "admin" and current_user.is_admin:
        render_admin_page(current_user)
    elif active_view == FUNDAMENTAL_STRATEGY.key:
        render_fundamental_page(current_user)
    elif active_view in GURU_PAGE_RENDERERS:
        GURU_PAGE_RENDERERS[active_view](current_user)
    else:
        active_strategy = STRATEGY_BY_KEY.get(active_view, STRATEGIES[0])
        render_strategy_page(active_strategy, current_user)
