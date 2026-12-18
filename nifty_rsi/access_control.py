"""Access control, duration plans, page permissions, and Email/Mobile OTP authentication."""

from __future__ import annotations

import hashlib
import hmac
import math
import re
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from nifty_rsi import storage

OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OIDC_ALLOWLIST_PLAN_KEY = "global_oidc_require_grant"

DURATION_PLANS: dict[str, tuple[str, int]] = {
    "15_days": ("15 Days", 15),
    "monthly": ("Monthly (30 Days)", 30),
    "quarterly": ("Quarterly (90 Days)", 90),
    "half_yearly": ("Half Yearly (180 Days)", 180),
    "yearly": ("Yearly (365 Days)", 365),
    "custom": ("Custom Days", 30),
}

ALL_PAGES_CATALOG: tuple[tuple[str, str, str], ...] = (
    # RSI & EMA Trackers
    ("nifty50", "NIFTY50 RSI & EMA", "RSI & EMA Tracker"),
    ("niftynext50", "NIFTYNEXT50 RSI & EMA", "RSI & EMA Tracker"),
    ("niftylargecap250", "NIFTYLargeCap250 RSI & EMA", "RSI & EMA Tracker"),
    # Current Strategies
    ("fundamental_scanner", "Fundamental Scanner", "Current Strategies"),
    ("cool_cool", "GURU COOL COOL STRATEGY", "Current Strategies"),
    # Strategies
    ("nicolas_darvas", "GURU Magic BOX Strategy", "Strategies"),
    ("pom", "GURU Peace Of Mind Strategy", "Strategies"),
    ("etf_strategy", "GURU ETF Strategy", "Strategies"),
    ("reverse_db", "GURU Reverse BOX Strategy", "Strategies"),
    ("bullish_candle", "GURU Bullish Candle Scanner", "Strategies"),
    ("heikin_ashi", "GURU Heikin Ashi Candle Scanner", "Strategies"),
    ("etf_shop", "GURU ETF SHOP", "Strategies"),
    ("tension_free", "GURU Tension Free Invest Plan", "Strategies"),
    ("ltha", "GURU Long Term Holdings (LTHA)", "Strategies"),
    ("valuation_stocks", "GURU Valuation Stocks", "Strategies"),
    ("guru_smart_business", "GURU Smart Business Analysis", "Strategies"),
    ("rsi_screener", "GURU RSI Screener", "Strategies"),
    ("base_price_screener", "GURU Base Price Screener", "Strategies"),
    ("general_strategy", "GURU General Strategy", "Strategies"),
    ("turtle_trading", "GURU Turtle Trading", "Strategies"),
    ("dhan_etf", "GURU Dhan ETF Watchlist", "Strategies"),
    # Portfolio / Holdings
    ("my_holdings", "My Holdings (All Assets)", "Portfolio"),
    ("firstok_holdings", "Firstok Holdings", "Portfolio"),
    ("definedge_holdings", "Definedge Holdings", "Portfolio"),
    ("dhan_holdings", "Dhan Holdings", "Portfolio"),
    ("zerodha_holdings", "Zerodha Holdings", "Portfolio"),
    ("paiso_ka_jungle", "Paiso Ka Jungle", "Portfolio"),
)

PAGE_TITLE_BY_KEY: dict[str, str] = {k: t for k, t, _ in ALL_PAGES_CATALOG}
ALL_PAGE_KEYS: tuple[str, ...] = tuple(k for k, _, _ in ALL_PAGES_CATALOG)

PAGE_PRESETS: dict[str, list[str]] = {
    "All Pages": ["*"],
    "RSI & EMA Trackers": ["nifty50", "niftynext50", "niftylargecap250"],
    "Current Strategies": [
        "nifty50",
        "niftynext50",
        "niftylargecap250",
        "fundamental_scanner",
        "cool_cool",
    ],
    "GURU Strategies Only": [k for k, _, g in ALL_PAGES_CATALOG if g == "Strategies"],
    "Portfolio & Holdings Only": [k for k, _, g in ALL_PAGES_CATALOG if g == "Portfolio"],
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(raw: str) -> str:
    """Validate and normalize an email address to lowercase."""
    cleaned = str(raw or "").strip().lower()
    if not cleaned or not _EMAIL_RE.match(cleaned):
        raise ValueError("Enter a valid email address (e.g. name@example.com).")
    return cleaned


def normalize_mobile(raw: str) -> str:
    """Normalize an Indian or E.164 mobile number into canonical +<country><number> form."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError("Enter a valid mobile number (10 digits or +91XXXXXXXXXX).")
    has_plus = text.startswith("+")
    digits = re.sub(r"\D", "", text)
    if text.startswith("00") and len(digits) > 10:
        digits = digits[2:]
        has_plus = True
    if not digits:
        raise ValueError("Enter a valid mobile number containing digits.")

    if has_plus:
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("International mobile numbers must be 10–15 digits.")
        return f"+{digits}"

    # Strip single leading trunk '0' from 11-digit domestic numbers (e.g. 09876543210)
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    if 10 <= len(digits) <= 15:
        return f"+{digits}"
    raise ValueError("Enter a valid 10-digit mobile number or include country code (e.g. +919876543210).")


def normalize_identifier(channel: str, raw: str) -> str:
    ch = str(channel or "").strip().lower()
    if ch == "email":
        return normalize_email(raw)
    if ch == "mobile":
        return normalize_mobile(raw)
    raise ValueError(f"Unsupported login channel: {channel}")


def resolve_duration(
    duration_plan: str,
    custom_days: int | None = None,
    now: datetime | None = None,
) -> tuple[str, str, int, str, str]:
    """Compute canonical plan key, display label, days, start ISO, and expiry ISO."""
    plan_key = str(duration_plan or "15_days").strip().lower()
    if plan_key not in DURATION_PLANS:
        raise ValueError(f"Unsupported duration plan: {duration_plan}")
    label, default_days = DURATION_PLANS[plan_key]
    if plan_key == "custom":
        days = int(custom_days or 0)
        if days < 1 or days > 3650:
            raise ValueError("Custom duration days must be between 1 and 3650.")
        label = f"Custom ({days} Days)"
    else:
        days = default_days

    ref = now or datetime.now()
    starts_at = ref.isoformat(timespec="seconds")
    expires_at = (ref + timedelta(days=days)).isoformat(timespec="seconds")
    return plan_key, label, days, starts_at, expires_at


def format_duration_label(duration_plan: str, duration_days: int) -> str:
    if duration_plan == "custom":
        return f"Custom ({int(duration_days)} Days)"
    if duration_plan in DURATION_PLANS:
        return DURATION_PLANS[duration_plan][0]
    return f"{int(duration_days)} Days"


def normalize_allowed_pages(allowed_pages: list[str] | tuple[str, ...] | None) -> list[str]:
    """Validate and deduplicate allowed page keys, supporting wildcard ['*']."""
    if not allowed_pages:
        raise ValueError("Select at least one allowed page or choose All Pages.")
    cleaned = []
    seen: set[str] = set()
    for p in allowed_pages:
        key = str(p).strip()
        if not key:
            continue
        if key == "*":
            return ["*"]
        if key in PAGE_TITLE_BY_KEY and key not in seen:
            seen.add(key)
            cleaned.append(key)
    if not cleaned:
        raise ValueError("Select at least one valid page or choose All Pages.")
    return cleaned


def is_page_allowed(
    page_key: str,
    allowed_pages: tuple[str, ...] | list[str] | None,
    is_admin: bool = False,
) -> bool:
    """Return True if the user may view and navigate to page_key."""
    if is_admin:
        return True
    if page_key == "admin":
        return False
    if not allowed_pages:
        return False
    if "*" in allowed_pages:
        return True
    return page_key in allowed_pages


def summarize_allowed_pages(allowed_pages: list[str] | tuple[str, ...]) -> str:
    if not allowed_pages:
        return "None"
    if "*" in allowed_pages:
        return f"All Pages ({len(ALL_PAGE_KEYS)})"
    names = [PAGE_TITLE_BY_KEY.get(k, k) for k in allowed_pages]
    if len(names) <= 2:
        return ", ".join(names)
    return f"{names[0]}, {names[1]} (+{len(names) - 2} more)"


def evaluate_grant(
    grant: dict[str, object],
    now: datetime | None = None,
) -> tuple[str, bool, int, str]:
    """Evaluate grant status -> (status, ok, remaining_days, reason)."""
    if not bool(grant.get("is_active", True)):
        return "revoked", False, 0, "Access has been disabled by Admin."
    exp_raw = str(grant.get("expires_at") or "").strip()
    try:
        exp_dt = datetime.fromisoformat(exp_raw)
    except ValueError:
        return "expired", False, 0, "Invalid access expiry timestamp."

    ref = now or datetime.now()
    if ref >= exp_dt:
        plan_lbl = format_duration_label(
            str(grant.get("duration_plan") or ""),
            int(grant.get("duration_days") or 0),
        )
        return (
            "expired",
            False,
            0,
            f"Your {plan_lbl} access expired on {exp_dt.strftime('%Y-%m-%d %H:%M')}. Ask Admin to renew.",
        )

    remaining_secs = (exp_dt - ref).total_seconds()
    remaining_days = max(1, int(math.ceil(remaining_secs / 86400.0)))
    return "active", True, remaining_days, ""


def grant_access(
    *,
    email: str = "",
    mobile: str = "",
    display_name: str = "",
    duration_plan: str = "15_days",
    custom_days: int | None = None,
    allowed_pages: list[str] | tuple[str, ...] | None = None,
    is_admin: bool = False,
    is_active: bool = True,
    granted_by: str = "admin",
    notes: str = "",
    now: datetime | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object]:
    """Admin API to create or update access by email ID and/or mobile number."""
    norm_email = normalize_email(email) if str(email or "").strip() else None
    norm_mobile = normalize_mobile(mobile) if str(mobile or "").strip() else None
    if not norm_email and not norm_mobile:
        raise ValueError("Provide an Email ID, a Mobile Number, or both.")

    identifier = norm_email or norm_mobile  # type: ignore[assignment]
    id_type = "email" if norm_email else "mobile"
    clean_pages = ["*"] if is_admin else normalize_allowed_pages(allowed_pages or ["*"])
    plan_key, plan_label, days, starts_at, expires_at = resolve_duration(
        duration_plan, custom_days=custom_days, now=now
    )
    clean_name = str(display_name or "").strip() or str(identifier)
    ref_iso = (now or datetime.now()).isoformat(timespec="seconds")

    gid = storage.upsert_access_grant(
        identifier=str(identifier),
        identifier_type=id_type,
        email=norm_email,
        mobile=norm_mobile,
        display_name=clean_name,
        is_admin=is_admin,
        is_active=is_active,
        duration_plan=plan_key,
        duration_days=days,
        allowed_pages=clean_pages,
        starts_at=starts_at,
        expires_at=expires_at,
        granted_by=granted_by,
        notes=notes,
        now_iso=ref_iso,
        db_path=db_path,
        db_url=db_url,
    )
    return {
        "id": gid,
        "identifier": identifier,
        "identifier_type": id_type,
        "email": norm_email,
        "mobile": norm_mobile,
        "display_name": clean_name,
        "duration_plan": plan_key,
        "duration_label": plan_label,
        "duration_days": days,
        "allowed_pages": clean_pages,
        "starts_at": starts_at,
        "expires_at": expires_at,
        "is_admin": is_admin,
        "is_active": is_active,
    }


def renew_access_grant(
    grant_id: int,
    *,
    duration_plan: str,
    custom_days: int | None = None,
    allowed_pages: list[str] | tuple[str, ...] | None = None,
    now: datetime | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object]:
    """Renew or update duration and/or allowed pages for an existing grant."""
    existing = storage.get_access_grant_by_id(grant_id, db_path=db_path, db_url=db_url)
    if existing is None:
        raise ValueError("Access grant record not found.")

    plan_key, plan_label, days, starts_at, expires_at = resolve_duration(
        duration_plan, custom_days=custom_days, now=now
    )
    is_admin = bool(existing.get("is_admin"))
    pages = (
        ["*"]
        if is_admin
        else (
            normalize_allowed_pages(allowed_pages)
            if allowed_pages is not None
            else list(existing.get("allowed_pages") or ["*"])
        )
    )
    ref_iso = (now or datetime.now()).isoformat(timespec="seconds")
    storage.upsert_access_grant(
        identifier=str(existing["identifier"]),
        identifier_type=str(existing["identifier_type"]),
        email=existing.get("email"),  # type: ignore[arg-type]
        mobile=existing.get("mobile"),  # type: ignore[arg-type]
        display_name=str(existing["display_name"]),
        is_admin=is_admin,
        is_active=True,
        duration_plan=plan_key,
        duration_days=days,
        allowed_pages=pages,
        starts_at=starts_at,
        expires_at=expires_at,
        granted_by=str(existing.get("granted_by") or "admin"),
        notes=str(existing.get("notes") or ""),
        now_iso=ref_iso,
        db_path=db_path,
        db_url=db_url,
    )
    return {
        "id": grant_id,
        "duration_plan": plan_key,
        "duration_label": plan_label,
        "duration_days": days,
        "allowed_pages": pages,
        "expires_at": expires_at,
    }


def list_grants_with_status(
    now: datetime | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """Return all grants enriched with computed status, remaining days, and page summary."""
    grants = storage.list_access_grants(db_path=db_path, db_url=db_url)
    enriched: list[dict[str, object]] = []
    for g in grants:
        status, ok, rem_days, reason = evaluate_grant(g, now=now)
        item = dict(g)
        item["status"] = status
        item["is_valid_now"] = ok
        item["remaining_days"] = rem_days
        item["status_reason"] = reason
        item["duration_label"] = format_duration_label(
            str(g.get("duration_plan") or ""),
            int(g.get("duration_days") or 0),
        )
        item["pages_summary"] = (
            f"All Pages ({len(ALL_PAGE_KEYS)}) + Admin"
            if g.get("is_admin")
            else summarize_allowed_pages(list(g.get("allowed_pages") or []))
        )
        enriched.append(item)
    return enriched


def resolve_grant_for_login(
    channel: str,
    raw_identifier: str,
    *,
    admin_emails: set[str] | None = None,
    now: datetime | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object]:
    """Validate identifier against user_access_grants (or configured admin emails)."""
    norm_id = normalize_identifier(channel, raw_identifier)
    grant = storage.find_access_grant(norm_id, db_path=db_path, db_url=db_url)
    if grant is not None:
        status, ok, rem_days, reason = evaluate_grant(grant, now=now)
        return {
            "found": True,
            "ok": ok,
            "status": status,
            "reason": reason,
            "remaining_days": rem_days,
            "identifier": norm_id,
            "user_id": str(grant["identifier"]),
            "display_name": str(grant["display_name"]),
            "is_admin": bool(grant.get("is_admin")),
            "allowed_pages": tuple(grant.get("allowed_pages") or []),
            "duration_label": format_duration_label(
                str(grant.get("duration_plan") or ""),
                int(grant.get("duration_days") or 0),
            ),
            "expires_at": str(grant.get("expires_at") or ""),
        }

    if channel == "email" and admin_emails and norm_id in admin_emails:
        return {
            "found": True,
            "ok": True,
            "status": "active",
            "reason": "",
            "remaining_days": 3650,
            "identifier": norm_id,
            "user_id": norm_id,
            "display_name": norm_id.split("@")[0].title(),
            "is_admin": True,
            "allowed_pages": ("*",),
            "duration_label": "Admin",
            "expires_at": None,
        }

    return {
        "found": False,
        "ok": False,
        "status": "not_found",
        "reason": "Access not granted for this email/mobile yet. Please contact Admin to grant access.",
        "remaining_days": 0,
        "identifier": norm_id,
    }


def _hash_otp(salt: str, otp_code: str) -> str:
    return hashlib.sha256(f"{salt}:{otp_code}".encode("utf-8")).hexdigest()


def deliver_otp(channel: str, identifier: str, otp_code: str) -> dict[str, object]:
    """Deliver OTP using on-screen preview today; future SMS/Email gateway hook sits here."""
    return {
        "mode": "on_screen",
        "delivered": True,
        "channel": channel,
        "identifier": identifier,
        "otp_preview": otp_code,
        "message": (
            f"On-screen OTP ready for {identifier} "
            "(SMS/Email gateway will be integrated later)."
        ),
    }


def issue_otp(
    channel: str,
    raw_identifier: str,
    *,
    admin_emails: set[str] | None = None,
    ttl_minutes: int = OTP_TTL_MINUTES,
    now: datetime | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object]:
    """Generate and store a 6-digit OTP challenge for an admin-authorized email/mobile."""
    try:
        resolved = resolve_grant_for_login(
            channel,
            raw_identifier,
            admin_emails=admin_emails,
            now=now,
            db_path=db_path,
            db_url=db_url,
        )
    except ValueError as exc:
        return {"ok": False, "reason": str(exc), "status": "invalid_input"}

    if not resolved["ok"]:
        return {
            "ok": False,
            "reason": str(resolved["reason"]),
            "status": str(resolved["status"]),
        }

    ref = now or datetime.now()
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    salt = secrets.token_hex(16)
    otp_hash = _hash_otp(salt, otp_code)
    exp_iso = (ref + timedelta(minutes=ttl_minutes)).isoformat(timespec="seconds")

    norm_id = str(resolved["identifier"])
    challenge_id = storage.create_otp_challenge(
        identifier=norm_id,
        channel=channel,
        otp_hash=otp_hash,
        salt=salt,
        expires_at=exp_iso,
        max_attempts=OTP_MAX_ATTEMPTS,
        now_iso=ref.isoformat(timespec="seconds"),
        db_path=db_path,
        db_url=db_url,
    )
    delivery = deliver_otp(channel, norm_id, otp_code)
    return {
        "ok": True,
        "challenge_id": challenge_id,
        "identifier": norm_id,
        "channel": channel,
        "user_id": resolved["user_id"],
        "display_name": resolved["display_name"],
        "otp_code": otp_code,
        "expires_at": exp_iso,
        "ttl_minutes": ttl_minutes,
        "duration_label": resolved["duration_label"],
        "remaining_days": resolved["remaining_days"],
        "delivery_mode": delivery["mode"],
        "delivery_message": delivery["message"],
    }


def verify_otp(
    channel: str,
    raw_identifier: str,
    otp_code: str,
    *,
    admin_emails: set[str] | None = None,
    now: datetime | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object]:
    """Verify a submitted 6-digit OTP and enforce single-use, TTL, attempts, and active grant."""
    try:
        norm_id = normalize_identifier(channel, raw_identifier)
    except ValueError as exc:
        return {"ok": False, "reason": str(exc), "status": "invalid_input"}

    clean_code = re.sub(r"\s+", "", str(otp_code or ""))
    if not re.fullmatch(r"\d{6}", clean_code):
        return {"ok": False, "reason": "Enter the 6-digit numeric OTP.", "status": "invalid_otp"}

    challenge = storage.get_latest_otp_challenge(
        norm_id, channel=channel, db_path=db_path, db_url=db_url
    )
    if challenge is None:
        return {
            "ok": False,
            "reason": "No OTP found. Click 'Send / Show OTP' first.",
            "status": "no_challenge",
        }

    cid = int(challenge["id"])
    if int(challenge.get("consumed") or 0) != 0:
        return {
            "ok": False,
            "reason": "This OTP has already been used. Request a new OTP.",
            "status": "consumed",
        }

    attempts = int(challenge.get("attempts") or 0)
    max_attempts = int(challenge.get("max_attempts") or OTP_MAX_ATTEMPTS)
    if attempts >= max_attempts:
        return {
            "ok": False,
            "reason": "Too many incorrect OTP attempts. Request a fresh OTP.",
            "status": "locked",
        }

    ref = now or datetime.now()
    try:
        exp_dt = datetime.fromisoformat(str(challenge["expires_at"]))
    except ValueError:
        return {"ok": False, "reason": "OTP expired. Request a new OTP.", "status": "expired"}

    if ref >= exp_dt:
        return {
            "ok": False,
            "reason": "OTP has expired (10 min limit). Click 'Send / Show OTP' for a new code.",
            "status": "expired",
        }

    expected = _hash_otp(str(challenge["salt"]), clean_code)
    if not hmac.compare_digest(expected, str(challenge["otp_hash"])):
        storage.increment_otp_attempts(cid, db_path=db_path, db_url=db_url)
        left = max(0, max_attempts - (attempts + 1))
        if left == 0:
            return {
                "ok": False,
                "reason": "Incorrect OTP. Maximum attempts reached; request a new OTP.",
                "status": "locked",
            }
        return {
            "ok": False,
            "reason": f"Incorrect OTP. {left} attempt(s) remaining.",
            "status": "wrong_code",
        }

    # Re-check grant right before issuing session so revoked/expired accounts never log in
    resolved = resolve_grant_for_login(
        channel,
        norm_id,
        admin_emails=admin_emails,
        now=ref,
        db_path=db_path,
        db_url=db_url,
    )
    if not resolved["ok"]:
        return {
            "ok": False,
            "reason": str(resolved["reason"]),
            "status": str(resolved["status"]),
        }

    storage.consume_otp_challenge(cid, db_path=db_path, db_url=db_url)
    return {
        "ok": True,
        "status": "authenticated",
        "user_id": resolved["user_id"],
        "display_name": resolved["display_name"],
        "identifier": norm_id,
        "channel": channel,
        "is_admin": resolved["is_admin"],
        "allowed_pages": resolved["allowed_pages"],
        "duration_label": resolved["duration_label"],
        "expires_at": resolved["expires_at"],
        "remaining_days": resolved["remaining_days"],
    }


def is_oidc_allowlist_required(
    db_path: Path | None = None, db_url: str | None = None
) -> bool:
    """Return True if non-admin OIDC users also require an explicit Admin grant."""
    cfg = storage.load_user_plan(
        OIDC_ALLOWLIST_PLAN_KEY, user_id=storage.DEFAULT_USER_ID, db_path=db_path, db_url=db_url
    )
    return bool(isinstance(cfg, dict) and cfg.get("require_grant"))


def set_oidc_allowlist_required(
    required: bool, db_path: Path | None = None, db_url: str | None = None
) -> None:
    storage.save_user_plan(
        OIDC_ALLOWLIST_PLAN_KEY,
        {"require_grant": bool(required)},
        user_id=storage.DEFAULT_USER_ID,
        db_path=db_path,
        db_url=db_url,
    )
