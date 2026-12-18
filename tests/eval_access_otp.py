"""Automated evaluation suite (evals) for Admin access grants, durations, pages, and Email/Mobile OTP."""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from nifty_rsi import access_control, storage


@dataclass(frozen=True)
class EvalCaseResult:
    case_id: str
    category: str
    passed: bool
    detail: str


def run_access_otp_evals(work_dir: Path | None = None) -> list[EvalCaseResult]:
    """Run all 20 access-control & OTP benchmark scenarios against an isolated database."""
    if work_dir is None:
        with tempfile.TemporaryDirectory() as tmp:
            return run_access_otp_evals(Path(tmp))

    db = work_dir / "eval_suite.db"
    results: list[EvalCaseResult] = []
    t0 = datetime(2026, 12, 18, 9, 30, 0)

    def _rec(cid: str, cat: str, cond: bool, detail: str) -> None:
        results.append(EvalCaseResult(case_id=cid, category=cat, passed=bool(cond), detail=detail))

    # ── 1. Identifier Normalization & Unified Linking ─────────────────────────
    _rec(
        "E01_email_norm",
        "Normalization",
        access_control.normalize_email("  Alpha.User@GMAIL.COM ") == "alpha.user@gmail.com",
        "Email lowercased and stripped",
    )
    _rec(
        "E02_mobile_domestic_norm",
        "Normalization",
        access_control.normalize_mobile("098765-43210") == "+919876543210",
        "Domestic 11-digit trunk-0 formatted to +91",
    )
    _rec(
        "E03_mobile_intl_norm",
        "Normalization",
        access_control.normalize_mobile("+1 (415) 555-2671") == "+14155552671",
        "International E.164 formatted cleanly",
    )
    try:
        access_control.normalize_mobile("abc")
        bad_mob_rejected = False
    except ValueError:
        bad_mob_rejected = True
    _rec("E04_invalid_mobile_rejected", "Normalization", bad_mob_rejected, "Non-numeric mobile rejected")

    # ── 2. Duration Plans (15d, Monthly, Quarterly, Half-Yearly, Yearly, Custom) ──
    for idx, (plan_key, custom_days, expected_days) in enumerate(
        [
            ("15_days", None, 15),
            ("monthly", None, 30),
            ("quarterly", None, 90),
            ("half_yearly", None, 180),
            ("yearly", None, 365),
            ("custom", 21, 21),
        ],
        start=5,
    ):
        email = f"plan_{plan_key}@example.com"
        grant = access_control.grant_access(
            email=email,
            duration_plan=plan_key,
            custom_days=custom_days,
            allowed_pages=["nifty50"],
            now=t0,
            db_path=db,
        )
        ok_before = access_control.resolve_grant_for_login(
            "email", email, now=t0 + timedelta(days=expected_days, seconds=-1), db_path=db
        )["ok"]
        ok_after = access_control.resolve_grant_for_login(
            "email", email, now=t0 + timedelta(days=expected_days), db_path=db
        )["ok"]
        _rec(
            f"E{idx:02d}_duration_{plan_key}",
            "Duration",
            grant["duration_days"] == expected_days and ok_before is True and ok_after is False,
            f"days={expected_days}, before={ok_before}, at_expiry={ok_after}",
        )

    # ── 3. On-Screen OTP Security & Anti-Abuse ────────────────────────────────
    unauth = access_control.issue_otp("mobile", "9000000001", now=t0, db_path=db)
    _rec(
        "E11_ungranted_mobile_blocked",
        "OTP Security",
        unauth["ok"] is False and "otp_code" not in unauth,
        "Ungranted mobile gets no OTP",
    )

    access_control.grant_access(
        email="dual@example.com",
        mobile="9123456789",
        display_name="Dual Channel",
        duration_plan="monthly",
        allowed_pages=["cool_cool", "etf_shop"],
        now=t0,
        db_path=db,
    )
    m_issue = access_control.issue_otp("mobile", "9123456789", now=t0, db_path=db)
    m_ok = access_control.verify_otp(
        "mobile", "+91 91234 56789", str(m_issue["otp_code"]), now=t0 + timedelta(minutes=1), db_path=db
    )
    _rec(
        "E12_mobile_onscreen_otp_login",
        "OTP Security",
        m_issue["delivery_mode"] == "on_screen" and m_ok["ok"] is True and m_ok["user_id"] == "dual@example.com",
        "Mobile OTP issued on-screen and verified",
    )

    m_replay = access_control.verify_otp(
        "mobile", "9123456789", str(m_issue["otp_code"]), now=t0 + timedelta(minutes=2), db_path=db
    )
    _rec(
        "E13_otp_replay_blocked",
        "OTP Security",
        m_replay["ok"] is False and m_replay["status"] == "consumed",
        "Consumed OTP cannot be replayed",
    )

    e_issue = access_control.issue_otp("email", "dual@example.com", now=t0, db_path=db)
    e_exp = access_control.verify_otp(
        "email", "dual@example.com", str(e_issue["otp_code"]), now=t0 + timedelta(minutes=10, seconds=1), db_path=db
    )
    _rec(
        "E14_otp_ttl_expired",
        "OTP Security",
        e_exp["ok"] is False and e_exp["status"] == "expired",
        "OTP rejected after 10 minute TTL",
    )

    e_issue2 = access_control.issue_otp("email", "dual@example.com", now=t0, db_path=db)
    for _ in range(access_control.OTP_MAX_ATTEMPTS):
        access_control.verify_otp("email", "dual@example.com", "111111", now=t0 + timedelta(seconds=5), db_path=db)
    locked_res = access_control.verify_otp(
        "email", "dual@example.com", str(e_issue2["otp_code"]), now=t0 + timedelta(seconds=6), db_path=db
    )
    _rec(
        "E15_otp_bruteforce_lockout",
        "OTP Security",
        locked_res["ok"] is False and locked_res["status"] == "locked",
        "Brute-force attempt lockout enforced",
    )

    # ── 4. Page-Level RBAC & Privilege Escalation Resistance ─────────────────
    _rec(
        "E16_page_allowlist_enforced",
        "Page RBAC",
        access_control.is_page_allowed("cool_cool", ("cool_cool", "etf_shop"), is_admin=False)
        and not access_control.is_page_allowed("nifty50", ("cool_cool", "etf_shop"), is_admin=False),
        "Permitted pages allowed, unassigned pages blocked",
    )
    _rec(
        "E17_admin_route_blocked_for_members",
        "Page RBAC",
        not access_control.is_page_allowed("admin", ("*",), is_admin=False)
        and access_control.is_page_allowed("admin", (), is_admin=True),
        "Admin page restricted strictly to is_admin=True",
    )

    dual_grant = storage.find_access_grant("dual@example.com", db_path=db)
    assert dual_grant is not None
    gid = int(dual_grant["id"])
    storage.set_access_grant_active(gid, False, db_path=db)
    revoked_check = access_control.resolve_grant_for_login("mobile", "9123456789", now=t0, db_path=db)
    renewed = access_control.renew_access_grant(
        gid, duration_plan="quarterly", allowed_pages=["nifty50"], now=t0, db_path=db
    )
    renewed_check = access_control.resolve_grant_for_login("mobile", "9123456789", now=t0, db_path=db)
    _rec(
        "E18_revoke_and_renew_lifecycle",
        "Page RBAC",
        revoked_check["ok"] is False
        and renewed_check["ok"] is True
        and list(renewed_check["allowed_pages"]) == ["nifty50"]
        and renewed["duration_days"] == 90,
        "Revoke blocks immediately; renew restores with updated pages/duration",
    )

    # ── 5. Cross-Channel Identity & Workspace Isolation ──────────────────────
    e_issue3 = access_control.issue_otp("email", "dual@example.com", now=t0, db_path=db)
    e_ok3 = access_control.verify_otp(
        "email", "dual@example.com", str(e_issue3["otp_code"]), now=t0 + timedelta(seconds=10), db_path=db
    )
    _rec(
        "E19_cross_channel_unified_userid",
        "Identity",
        e_ok3["ok"] is True and m_ok["user_id"] == e_ok3["user_id"] == "dual@example.com",
        "Mobile OTP and Email OTP share identical workspace user_id",
    )

    admin_resolve = access_control.resolve_grant_for_login(
        "email", "owner@example.com", admin_emails={"owner@example.com"}, now=t0, db_path=db
    )
    _rec(
        "E20_preconfigured_admin_otp_access",
        "Identity",
        admin_resolve["ok"] is True and admin_resolve["is_admin"] is True,
        "Configured admin email can authenticate via Email OTP directly",
    )
    return results


def format_eval_scorecard(results: list[EvalCaseResult]) -> str:
    passed = sum(1 for r in results if r.passed)
    total = len(results)
    pct = (passed / total * 100.0) if total else 0.0
    lines = [f"Access & OTP Eval Scorecard: {passed}/{total} ({pct:.1f}%)"]
    for r in results:
        mark = "PASS" if r.passed else "FAIL"
        lines.append(f"  [{mark}] {r.case_id} ({r.category}): {r.detail}")
    return "\n".join(lines)


def test_access_control_eval_benchmark(tmp_path: Path) -> None:
    results = run_access_otp_evals(tmp_path)
    failed = [r for r in results if not r.passed]
    assert len(results) == 20
    assert not failed, format_eval_scorecard(results)


if __name__ == "__main__":
    eval_results = run_access_otp_evals()
    print(format_eval_scorecard(eval_results))
    raise SystemExit(0 if all(r.passed for r in eval_results) else 1)
