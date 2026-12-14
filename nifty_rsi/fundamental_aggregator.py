"""Fundamental Stock Scanner aggregator combining NSE MCP + NSE Quote API + Screener.in."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, Optional

from nifty_rsi import nse_mcp_client
from nifty_rsi.fundamental_models import StockData
from nifty_rsi.screener_scraper import ScreenerScraper

_IST = timezone(timedelta(hours=5, minutes=30))


def _fmt_timestamp() -> str:
    now = datetime.now(_IST)
    hour = now.hour % 12 or 12
    minute = now.strftime("%M")
    ampm = "a.m." if now.hour < 12 else "p.m."
    return f"{now.day} {now.strftime('%b')} {hour}:{minute} {ampm}"


def _build_stock_data(
    symbol: str,
    sc: Optional[dict],
    mcp_quote: Optional[dict],
    official_quote: Optional[dict],
) -> StockData:
    sc = sc or {}
    mcp_quote = mcp_quote or {}
    official_quote = official_quote or {}

    if not sc and not mcp_quote and not official_quote:
        return StockData(
            symbol=symbol,
            company_name=symbol,
            error="No data from Screener.in or NSE. Verify the NSE symbol is correct.",
            data_source="error",
            fetched_at=datetime.now(_IST),
        )

    mcp_price = nse_mcp_client._f(mcp_quote.get("close"))
    mcp_pct = nse_mcp_client._f(mcp_quote.get("pct_change"))
    mcp_date = str(mcp_quote.get("date") or "")[:10]

    off_price = nse_mcp_client._f(official_quote.get("current_price"))
    off_pct = nse_mcp_client._f(official_quote.get("pct_change"))
    off_date = str(official_quote.get("trade_date") or "")[:10]

    # Prefer NSE official quote when its session is at least as fresh as MCP; otherwise NSE MCP;
    # fall back to Screener price only if both NSE endpoints returned nothing.
    if off_price and (not mcp_price or (off_date and mcp_date and off_date >= mcp_date)):
        price = round(off_price, 2)
        price_change_pct = off_pct if off_pct is not None else mcp_pct
    elif mcp_price:
        price = round(mcp_price, 2)
        price_change_pct = mcp_pct if mcp_pct is not None else off_pct
    else:
        price = off_price or sc.get("current_price")
        price_change_pct = off_pct if off_pct is not None else sc.get("price_change_pct")

    # 52W High/Low: official NSE quote API takes priority, Screener.in as fallback
    high_52w = official_quote.get("week52_high") or sc.get("high_52w")
    low_52w = official_quote.get("week52_low") or sc.get("low_52w")

    # Fundamentals from Screener.in
    bv = sc.get("book_value")
    roe = sc.get("roe")
    ronw = sc.get("ronw") or roe
    mcap = sc.get("market_cap_cr")
    rev = sc.get("revenue_cr")

    # Recalculate price-sensitive ratios using the NSE price
    pb = None
    if price and bv and bv > 0:
        pb = round(price / bv, 2)
    elif sc.get("pb_ratio"):
        pb = sc.get("pb_ratio")

    pronw = None
    if price and ronw and ronw > 0:
        pronw = round(price / ronw, 2)

    nsps = None
    if price and mcap and rev and mcap > 0:
        nsps = round(rev * price / mcap, 2)
    elif sc.get("nsps"):
        nsps = sc.get("nsps")

    pnsps = None
    if price and nsps and nsps > 0:
        pnsps = round(price / nsps, 2)

    pts = sc.get("price_to_sales")
    if pts is None and mcap and rev and rev > 0:
        pts = round(mcap / rev, 2)

    borrowings_cr = sc.get("borrowings_cr") or 0
    enterprise_value = round(mcap + borrowings_cr, 1) if mcap else None

    equity_capital_cr = sc.get("equity_capital_cr") or 0
    reserves_cr = sc.get("reserves_cr") or 0
    shareholders_equity = equity_capital_cr + reserves_cr
    debt_equity = None
    if borrowings_cr > 0 and shareholders_equity > 0:
        debt_equity = round(borrowings_cr / shareholders_equity, 2)

    operating_profit = sc.get("operating_profit_cr")
    sales_cr = sc.get("revenue_cr")

    face_value = sc.get("face_value")
    num_shares_cr = None
    if equity_capital_cr > 0 and face_value and face_value > 0:
        num_shares_cr = round(equity_capital_cr / face_value, 2)

    stock_pe = sc.get("stock_pe")
    ev_ebitda = sc.get("ev_ebitda")
    marking = None
    if pb is not None:
        parts = [x for x in (stock_pe, pb, pts, ev_ebitda) if x is not None]
        if len(parts) >= 2:
            marking = round(sum(parts), 2)

    qtr_profit_var = sc.get("qtr_profit_var")

    final_roe = roe or ronw
    p_roe = None
    if price and final_roe and final_roe > 0:
        p_roe = round(price / final_roe, 2)

    eps_val = sc.get("eps") or sc.get("eps_ttm")
    p_eps = None
    if price and eps_val and eps_val > 0:
        p_eps = round(price / eps_val, 2)

    ltvi = None
    if pb and p_eps and p_roe and pnsps:
        ltvi = round(pb + p_eps + p_roe + pnsps, 2)

    nse_used = bool(mcp_price or off_price)
    if nse_used and sc:
        source = "NSE MCP + NSE Quote + Screener.in"
    elif nse_used:
        source = "NSE MCP / Quote"
    else:
        source = "Screener.in"

    company_name = sc.get("company_name") or official_quote.get("company_name") or symbol
    as_of = mcp_date or off_date or sc.get("data_timestamp") or _fmt_timestamp()

    return StockData(
        symbol=symbol,
        company_name=company_name,
        current_price=price,
        price_change_pct=round(price_change_pct, 2) if price_change_pct is not None else None,
        data_as_of=as_of,
        market_cap=sc.get("market_cap_str"),
        market_cap_cr=mcap,
        high_52w=high_52w,
        low_52w=low_52w,
        week52_high_date=official_quote.get("week52_high_date"),
        week52_low_date=official_quote.get("week52_low_date"),
        book_value=bv,
        face_value=face_value,
        nsps=nsps,
        eps=eps_val,
        dividend_yield=sc.get("dividend_yield"),
        roce=sc.get("roce"),
        roe=roe,
        ronw=ronw,
        stock_pe=stock_pe,
        pb_ratio=pb,
        pnsps=pnsps,
        price_to_sales=pts,
        peg_ratio=sc.get("peg_ratio"),
        ev_ebitda=ev_ebitda,
        pronw=pronw,
        p_roe=p_roe,
        ltvi=ltvi,
        debt=sc.get("borrowings_cr"),
        enterprise_value=enterprise_value,
        debt_equity=debt_equity,
        operating_profit=operating_profit,
        promoter_pledging=sc.get("pledged_pct"),
        sales_cr=sales_cr,
        num_shares_cr=num_shares_cr,
        marking=marking,
        qtr_profit_var=qtr_profit_var,
        bse_code=sc.get("bse_code"),
        nse_code=sc.get("nse_code") or symbol,
        sector=sc.get("sector"),
        data_source=source,
        fetched_at=datetime.now(_IST),
    )


class FundamentalAggregator:
    """Combines official NSE MCP + NSE Quote API with Screener.in fundamentals."""

    def __init__(self, scraper: Optional[ScreenerScraper] = None) -> None:
        self._scraper = scraper or ScreenerScraper()

    def fetch_batch(
        self,
        symbols: Iterable[str],
        max_workers: int = 10,
        progress_callback: Callable[[int, int, StockData], None] | None = None,
    ) -> list[StockData]:
        """Fetch fundamentals (Screener.in) + live NSE MCP & Quote API concurrently."""
        syms = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s).strip()))
        total = len(syms)
        if total == 0:
            return []

        mcp_quotes: dict[str, dict] = {}
        official_quotes: dict[str, dict] = {}
        screener_map: dict[str, dict] = {}

        # Run NSE MCP, NSE Quote API, and Screener.in scraper pool concurrently.
        with ThreadPoolExecutor(max_workers=2) as nse_ex, ThreadPoolExecutor(
            max_workers=min(max_workers, total)
        ) as sc_ex:
            fut_mcp = nse_ex.submit(nse_mcp_client.fetch_last_session_quotes, syms)
            fut_off = nse_ex.submit(nse_mcp_client.fetch_official_52w, syms, 12, (0, 1))
            fut_to_sym = {
                sc_ex.submit(self._scraper.fetch_company_data, sym): sym for sym in syms
            }
            for fut in as_completed(fut_to_sym):
                sym = fut_to_sym[fut]
                try:
                    screener_map[sym] = fut.result() or {}
                except Exception as exc:
                    screener_map[sym] = {"_error": str(exc)}
            try:
                mcp_quotes = fut_mcp.result() or {}
            except Exception:
                mcp_quotes = {}
            try:
                official_quotes = fut_off.result() or {}
            except Exception:
                official_quotes = {}

        results: list[StockData] = []
        for idx, sym in enumerate(syms, start=1):
            sc = screener_map.get(sym)
            if isinstance(sc, dict) and "_error" in sc:
                stock_data = StockData(
                    symbol=sym,
                    company_name=sym,
                    error=str(sc["_error"]),
                    data_source="error",
                    fetched_at=datetime.now(_IST),
                )
            else:
                stock_data = _build_stock_data(
                    sym,
                    sc or None,
                    mcp_quotes.get(sym),
                    official_quotes.get(sym),
                )
            results.append(stock_data)
            if progress_callback is not None:
                progress_callback(idx, total, stock_data)

        return results

    def fetch_stock(self, symbol: str) -> StockData:
        """Fetch a single symbol's combined fundamental + NSE record."""
        res = self.fetch_batch([symbol], max_workers=1)
        return res[0]
