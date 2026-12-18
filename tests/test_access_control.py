"""Tests for Email/Mobile OTP login, Admin access grants, durations, and page control."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from nifty_rsi import access_control, storage


def test_normalize_email_and_mobile_variants() -> None:
    assert access_control.normalize_email("  Trader@Example.COM ") == "trader@example.com"
    with pytest.raises(ValueError):
        access_control.normalize_email("not-an-email")

    assert access_control.normalize_mobile("9876543210") == "+919876543210"
    assert access_control.normalize_mobile("09876543210") == "+919876543210"
    assert access_control.normalize_mobile("91 98765-43210") == "+919876543210"
    assert access_control.normalize_mobile("+91 98765 43210") == "+919876543210"
    assert access_control.normalize_mobile("+1 (415) 555-0199") == "+14155550199"
    with pytest.raises(ValueError):
        access_control.normalize_mobile("12345")


@pytest.mark.parametrize(
    "plan_key,custom_days,expected_days",
    [
        ("15_days", None, 15),
        ("monthly", None, 30),
        ("quarterly", None, 90),
        ("half_yearly", None, 180),
        ("yearly", None, 365),
        ("custom", 45, 45),
        ("custom", 7, 7),
    ],
)
def test_grant_duration_plans_and_expiry_boundaries(
    tmp_path: Path, plan_key: str, custom_days: int | None, expected_days: int
) -> None:
    db = tmp_path / f"grant_{plan_key}.db"
    t0 = datetime(2026, 12, 1, 9, 0, 0)
    saved = access_control.grant_access(
        email="user@example.com",
        duration_plan=plan_key,
        custom_days=custom_days,
        allowed_pages=["nifty50", "cool_cool"],
        now=t0,
        db_path=db,
    )
    assert saved["duration_days"] == expected_days

    # Active right before expiration
    before = access_control.resolve_grant_for_login(
        "email", "user@example.com", now=t0 + timedelta(days=expected_days, seconds=-1), db_path=db
    )
    assert before["ok"] is True
    assert before["status"] == "active"
    assert before["remaining_days"] == 1

    # Expired exactly at expiry boundary
    at_exp = access_control.resolve_grant_for_login(
        "email", "user@example.com", now=t0 + timedelta(days=expected_days), db_path=db
    )
    assert at_exp["ok"] is False
    assert at_exp["status"] == "expired"


def test_otp_issue_on_screen_verify_replay_expiry_and_lockout(tmp_path: Path) -> None:
    db = tmp_path / "otp_lifecycle.db"
    t0 = datetime(2026, 12, 18, 10, 0, 0)

    # Unauthorized mobile is rejected without issuing OTP
    unauth = access_control.issue_otp("mobile", "9876543210", now=t0, db_path=db)
    assert unauth["ok"] is False
    assert unauth["status"] == "not_found"

    # Admin grants access to both email and mobile for 15 days on specific pages
    access_control.grant_access(
        email="client@example.com",
        mobile="9876543210",
        display_name="Client One",
        duration_plan="15_days",
        allowed_pages=["cool_cool", "my_holdings"],
        now=t0,
        db_path=db,
    )

    # Mobile OTP issues on-screen 6-digit code
    issued = access_control.issue_otp("mobile", "+91 98765 43210", now=t0, db_path=db)
    assert issued["ok"] is True
    assert issued["delivery_mode"] == "on_screen"
    assert re.fullmatch(r"\d{6}", str(issued["otp_code"]))
    code = str(issued["otp_code"])

    # Wrong OTP decrements remaining attempts
    bad = access_control.verify_otp(
        "mobile", "9876543210", "000000", now=t0 + timedelta(minutes=1), db_path=db
    )
    assert bad["ok"] is False
    assert bad["status"] == "wrong_code"

    # Valid OTP verifies and returns workspace identity + page permissions
    ok = access_control.verify_otp(
        "mobile", "9876543210", code, now=t0 + timedelta(minutes=2), db_path=db
    )
    assert ok["ok"] is True
    assert ok["user_id"] == "client@example.com"
    assert set(ok["allowed_pages"]) == {"cool_cool", "my_holdings"}

    # Replay with same OTP fails cleanly
    replay = access_control.verify_otp(
        "mobile", "9876543210", code, now=t0 + timedelta(minutes=3), db_path=db
    )
    assert replay["ok"] is False
    assert replay["status"] == "consumed"

    # Expired OTP (> 10 minutes) fails even if correct code is entered
    issued2 = access_control.issue_otp("email", "client@example.com", now=t0, db_path=db)
    assert issued2["ok"] is True
    expired_verify = access_control.verify_otp(
        "email",
        "client@example.com",
        str(issued2["otp_code"]),
        now=t0 + timedelta(minutes=11),
        db_path=db,
    )
    assert expired_verify["ok"] is False
    assert expired_verify["status"] == "expired"

    # Brute-force lockout after max failed attempts
    issued3 = access_control.issue_otp("email", "client@example.com", now=t0, db_path=db)
    for _ in range(access_control.OTP_MAX_ATTEMPTS):
        res_bad = access_control.verify_otp(
            "email", "client@example.com", "999999", now=t0 + timedelta(seconds=5), db_path=db
        )
    assert res_bad["ok"] is False
    assert res_bad["status"] == "locked"
    # Even right code is blocked once locked
    after_lock = access_control.verify_otp(
        "email",
        "client@example.com",
        str(issued3["otp_code"]),
        now=t0 + timedelta(seconds=10),
        db_path=db,
    )
    assert after_lock["ok"] is False
    assert after_lock["status"] == "locked"


def _extract_onscreen_otps(at: AppTest) -> list[str]:
    codes: list[str] = []
    for block in at.markdown:
        val = str(getattr(block, "value", "") or "")
        m = re.search(r'class="otp-code">(\d{6})</div>', val)
        if m:
            codes.append(m.group(1))
    return codes


def test_app_admin_grant_mobile_email_otp_login_and_page_restrictions(tmp_path: Path) -> None:
    temp_db = tmp_path / "access_ui.db"
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")

    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=False),
    ):
        # 1. Local Admin navigates to Admin Overview and grants Mobile + Email user custom 10-day access
        at = AppTest.from_file(app_path, default_timeout=10).run()
        assert not at.exception
        at.sidebar.button(key="nav_admin").click().run()
        assert not at.exception

        at.text_input(key="admin_grant_email").set_value("vip.trader@example.com")
        at.text_input(key="admin_grant_mobile").set_value("9876543210")
        at.text_input(key="admin_grant_name").set_value("VIP Trader")
        at.selectbox(key="admin_grant_plan").set_value("custom").run()
        at.number_input(key="admin_grant_custom_days").set_value(10)
        at.radio(key="admin_grant_page_scope").set_value("Specific Pages Only").run()
        at.multiselect(key="admin_grant_pages").set_value(["cool_cool", "my_holdings"]).run()
        at.button(key="admin_grant_submit_btn").click().run()
        assert not at.exception

        grants = storage.list_access_grants(db_path=temp_db)
        assert len(grants) == 1
        assert grants[0]["duration_days"] == 10
        assert grants[0]["allowed_pages"] == ["cool_cool", "my_holdings"]

        # 2. Switch from Local Admin to OTP Login Portal
        at.sidebar.button(key="switch_to_otp_login_btn").click().run()
        assert not at.exception
        assert at.button(key="send_mobile_otp_btn")
        assert at.button(key="send_email_otp_btn")

        # 3. Mobile OTP login: get on-screen OTP, verify, and confirm page restriction enforcement
        at.text_input(key="login_mobile_input").set_value("9876543210")
        at.button(key="send_mobile_otp_btn").click().run()
        assert not at.exception
        otps = _extract_onscreen_otps(at)
        assert len(otps) == 1

        at.text_input(key="verify_mobile_otp_input").set_value(otps[0])
        at.button(key="verify_mobile_otp_btn").click().run()
        assert not at.exception

        # User sees ONLY allowed pages (cool_cool & my_holdings) and NOT nifty50 or admin
        sidebar_keys = {b.key for b in at.sidebar.button}
        assert "nav_cool_cool" in sidebar_keys
        assert "nav_my_holdings" in sidebar_keys
        assert "nav_nifty50" not in sidebar_keys
        assert "nav_admin" not in sidebar_keys
        assert "oidc_logout_btn" in sidebar_keys
        assert at.session_state.active_view == "cool_cool"

        # 4. Log out and sign in via Email OTP too
        at.sidebar.button(key="oidc_logout_btn").click().run()
        assert not at.exception
        at.text_input(key="login_email_input").set_value("vip.trader@example.com")
        at.button(key="send_email_otp_btn").click().run()
        assert not at.exception
        email_otps = _extract_onscreen_otps(at)
        assert len(email_otps) == 1

        at.text_input(key="verify_email_otp_input").set_value(email_otps[0])
        at.button(key="verify_email_otp_btn").click().run()
        assert not at.exception
        assert at.session_state.active_view == "cool_cool"


def test_app_oidc_strict_allowlist_and_admin_revoke_flow(tmp_path: Path) -> None:
    temp_db = tmp_path / "strict_oidc.db"
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")

    with (
        patch.object(storage, "DEFAULT_DB_PATH", temp_db),
        patch.object(storage, "get_database_url", return_value=None),
        patch("nifty_rsi.auth.is_oidc_configured", return_value=True),
        patch("nifty_rsi.auth._get_admin_emails", return_value={"owner@example.com"}),
    ):
        access_control.set_oidc_allowlist_required(True, db_path=temp_db)
        access_control.grant_access(
            email="limited@example.com",
            duration_plan="monthly",
            allowed_pages=["fundamental_scanner"],
            db_path=temp_db,
        )

        # Ungranted OIDC user is blocked
        at_blocked = AppTest.from_file(app_path, default_timeout=10)
        at_blocked.user = {"is_logged_in": True, "email": "stranger@example.com", "name": "Stranger"}
        at_blocked.run()
        assert not at_blocked.exception
        assert at_blocked.button(key="oidc_ungranted_logout_btn")

        # Granted OIDC user only sees Fundamental Scanner
        at_ok = AppTest.from_file(app_path, default_timeout=10)
        at_ok.user = {"is_logged_in": True, "email": "limited@example.com", "name": "Limited"}
        at_ok.run()
        assert not at_ok.exception
        sb_keys = {b.key for b in at_ok.sidebar.button}
        assert "nav_fundamental_scanner" in sb_keys
        assert "nav_nifty50" not in sb_keys
        assert at_ok.session_state.active_view == "fundamental_scanner"

        # Disable grant -> OIDC user is blocked immediately on next run
        gid = int(storage.list_access_grants(db_path=temp_db)[0]["id"])
        storage.set_access_grant_active(gid, False, db_path=temp_db)
        at_revoked = AppTest.from_file(app_path, default_timeout=10)
        at_revoked.user = {"is_logged_in": True, "email": "limited@example.com", "name": "Limited"}
        at_revoked.run()
        assert not at_revoked.exception
        assert at_revoked.button(key="oidc_denied_logout_btn")



def test_upsert_access_grant_postgres_sql_has_no_untyped_null_params(tmp_path: Path) -> None:
    """Verify SQL sent under PostgreSQL backend never uses untyped `%s IS NOT NULL` placeholders."""
    from contextlib import contextmanager

    executed_sqls: list[str] = []

    class _FakeCursor:
        def fetchone(self):
            return {"id": 99}

    class _FakePGConn:
        pass

    def _fake_execute(conn, is_pg, sql, params=()):
        executed_sqls.append(storage._adapt_sql(sql, True))
        return _FakeCursor()

    @contextmanager
    def _fake_session(db_path=None, db_url=None):
        yield _FakePGConn(), True

    with (
        patch.object(storage, "init_db"),
        patch.object(storage, "_db_session", _fake_session),
        patch.object(storage, "_execute", _fake_execute),
    ):
        gid = access_control.grant_access(
            email="dsgurushanthahuf@gmail.com",
            mobile="8618542648",
            display_name="Guru HUF",
            duration_plan="15_days",
            allowed_pages=["*"],
            notes="READ Access",
        )["id"]
    assert gid == 99
    assert executed_sqls
    assert all("IS NOT NULL" not in sql for sql in executed_sqls)



def test_install_themed_echarts_survives_module_reload() -> None:
    """Verify st.echarts_chart wrapper never breaks with TypeError after importlib.reload."""
    import importlib
    import streamlit as st
    from nifty_rsi import ui_theme

    calls: list[tuple[object, dict]] = []

    def _dummy_echarts(spec, *, width="stretch", height="content", theme="streamlit", renderer="canvas", alt=None):
        calls.append((spec, {"theme": theme, "renderer": renderer, "alt": alt}))
        return "ok"

    orig_attr = getattr(st, "_guru_orig_echarts_chart", None)
    orig_chart = st.echarts_chart
    try:
        if hasattr(st, "_guru_orig_echarts_chart"):
            delattr(st, "_guru_orig_echarts_chart")
        st.echarts_chart = _dummy_echarts
        ui_theme.install_themed_echarts()
        importlib.reload(ui_theme)
        ui_theme.install_themed_echarts()
        res = st.echarts_chart({"xAxis": {"type": "category"}, "yAxis": {"type": "value"}, "series": []})
        assert res == "ok"
        assert len(calls) == 1
        assert calls[0][1]["theme"] is None
        assert calls[0][1]["renderer"] == "svg"
    finally:
        st.echarts_chart = orig_chart
        if orig_attr is not None:
            st._guru_orig_echarts_chart = orig_attr
        elif hasattr(st, "_guru_orig_echarts_chart"):
            delattr(st, "_guru_orig_echarts_chart")
