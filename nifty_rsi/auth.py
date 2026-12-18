"""User identity, Mobile/Email OTP login, OIDC gate, and access control helpers."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from nifty_rsi import access_control, storage
from nifty_rsi.storage import DEFAULT_USER_ID


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated user context for workspace isolation and page/duration enforcement."""

    user_id: str
    display_name: str
    is_admin: bool
    oidc_enabled: bool
    allowed_pages: tuple[str, ...] = ("*",)
    access_expires_at: str | None = None
    duration_label: str | None = None
    remaining_days: int | None = None
    auth_method: str = "local_admin"

    def can_access(self, page_key: str) -> bool:
        """Return True if this user is permitted to open page_key."""
        return access_control.is_page_allowed(
            page_key, self.allowed_pages, is_admin=self.is_admin
        )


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


def _render_otp_channel_panel(channel: str, admin_emails: set[str]) -> None:
    is_mobile = channel == "mobile"
    pending_key = f"_pending_otp_{channel}"
    err_key = f"_otp_err_{channel}"
    label = "Mobile Number" if is_mobile else "Email ID"
    placeholder = (
        "e.g. 9876543210 or +919876543210" if is_mobile else "e.g. trader@example.com"
    )
    btn_label = "Send / Show Mobile OTP" if is_mobile else "Send / Show Email OTP"
    btn_icon = ":material/sms:" if is_mobile else ":material/mail:"

    raw_id = st.text_input(label, placeholder=placeholder, key=f"login_{channel}_input")
    c_send, c_clear = st.columns([2.2, 1])
    if c_send.button(
        btn_label,
        type="primary",
        icon=btn_icon,
        key=f"send_{channel}_otp_btn",
        width="stretch",
    ):
        res = access_control.issue_otp(channel, raw_id, admin_emails=admin_emails)
        if res["ok"]:
            st.session_state[pending_key] = res
            st.session_state.pop(err_key, None)
        else:
            st.session_state.pop(pending_key, None)
            st.session_state[err_key] = str(res.get("reason") or "Unable to generate OTP.")

    if c_clear.button("Reset", key=f"reset_{channel}_otp_btn", width="stretch"):
        st.session_state.pop(pending_key, None)
        st.session_state.pop(err_key, None)
        st.rerun()

    if st.session_state.get(err_key):
        st.error(str(st.session_state[err_key]))

    pending = st.session_state.get(pending_key)
    if isinstance(pending, dict) and pending.get("ok"):
        st.markdown(
            f"""
            <div class="guru-otp-box">
                <div class="otp-kicker">On-Screen Verification OTP · {pending['channel'].upper()}</div>
                <div class="otp-code">{pending['otp_code']}</div>
                <div class="otp-meta">
                    For <b>{pending['identifier']}</b> · Valid for {pending.get('ttl_minutes', 10)} mins ·
                    Access Plan: <b>{pending['duration_label']}</b> ({pending['remaining_days']}d remaining)<br/>
                    <span>Direct on-screen OTP mode active (SMS/Email gateway will be linked later).</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        code_val = st.text_input(
            f"Enter 6-digit {'Mobile' if is_mobile else 'Email'} OTP",
            placeholder="6-digit OTP code",
            max_chars=6,
            key=f"verify_{channel}_otp_input",
        )
        if st.button(
            f"Verify {'Mobile' if is_mobile else 'Email'} OTP & Sign In",
            type="primary",
            icon=":material/verified_user:",
            key=f"verify_{channel}_otp_btn",
            width="stretch",
        ):
            v = access_control.verify_otp(
                channel,
                str(pending["identifier"]),
                code_val,
                admin_emails=admin_emails,
            )
            if v["ok"]:
                st.session_state["otp_auth_session"] = {
                    "user_id": v["user_id"],
                    "display_name": v["display_name"],
                    "identifier": v["identifier"],
                    "channel": v["channel"],
                    "is_admin": bool(v["is_admin"]),
                    "allowed_pages": list(v["allowed_pages"]),
                    "duration_label": v["duration_label"],
                    "expires_at": v["expires_at"],
                    "remaining_days": v["remaining_days"],
                }
                st.session_state.pop(pending_key, None)
                st.session_state.pop(err_key, None)
                st.session_state.pop("_show_local_otp_login", None)
                st.session_state.pop("_auth_notice", None)
                st.rerun()
            else:
                st.error(str(v.get("reason") or "Invalid OTP."))


def _render_login_portal(oidc_enabled: bool, admin_emails: set[str]) -> None:
    from nifty_rsi.ui_theme import inject_global_theme, render_hero_banner

    inject_global_theme(str(st.session_state.get("_login_theme_mode", "light")))
    render_hero_banner(
        "GURU Smart Stock Platform",
        "Sign in with Mobile Number + OTP, Email ID + OTP, or Google to access your personalized NSE scanners and Holdings Vault.",
        ["Mobile & Email OTP", "Time-Limited Access", "Per-Page Control"],
        category="WELCOME · SECURE ACCESS",
        theme="theme-login",
    )
    c1, c2, c3 = st.columns(3)
    c1.metric("Technical Trackers", "RSI + EMA 10/20", "NIFTY50 · NEXT50 · LargeCap250", border=True)
    c2.metric("GURU Strategy Suite", "27 Scanners", "Cool Cool · Darvas · POM · LTHA", border=True)
    c3.metric("Portfolio Vault", "Multi-Asset", "Profit Booking & FIFO Tracking", border=True)

    auth_notice = st.session_state.pop("_auth_notice", None)
    if auth_notice:
        st.error(str(auth_notice))

    with st.container(border=True):
        st.subheader("Sign In to Your Workspace", anchor=False)
        st.caption(
            "Enter an Admin-approved **Mobile Number** or **Email ID**. "
            "Your 6-digit OTP appears directly on-screen for immediate verification."
        )
        tab_mobile, tab_email = st.tabs(["📱 Mobile Number OTP", "📧 Email ID OTP"])
        with tab_mobile:
            _render_otp_channel_panel("mobile", admin_emails)
        with tab_email:
            _render_otp_channel_panel("email", admin_emails)

    if oidc_enabled:
        st.divider()
        if st.button(
            "Sign in with Google",
            type="secondary",
            icon=":material/login:",
            key="oidc_login_btn",
            width="stretch",
        ):
            st.login()
    elif st.session_state.get("_show_local_otp_login"):
        st.divider()
        if st.button(
            "🔐 Continue as Local Admin",
            key="local_admin_enter_btn",
            width="stretch",
        ):
            st.session_state.pop("_show_local_otp_login", None)
            st.rerun()


def logout_active_session(user: CurrentUser) -> None:
    """Log out the active OTP/OIDC session and return to the Login Portal."""
    st.session_state.pop("otp_auth_session", None)
    st.session_state.pop("_pending_otp_mobile", None)
    st.session_state.pop("_pending_otp_email", None)
    st.session_state.pop("_otp_err_mobile", None)
    st.session_state.pop("_otp_err_email", None)
    st.session_state.pop("active_view", None)
    if user.auth_method == "oidc" and is_oidc_configured():
        st.logout()
    elif not is_oidc_configured():
        st.session_state["_show_local_otp_login"] = True
        st.rerun()
    else:
        st.rerun()


def require_user() -> CurrentUser:
    """Enforce OTP / OIDC authentication and live DB access grant validation."""
    admin_emails = _get_admin_emails()
    oidc_enabled = is_oidc_configured()

    # 1. Active Email/Mobile OTP session (works both locally and in Streamlit Cloud)
    otp_sess = st.session_state.get("otp_auth_session")
    if isinstance(otp_sess, dict) and otp_sess.get("identifier") and otp_sess.get("channel"):
        live_grant = access_control.resolve_grant_for_login(
            str(otp_sess["channel"]),
            str(otp_sess["identifier"]),
            admin_emails=admin_emails,
        )
        if live_grant["ok"]:
            ch = str(otp_sess["channel"])
            return CurrentUser(
                user_id=str(live_grant["user_id"]),
                display_name=str(live_grant["display_name"]),
                is_admin=bool(live_grant["is_admin"]),
                oidc_enabled=True,
                allowed_pages=tuple(live_grant["allowed_pages"]),
                access_expires_at=live_grant.get("expires_at"),  # type: ignore[arg-type]
                duration_label=str(live_grant.get("duration_label") or ""),
                remaining_days=int(live_grant.get("remaining_days") or 0),
                auth_method=f"{ch}_otp",
            )
        st.session_state.pop("otp_auth_session", None)
        st.session_state["_auth_notice"] = str(
            live_grant.get("reason") or "Your session access has expired or been revoked."
        )

    # 2. Signed-in Google OIDC user
    if oidc_enabled and getattr(st.user, "is_logged_in", False):
        email = str(getattr(st.user, "email", "") or "").strip().lower()
        name = str(getattr(st.user, "name", "") or email or "User").strip()
        user_id = email or name.lower()
        is_admin = user_id in admin_emails

        db_grant = storage.find_access_grant(user_id) if user_id else None
        if db_grant is not None and bool(db_grant.get("is_admin")):
            is_admin = True

        if is_admin:
            return CurrentUser(
                user_id=user_id,
                display_name=name,
                is_admin=True,
                oidc_enabled=True,
                allowed_pages=("*",),
                duration_label="Admin",
                auth_method="oidc",
            )

        if db_grant is not None:
            status, ok, rem_days, reason = access_control.evaluate_grant(db_grant)
            if not ok:
                st.error(reason or f"Account access is {status}.")
                if st.button("Sign out", key="oidc_denied_logout_btn", icon=":material/logout:"):
                    st.logout()
                st.stop()
            return CurrentUser(
                user_id=str(db_grant["identifier"]),
                display_name=str(db_grant.get("display_name") or name),
                is_admin=False,
                oidc_enabled=True,
                allowed_pages=tuple(db_grant.get("allowed_pages") or []),
                access_expires_at=str(db_grant.get("expires_at") or ""),
                duration_label=access_control.format_duration_label(
                    str(db_grant.get("duration_plan") or ""),
                    int(db_grant.get("duration_days") or 0),
                ),
                remaining_days=rem_days,
                auth_method="oidc",
            )

        if access_control.is_oidc_allowlist_required():
            st.error(
                f"Access for Google account `{user_id}` has not been granted by Admin yet."
            )
            if st.button("Sign out", key="oidc_ungranted_logout_btn", icon=":material/logout:"):
                st.logout()
            st.stop()

        return CurrentUser(
            user_id=user_id,
            display_name=name,
            is_admin=False,
            oidc_enabled=True,
            allowed_pages=("*",),
            duration_label="OIDC Open",
            auth_method="oidc",
        )

    # 3. Local Admin convenience fallback unless user explicitly switched to OTP Login Portal
    if not oidc_enabled and not st.session_state.get("_show_local_otp_login"):
        return CurrentUser(
            user_id=DEFAULT_USER_ID,
            display_name="Local Admin",
            is_admin=True,
            oidc_enabled=False,
            allowed_pages=("*",),
            duration_label="Local Admin",
            auth_method="local_admin",
        )

    # 4. Unauthenticated visitor -> Login Portal (Mobile OTP + Email OTP + Google OIDC)
    _render_login_portal(oidc_enabled=oidc_enabled, admin_emails=admin_emails)
    st.stop()
