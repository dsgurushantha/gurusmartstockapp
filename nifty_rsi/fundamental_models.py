"""Pydantic data model for Fundamental Stock Scanner records."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class StockData(BaseModel):
    symbol: str
    company_name: str

    # Price info (sourced from NSE MCP / NSE Quote API)
    current_price: Optional[float] = None
    price_change_pct: Optional[float] = None
    data_as_of: Optional[str] = None

    # Market / valuation
    market_cap: Optional[str] = None
    market_cap_cr: Optional[float] = None
    high_52w: Optional[float] = None
    low_52w: Optional[float] = None
    week52_high_date: Optional[str] = None
    week52_low_date: Optional[str] = None

    # Per-share
    book_value: Optional[float] = None
    face_value: Optional[float] = None
    nsps: Optional[float] = None
    eps: Optional[float] = None

    # Yield / dividend
    dividend_yield: Optional[float] = None

    # Return ratios
    roce: Optional[float] = None
    roe: Optional[float] = None
    ronw: Optional[float] = None

    # Valuation multiples
    stock_pe: Optional[float] = None
    median_pe_5y: Optional[float] = None
    pb_ratio: Optional[float] = None
    pnsps: Optional[float] = None
    price_to_sales: Optional[float] = None
    ev_ebitda: Optional[float] = None
    peg_ratio: Optional[float] = None
    pronw: Optional[float] = None
    p_roe: Optional[float] = None
    ltvi: Optional[float] = None

    # Debt
    debt: Optional[float] = None
    enterprise_value: Optional[float] = None
    debt_equity: Optional[float] = None

    # Operating metrics
    operating_profit: Optional[float] = None
    promoter_pledging: Optional[float] = None
    sales_cr: Optional[float] = None
    num_shares_cr: Optional[float] = None
    marking: Optional[float] = None
    qtr_profit_var: Optional[float] = None

    # Identifiers
    bse_code: Optional[str] = None
    nse_code: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None

    # Meta
    data_source: str = "unknown"
    fetched_at: Optional[datetime] = None
    error: Optional[str] = None
