"""Dual-backend (SQLite local / PostgreSQL cloud) persistence layer."""

from __future__ import annotations

import json
import os
import queue
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from nifty_rsi.file_parser import StockInput
from nifty_rsi.indicators import detect_ema_crossover_from_history
from nifty_rsi.nse_client import StockQuoteResult

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "nifty_rsi.db"
DEFAULT_USER_ID = "admin@local"

_INIT_LOCK = threading.Lock()
_INITIALIZED_TARGETS: set[str] = set()
_POOL_LOCK = threading.Lock()
_PG_POOLS: dict[str, queue.LifoQueue] = {}


def reset_db_pools() -> None:
    """Clear initialization flags and close pooled PostgreSQL connections (for tests)."""
    with _INIT_LOCK:
        _INITIALIZED_TARGETS.clear()
    with _POOL_LOCK:
        for pool in _PG_POOLS.values():
            while not pool.empty():
                try:
                    conn = pool.get_nowait()
                    conn.close()
                except Exception:
                    pass
        _PG_POOLS.clear()


def get_database_url() -> str | None:
    """Return configured PostgreSQL URL from environment or Streamlit secrets, if any."""
    env_url = os.environ.get("DATABASE_URL", "").strip()
    if env_url:
        return env_url

    try:
        import streamlit as st

        if "DATABASE_URL" in st.secrets:
            val = str(st.secrets["DATABASE_URL"]).strip()
            if val:
                return val
        if "database" in st.secrets and "url" in st.secrets["database"]:
            val = str(st.secrets["database"]["url"]).strip()
            if val:
                return val
    except Exception:
        pass
    return None


def get_backend_name(db_url: str | None = None) -> str:
    """Return 'PostgreSQL' when a database URL is active, otherwise 'SQLite'."""
    url = db_url if db_url is not None else get_database_url()
    return "PostgreSQL" if url else "SQLite"


def _adapt_sql(sql: str, is_postgres: bool) -> str:
    if not is_postgres:
        return sql
    return sql.replace("?", "%s")


def _resolve_db_target(
    db_path: Path | None = None, db_url: str | None = None
) -> tuple[str | None, Path | None, str]:
    if db_url is not None:
        resolved_url: str | None = db_url
    elif db_path is not None:
        resolved_url = None
    else:
        resolved_url = get_database_url()

    if resolved_url:
        return resolved_url, None, f"pg::{resolved_url}"
    resolved_path = (db_path if db_path is not None else DEFAULT_DB_PATH).resolve()
    return None, resolved_path, f"sqlite::{resolved_path}"


def _get_pg_pool(resolved_url: str) -> queue.LifoQueue:
    with _POOL_LOCK:
        pool = _PG_POOLS.get(resolved_url)
        if pool is None:
            pool = queue.LifoQueue(maxsize=8)
            _PG_POOLS[resolved_url] = pool
        return pool


def _open_pg_connection(resolved_url: str):
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(
        resolved_url,
        row_factory=dict_row,
        connect_timeout=10,
        keepalives=1,
        keepalives_idle=30,
        keepalives_interval=10,
        keepalives_count=5,
    )


@contextmanager
def _db_session(
    db_path: Path | None = None, db_url: str | None = None
) -> Iterator[tuple[object, bool]]:
    """Yield (connection, is_postgres) reusing pooled PostgreSQL connections."""
    resolved_url, resolved_path, _ = _resolve_db_target(db_path=db_path, db_url=db_url)
    if resolved_url:
        pool = _get_pg_pool(resolved_url)
        conn = None
        while not pool.empty():
            try:
                candidate = pool.get_nowait()
                if not getattr(candidate, "closed", True) and not getattr(candidate, "broken", False):
                    conn = candidate
                    break
                try:
                    candidate.close()
                except Exception:
                    pass
            except queue.Empty:
                break

        if conn is None:
            conn = _open_pg_connection(resolved_url)

        reusable = True
        try:
            yield conn, True
            conn.commit()
        except Exception as exc:
            reusable = False
            try:
                conn.rollback()
            except Exception:
                pass
            # Retry once transparently only if connection died? No, raise; close dead conn.
            if getattr(conn, "closed", False) or getattr(conn, "broken", False):
                reusable = False
            raise exc
        finally:
            if reusable and not getattr(conn, "closed", True) and not getattr(conn, "broken", False):
                try:
                    pool.put_nowait(conn)
                except queue.Full:
                    conn.close()
            else:
                try:
                    conn.close()
                except Exception:
                    pass
    else:
        assert resolved_path is not None
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(resolved_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn, False
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _execute(conn: object, is_postgres: bool, sql: str, params: tuple = ()):
    adapted = _adapt_sql(sql, is_postgres)
    if is_postgres:
        cur = conn.cursor()  # type: ignore[attr-defined]
        cur.execute(adapted, params)
        return cur
    return conn.execute(adapted, params)  # type: ignore[attr-defined]


def _executemany(conn: object, is_postgres: bool, sql: str, seq_of_params: list[tuple]) -> None:
    if not seq_of_params:
        return
    adapted = _adapt_sql(sql, is_postgres)
    if is_postgres:
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.executemany(adapted, seq_of_params)
    else:
        conn.executemany(adapted, seq_of_params)  # type: ignore[attr-defined]


def _insert_returning_id(
    conn: object, is_postgres: bool, sql: str, params: tuple
) -> int:
    if is_postgres:
        cur = _execute(conn, True, f"{sql} RETURNING id", params)
        row = cur.fetchone()
        return int(row["id"])
    cur = _execute(conn, False, sql, params)
    return int(cur.lastrowid)


def init_db(db_path: Path | None = None, db_url: str | None = None) -> None:
    """Create database tables and migrate missing columns once per DB target."""
    resolved_url, resolved_path, target_key = _resolve_db_target(
        db_path=db_path, db_url=db_url
    )
    if target_key in _INITIALIZED_TARGETS and (
        resolved_url is not None or (resolved_path is not None and resolved_path.exists())
    ):
        return

    with _INIT_LOCK:
        if target_key in _INITIALIZED_TARGETS and (
            resolved_url is not None or (resolved_path is not None and resolved_path.exists())
        ):
            return
        with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
            pk_def = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
            statements = [
                f"""
                CREATE TABLE IF NOT EXISTS user_watchlists (
                    id {pk_def},
                    user_id TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}',
                    strategy TEXT NOT NULL,
                    source_filename TEXT,
                    symbols_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, strategy)
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS snapshots (
                    id {pk_def},
                    user_id TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}',
                    profile TEXT NOT NULL DEFAULT 'Default',
                    name TEXT NOT NULL,
                    source_filename TEXT,
                    rsi_period INTEGER NOT NULL DEFAULT 14,
                    last_trading_date TEXT,
                    created_at TEXT NOT NULL,
                    stock_count INTEGER NOT NULL,
                    symbols_json TEXT NOT NULL
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS snapshot_rows (
                    id {pk_def},
                    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
                    row_order INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    company_name TEXT,
                    current_price DOUBLE PRECISION,
                    rsi DOUBLE PRECISION,
                    ema10 DOUBLE PRECISION,
                    ema20 DOUBLE PRECISION,
                    alert TEXT,
                    history_json TEXT,
                    error TEXT
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS holdings_buys (
                    id {pk_def},
                    user_id TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}',
                    strategy TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    company_name TEXT,
                    buy_price DOUBLE PRECISION NOT NULL,
                    buy_qty DOUBLE PRECISION NOT NULL,
                    buy_date TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS holdings_sells (
                    id {pk_def},
                    user_id TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}',
                    buy_id INTEGER NOT NULL REFERENCES holdings_buys(id) ON DELETE CASCADE,
                    strategy TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    sell_price DOUBLE PRECISION NOT NULL,
                    sell_qty DOUBLE PRECISION NOT NULL,
                    sell_date TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS fundamental_snapshots (
                    id {pk_def},
                    user_id TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}',
                    strategy TEXT NOT NULL DEFAULT 'Fundamental Scanner',
                    name TEXT NOT NULL,
                    source_filename TEXT,
                    created_at TEXT NOT NULL,
                    stock_count INTEGER NOT NULL,
                    rows_json TEXT NOT NULL
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS user_plans (
                    id {pk_def},
                    user_id TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}',
                    plan_key TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, plan_key)
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS user_access_grants (
                    id {pk_def},
                    identifier TEXT NOT NULL UNIQUE,
                    identifier_type TEXT NOT NULL,
                    email TEXT,
                    mobile TEXT,
                    display_name TEXT NOT NULL,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    duration_plan TEXT NOT NULL,
                    duration_days INTEGER NOT NULL,
                    allowed_pages_json TEXT NOT NULL,
                    starts_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    granted_by TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS otp_challenges (
                    id {pk_def},
                    identifier TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    otp_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 5,
                    consumed INTEGER NOT NULL DEFAULT 0,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            ]
            index_statements = [
                """
                CREATE INDEX IF NOT EXISTS idx_snapshots_user_profile
                    ON snapshots (user_id, profile, id DESC)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_holdings_buys_user_strategy
                    ON holdings_buys (user_id, strategy, buy_date DESC, id DESC)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_holdings_sells_user_strategy
                    ON holdings_sells (user_id, strategy, sell_date DESC, id DESC)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_fund_snapshots_user_strategy
                    ON fundamental_snapshots (user_id, strategy, id DESC)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_access_grants_email
                    ON user_access_grants (email)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_access_grants_mobile
                    ON user_access_grants (mobile)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_otp_challenges_lookup
                    ON otp_challenges (identifier, channel, id DESC)
                """,
            ]

            if is_pg:
                # Batch all DDL into a single PostgreSQL round-trip.
                combined_ddl = ";\n".join(s.strip().rstrip(";") for s in (statements + index_statements)) + ";"
                with conn.cursor() as cur:  # type: ignore[attr-defined]
                    cur.execute(combined_ddl)
            else:
                for stmt in statements:
                    _execute(conn, False, stmt)
                migrations = {
                    "snapshot_rows": [("alert", "TEXT")],
                    "snapshots": [
                        ("user_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}'"),
                        ("last_trading_date", "TEXT"),
                    ],
                    "holdings_buys": [
                        ("user_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}'")
                    ],
                    "holdings_sells": [
                        ("user_id", f"TEXT NOT NULL DEFAULT '{DEFAULT_USER_ID}'")
                    ],
                }
                for table, cols_to_add in migrations.items():
                    existing = {
                        r["name"]
                        for r in _execute(conn, False, f"PRAGMA table_info({table})").fetchall()
                    }
                    for col_name, col_def in cols_to_add:
                        if col_name not in existing:
                            _execute(
                                conn,
                                False,
                                f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}",
                            )
                for idx_stmt in index_statements:
                    _execute(conn, False, idx_stmt)
        _INITIALIZED_TARGETS.add(target_key)


# ---------------------------------------------------------------------------
# Watchlist (Uploaded CSV / XLSX / TXT Symbols) Persistence
# ---------------------------------------------------------------------------


def save_watchlist(
    strategy: str,
    stocks: list[StockInput],
    source_filename: str | None = None,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Persist the user's uploaded stock list for a strategy."""
    init_db(db_path=db_path, db_url=db_url)
    now_iso = datetime.now().isoformat(timespec="seconds")
    payload = json.dumps(
        [{"symbol": s.symbol, "company_name": s.company_name} for s in stocks]
    )
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            """
            INSERT INTO user_watchlists (user_id, strategy, source_filename, symbols_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, strategy) DO UPDATE SET
                source_filename = excluded.source_filename,
                symbols_json = excluded.symbols_json,
                updated_at = excluded.updated_at
            """,
            (user_id, strategy, source_filename, payload, now_iso),
        )


def load_watchlist(
    strategy: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Load the user's saved stock symbol list for a strategy."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT source_filename, symbols_json, updated_at
            FROM user_watchlists
            WHERE user_id = ? AND strategy = ?
            """,
            (user_id, strategy),
        ).fetchone()
    if row is None:
        return None
    raw_items = json.loads(row["symbols_json"])
    stocks = [
        StockInput(symbol=str(i["symbol"]), company_name=i.get("company_name"))
        for i in raw_items
    ]
    return {
        "source_filename": row["source_filename"],
        "updated_at": row["updated_at"],
        "stocks": stocks,
    }


# ---------------------------------------------------------------------------
# Snapshot Persistence
# ---------------------------------------------------------------------------


def save_snapshot(
    results: list[StockQuoteResult],
    profile: str = "Default",
    name: str | None = None,
    source_filename: str | None = None,
    rsi_period: int = 14,
    last_trading_date: str | None = None,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Persist fetched stock results and return the newly created snapshot ID."""
    init_db(db_path=db_path, db_url=db_url)
    clean_profile = profile.strip() or "Default"
    now_iso = datetime.now().isoformat(timespec="seconds")
    snapshot_name = (name or "").strip() or f"Snapshot {datetime.now().strftime('%d %b %Y %H:%M')}"
    symbols_json = json.dumps([r.symbol for r in results])

    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        snapshot_id = _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO snapshots (
                user_id, profile, name, source_filename, rsi_period,
                last_trading_date, created_at, stock_count, symbols_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                clean_profile,
                snapshot_name,
                source_filename,
                rsi_period,
                last_trading_date,
                now_iso,
                len(results),
                symbols_json,
            ),
        )

        _executemany(
            conn,
            is_pg,
            """
            INSERT INTO snapshot_rows (
                snapshot_id, row_order, symbol, company_name,
                current_price, rsi, ema10, ema20, alert, history_json, error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    snapshot_id,
                    idx,
                    row.symbol,
                    row.company_name,
                    row.current_price,
                    row.rsi,
                    row.ema10,
                    row.ema20,
                    row.alert,
                    json.dumps(row.history) if row.history else None,
                    row.error,
                )
                for idx, row in enumerate(results)
            ],
        )
    return snapshot_id


def list_profiles(
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[str]:
    """Return all saved workspace profiles for a user, always including 'Default'."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            "SELECT DISTINCT profile FROM snapshots WHERE user_id = ? ORDER BY profile",
            (user_id,),
        ).fetchall()
    profiles = [str(r["profile"]) for r in rows]
    if "Default" not in profiles:
        profiles.insert(0, "Default")
    return profiles


def list_snapshots(
    profile: str | None = None,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """List saved snapshots metadata ordered newest first."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        if profile:
            rows = _execute(
                conn,
                is_pg,
                """
                SELECT id, user_id, profile, name, source_filename, rsi_period,
                       last_trading_date, created_at, stock_count
                FROM snapshots
                WHERE user_id = ? AND profile = ?
                ORDER BY id DESC
                """,
                (user_id, profile),
            ).fetchall()
        else:
            rows = _execute(
                conn,
                is_pg,
                """
                SELECT id, user_id, profile, name, source_filename, rsi_period,
                       last_trading_date, created_at, stock_count
                FROM snapshots
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# User Access Grants & OTP Challenge Persistence
# ---------------------------------------------------------------------------


def _decode_grant_row(row: object) -> dict[str, object]:
    d = dict(row)  # type: ignore[arg-type]
    try:
        pages = json.loads(str(d.get("allowed_pages_json") or "[]"))
        if not isinstance(pages, list):
            pages = []
    except Exception:
        pages = []
    d["allowed_pages"] = [str(p) for p in pages]
    d["is_admin"] = bool(d.get("is_admin"))
    d["is_active"] = bool(d.get("is_active"))
    d["duration_days"] = int(d.get("duration_days") or 0)
    return d


def upsert_access_grant(
    *,
    identifier: str,
    identifier_type: str,
    email: str | None,
    mobile: str | None,
    display_name: str,
    is_admin: bool,
    is_active: bool,
    duration_plan: str,
    duration_days: int,
    allowed_pages: list[str],
    starts_at: str,
    expires_at: str,
    granted_by: str,
    notes: str = "",
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Create or update an admin-managed user access grant by email/mobile identifier."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    pages_json = json.dumps(allowed_pages)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        existing = _execute(
            conn,
            is_pg,
            """
            SELECT id FROM user_access_grants
            WHERE identifier = ?
               OR (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND mobile = ?)
            ORDER BY id ASC LIMIT 1
            """,
            (identifier, email, email, mobile, mobile),
        ).fetchone()
        if existing is not None:
            gid = int(existing["id"])
            _execute(
                conn,
                is_pg,
                """
                UPDATE user_access_grants
                SET identifier = ?, identifier_type = ?, email = ?, mobile = ?,
                    display_name = ?, is_admin = ?, is_active = ?,
                    duration_plan = ?, duration_days = ?, allowed_pages_json = ?,
                    starts_at = ?, expires_at = ?, granted_by = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    identifier,
                    identifier_type,
                    email,
                    mobile,
                    display_name,
                    1 if is_admin else 0,
                    1 if is_active else 0,
                    duration_plan,
                    int(duration_days),
                    pages_json,
                    starts_at,
                    expires_at,
                    granted_by,
                    notes.strip(),
                    ts,
                    gid,
                ),
            )
            return gid

        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO user_access_grants (
                identifier, identifier_type, email, mobile, display_name,
                is_admin, is_active, duration_plan, duration_days, allowed_pages_json,
                starts_at, expires_at, granted_by, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identifier,
                identifier_type,
                email,
                mobile,
                display_name,
                1 if is_admin else 0,
                1 if is_active else 0,
                duration_plan,
                int(duration_days),
                pages_json,
                starts_at,
                expires_at,
                granted_by,
                notes.strip(),
                ts,
                ts,
            ),
        )


def find_access_grant(
    lookup: str,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Find an access grant matching identifier, email, or mobile."""
    clean = str(lookup or "").strip()
    if not clean:
        return None
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM user_access_grants
            WHERE identifier = ? OR email = ? OR mobile = ?
            ORDER BY id DESC LIMIT 1
            """,
            (clean, clean, clean),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def get_access_grant_by_id(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants WHERE id = ?",
            (grant_id,),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def list_access_grants(
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants ORDER BY updated_at DESC, id DESC",
        ).fetchall()
    return [_decode_grant_row(r) for r in rows]


def set_access_grant_active(
    grant_id: int,
    is_active: bool,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE user_access_grants SET is_active = ?, updated_at = ? WHERE id = ?",
            (1 if is_active else 0, ts, grant_id),
        )


def delete_access_grant(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(conn, is_pg, "DELETE FROM user_access_grants WHERE id = ?", (grant_id,))


def create_otp_challenge(
    *,
    identifier: str,
    channel: str,
    otp_hash: str,
    salt: str,
    expires_at: str,
    max_attempts: int = 5,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Invalidate older unconsumed challenges for identifier+channel and insert a new OTP challenge."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE identifier = ? AND channel = ? AND consumed = 0",
            (identifier, channel),
        )
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO otp_challenges (
                identifier, channel, otp_hash, salt, attempts, max_attempts,
                consumed, expires_at, created_at
            ) VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?)
            """,
            (identifier, channel, otp_hash, salt, int(max_attempts), expires_at, ts),
        )


def get_latest_otp_challenge(
    identifier: str,
    channel: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        if channel:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? AND channel = ? ORDER BY id DESC LIMIT 1",
                (identifier, channel),
            ).fetchone()
        else:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? ORDER BY id DESC LIMIT 1",
                (identifier,),
            ).fetchone()
    return dict(row) if row is not None else None


def increment_otp_attempts(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?",
            (challenge_id,),
        )


def consume_otp_challenge(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE id = ?",
            (challenge_id,),
        )


def load_snapshot(
    snapshot_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Load a full saved snapshot including its rows and symbol list."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        meta = _execute(
            conn, is_pg, "SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)
        ).fetchone()
        if meta is None:
            return None
        row_records = _execute(
            conn,
            is_pg,
            """
            SELECT symbol, company_name, current_price, rsi, ema10, ema20, alert, history_json, error
            FROM snapshot_rows
            WHERE snapshot_id = ?
            ORDER BY row_order ASC
            """,
            (snapshot_id,),
        ).fetchall()

    results = []
    for r in row_records:
        history = json.loads(r["history_json"]) if r["history_json"] else []
        alert = (
            r["alert"]
            if r["alert"] is not None
            else detect_ema_crossover_from_history(history)
        )
        results.append(
            StockQuoteResult(
                symbol=str(r["symbol"]),
                company_name=str(r["company_name"] or r["symbol"]),
                current_price=r["current_price"],
                rsi=r["rsi"],
                ema10=r["ema10"],
                ema20=r["ema20"],
                alert=str(alert or "NONE"),
                history=history,
                error=r["error"],
            )
        )

    data = dict(meta)
    data["symbols"] = json.loads(meta["symbols_json"])
    data["results"] = results
    return data


def _decode_snapshot_rows(row_records: list) -> list[StockQuoteResult]:
    results = []
    for r in row_records:
        history = json.loads(r["history_json"]) if r["history_json"] else []
        alert = (
            r["alert"]
            if r["alert"] is not None
            else detect_ema_crossover_from_history(history)
        )
        results.append(
            StockQuoteResult(
                symbol=str(r["symbol"]),
                company_name=str(r["company_name"] or r["symbol"]),
                current_price=r["current_price"],
                rsi=r["rsi"],
                ema10=r["ema10"],
                ema20=r["ema20"],
                alert=str(alert or "NONE"),
                history=history,
                error=r["error"],
            )
        )
    return results


def load_latest_snapshot(
    profile: str = "Default",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Load the most recent saved snapshot for the given user and profile in one session."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        meta = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM snapshots
            WHERE user_id = ? AND profile = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id, profile),
        ).fetchone()
        if meta is None:
            return None
        row_records = _execute(
            conn,
            is_pg,
            """
            SELECT symbol, company_name, current_price, rsi, ema10, ema20, alert, history_json, error
            FROM snapshot_rows
            WHERE snapshot_id = ?
            ORDER BY row_order ASC
            """,
            (int(meta["id"]),),
        ).fetchall()

    data = dict(meta)
    data["symbols"] = json.loads(meta["symbols_json"])
    data["results"] = _decode_snapshot_rows(row_records)
    return data


def load_strategy_bootstrap(
    strategy_title: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """Load both saved watchlist and latest snapshot in ONE DB session."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        wl_row = _execute(
            conn,
            is_pg,
            """
            SELECT source_filename, symbols_json, updated_at
            FROM user_watchlists
            WHERE user_id = ? AND strategy = ?
            """,
            (user_id, strategy_title),
        ).fetchone()
        meta = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM snapshots
            WHERE user_id = ? AND profile = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id, strategy_title),
        ).fetchone()
        row_records = (
            _execute(
                conn,
                is_pg,
                """
                SELECT symbol, company_name, current_price, rsi, ema10, ema20, alert, history_json, error
                FROM snapshot_rows
                WHERE snapshot_id = ?
                ORDER BY row_order ASC
                """,
                (int(meta["id"]),),
            ).fetchall()
            if meta is not None
            else []
        )

    watchlist = None
    if wl_row is not None:
        raw_items = json.loads(wl_row["symbols_json"])
        stocks = [
            StockInput(symbol=str(i["symbol"]), company_name=i.get("company_name"))
            for i in raw_items
            if i.get("symbol")
        ]
        watchlist = {
            "source_filename": wl_row["source_filename"],
            "stocks": stocks,
            "updated_at": wl_row["updated_at"],
        }

    snapshot = None
    if meta is not None:
        snapshot = dict(meta)
        snapshot["symbols"] = json.loads(meta["symbols_json"])
        snapshot["results"] = _decode_snapshot_rows(row_records)

    return watchlist, snapshot


def load_guru_bootstrap(
    scan_key: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """Load both saved watchlist and latest GURU/Fundamental snapshot in ONE DB session."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        wl_row = _execute(
            conn,
            is_pg,
            """
            SELECT source_filename, symbols_json, updated_at
            FROM user_watchlists
            WHERE user_id = ? AND strategy = ?
            """,
            (user_id, scan_key),
        ).fetchone()
        snap_row = _execute(
            conn,
            is_pg,
            """
            SELECT id, name, source_filename, created_at, stock_count, rows_json
            FROM fundamental_snapshots
            WHERE user_id = ? AND strategy = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id, scan_key),
        ).fetchone()

    watchlist = None
    if wl_row is not None:
        raw_items = json.loads(wl_row["symbols_json"])
        stocks = [
            StockInput(symbol=str(i["symbol"]), company_name=i.get("company_name"))
            for i in raw_items
            if i.get("symbol")
        ]
        watchlist = {
            "source_filename": wl_row["source_filename"],
            "stocks": stocks,
            "updated_at": wl_row["updated_at"],
        }

    latest = None
    if snap_row is not None:
        try:
            rows = json.loads(snap_row["rows_json"])
        except Exception:
            rows = []
        latest = {
            "id": int(snap_row["id"]),
            "name": snap_row["name"],
            "source_filename": snap_row["source_filename"],
            "created_at": snap_row["created_at"],
            "stock_count": int(snap_row["stock_count"]),
            "rows": rows,
        }

    return watchlist, latest


def delete_snapshot(
    snapshot_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Delete a saved snapshot and its child rows."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(conn, is_pg, "DELETE FROM snapshots WHERE id = ?", (snapshot_id,))


# ---------------------------------------------------------------------------
# Holdings BUY / SELL Persistence
# ---------------------------------------------------------------------------


def add_holding_buy(
    strategy: str,
    symbol: str,
    company_name: str,
    buy_price: float,
    buy_qty: float,
    buy_date: str,
    notes: str = "",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Insert a permanent BUY entry for a user's strategy portfolio."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("Symbol is required.")
    if buy_price <= 0:
        raise ValueError("Buy price must be greater than zero.")
    if buy_qty <= 0:
        raise ValueError("Buy quantity must be greater than zero.")

    init_db(db_path=db_path, db_url=db_url)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO holdings_buys (
                user_id, strategy, symbol, company_name, buy_price, buy_qty, buy_date, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                strategy,
                clean_symbol,
                (company_name or clean_symbol).strip(),
                float(buy_price),
                float(buy_qty),
                buy_date,
                notes.strip(),
                now_iso,
            ),
        )


def list_holding_buys(
    strategy: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """List BUY entries for a user and strategy along with sold and remaining quantities."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            """
            SELECT
                b.id,
                b.user_id,
                b.strategy,
                b.symbol,
                b.company_name,
                b.buy_price,
                b.buy_qty,
                b.buy_date,
                b.notes,
                b.created_at,
                COALESCE(SUM(s.sell_qty), 0.0) AS sold_qty,
                CASE
                    WHEN b.buy_qty - COALESCE(SUM(s.sell_qty), 0.0) > 0
                    THEN b.buy_qty - COALESCE(SUM(s.sell_qty), 0.0)
                    ELSE 0.0
                END AS remaining_qty
            FROM holdings_buys b
            LEFT JOIN holdings_sells s ON s.buy_id = b.id
            WHERE b.user_id = ? AND b.strategy = ?
            GROUP BY b.id, b.user_id, b.strategy, b.symbol, b.company_name,
                     b.buy_price, b.buy_qty, b.buy_date, b.notes, b.created_at
            ORDER BY b.buy_date DESC, b.id DESC
            """,
            (user_id, strategy),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# User Access Grants & OTP Challenge Persistence
# ---------------------------------------------------------------------------


def _decode_grant_row(row: object) -> dict[str, object]:
    d = dict(row)  # type: ignore[arg-type]
    try:
        pages = json.loads(str(d.get("allowed_pages_json") or "[]"))
        if not isinstance(pages, list):
            pages = []
    except Exception:
        pages = []
    d["allowed_pages"] = [str(p) for p in pages]
    d["is_admin"] = bool(d.get("is_admin"))
    d["is_active"] = bool(d.get("is_active"))
    d["duration_days"] = int(d.get("duration_days") or 0)
    return d


def upsert_access_grant(
    *,
    identifier: str,
    identifier_type: str,
    email: str | None,
    mobile: str | None,
    display_name: str,
    is_admin: bool,
    is_active: bool,
    duration_plan: str,
    duration_days: int,
    allowed_pages: list[str],
    starts_at: str,
    expires_at: str,
    granted_by: str,
    notes: str = "",
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Create or update an admin-managed user access grant by email/mobile identifier."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    pages_json = json.dumps(allowed_pages)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        existing = _execute(
            conn,
            is_pg,
            """
            SELECT id FROM user_access_grants
            WHERE identifier = ?
               OR (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND mobile = ?)
            ORDER BY id ASC LIMIT 1
            """,
            (identifier, email, email, mobile, mobile),
        ).fetchone()
        if existing is not None:
            gid = int(existing["id"])
            _execute(
                conn,
                is_pg,
                """
                UPDATE user_access_grants
                SET identifier = ?, identifier_type = ?, email = ?, mobile = ?,
                    display_name = ?, is_admin = ?, is_active = ?,
                    duration_plan = ?, duration_days = ?, allowed_pages_json = ?,
                    starts_at = ?, expires_at = ?, granted_by = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    identifier,
                    identifier_type,
                    email,
                    mobile,
                    display_name,
                    1 if is_admin else 0,
                    1 if is_active else 0,
                    duration_plan,
                    int(duration_days),
                    pages_json,
                    starts_at,
                    expires_at,
                    granted_by,
                    notes.strip(),
                    ts,
                    gid,
                ),
            )
            return gid

        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO user_access_grants (
                identifier, identifier_type, email, mobile, display_name,
                is_admin, is_active, duration_plan, duration_days, allowed_pages_json,
                starts_at, expires_at, granted_by, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identifier,
                identifier_type,
                email,
                mobile,
                display_name,
                1 if is_admin else 0,
                1 if is_active else 0,
                duration_plan,
                int(duration_days),
                pages_json,
                starts_at,
                expires_at,
                granted_by,
                notes.strip(),
                ts,
                ts,
            ),
        )


def find_access_grant(
    lookup: str,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Find an access grant matching identifier, email, or mobile."""
    clean = str(lookup or "").strip()
    if not clean:
        return None
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM user_access_grants
            WHERE identifier = ? OR email = ? OR mobile = ?
            ORDER BY id DESC LIMIT 1
            """,
            (clean, clean, clean),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def get_access_grant_by_id(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants WHERE id = ?",
            (grant_id,),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def list_access_grants(
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants ORDER BY updated_at DESC, id DESC",
        ).fetchall()
    return [_decode_grant_row(r) for r in rows]


def set_access_grant_active(
    grant_id: int,
    is_active: bool,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE user_access_grants SET is_active = ?, updated_at = ? WHERE id = ?",
            (1 if is_active else 0, ts, grant_id),
        )


def delete_access_grant(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(conn, is_pg, "DELETE FROM user_access_grants WHERE id = ?", (grant_id,))


def create_otp_challenge(
    *,
    identifier: str,
    channel: str,
    otp_hash: str,
    salt: str,
    expires_at: str,
    max_attempts: int = 5,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Invalidate older unconsumed challenges for identifier+channel and insert a new OTP challenge."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE identifier = ? AND channel = ? AND consumed = 0",
            (identifier, channel),
        )
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO otp_challenges (
                identifier, channel, otp_hash, salt, attempts, max_attempts,
                consumed, expires_at, created_at
            ) VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?)
            """,
            (identifier, channel, otp_hash, salt, int(max_attempts), expires_at, ts),
        )


def get_latest_otp_challenge(
    identifier: str,
    channel: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        if channel:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? AND channel = ? ORDER BY id DESC LIMIT 1",
                (identifier, channel),
            ).fetchone()
        else:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? ORDER BY id DESC LIMIT 1",
                (identifier,),
            ).fetchone()
    return dict(row) if row is not None else None


def increment_otp_attempts(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?",
            (challenge_id,),
        )


def consume_otp_challenge(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE id = ?",
            (challenge_id,),
        )


def add_holding_sell(
    buy_id: int,
    sell_price: float,
    sell_qty: float,
    sell_date: str,
    notes: str = "",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Record a SELL transaction against an existing BUY position."""
    if sell_price <= 0:
        raise ValueError("Sell price must be greater than zero.")
    if sell_qty <= 0:
        raise ValueError("Sell quantity must be greater than zero.")

    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        buy_row = _execute(
            conn,
            is_pg,
            """
            SELECT
                b.id, b.user_id, b.strategy, b.symbol, b.buy_qty,
                COALESCE(SUM(s.sell_qty), 0.0) AS sold_qty
            FROM holdings_buys b
            LEFT JOIN holdings_sells s ON s.buy_id = b.id
            WHERE b.id = ? AND b.user_id = ?
            GROUP BY b.id, b.user_id, b.strategy, b.symbol, b.buy_qty
            """,
            (buy_id, user_id),
        ).fetchone()
        if buy_row is None:
            raise ValueError(f"BUY position #{buy_id} does not exist.")

        remaining = float(buy_row["buy_qty"]) - float(buy_row["sold_qty"])
        if sell_qty > remaining + 1e-9:
            raise ValueError(
                f"Sell quantity ({sell_qty}) exceeds remaining quantity ({remaining:.4f})."
            )

        now_iso = datetime.now().isoformat(timespec="seconds")
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO holdings_sells (
                user_id, buy_id, strategy, symbol, sell_price, sell_qty, sell_date, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(buy_row["user_id"]),
                buy_id,
                str(buy_row["strategy"]),
                str(buy_row["symbol"]),
                float(sell_price),
                float(sell_qty),
                sell_date,
                notes.strip(),
                now_iso,
            ),
        )


def list_holding_sells(
    strategy: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """List SELL transactions for a user and strategy including booked profit & proceeds."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            """
            SELECT
                s.*,
                b.buy_price,
                b.buy_qty,
                b.buy_date,
                b.company_name,
                (s.sell_price - b.buy_price) * s.sell_qty AS booked_profit,
                (s.sell_price * s.sell_qty) AS sell_proceeds
            FROM holdings_sells s
            JOIN holdings_buys b ON b.id = s.buy_id
            WHERE s.user_id = ? AND s.strategy = ?
            ORDER BY s.sell_date DESC, s.id DESC
            """,
            (user_id, strategy),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# User Access Grants & OTP Challenge Persistence
# ---------------------------------------------------------------------------


def _decode_grant_row(row: object) -> dict[str, object]:
    d = dict(row)  # type: ignore[arg-type]
    try:
        pages = json.loads(str(d.get("allowed_pages_json") or "[]"))
        if not isinstance(pages, list):
            pages = []
    except Exception:
        pages = []
    d["allowed_pages"] = [str(p) for p in pages]
    d["is_admin"] = bool(d.get("is_admin"))
    d["is_active"] = bool(d.get("is_active"))
    d["duration_days"] = int(d.get("duration_days") or 0)
    return d


def upsert_access_grant(
    *,
    identifier: str,
    identifier_type: str,
    email: str | None,
    mobile: str | None,
    display_name: str,
    is_admin: bool,
    is_active: bool,
    duration_plan: str,
    duration_days: int,
    allowed_pages: list[str],
    starts_at: str,
    expires_at: str,
    granted_by: str,
    notes: str = "",
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Create or update an admin-managed user access grant by email/mobile identifier."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    pages_json = json.dumps(allowed_pages)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        existing = _execute(
            conn,
            is_pg,
            """
            SELECT id FROM user_access_grants
            WHERE identifier = ?
               OR (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND mobile = ?)
            ORDER BY id ASC LIMIT 1
            """,
            (identifier, email, email, mobile, mobile),
        ).fetchone()
        if existing is not None:
            gid = int(existing["id"])
            _execute(
                conn,
                is_pg,
                """
                UPDATE user_access_grants
                SET identifier = ?, identifier_type = ?, email = ?, mobile = ?,
                    display_name = ?, is_admin = ?, is_active = ?,
                    duration_plan = ?, duration_days = ?, allowed_pages_json = ?,
                    starts_at = ?, expires_at = ?, granted_by = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    identifier,
                    identifier_type,
                    email,
                    mobile,
                    display_name,
                    1 if is_admin else 0,
                    1 if is_active else 0,
                    duration_plan,
                    int(duration_days),
                    pages_json,
                    starts_at,
                    expires_at,
                    granted_by,
                    notes.strip(),
                    ts,
                    gid,
                ),
            )
            return gid

        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO user_access_grants (
                identifier, identifier_type, email, mobile, display_name,
                is_admin, is_active, duration_plan, duration_days, allowed_pages_json,
                starts_at, expires_at, granted_by, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identifier,
                identifier_type,
                email,
                mobile,
                display_name,
                1 if is_admin else 0,
                1 if is_active else 0,
                duration_plan,
                int(duration_days),
                pages_json,
                starts_at,
                expires_at,
                granted_by,
                notes.strip(),
                ts,
                ts,
            ),
        )


def find_access_grant(
    lookup: str,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Find an access grant matching identifier, email, or mobile."""
    clean = str(lookup or "").strip()
    if not clean:
        return None
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM user_access_grants
            WHERE identifier = ? OR email = ? OR mobile = ?
            ORDER BY id DESC LIMIT 1
            """,
            (clean, clean, clean),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def get_access_grant_by_id(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants WHERE id = ?",
            (grant_id,),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def list_access_grants(
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants ORDER BY updated_at DESC, id DESC",
        ).fetchall()
    return [_decode_grant_row(r) for r in rows]


def set_access_grant_active(
    grant_id: int,
    is_active: bool,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE user_access_grants SET is_active = ?, updated_at = ? WHERE id = ?",
            (1 if is_active else 0, ts, grant_id),
        )


def delete_access_grant(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(conn, is_pg, "DELETE FROM user_access_grants WHERE id = ?", (grant_id,))


def create_otp_challenge(
    *,
    identifier: str,
    channel: str,
    otp_hash: str,
    salt: str,
    expires_at: str,
    max_attempts: int = 5,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Invalidate older unconsumed challenges for identifier+channel and insert a new OTP challenge."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE identifier = ? AND channel = ? AND consumed = 0",
            (identifier, channel),
        )
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO otp_challenges (
                identifier, channel, otp_hash, salt, attempts, max_attempts,
                consumed, expires_at, created_at
            ) VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?)
            """,
            (identifier, channel, otp_hash, salt, int(max_attempts), expires_at, ts),
        )


def get_latest_otp_challenge(
    identifier: str,
    channel: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        if channel:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? AND channel = ? ORDER BY id DESC LIMIT 1",
                (identifier, channel),
            ).fetchone()
        else:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? ORDER BY id DESC LIMIT 1",
                (identifier,),
            ).fetchone()
    return dict(row) if row is not None else None


def increment_otp_attempts(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?",
            (challenge_id,),
        )


def consume_otp_challenge(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE id = ?",
            (challenge_id,),
        )


def add_holding_sell_fifo(
    strategy: str,
    symbol: str,
    sell_price: float,
    sell_qty: float,
    sell_date: str,
    notes: str = "",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[int]:
    """Allocate a SELL quantity FIFO across open BUY lots for the given symbol."""
    if sell_price <= 0:
        raise ValueError("Sell price must be greater than zero.")
    if sell_qty <= 0:
        raise ValueError("Sell quantity must be greater than zero.")

    clean_symbol = symbol.strip().upper()
    buys = [
        b
        for b in list_holding_buys(
            strategy=strategy, user_id=user_id, db_path=db_path, db_url=db_url
        )
        if str(b["symbol"]).upper() == clean_symbol and float(b["remaining_qty"]) > 1e-9
    ]
    buys.sort(key=lambda b: (str(b.get("buy_date") or ""), int(b["id"])))
    total_rem = sum(float(b["remaining_qty"]) for b in buys)
    if not buys or sell_qty > total_rem + 1e-6:
        raise ValueError(
            f"Sell quantity ({sell_qty:g}) exceeds total remaining quantity ({total_rem:g}) for {clean_symbol}."
        )

    remaining_to_sell = float(sell_qty)
    sell_ids: list[int] = []
    for lot in buys:
        if remaining_to_sell <= 1e-9:
            break
        take = min(float(lot["remaining_qty"]), remaining_to_sell)
        if take <= 1e-9:
            continue
        sid = add_holding_sell(
            buy_id=int(lot["id"]),
            sell_price=float(sell_price),
            sell_qty=round(take, 6),
            sell_date=sell_date,
            notes=notes,
            user_id=user_id,
            db_path=db_path,
            db_url=db_url,
        )
        sell_ids.append(sid)
        remaining_to_sell -= take
    return sell_ids


def update_holding_buy(
    buy_id: int,
    symbol: str,
    company_name: str,
    buy_price: float,
    buy_qty: float,
    buy_date: str,
    notes: str = "",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Update an existing BUY position while preserving SELL consistency."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("Symbol is required.")
    if buy_price <= 0:
        raise ValueError("Buy price must be greater than zero.")
    if buy_qty <= 0:
        raise ValueError("Buy quantity must be greater than zero.")

    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT b.id, COALESCE(SUM(s.sell_qty), 0.0) AS sold_qty
            FROM holdings_buys b
            LEFT JOIN holdings_sells s ON s.buy_id = b.id
            WHERE b.id = ? AND b.user_id = ?
            GROUP BY b.id
            """,
            (buy_id, user_id),
        ).fetchone()
        if row is None:
            raise ValueError(f"BUY position #{buy_id} does not exist.")
        sold_qty = float(row["sold_qty"] or 0.0)
        if buy_qty + 1e-9 < sold_qty:
            raise ValueError(
                f"Buy qty ({buy_qty:g}) cannot be less than already sold qty ({sold_qty:g})."
            )
        _execute(
            conn,
            is_pg,
            """
            UPDATE holdings_buys
            SET symbol = ?, company_name = ?, buy_price = ?, buy_qty = ?, buy_date = ?, notes = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean_symbol,
                (company_name or clean_symbol).strip(),
                float(buy_price),
                float(buy_qty),
                buy_date,
                notes.strip(),
                buy_id,
                user_id,
            ),
        )


def update_holding_sell(
    sell_id: int,
    sell_price: float,
    sell_qty: float,
    sell_date: str,
    notes: str = "",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Update an existing SELL transaction, validating against lot remaining capacity."""
    if sell_price <= 0:
        raise ValueError("Sell price must be greater than zero.")
    if sell_qty <= 0:
        raise ValueError("Sell quantity must be greater than zero.")

    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        cur = _execute(
            conn,
            is_pg,
            "SELECT id, buy_id, sell_qty FROM holdings_sells WHERE id = ? AND user_id = ?",
            (sell_id, user_id),
        ).fetchone()
        if cur is None:
            raise ValueError(f"SELL transaction #{sell_id} does not exist.")
        buy_id = int(cur["buy_id"])
        lot = _execute(
            conn,
            is_pg,
            """
            SELECT b.buy_qty, COALESCE(SUM(s.sell_qty), 0.0) AS other_sold
            FROM holdings_buys b
            LEFT JOIN holdings_sells s ON s.buy_id = b.id AND s.id <> ?
            WHERE b.id = ? AND b.user_id = ?
            GROUP BY b.id, b.buy_qty
            """,
            (sell_id, buy_id, user_id),
        ).fetchone()
        max_avail = float(lot["buy_qty"]) - float(lot["other_sold"] or 0.0) if lot else sell_qty
        if sell_qty > max_avail + 1e-9:
            raise ValueError(
                f"Sell quantity ({sell_qty:g}) exceeds available lot capacity ({max_avail:g})."
            )
        _execute(
            conn,
            is_pg,
            """
            UPDATE holdings_sells
            SET sell_price = ?, sell_qty = ?, sell_date = ?, notes = ?
            WHERE id = ? AND user_id = ?
            """,
            (float(sell_price), float(sell_qty), sell_date, notes.strip(), sell_id, user_id),
        )


def delete_holding_buy(
    buy_id: int,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Delete a BUY entry (and cascading SELL transactions)."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "DELETE FROM holdings_buys WHERE id = ? AND user_id = ?",
            (buy_id, user_id),
        )


def delete_holding_sell(
    sell_id: int,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Delete a single SELL transaction."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "DELETE FROM holdings_sells WHERE id = ? AND user_id = ?",
            (sell_id, user_id),
        )


def list_all_users_summary(
    db_path: Path | None = None, db_url: str | None = None
) -> list[dict[str, object]]:
    """Aggregate per-user counts of watchlists, snapshots, BUY entries, and SELL txns for Admin."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        watchlists = _execute(
            conn,
            is_pg,
            "SELECT user_id, COUNT(*) AS cnt FROM user_watchlists GROUP BY user_id",
        ).fetchall()
        snaps = _execute(
            conn,
            is_pg,
            "SELECT user_id, COUNT(*) AS cnt FROM snapshots GROUP BY user_id",
        ).fetchall()
        buys = _execute(
            conn,
            is_pg,
            "SELECT user_id, COUNT(*) AS cnt FROM holdings_buys GROUP BY user_id",
        ).fetchall()
        sells = _execute(
            conn,
            is_pg,
            "SELECT user_id, COUNT(*) AS cnt FROM holdings_sells GROUP BY user_id",
        ).fetchall()

    users: dict[str, dict[str, object]] = {}

    def _ensure(uid: str) -> dict[str, object]:
        if uid not in users:
            users[uid] = {
                "user_id": uid,
                "watchlists": 0,
                "snapshots": 0,
                "buy_rows": 0,
                "sell_txns": 0,
            }
        return users[uid]

    for row in watchlists:
        _ensure(str(row["user_id"]))["watchlists"] = int(row["cnt"])
    for row in snaps:
        _ensure(str(row["user_id"]))["snapshots"] = int(row["cnt"])
    for row in buys:
        _ensure(str(row["user_id"]))["buy_rows"] = int(row["cnt"])
    for row in sells:
        _ensure(str(row["user_id"]))["sell_txns"] = int(row["cnt"])

    return sorted(users.values(), key=lambda d: str(d["user_id"]))


# ---------------------------------------------------------------------------
# Fundamental Scanner Snapshots Persistence
# ---------------------------------------------------------------------------


def save_fundamental_scan(
    rows: list[dict[str, object]],
    strategy: str = "Fundamental Scanner",
    name: str | None = None,
    source_filename: str | None = None,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Persist Fundamental Scanner results for a user and return the snapshot id."""
    init_db(db_path=db_path, db_url=db_url)
    now_iso = datetime.now().isoformat(timespec="seconds")
    clean_name = (name or "").strip() or f"Fundamental Scan ({now_iso})"
    rows_json = json.dumps(rows, default=str)

    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        snap_id = _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO fundamental_snapshots
                (user_id, strategy, name, source_filename, created_at, stock_count, rows_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, strategy, clean_name, source_filename, now_iso, len(rows), rows_json),
        )
    return snap_id


def load_latest_fundamental_scan(
    strategy: str = "Fundamental Scanner",
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Load the most recent saved Fundamental Scanner snapshot for a user."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT id, name, source_filename, created_at, stock_count, rows_json
            FROM fundamental_snapshots
            WHERE user_id = ? AND strategy = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id, strategy),
        ).fetchone()
    if row is None:
        return None
    try:
        rows = json.loads(row["rows_json"])
    except Exception:
        rows = []
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "source_filename": row["source_filename"],
        "created_at": row["created_at"],
        "stock_count": int(row["stock_count"]),
        "rows": rows,
    }


def list_fundamental_scans(
    strategy: str = "Fundamental Scanner",
    user_id: str = DEFAULT_USER_ID,
    limit: int = 15,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """List saved strategy scan sessions for a user & strategy."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            """
            SELECT id, name, source_filename, created_at, stock_count
            FROM fundamental_snapshots
            WHERE user_id = ? AND strategy = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, strategy, limit),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# User Access Grants & OTP Challenge Persistence
# ---------------------------------------------------------------------------


def _decode_grant_row(row: object) -> dict[str, object]:
    d = dict(row)  # type: ignore[arg-type]
    try:
        pages = json.loads(str(d.get("allowed_pages_json") or "[]"))
        if not isinstance(pages, list):
            pages = []
    except Exception:
        pages = []
    d["allowed_pages"] = [str(p) for p in pages]
    d["is_admin"] = bool(d.get("is_admin"))
    d["is_active"] = bool(d.get("is_active"))
    d["duration_days"] = int(d.get("duration_days") or 0)
    return d


def upsert_access_grant(
    *,
    identifier: str,
    identifier_type: str,
    email: str | None,
    mobile: str | None,
    display_name: str,
    is_admin: bool,
    is_active: bool,
    duration_plan: str,
    duration_days: int,
    allowed_pages: list[str],
    starts_at: str,
    expires_at: str,
    granted_by: str,
    notes: str = "",
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Create or update an admin-managed user access grant by email/mobile identifier."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    pages_json = json.dumps(allowed_pages)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        existing = _execute(
            conn,
            is_pg,
            """
            SELECT id FROM user_access_grants
            WHERE identifier = ?
               OR (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND mobile = ?)
            ORDER BY id ASC LIMIT 1
            """,
            (identifier, email, email, mobile, mobile),
        ).fetchone()
        if existing is not None:
            gid = int(existing["id"])
            _execute(
                conn,
                is_pg,
                """
                UPDATE user_access_grants
                SET identifier = ?, identifier_type = ?, email = ?, mobile = ?,
                    display_name = ?, is_admin = ?, is_active = ?,
                    duration_plan = ?, duration_days = ?, allowed_pages_json = ?,
                    starts_at = ?, expires_at = ?, granted_by = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    identifier,
                    identifier_type,
                    email,
                    mobile,
                    display_name,
                    1 if is_admin else 0,
                    1 if is_active else 0,
                    duration_plan,
                    int(duration_days),
                    pages_json,
                    starts_at,
                    expires_at,
                    granted_by,
                    notes.strip(),
                    ts,
                    gid,
                ),
            )
            return gid

        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO user_access_grants (
                identifier, identifier_type, email, mobile, display_name,
                is_admin, is_active, duration_plan, duration_days, allowed_pages_json,
                starts_at, expires_at, granted_by, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identifier,
                identifier_type,
                email,
                mobile,
                display_name,
                1 if is_admin else 0,
                1 if is_active else 0,
                duration_plan,
                int(duration_days),
                pages_json,
                starts_at,
                expires_at,
                granted_by,
                notes.strip(),
                ts,
                ts,
            ),
        )


def find_access_grant(
    lookup: str,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Find an access grant matching identifier, email, or mobile."""
    clean = str(lookup or "").strip()
    if not clean:
        return None
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM user_access_grants
            WHERE identifier = ? OR email = ? OR mobile = ?
            ORDER BY id DESC LIMIT 1
            """,
            (clean, clean, clean),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def get_access_grant_by_id(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants WHERE id = ?",
            (grant_id,),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def list_access_grants(
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants ORDER BY updated_at DESC, id DESC",
        ).fetchall()
    return [_decode_grant_row(r) for r in rows]


def set_access_grant_active(
    grant_id: int,
    is_active: bool,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE user_access_grants SET is_active = ?, updated_at = ? WHERE id = ?",
            (1 if is_active else 0, ts, grant_id),
        )


def delete_access_grant(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(conn, is_pg, "DELETE FROM user_access_grants WHERE id = ?", (grant_id,))


def create_otp_challenge(
    *,
    identifier: str,
    channel: str,
    otp_hash: str,
    salt: str,
    expires_at: str,
    max_attempts: int = 5,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Invalidate older unconsumed challenges for identifier+channel and insert a new OTP challenge."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE identifier = ? AND channel = ? AND consumed = 0",
            (identifier, channel),
        )
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO otp_challenges (
                identifier, channel, otp_hash, salt, attempts, max_attempts,
                consumed, expires_at, created_at
            ) VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?)
            """,
            (identifier, channel, otp_hash, salt, int(max_attempts), expires_at, ts),
        )


def get_latest_otp_challenge(
    identifier: str,
    channel: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        if channel:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? AND channel = ? ORDER BY id DESC LIMIT 1",
                (identifier, channel),
            ).fetchone()
        else:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? ORDER BY id DESC LIMIT 1",
                (identifier,),
            ).fetchone()
    return dict(row) if row is not None else None


def increment_otp_attempts(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?",
            (challenge_id,),
        )


def consume_otp_challenge(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE id = ?",
            (challenge_id,),
        )


def load_fundamental_scan_by_id(
    scan_id: int,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Load one saved strategy scan session by ID."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT id, name, source_filename, created_at, stock_count, rows_json
            FROM fundamental_snapshots
            WHERE id = ? AND user_id = ?
            """,
            (scan_id, user_id),
        ).fetchone()
    if row is None:
        return None
    try:
        rows = json.loads(row["rows_json"])
    except Exception:
        rows = []
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "source_filename": row["source_filename"],
        "created_at": row["created_at"],
        "stock_count": int(row["stock_count"]),
        "rows": rows,
    }


def delete_fundamental_scan(
    scan_id: int,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Delete a saved strategy scan session."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "DELETE FROM fundamental_snapshots WHERE id = ? AND user_id = ?",
            (scan_id, user_id),
        )


def save_user_plan(
    plan_key: str,
    data: dict[str, object],
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Save or update a per-user strategy configuration/plan (e.g. Tension-Free plan)."""
    init_db(db_path=db_path, db_url=db_url)
    now_iso = datetime.now().isoformat(timespec="seconds")
    payload = json.dumps(data, default=str)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            """
            INSERT INTO user_plans (user_id, plan_key, data_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, plan_key) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (user_id, plan_key, payload, now_iso),
        )


def load_user_plan(
    plan_key: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Load a per-user saved plan JSON dictionary, or None."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            "SELECT data_json FROM user_plans WHERE user_id = ? AND plan_key = ?",
            (user_id, plan_key),
        ).fetchone()
    if row is None:
        return None
    try:
        parsed = json.loads(row["data_json"])
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def delete_user_plan(
    plan_key: str,
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    """Delete a saved user plan."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "DELETE FROM user_plans WHERE user_id = ? AND plan_key = ?",
            (user_id, plan_key),
        )


def list_all_holding_buys_for_user(
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """List ALL BUY positions across all strategies/assets for one user."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        buys = _execute(
            conn,
            is_pg,
            """
            SELECT id, strategy, symbol, company_name, buy_price, buy_qty, buy_date, notes, created_at
            FROM holdings_buys
            WHERE user_id = ?
            ORDER BY buy_date DESC, id DESC
            """,
            (user_id,),
        ).fetchall()
        sells = _execute(
            conn,
            is_pg,
            """
            SELECT buy_id, SUM(sell_qty) AS sold_qty
            FROM holdings_sells
            WHERE user_id = ?
            GROUP BY buy_id
            """,
            (user_id,),
        ).fetchall()
    sold_by_buy = {int(s["buy_id"]): float(s["sold_qty"] or 0.0) for s in sells}
    enriched = []
    for row in buys:
        item = dict(row)
        buy_id = int(item["id"])
        sold_qty = sold_by_buy.get(buy_id, 0.0)
        rem_qty = max(float(item["buy_qty"]) - sold_qty, 0.0)
        item["sold_qty"] = round(sold_qty, 4)
        item["remaining_qty"] = round(rem_qty, 4)
        enriched.append(item)
    return enriched


def list_all_holding_sells_for_user(
    user_id: str = DEFAULT_USER_ID,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    """List ALL SELL transactions across all strategies/assets for one user."""
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            """
            SELECT s.id, s.buy_id, s.strategy, s.symbol, s.sell_price, s.sell_qty,
                   s.sell_date, s.notes, s.created_at,
                   b.buy_price, b.company_name,
                   ((s.sell_price - b.buy_price) * s.sell_qty) AS booked_profit,
                   (s.sell_price * s.sell_qty) AS sell_proceeds
            FROM holdings_sells s
            LEFT JOIN holdings_buys b ON b.id = s.buy_id
            WHERE s.user_id = ?
            ORDER BY s.sell_date DESC, s.id DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# User Access Grants & OTP Challenge Persistence
# ---------------------------------------------------------------------------


def _decode_grant_row(row: object) -> dict[str, object]:
    d = dict(row)  # type: ignore[arg-type]
    try:
        pages = json.loads(str(d.get("allowed_pages_json") or "[]"))
        if not isinstance(pages, list):
            pages = []
    except Exception:
        pages = []
    d["allowed_pages"] = [str(p) for p in pages]
    d["is_admin"] = bool(d.get("is_admin"))
    d["is_active"] = bool(d.get("is_active"))
    d["duration_days"] = int(d.get("duration_days") or 0)
    return d


def upsert_access_grant(
    *,
    identifier: str,
    identifier_type: str,
    email: str | None,
    mobile: str | None,
    display_name: str,
    is_admin: bool,
    is_active: bool,
    duration_plan: str,
    duration_days: int,
    allowed_pages: list[str],
    starts_at: str,
    expires_at: str,
    granted_by: str,
    notes: str = "",
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Create or update an admin-managed user access grant by email/mobile identifier."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    pages_json = json.dumps(allowed_pages)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        existing = _execute(
            conn,
            is_pg,
            """
            SELECT id FROM user_access_grants
            WHERE identifier = ?
               OR (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND mobile = ?)
            ORDER BY id ASC LIMIT 1
            """,
            (identifier, email, email, mobile, mobile),
        ).fetchone()
        if existing is not None:
            gid = int(existing["id"])
            _execute(
                conn,
                is_pg,
                """
                UPDATE user_access_grants
                SET identifier = ?, identifier_type = ?, email = ?, mobile = ?,
                    display_name = ?, is_admin = ?, is_active = ?,
                    duration_plan = ?, duration_days = ?, allowed_pages_json = ?,
                    starts_at = ?, expires_at = ?, granted_by = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    identifier,
                    identifier_type,
                    email,
                    mobile,
                    display_name,
                    1 if is_admin else 0,
                    1 if is_active else 0,
                    duration_plan,
                    int(duration_days),
                    pages_json,
                    starts_at,
                    expires_at,
                    granted_by,
                    notes.strip(),
                    ts,
                    gid,
                ),
            )
            return gid

        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO user_access_grants (
                identifier, identifier_type, email, mobile, display_name,
                is_admin, is_active, duration_plan, duration_days, allowed_pages_json,
                starts_at, expires_at, granted_by, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identifier,
                identifier_type,
                email,
                mobile,
                display_name,
                1 if is_admin else 0,
                1 if is_active else 0,
                duration_plan,
                int(duration_days),
                pages_json,
                starts_at,
                expires_at,
                granted_by,
                notes.strip(),
                ts,
                ts,
            ),
        )


def find_access_grant(
    lookup: str,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    """Find an access grant matching identifier, email, or mobile."""
    clean = str(lookup or "").strip()
    if not clean:
        return None
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            """
            SELECT * FROM user_access_grants
            WHERE identifier = ? OR email = ? OR mobile = ?
            ORDER BY id DESC LIMIT 1
            """,
            (clean, clean, clean),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def get_access_grant_by_id(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        row = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants WHERE id = ?",
            (grant_id,),
        ).fetchone()
    return _decode_grant_row(row) if row is not None else None


def list_access_grants(
    db_path: Path | None = None,
    db_url: str | None = None,
) -> list[dict[str, object]]:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        rows = _execute(
            conn,
            is_pg,
            "SELECT * FROM user_access_grants ORDER BY updated_at DESC, id DESC",
        ).fetchall()
    return [_decode_grant_row(r) for r in rows]


def set_access_grant_active(
    grant_id: int,
    is_active: bool,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE user_access_grants SET is_active = ?, updated_at = ? WHERE id = ?",
            (1 if is_active else 0, ts, grant_id),
        )


def delete_access_grant(
    grant_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(conn, is_pg, "DELETE FROM user_access_grants WHERE id = ?", (grant_id,))


def create_otp_challenge(
    *,
    identifier: str,
    channel: str,
    otp_hash: str,
    salt: str,
    expires_at: str,
    max_attempts: int = 5,
    now_iso: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> int:
    """Invalidate older unconsumed challenges for identifier+channel and insert a new OTP challenge."""
    init_db(db_path=db_path, db_url=db_url)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE identifier = ? AND channel = ? AND consumed = 0",
            (identifier, channel),
        )
        return _insert_returning_id(
            conn,
            is_pg,
            """
            INSERT INTO otp_challenges (
                identifier, channel, otp_hash, salt, attempts, max_attempts,
                consumed, expires_at, created_at
            ) VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?)
            """,
            (identifier, channel, otp_hash, salt, int(max_attempts), expires_at, ts),
        )


def get_latest_otp_challenge(
    identifier: str,
    channel: str | None = None,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> dict[str, object] | None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        if channel:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? AND channel = ? ORDER BY id DESC LIMIT 1",
                (identifier, channel),
            ).fetchone()
        else:
            row = _execute(
                conn,
                is_pg,
                "SELECT * FROM otp_challenges WHERE identifier = ? ORDER BY id DESC LIMIT 1",
                (identifier,),
            ).fetchone()
    return dict(row) if row is not None else None


def increment_otp_attempts(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = ?",
            (challenge_id,),
        )


def consume_otp_challenge(
    challenge_id: int,
    db_path: Path | None = None,
    db_url: str | None = None,
) -> None:
    init_db(db_path=db_path, db_url=db_url)
    with _db_session(db_path=db_path, db_url=db_url) as (conn, is_pg):
        _execute(
            conn,
            is_pg,
            "UPDATE otp_challenges SET consumed = 1 WHERE id = ?",
            (challenge_id,),
        )
