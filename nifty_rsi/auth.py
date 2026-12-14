"""User identity and role helpers (OIDC st.login in cloud, local admin fallback)."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from nifty_rsi.storage import DEFAULT_USER_ID


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated user context for scoping watchlists, snapshots, and holdings."""

    user_id: str
    display_name: str
    is_admin: bool
    oidc_enabled: bool


def is_oidc_configured() -> bool:
    """Return True when [auth] OIDC credentials are present in Streamlit secrets."""
    try:
        if "auth" not in st.secrets:
            return False
        auth_sec = st.secrets["auth"]
        if "client_id" in auth_sec and str(auth_sec["client_id"]).strip():
            return True
        # Named providers: [auth.google], [auth.microsoft], etc.
        for key in auth_sec:
            sub = auth_sec[key]
            if hasattr(sub, "get") and str(sub.get("client_id", "")).strip():
                return True
    except Exception:
        return False
    return False


def _get_admin_emails() -> set[str]:
    try:
        raw = st.secrets.get("admin_emails", [])
        if isinstance(raw, str):
            return {e.strip().lower() for e in raw.split(",") if e.strip()}
        return {str(e).strip().lower() for e in raw if str(e).strip()}
    except Exception:
        return set()


def require_user() -> CurrentUser:
    """Enforce OIDC sign-in when configured; otherwise run in local admin mode."""
    if not is_oidc_configured():
        return CurrentUser(
            user_id=DEFAULT_USER_ID,
            display_name="Local Admin",
            is_admin=True,
            oidc_enabled=False,
        )

    if not getattr(st.user, "is_logged_in", False):
        from nifty_rsi.ui_theme import render_hero_banner

        render_hero_banner(
            "GURU Smart Stock Platform",
            "Sign in with Google to access your personalized NSE MCP scanners, Screener.in fundamentals, and Holdings Vault.",
            ["NSE MCP Live", "Screener.in Ratios", "Locked-Base Vault"],
            category="WELCOME",
            theme="theme-login",
        )
        c1, c2, c3 = st.columns(3)
        c1.metric("Technical Trackers", "RSI + EMA 10/20", "NIFTY50 · NEXT50 · LargeCap250", border=True)
        c2.metric("GURU Strategy Suite", "21 Strategies", "Darvas · POM · ETF Shop · LTHA", border=True)
        c3.metric("Portfolio Vault", "Multi-Asset", "Profit Booking & FIFO Tracking", border=True)
        if st.button("Sign in", type="primary", icon=":material/login:", key="oidc_login_btn", width="stretch"):
            st.login()
        st.stop()

    email = str(getattr(st.user, "email", "") or "").strip().lower()
    name = str(getattr(st.user, "name", "") or email or "User").strip()
    user_id = email or name.lower()
    admin_emails = _get_admin_emails()
    is_admin = user_id in admin_emails

    return CurrentUser(
        user_id=user_id,
        display_name=name,
        is_admin=is_admin,
        oidc_enabled=True,
    )
