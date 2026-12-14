"""NSE India web API client using NSE's corporate-action-adjusted charting API."""

from __future__ import annotations

import base64
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable

import pandas as pd
from curl_cffi import requests

from nifty_rsi.file_parser import StockInput
from nifty_rsi.indicators import (
    detect_current_candle_ema_crossover,
    extract_latest_metrics,
)

CHARTING_BASE_URL = "https://charting.nseindia.in/v1"
SYMBOLS_DYNAMIC_URL = f"{CHARTING_BASE_URL}/exchanges/symbolsDynamic"
SYMBOL_HISTORY_URL = f"{CHARTING_BASE_URL}/charts/symbolHistoricalData"

IST = timezone(timedelta(hours=5, minutes=30))

CHARTING_HEADERS = {
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://charting.nseindia.in/",
}


@dataclass
class StockQuoteResult:
    """Fetched quote and computed technical indicators for a single NSE stock."""

    symbol: str
    company_name: str
    current_price: float | None
    rsi: float | None
    ema10: float | None
    ema20: float | None
    alert: str = "NONE"
    history: list[dict[str, object]] = field(default_factory=list)
    error: str | None = None


def _build_chart_token(scripcode: str, now_ist: datetime) -> str:
    ddmmyyyy = now_ist.strftime("%d%m%Y")
    raw = f"{scripcode}-{ddmmyyyy}".encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def _select_equity_entry(symbol: str, items: list[dict]) -> dict | None:
    upper = symbol.strip().upper()
    eq_target = f"{upper}-EQ"
    for item in items:
        if str(item.get("symbol", "")).upper() == eq_target:
            return item
    for item in items:
        sym_str = str(item.get("symbol", "")).upper()
        if sym_str.split("-", 1)[0] == upper:
            return item
    return None


def _parse_chart_bars(payload_data: object) -> pd.DataFrame:
    if isinstance(payload_data, dict) and "t" in payload_data:
        timestamps = payload_data.get("t") or []
        closes = payload_data.get("c") or []
        records = [
            {
                "date": datetime.fromtimestamp(float(ts), tz=IST).date(),
                "close": float(close),
            }
            for ts, close in zip(timestamps, closes)
            if ts is not None and close is not None
        ]
    elif isinstance(payload_data, list):
        records = [
            {
                "date": datetime.fromtimestamp(float(bar["time"]) / 1000.0, tz=IST).date(),
                "close": float(bar["close"]),
            }
            for bar in payload_data
            if isinstance(bar, dict)
            and bar.get("time") is not None
            and bar.get("close") is not None
        ]
    else:
        records = []

    if not records:
        return pd.DataFrame(columns=["date", "close"])

    df = pd.DataFrame(records)
    # Keep the latest bar if duplicate dates appear.
    df = df.drop_duplicates(subset=["date"], keep="last")
    return df.sort_values("date", kind="mergesort").reset_index(drop=True)


class NSEClient:
    """Thread-safe NSE India Technical Charting API client (corporate-action adjusted)."""

    def __init__(
        self,
        timeout: tuple[int, int] | int = (5, 10),
        max_retries: int = 3,
        rotate_every: int = 25,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.rotate_every = rotate_every
        self._local = threading.local()

    def _close_thread_session(self) -> None:
        session = getattr(self._local, "session", None)
        if session is not None:
            try:
                session.close()
            except Exception:
                pass
        self._local.session = None
        self._local.req_count = 0

    def _get_session(self, force_refresh: bool = False) -> requests.Session:
        req_count = getattr(self._local, "req_count", 0)
        if force_refresh or req_count >= self.rotate_every:
            self._close_thread_session()

        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session(impersonate="chrome")
            self._local.session = session
            self._local.req_count = 0
        return session

    def _get_json(self, url: str, params: dict[str, object]) -> dict:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            force_refresh = attempt > 0
            try:
                session = self._get_session(force_refresh=force_refresh)
                self._local.req_count = getattr(self._local, "req_count", 0) + 1
                resp = session.get(
                    url, params=params, headers=CHARTING_HEADERS, timeout=self.timeout
                )
                if resp.status_code in (401, 403, 429, 500, 502, 503, 504):
                    last_exc = RuntimeError(f"HTTP {resp.status_code} from {url}")
                    self._close_thread_session()
                    time.sleep(0.3 * (attempt + 1) + random.uniform(0.05, 0.2))
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"HTTP {resp.status_code} from {url}")
                return resp.json()
            except Exception as exc:
                last_exc = exc
                self._close_thread_session()
                if attempt + 1 < self.max_retries:
                    time.sleep(0.3 * (attempt + 1) + random.uniform(0.05, 0.2))
        raise RuntimeError(
            f"NSE API request failed after {self.max_retries} attempts: {last_exc}"
        )

    def lookup_company_name(self, symbol: str) -> str | None:
        """Resolve an NSE equity symbol's official company name via NSE charting masters."""
        clean = symbol.strip().upper()
        if not clean:
            return None
        meta_payload = self._get_json(
            SYMBOLS_DYNAMIC_URL, params={"symbol": clean, "segment": "EQ"}
        )
        items = meta_payload.get("data") or []
        entry = _select_equity_entry(clean, items)
        if entry is None:
            return None
        desc = str(entry.get("description") or "").strip()
        return desc or None

    def fetch_stock_metrics(
        self, stock: StockInput, rsi_period: int = 14, lookback_days: int = 365
    ) -> StockQuoteResult:
        """Fetch adjusted daily bars from NSE charting API and compute RSI, EMA10, EMA20."""
        symbol = stock.symbol
        fallback_name = stock.company_name or symbol
        try:
            meta_payload = self._get_json(
                SYMBOLS_DYNAMIC_URL, params={"symbol": symbol, "segment": "EQ"}
            )
            items = meta_payload.get("data") or []
            entry = _select_equity_entry(symbol, items)
            if entry is None:
                raise ValueError(f"Symbol '{symbol}' was not found in NSE EQ masters.")

            scripcode = str(entry.get("scripcode") or "").strip()
            chart_symbol = str(entry.get("symbol") or f"{symbol}-EQ").strip()
            symbol_type = str(entry.get("type") or "Equity").strip()
            company_name = str(entry.get("description") or fallback_name).strip()

            now_ist = datetime.now(IST)
            from_ts = int((now_ist - timedelta(days=lookback_days)).timestamp())
            to_ts = int(now_ist.timestamp())
            token = _build_chart_token(scripcode, now_ist)

            hist_payload = self._get_json(
                SYMBOL_HISTORY_URL,
                params={
                    "token": token,
                    "fromDate": from_ts,
                    "toDate": to_ts,
                    "symbol": chart_symbol,
                    "symbolType": symbol_type,
                    "chartType": "D",
                    "timeInterval": 1,
                },
            )
            history_df = _parse_chart_bars(hist_payload.get("data"))
            if history_df.empty:
                raise ValueError(f"No historical OHLC data returned by NSE for '{symbol}'.")

            current_price = round(float(history_df.iloc[-1]["close"]), 2)
            metrics, enriched = extract_latest_metrics(history_df, rsi_period=rsi_period)
            alert_signal = detect_current_candle_ema_crossover(enriched)

            history_records: list[dict[str, object]] = []
            for _, row in enriched.tail(90).iterrows():
                history_records.append(
                    {
                        "date": row["date"].isoformat(),
                        "close": round(float(row["close"]), 2),
                        "rsi": None if pd.isna(row["rsi"]) else round(float(row["rsi"]), 2),
                        "ema10": None if pd.isna(row["ema10"]) else round(float(row["ema10"]), 2),
                        "ema20": None if pd.isna(row["ema20"]) else round(float(row["ema20"]), 2),
                    }
                )

            return StockQuoteResult(
                symbol=symbol,
                company_name=company_name,
                current_price=current_price,
                rsi=metrics["rsi"],
                ema10=metrics["ema10"],
                ema20=metrics["ema20"],
                alert=alert_signal,
                history=history_records,
            )
        except Exception as exc:
            return StockQuoteResult(
                symbol=symbol,
                company_name=fallback_name,
                current_price=None,
                rsi=None,
                ema10=None,
                ema20=None,
                error=str(exc),
            )

    def fetch_batch(
        self,
        stocks: list[StockInput],
        rsi_period: int = 14,
        max_workers: int = 8,
        progress_callback: Callable[[int, int, StockQuoteResult], None] | None = None,
        prefer_mcp: bool = True,
    ) -> list[StockQuoteResult]:
        """Fetch NSE bars via official NSE MCP first, with NSE charting API fallback."""
        total = len(stocks)
        if total == 0:
            return []

        results: list[StockQuoteResult | None] = [None] * total
        completed = 0

        if prefer_mcp:
            try:
                from nifty_rsi import nse_mcp_client

                symbols = [s.symbol for s in stocks]
                bundle = nse_mcp_client.fetch_technical_bundle(symbols, days=365)
                missing_name_syms = [
                    s.symbol
                    for s in stocks
                    if s.symbol in bundle and (not s.company_name or s.company_name == s.symbol)
                ]
                official_names: dict[str, str] = {}
                if missing_name_syms:
                    try:
                        with ThreadPoolExecutor(
                            max_workers=min(max_workers, len(missing_name_syms))
                        ) as ex:
                            fut_map = {
                                ex.submit(self.lookup_company_name, sym): sym
                                for sym in missing_name_syms
                            }
                            for fut in as_completed(fut_map):
                                sym = fut_map[fut]
                                try:
                                    resolved = fut.result()
                                except Exception:
                                    resolved = None
                                if resolved:
                                    official_names[sym] = resolved
                    except Exception:
                        pass

                for idx, stock in enumerate(stocks):
                    item = bundle.get(stock.symbol)
                    if not item:
                        continue
                    df_ohlc = item["df"]
                    hist_df = pd.DataFrame(
                        {
                            "date": [ts.date() for ts in df_ohlc.index],
                            "close": df_ohlc["Close"].astype(float).tolist(),
                        }
                    )
                    if len(hist_df) < 20:
                        continue
                    quote = item.get("quote") or {}
                    q_close = quote.get("close")
                    q_date_raw = quote.get("date")
                    if q_close is not None and q_date_raw:
                        try:
                            q_date = pd.to_datetime(q_date_raw).date()
                            q_val = float(str(q_close).replace(",", ""))
                            last_date = hist_df.iloc[-1]["date"]
                            if q_date > last_date and q_val > 0:
                                hist_df = pd.concat(
                                    [
                                        hist_df,
                                        pd.DataFrame([{"date": q_date, "close": q_val}]),
                                    ],
                                    ignore_index=True,
                                )
                        except Exception:
                            pass

                    current_price = round(float(hist_df.iloc[-1]["close"]), 2)
                    metrics, enriched = extract_latest_metrics(hist_df, rsi_period=rsi_period)
                    alert_signal = detect_current_candle_ema_crossover(enriched)
                    history_records: list[dict[str, object]] = [
                        {
                            "date": row["date"].isoformat(),
                            "close": round(float(row["close"]), 2),
                            "rsi": None if pd.isna(row["rsi"]) else round(float(row["rsi"]), 2),
                            "ema10": None if pd.isna(row["ema10"]) else round(float(row["ema10"]), 2),
                            "ema20": None if pd.isna(row["ema20"]) else round(float(row["ema20"]), 2),
                        }
                        for _, row in enriched.tail(90).iterrows()
                    ]
                    company_name = (
                        stock.company_name
                        if (stock.company_name and stock.company_name != stock.symbol)
                        else official_names.get(stock.symbol, stock.symbol)
                    )
                    res = StockQuoteResult(
                        symbol=stock.symbol,
                        company_name=company_name,
                        current_price=current_price,
                        rsi=metrics["rsi"],
                        ema10=metrics["ema10"],
                        ema20=metrics["ema20"],
                        alert=alert_signal,
                        history=history_records,
                    )
                    results[idx] = res
                    completed += 1
                    if progress_callback is not None:
                        progress_callback(completed, total, res)
            except Exception:
                pass

        pending_indices = [idx for idx, res in enumerate(results) if res is None]
        if pending_indices:
            with ThreadPoolExecutor(max_workers=min(max_workers, len(pending_indices))) as executor:
                future_to_idx = {
                    executor.submit(self.fetch_stock_metrics, stocks[idx], rsi_period): idx
                    for idx in pending_indices
                }
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    res = future.result()
                    results[idx] = res
                    completed += 1
                    if progress_callback is not None:
                        progress_callback(completed, total, res)

        failed_indices = [
            idx for idx, res in enumerate(results) if res is not None and res.error is not None
        ]
        if failed_indices:
            time.sleep(0.5)
            recovery_client = NSEClient(timeout=(8, 15), max_retries=3, rotate_every=5)
            rec_completed = 0
            with ThreadPoolExecutor(max_workers=min(3, len(failed_indices))) as executor:
                future_to_idx = {
                    executor.submit(
                        recovery_client.fetch_stock_metrics, stocks[idx], rsi_period
                    ): idx
                    for idx in failed_indices
                }
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    res = future.result()
                    results[idx] = res
                    rec_completed += 1
                    if progress_callback is not None:
                        progress_callback(rec_completed, len(failed_indices), res)

        return [r for r in results if r is not None]
