"""Official NSE MCP (https://mcp.nseindia.in/bhavcopy/cm/mcp) and NSE Quote API client.

Provides:
1. Official NSE MCP session-serialized helpers (`get_bulk_quote`, `get_stock_history`,
   `get_corporate_actions`) with corporate-action split/bonus adjustment and unlisted
   split repair.
2. Official NSE `GetQuoteApi` 52-week high/low, live/last price, and company name
   from `www.nseindia.in` / `www.nseindia.com`.

Never falls back to non-NSE sources (no Yahoo Finance).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import math
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional
from urllib.parse import quote

import pandas as pd
from curl_cffi import requests as cffi_requests

from nifty_rsi.price_adjust import (
    adjust_factor,
    adjusted_extremes,
    parse_actions,
    repair_unadjusted,
)

logging.getLogger("mcp.client.streamable_http").setLevel(logging.ERROR)

BHAV_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
LAST_ERROR = ""
_MCP_LOCK = threading.Lock()  # NSE MCP server rejects overlapping sessions from one client

_IST = timezone(timedelta(hours=5, minutes=30))
_BULK_CHUNK = 50
_CONCURRENCY = 10
_TIMEOUT_S = 240.0

_BASES = ("www.nseindia.in", "www.nseindia.com")
_SERIES = ("EQ", "BE", "BZ", "SM", "ST")
_SERIES_REIT = ("RR", "IV", "IL")
_QUOTE_HDR = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
_quote_local = threading.local()


def _note(exc: BaseException) -> None:
    """Remember the root cause of the first failure (unwraps ExceptionGroups)."""
    global LAST_ERROR
    if LAST_ERROR:
        return
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    LAST_ERROR = f"{type(exc).__name__}: {str(exc)[:300]}"


def _f(v) -> Optional[float]:
    try:
        x = float(str(v).replace(",", ""))
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _iso(v) -> Optional[str]:
    if not v:
        return None
    s = str(v).strip().split(" ")[0]
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    try:
        return str(pd.to_datetime(v).date())
    except Exception:
        return None


def today_ist() -> date:
    """Today's date in IST."""
    return datetime.now(_IST).date()


@asynccontextmanager
async def _open_session(url: str):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def _call(session, tool: str, args: dict) -> dict:
    for attempt in range(4):
        try:
            res = await session.call_tool(tool, args)
            break
        except Exception:
            if attempt == 3:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    text = "".join(getattr(c, "text", "") or "" for c in res.content)
    if res.is_error:
        raise RuntimeError(text[:200] or "tool error")
    out = json.loads(text)
    if not isinstance(out, dict) or out.get("error"):
        raise RuntimeError(str((out or {}).get("error"))[:200])
    return out


async def _bulk_quotes(session, symbols: List[str]) -> Dict[str, dict]:
    quotes: Dict[str, dict] = {}
    for i in range(0, len(symbols), _BULK_CHUNK):
        chunk = symbols[i : i + _BULK_CHUNK]
        try:
            out = await _call(session, "get_bulk_quote", {"symbols": chunk})
        except Exception as exc:
            _note(exc)
            continue
        for q in out.get("quotes") or []:
            if isinstance(q, dict) and q.get("symbol") and not q.get("error"):
                quotes[str(q["symbol"]).upper()] = q
    return quotes


def rows_to_ohlc(rows: List[dict]) -> pd.DataFrame:
    """Convert MCP history rows to oldest-first OHLCV DataFrame indexed by Timestamp."""
    recs = []
    for r in rows or []:
        d = _iso(r.get("date"))
        o, h, lo, c = (_f(r.get(k)) for k in ("open", "high", "low", "close"))
        if d and None not in (o, h, lo, c):
            recs.append(
                {
                    "Date": pd.Timestamp(d),
                    "Open": o,
                    "High": h,
                    "Low": lo,
                    "Close": c,
                    "Volume": _f(r.get("volume")) or 0.0,
                }
            )
    if not recs:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    df = pd.DataFrame(recs).drop_duplicates("Date", keep="last").set_index("Date").sort_index()
    return repair_unadjusted(df)[0]


async def _quotes_run(symbols: List[str]) -> Dict[str, dict]:
    async with _open_session(BHAV_URL) as session:
        return await _bulk_quotes(session, symbols)


def fetch_last_session_quotes(symbols: Iterable[str], timeout: float = 60.0) -> Dict[str, dict]:
    """{SYMBOL: official OHLCV quote of the latest completed NSE session}. Never raises."""
    global LAST_ERROR
    LAST_ERROR = ""
    syms = list(dict.fromkeys(str(x).strip().upper() for x in symbols if x))
    box: Dict[str, dict] = {}
    if not syms:
        return box

    def _worker():
        try:
            box.update(asyncio.run(asyncio.wait_for(_quotes_run(syms), timeout)))
        except BaseException as exc:
            _note(exc)

    with _MCP_LOCK:
        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        t.join(timeout + 10)
    return dict(box)


async def _history_for_symbol(session, sem, sym: str, end: date, since: date, max_chunks: int):
    async with sem:
        rows: List[dict] = []
        cur_end = end.isoformat()

        async def _first_chunk():
            return await _call(
                session, "get_stock_history", {"symbol": sym, "months": 3, "endDate": cur_end}
            )

        async def _corp_actions():
            try:
                ca = await _call(
                    session,
                    "get_corporate_actions",
                    {"symbol": sym, "fromDate": since.isoformat(), "toDate": end.isoformat()},
                )
                return parse_actions(ca.get("actions"))
            except Exception as exc:
                _note(exc)
                return []

        first_res, actions = await asyncio.gather(
            _first_chunk(),
            _corp_actions(),
            return_exceptions=True,
        )
        if isinstance(first_res, BaseException):
            _note(first_res)
            return sym, None, []
        if isinstance(actions, BaseException):
            actions = []

        data = first_res.get("data") or []
        rows.extend(data)
        earliest = min((str(r.get("date")) for r in data), default=None)
        nxt = first_res.get("next_end_date")
        cur_end = nxt or ""

        for _ in range(1, max_chunks):
            if not cur_end or not earliest or earliest <= since.isoformat():
                break
            try:
                h = await _call(
                    session, "get_stock_history", {"symbol": sym, "months": 3, "endDate": cur_end}
                )
            except Exception:
                break
            data = h.get("data") or []
            rows.extend(data)
            earliest = min((str(r.get("date")) for r in data), default=None)
            cur_end = h.get("next_end_date") or ""

        if actions:
            adj = []
            for r in rows:
                d = _iso(r.get("date"))
                f = adjust_factor(date.fromisoformat(d), actions) if d else 1.0
                adj.append(
                    {
                        **r,
                        **{
                            k: (_f(r.get(k)) * f if _f(r.get(k)) is not None else None)
                            for k in ("open", "high", "low", "close")
                        },
                    }
                )
            rows = adj
        return sym, rows, actions


async def _history_run(
    symbols: List[str], end: date, days: int, concurrency: int
) -> Dict[str, List[dict]]:
    since = end - timedelta(days=days)
    chunks = max(1, days // 80 + 2)
    async with _open_session(BHAV_URL) as session:
        sem = asyncio.Semaphore(concurrency)
        triples = await asyncio.gather(
            *[_history_for_symbol(session, sem, s, end, since, chunks) for s in symbols]
        )
    return {sym: rows for sym, rows, _ in triples if rows}


def fetch_history_ohlc(
    symbols: Iterable[str],
    end: Optional[date] = None,
    days: int = 365,
    concurrency: int = _CONCURRENCY,
    timeout: float = _TIMEOUT_S,
) -> Dict[str, pd.DataFrame]:
    """{SYMBOL: DataFrame(Open, High, Low, Close, Volume)} of split/bonus-adjusted daily NSE candles."""
    global LAST_ERROR
    LAST_ERROR = ""
    syms = list(dict.fromkeys(str(x).strip().upper() for x in symbols if x))
    end = end or today_ist()
    box: Dict[str, List[dict]] = {}
    if not syms:
        return {}

    def _worker():
        try:
            box.update(
                asyncio.run(asyncio.wait_for(_history_run(syms, end, days, concurrency), timeout))
            )
        except BaseException as exc:
            _note(exc)

    with _MCP_LOCK:
        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        t.join(timeout + 10)

    out: Dict[str, pd.DataFrame] = {}
    for sym, rows in dict(box).items():
        df = rows_to_ohlc(rows)
        if not df.empty:
            out[sym] = df
    return out


async def _technical_bundle_run(
    symbols: List[str], end: date, days: int, concurrency: int
) -> tuple[Dict[str, dict], Dict[str, tuple[List[dict], list]]]:
    since = end - timedelta(days=days)
    chunks = max(1, days // 80 + 2)
    async with _open_session(BHAV_URL) as session:
        quotes = await _bulk_quotes(session, symbols)
        sem = asyncio.Semaphore(concurrency)
        triples = await asyncio.gather(
            *[_history_for_symbol(session, sem, s, end, since, chunks) for s in symbols]
        )
    hist_map = {sym: (rows, actions) for sym, rows, actions in triples if rows}
    return quotes, hist_map


def fetch_technical_bundle(
    symbols: Iterable[str],
    end: Optional[date] = None,
    days: int = 365,
    concurrency: int = _CONCURRENCY,
    timeout: float = _TIMEOUT_S,
) -> Dict[str, dict]:
    """Fetch quotes and adjusted daily OHLCV history in ONE MCP session per batch.

    Returns `{SYMBOL: {"quote": dict|None, "df": DataFrame, "actions": list, "week52": dict|None}}`.
    Never raises; symbols that fail are omitted cleanly.
    """
    global LAST_ERROR
    LAST_ERROR = ""
    syms = list(dict.fromkeys(str(x).strip().upper() for x in symbols if x))
    end = end or today_ist()
    if not syms:
        return {}

    quotes_box: Dict[str, dict] = {}
    hist_box: Dict[str, tuple[List[dict], list]] = {}

    def _worker():
        try:
            quotes, hist = asyncio.run(
                asyncio.wait_for(_technical_bundle_run(syms, end, days, concurrency), timeout)
            )
            quotes_box.update(quotes)
            hist_box.update(hist)
        except BaseException as exc:
            _note(exc)

    with _MCP_LOCK:
        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        t.join(timeout + 10)

    out: Dict[str, dict] = {}
    for sym in syms:
        pair = hist_box.get(sym)
        if not pair:
            continue
        rows, actions = pair
        df = rows_to_ohlc(rows)
        if df.empty:
            continue
        # Note: `rows` in `_history_for_symbol` were already adjusted for `actions`,
        # so compute adjusted_extremes using actions=[] to avoid double adjustment.
        week52 = adjusted_extremes(rows, [], latest=df.index[-1].date())
        out[sym] = {
            "quote": quotes_box.get(sym),
            "df": df,
            "actions": actions,
            "week52": week52,
        }
    return out


# ── Official NSE Quote API (52-week high/low, live price, company name) ─────────────────────


_quote_lock = threading.Lock()
_WARMED_COOKIES: Dict[str, dict] = {}


def _quote_session(base: str) -> cffi_requests.Session:
    cache = getattr(_quote_local, "sessions", None)
    if cache is None:
        cache = _quote_local.sessions = {}
    s = cache.get(base)
    if s is None:
        s = cffi_requests.Session(impersonate="chrome")
        cookies = _WARMED_COOKIES.get(base)
        if cookies is None:
            with _quote_lock:
                cookies = _WARMED_COOKIES.get(base)
                if cookies is None:
                    try:
                        s.get(f"https://{base}", headers=_QUOTE_HDR, timeout=6)
                        cookies = dict(s.cookies.get_dict())
                    except Exception:
                        cookies = {}
                    _WARMED_COOKIES[base] = cookies
        if cookies:
            try:
                s.cookies.update(cookies)
            except Exception:
                pass
        cache[base] = s
    return s


def fetch_one_official_quote(symbol: str, series_list=None) -> Optional[dict]:
    """Official NSE `GetQuoteApi` snapshot for one symbol, or None when unavailable."""
    sym = symbol.strip().upper()
    if not sym:
        return None
    for base in _BASES:
        s = _quote_session(base)
        for series in series_list or _SERIES:
            try:
                r = s.get(
                    f"https://{base}/api/NextApi/apiClient/GetQuoteApi"
                    f"?functionName=getSymbolData&marketType=N&series={series}&symbol={quote(sym, safe='')}",
                    headers={**_QUOTE_HDR, "Referer": f"https://{base}/"},
                    timeout=8,
                )
                if r.status_code in (401, 403):
                    break
                if r.status_code != 200:
                    continue
                eq = (r.json().get("equityResponse") or [{}])[0]
                pi = eq.get("priceInfo") or {}
                meta = eq.get("metaData") or {}
                hi, lo = _f(pi.get("yearHigh")), _f(pi.get("yearLow"))
                hd, ld = _iso(pi.get("yearHightDt")), _iso(pi.get("yearLowDt"))
                last_price = _f(pi.get("lastPrice")) or _f(pi.get("close"))
                prev_close = _f(pi.get("previousClose"))
                p_change = _f(pi.get("pChange"))
                company_name = str(meta.get("companyName") or "").strip() or None
                if hi or lo or last_price:
                    return {
                        "week52_high": round(hi, 2) if hi else None,
                        "week52_high_date": hd,
                        "week52_low": round(lo, 2) if lo else None,
                        "week52_low_date": ld,
                        "current_price": round(last_price, 2) if last_price else None,
                        "prev_close": round(prev_close, 2) if prev_close else None,
                        "pct_change": round(p_change, 2) if p_change is not None else None,
                        "trade_date": _iso(eq.get("lastUpdateTime")),
                        "company_name": company_name,
                    }
            except Exception:
                continue
    return None


def fetch_official_52w(
    symbols: Iterable[str],
    workers: int = 12,
    pauses: tuple[int, ...] = (0, 1),
) -> Dict[str, dict]:
    """{SYMBOL: official NSE quote dict} for every symbol NSE could answer. Never raises."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if s))
    out: Dict[str, dict] = {}
    if not syms:
        return out
    for pause in pauses:
        todo = [s for s in syms if s not in out]
        if not todo:
            break
        if pause:
            time.sleep(pause)
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(todo))) as ex:
                for sym, res in zip(todo, ex.map(fetch_one_official_quote, todo)):
                    if res:
                        out[sym] = res
        except Exception:
            pass
    return out


def fetch_official_52w_reit(
    symbols: Iterable[str],
    workers: int = 4,
    pauses: tuple[int, ...] = (0, 2),
) -> Dict[str, dict]:
    """{SYMBOL: official NSE quote dict} for REIT / InvIT symbols using RR/IV/IL series."""
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if s))
    out: Dict[str, dict] = {}
    if not syms:
        return out
    for pause in pauses:
        todo = [s for s in syms if s not in out]
        if not todo:
            break
        if pause:
            time.sleep(pause)
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(todo))) as ex:
                for sym, res in zip(
                    todo, ex.map(lambda s: fetch_one_official_quote(s, _SERIES_REIT), todo)
                ):
                    if res:
                        out[sym] = res
        except Exception:
            pass
    return out


def fetch_nse_etf_live() -> dict:
    """Fetch live NSE ETF market watch table from official NSE `/api/etf` endpoint."""
    for base in _BASES:
        try:
            s = _quote_session(base)
            r = s.get(
                f"https://{base}/api/etf",
                headers={**_QUOTE_HDR, "Referer": f"https://{base}/market-data/exchange-traded-funds-etf"},
                timeout=12,
            )
            if r.status_code == 200:
                payload = r.json()
                rows = payload.get("data") or []
                if rows:
                    return {"rows": rows, "timestamp": payload.get("timestamp"), "error": None}
        except Exception:
            continue
    return {"rows": [], "timestamp": None, "error": "Unable to reach NSE ETF live feed."}


def _fetch_charting_ohlcv_one(
    symbol: str,
    end: date,
    days: int = 460,
) -> tuple[pd.DataFrame, Optional[str]]:
    """Fetch corporate-action-adjusted daily OHLCV bars from NSE charting.nseindia.in with retries."""
    import base64

    sym = symbol.strip().upper()
    hdr = {
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://charting.nseindia.in/",
    }
    end_dt = datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=_IST)
    from_ts = int((end_dt - timedelta(days=days)).timestamp())
    to_ts = int(end_dt.timestamp())

    for attempt in range(3):
        if attempt > 0:
            time.sleep(0.4 * attempt)
        sess = cffi_requests.Session(impersonate="chrome")
        try:
            meta = sess.get(
                "https://charting.nseindia.in/v1/exchanges/symbolsDynamic",
                params={"symbol": sym, "segment": "EQ"},
                headers=hdr,
                timeout=12,
            )
            if meta.status_code != 200:
                continue
            items = (meta.json() or {}).get("data") or []
            entry = None
            eq_target = f"{sym}-EQ"
            for it in items:
                if str(it.get("symbol", "")).upper() == eq_target:
                    entry = it
                    break
            if entry is None:
                for it in items:
                    if str(it.get("symbol", "")).upper().split("-", 1)[0] == sym:
                        entry = it
                        break
            if entry is None:
                return pd.DataFrame(), None

            scripcode = str(entry.get("scripcode") or "").strip()
            chart_sym = str(entry.get("symbol") or eq_target).strip()
            sym_type = str(entry.get("type") or "Equity").strip()
            company_name = str(entry.get("description") or "").strip() or None

            token = base64.b64encode(f"{scripcode}-{datetime.now(_IST).strftime('%d%m%Y')}".encode()).decode("ascii")
            hist = sess.get(
                "https://charting.nseindia.in/v1/charts/symbolHistoricalData",
                params={
                    "token": token,
                    "fromDate": from_ts,
                    "toDate": to_ts,
                    "symbol": chart_sym,
                    "symbolType": sym_type,
                    "chartType": "D",
                    "timeInterval": 1,
                },
                headers=hdr,
                timeout=16,
            )
            if hist.status_code != 200:
                continue
            raw = (hist.json() or {}).get("data")
            recs = []
            if isinstance(raw, dict) and "t" in raw:
                ts_l = raw.get("t") or []
                o_l = raw.get("o") or raw.get("c") or []
                h_l = raw.get("h") or raw.get("c") or []
                l_l = raw.get("l") or raw.get("c") or []
                c_l = raw.get("c") or []
                v_l = raw.get("v") or [0.0] * len(c_l)
                for ts, o, h, lo, c, v in zip(ts_l, o_l, h_l, l_l, c_l, v_l):
                    if ts is not None and c is not None:
                        d_str = datetime.fromtimestamp(float(ts), tz=_IST).date().isoformat()
                        c_f = _f(c)
                        if c_f:
                            recs.append(
                                {
                                    "Date": pd.Timestamp(d_str),
                                    "Open": _f(o) or c_f,
                                    "High": _f(h) or c_f,
                                    "Low": _f(lo) or c_f,
                                    "Close": c_f,
                                    "Volume": _f(v) or 0.0,
                                }
                            )
            elif isinstance(raw, list):
                for bar in raw:
                    if isinstance(bar, dict) and bar.get("time") is not None and bar.get("close") is not None:
                        d_str = datetime.fromtimestamp(float(bar["time"]) / 1000.0, tz=_IST).date().isoformat()
                        c_f = _f(bar.get("close"))
                        if c_f:
                            recs.append(
                                {
                                    "Date": pd.Timestamp(d_str),
                                    "Open": _f(bar.get("open")) or c_f,
                                    "High": _f(bar.get("high")) or c_f,
                                    "Low": _f(bar.get("low")) or c_f,
                                    "Close": c_f,
                                    "Volume": _f(bar.get("volume")) or 0.0,
                                }
                            )
            if not recs:
                continue
            df = pd.DataFrame(recs).drop_duplicates("Date", keep="last").set_index("Date").sort_index()
            return repair_unadjusted(df)[0], company_name
        except Exception:
            continue
        finally:
            try:
                sess.close()
            except Exception:
                pass
    return pd.DataFrame(), None


def fetch_multi_ohlcv(
    symbols: Iterable[str],
    end: Optional[date] = None,
    days: int = 460,
    max_workers: int = 8,
) -> Dict[str, dict]:
    """Fetch official NSE OHLCV history + quote + company names for any strategy lookback.

    Uses official NSE MCP first in clean 50-symbol chunks for <=750 calendar days, then retries
    any missing or short-history symbols against NSE Charting API + MCP quotes so all symbols
    resolve reliably without timeouts. Never uses Yahoo Finance.
    """
    syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
    if not syms:
        return {}
    end = end or today_ist()
    out: Dict[str, dict] = {}
    quotes_cache: Dict[str, dict] = {}

    if days <= 750:
        for i in range(0, len(syms), _BULK_CHUNK):
            chunk = syms[i : i + _BULK_CHUNK]
            bundle = fetch_technical_bundle(chunk, end=end, days=days)
            for sym, item in bundle.items():
                out[sym] = {
                    "df": item["df"],
                    "quote": item.get("quote"),
                    "actions": item.get("actions") or [],
                    "week52": item.get("week52"),
                    "company_name": None,
                    "source": "NSE MCP",
                }
        # Retry any symbols skipped if an MCP chunk hit a transient disconnect before Charting fallback
        missing_mcp = [s for s in syms if s not in out]
        if missing_mcp:
            time.sleep(1.0)
            for i in range(0, len(missing_mcp), _BULK_CHUNK):
                chunk = missing_mcp[i : i + _BULK_CHUNK]
                bundle = fetch_technical_bundle(chunk, end=end, days=days)
                for sym, item in bundle.items():
                    out[sym] = {
                        "df": item["df"],
                        "quote": item.get("quote"),
                        "actions": item.get("actions") or [],
                        "week52": item.get("week52"),
                        "company_name": None,
                        "source": "NSE MCP",
                    }
        # Fallback if a symbol is still missing OR has fewer than 200 bars on a multi-quarter lookback
        min_bars_expected = 200 if days >= 450 else 0
        fallback_syms = [
            s for s in syms if s not in out or (min_bars_expected and len(out[s]["df"]) < min_bars_expected)
        ]
    else:
        fallback_syms = syms

    if fallback_syms:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(max_workers + 1, len(fallback_syms) + 1)
        ) as ex:
            fut_quotes = (
                ex.submit(fetch_last_session_quotes, fallback_syms)
                if days > 750
                else None
            )
            fut_map = {ex.submit(_fetch_charting_ohlcv_one, sym, end, days): sym for sym in fallback_syms}
            if fut_quotes is not None:
                try:
                    quotes_cache = fut_quotes.result() or {}
                except Exception:
                    quotes_cache = {}
            for fut in concurrent.futures.as_completed(fut_map):
                sym = fut_map[fut]
                try:
                    df, cname = fut.result()
                except Exception:
                    df, cname = pd.DataFrame(), None
                existing = out.get(sym)
                if not df.empty and (existing is None or len(df) > len(existing["df"])):
                    q = (existing.get("quote") if existing else None) or quotes_cache.get(sym)
                    out[sym] = {
                        "df": df,
                        "quote": q,
                        "actions": existing.get("actions", []) if existing else [],
                        "week52": existing.get("week52") if existing else None,
                        "company_name": cname,
                        "source": "NSE Charting + MCP" if q else "NSE Charting",
                    }
                elif existing is not None and cname and not existing.get("company_name"):
                    existing["company_name"] = cname

    still_missing = [s for s in syms if s not in out]
    if still_missing:
        # Final sequential/low-concurrency pass via Charting for any stubborn symbols
        for sym in still_missing:
            df, cname = _fetch_charting_ohlcv_one(sym, end, days)
            if not df.empty:
                q = quotes_cache.get(sym)
                out[sym] = {
                    "df": df,
                    "quote": q,
                    "actions": [],
                    "week52": None,
                    "company_name": cname,
                    "source": "NSE Charting + MCP" if q else "NSE Charting",
                }
    return out
