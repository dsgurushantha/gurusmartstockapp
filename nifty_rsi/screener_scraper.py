"""Screener.in fundamental scraper adapted from GURU-Fundamental-Scanner."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any, Dict, Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

_LOGIN_URL = "https://www.screener.in/login/"
_REQUEST_DELAY = 0.5
_REQUEST_TIMEOUT = 18

_BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;"
        "q=0.9,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
    "Referer": "https://www.screener.in/",
    "Host": "www.screener.in",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Upgrade-Insecure-Requests": "1",
}


class ScreenerScraper:
    """Thread-safe Screener.in scraper supporting consolidated/standalone fallback and optional auth."""

    HOME_URL = "https://www.screener.in"
    COMPANY_URL = "https://www.screener.in/company/{symbol}/"

    def __init__(self) -> None:
        self._local = threading.local()
        self._init_lock = threading.Lock()
        self._url_cache: dict[str, str] = {}
        self._shared_cookies: dict[str, str] | None = None
        self._shared_csrf: str = ""
        self._is_authenticated = False

    def _get_session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update(_BASE_HEADERS)
            if self._shared_cookies:
                s.cookies.update(self._shared_cookies)
            if self._shared_csrf:
                s.headers["X-CSRFToken"] = self._shared_csrf
            self._local.session = s
        return s

    def _ensure_session(self, username: str | None = None, password: str | None = None) -> None:
        if self._shared_cookies is not None:
            return
        with self._init_lock:
            if self._shared_cookies is not None:
                return
            sess = self._get_session()
            try:
                sess.get(self.HOME_URL, timeout=15)
                self._try_authenticate(sess, username=username, password=password)
                self._shared_cookies = sess.cookies.get_dict()
            except Exception as exc:
                logger.warning("Screener session init failed: %s", exc)
                self._shared_cookies = {}

    def _try_authenticate(
        self,
        sess: requests.Session,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        """Authenticate with screener.in if optional credentials exist in env or st.secrets."""
        if not username:
            username = os.environ.get("SCREENER_USERNAME") or os.environ.get("SCREENER_EMAIL")
        if not password:
            password = os.environ.get("SCREENER_PASSWORD")

        if not username or not password:
            try:
                import streamlit as st

                cfg = st.secrets.get("screener", {})
                if isinstance(cfg, dict):
                    username = username or cfg.get("username") or cfg.get("email")
                    password = password or cfg.get("password")
                if not username:
                    username = st.secrets.get("SCREENER_USERNAME")
                if not password:
                    password = st.secrets.get("SCREENER_PASSWORD")
            except Exception:
                pass

        if not username or not password:
            return

        try:
            login_page = sess.get(_LOGIN_URL, timeout=15)
            soup = BeautifulSoup(login_page.content, "lxml")
            csrf_inp = soup.find("input", {"name": "csrfmiddlewaretoken"})
            if not csrf_inp:
                return
            csrf = csrf_inp["value"]
            auth_resp = sess.post(
                _LOGIN_URL,
                data={
                    "csrfmiddlewaretoken": csrf,
                    "username": username,
                    "password": password,
                    "next": "",
                },
                headers={
                    "Referer": _LOGIN_URL,
                    "Origin": self.HOME_URL,
                    "Sec-Fetch-Mode": "navigate",
                    "Sec-Fetch-Site": "same-origin",
                },
                timeout=20,
                allow_redirects=True,
            )
            if auth_resp.url and "login" not in auth_resp.url:
                self._is_authenticated = True
                new_csrf = sess.cookies.get("csrftoken", "")
                if new_csrf:
                    self._shared_csrf = new_csrf
                    sess.headers["X-CSRFToken"] = new_csrf
        except Exception as exc:
            logger.warning("Screener auth failed: %s", exc)

    def _make_request(self, url: str, retries: int = 3) -> Optional[requests.Response]:
        sess = self._get_session()
        for attempt in range(retries):
            try:
                if attempt > 0:
                    time.sleep(_REQUEST_DELAY * (2 ** (attempt - 1)))
                resp = sess.get(url, timeout=_REQUEST_TIMEOUT)
                if resp.status_code == 200:
                    return resp
                if resp.status_code == 404:
                    return None
                if resp.status_code == 429:
                    time.sleep(5 * (attempt + 1))
                    continue
                if resp.status_code in (500, 502, 503):
                    continue
            except Exception as exc:
                logger.debug("Request error on %s: %s", url, exc)
        return None

    def fetch_company_data(self, symbol: str) -> Optional[Dict[str, Any]]:
        self._ensure_session()
        sym = symbol.strip().upper()
        if not sym:
            return None

        cached_path = self._url_cache.get(sym)
        if cached_path is not None:
            return self._fetch_page(sym, cached_path)

        data = self._fetch_page(sym, "consolidated/")
        if data is not None:
            self._url_cache[sym] = "consolidated/"
            return data

        data = self._fetch_page(sym, "")
        if data is not None:
            self._url_cache[sym] = ""
        return data

    def _fetch_page(self, symbol: str, path: str = "") -> Optional[Dict[str, Any]]:
        url = f"{self.COMPANY_URL.format(symbol=symbol)}{path}"
        try:
            resp = self._make_request(url)
            if resp is None:
                return None

            soup = BeautifulSoup(resp.content, "lxml")
            data: Dict[str, Any] = {"symbol": symbol}

            if soup.find("div", class_="login-form") or soup.find(
                "h1", string=re.compile(r"not found", re.I)
            ):
                return None

            ci = soup.find(id="company-info")
            if ci:
                data["_company_id"] = ci.get("data-company-id")

            self._extract_name(soup, data)
            self._extract_company_links(soup, data)
            self._extract_sector(soup, data)
            self._extract_top_ratios(soup, data)
            self._extract_price_meta(soup, data)
            self._extract_ratios_table(soup, data)
            self._extract_pl_table(soup, data)
            self._extract_balance_sheet(soup, data)
            self._extract_quarterly(soup, data)
            self._fetch_pledging(data)
            self._calculate_derived(data)

            return data if data.get("current_price") or data.get("market_cap_cr") else None
        except Exception as exc:
            logger.warning("_fetch_page(%s/%s): %s", symbol, path, exc)
            return None

    def _extract_name(self, soup: BeautifulSoup, data: dict) -> None:
        for selector in [
            {"class_": "margin-0"},
            {"class_": "company-name"},
            {"id": "company-name"},
        ]:
            tag = soup.find("h1", **selector)
            if tag:
                data["company_name"] = tag.get_text(strip=True)
                return
        h1 = soup.find("h1")
        if h1:
            data["company_name"] = h1.get_text(strip=True)

    def _extract_company_links(self, soup: BeautifulSoup, data: dict) -> None:
        top_section = (
            soup.find("section", id="company-top")
            or soup.find("div", id="company-top")
            or soup.find("div", class_=re.compile(r"company[-_]", re.I))
        )
        raw = (top_section or soup).get_text(" ", strip=True)[:2000]
        m_bse = re.search(r"BSE[:\s]+(\d{5,6})", raw)
        m_nse = re.search(r"NSE[:\s]+([A-Z0-9&\-]{1,20})", raw)
        if m_bse:
            data["bse_code"] = m_bse.group(1)
        if m_nse:
            data["nse_code"] = m_nse.group(1)

    def _extract_sector(self, soup: BeautifulSoup, data: dict) -> None:
        peers_sec = soup.find(id="peers")
        if peers_sec:
            a_broad = peers_sec.find("a", title="Broad Industry")
            if a_broad:
                data["sector"] = a_broad.get_text(strip=True)
                return
            a_ind = peers_sec.find("a", title="Industry")
            if a_ind:
                data["sector"] = a_ind.get_text(strip=True)
                return

        top = (
            soup.find("section", id="company-top")
            or soup.find("div", id="company-top")
            or soup.find("div", class_=re.compile(r"company[-_]top", re.I))
            or soup.body
        )
        if not top:
            return
        skip = {
            "bse",
            "nse",
            "nifty",
            "export",
            "chart",
            "login",
            "peers",
            "compare",
            "concall",
            "annual",
            "quarterly",
            "share",
        }
        for a in top.find_all("a", href=True):
            href = str(a.get("href", ""))
            text = a.get_text(strip=True)
            if not text or not (2 < len(text) < 60):
                continue
            if any(s in text.lower() for s in skip):
                continue
            if "/screens/" in href or "/industry/" in href or "/sector/" in href:
                data["sector"] = text
                return
        for attr in ("data-industry", "data-sector"):
            tag = soup.find(True, attrs={attr: True})
            if tag:
                val = str(tag.get(attr, "")).strip()
                if val:
                    data["sector"] = val
                    return

    def _extract_top_ratios(self, soup: BeautifulSoup, data: dict) -> None:
        containers = []
        ul = soup.find("ul", {"id": "top-ratios"}) or soup.find("ul", class_="ranges")
        if ul:
            containers.append(ul)
        for sec in soup.find_all(["section", "div"], id=re.compile(r"company.ratio", re.I)):
            containers.append(sec)
        for sec in soup.find_all(["section", "div"], class_=re.compile(r"company.ratio", re.I)):
            if sec not in containers:
                containers.append(sec)

        seen: set[str] = set()
        for container in containers:
            for item in container.find_all(["li", "div", "td"], recursive=True):
                name_s = item.find("span", class_="name")
                val_s = item.find("span", class_="number")
                if not name_s or not val_s:
                    continue
                name = name_s.get_text(strip=True).lower()
                if name in seen:
                    continue
                seen.add(name)
                raw = val_s.get_text(strip=True)
                num = self._num(raw)

                if "market cap" in name:
                    data["market_cap_str"] = raw
                    data["market_cap_cr"] = self._parse_cr(raw)
                elif "current price" in name:
                    data["current_price"] = num
                elif "high" in name and "low" in name:
                    cleaned = re.sub(r"[₹,\s]", "", raw)
                    parts = cleaned.split("/")
                    if len(parts) == 2:
                        h, l = self._num(parts[0]), self._num(parts[1])
                        if h:
                            data["high_52w"] = h
                        if l:
                            data["low_52w"] = l
                elif "stock p/e" in name or name.strip() == "p/e":
                    data["stock_pe"] = num
                elif "price to earning" in name and "stock_pe" not in data:
                    data["stock_pe"] = num
                elif "book value" in name and "price" not in name:
                    data["book_value"] = num
                elif "p/b" in name or "price to book" in name:
                    data["pb_ratio"] = num
                elif "dividend yield" in name:
                    data["dividend_yield"] = num
                elif "roce" in name:
                    data["roce"] = num
                elif name.strip() == "roe" or ("return on equity" in name and "net" not in name):
                    data["roe"] = num
                elif "face value" in name:
                    data["face_value"] = num
                elif "eps" in name and "growth" not in name:
                    data["eps"] = num
                elif "peg" in name:
                    data["peg_ratio"] = num
                elif "ev/ebitda" in name or "evebitda" in name or ("ev" in name and "ebitda" in name):
                    data["ev_ebitda"] = num
                elif (name.strip() == "ronw" or "return on net worth" in name) and "ronw" not in data:
                    data["ronw"] = num
                elif "net worth" in name and "per" not in name and "return" not in name:
                    data["net_worth_cr"] = num
                elif name.strip() == "net profit" and "net_profit_cr" not in data:
                    data["net_profit_cr"] = num
                elif name.strip() == "nsps":
                    data["nsps"] = num
                elif name.strip() == "pnsps":
                    data["pnsps"] = num
                elif name.strip() == "pronw" and "pronw" not in data:
                    data["pronw"] = num
                elif ("pledged percentage" in name or "pledged %" in name) and "pledged_pct" not in data:
                    data["pledged_pct"] = num

    def _extract_price_meta(self, soup: BeautifulSoup, data: dict) -> None:
        for sel in [{"class_": re.compile(r"change", re.I)}, {"id": re.compile(r"change", re.I)}]:
            el = soup.find("span", **sel)
            if el:
                n = self._num(el.get_text(strip=True).replace("%", ""))
                if n is not None:
                    data["price_change_pct"] = n
                    break

        time_tag = soup.find("time")
        if time_tag:
            data["data_timestamp"] = time_tag.get_text(strip=True)
            return

        top = soup.find("section", id="company-top") or soup.body
        if top:
            text = top.get_text(" ", strip=True)[:3000]
            m = re.search(
                r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}:\d{2}",
                text,
                re.I,
            )
            if m:
                data["data_timestamp"] = m.group(0)

    def _extract_ratios_table(self, soup: BeautifulSoup, data: dict) -> None:
        section = soup.find(id="ratios")
        if not section:
            return
        table = section.find("table")
        if not table:
            return

        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"])
            if not cells:
                continue
            label = cells[0].get_text(strip=True).lower()
            vals = [c.get_text(strip=True) for c in cells[1:]]
            vals = [v for v in vals if v and v not in ("-", "—")]
            if not vals:
                continue
            latest = vals[-1]

            if "ronw" in label or "return on net worth" in label:
                if "ronw" not in data:
                    data["ronw"] = self._num(latest)
            elif ("roe" in label or "return on equity" in label) and "ronw" not in data:
                data["_ronw_fallback"] = self._num(latest)
            elif "roce" in label and "roce" not in data:
                data["roce"] = self._num(latest)

        if "ronw" not in data:
            data["ronw"] = data.pop("_ronw_fallback", None)
        else:
            data.pop("_ronw_fallback", None)

    def _extract_pl_table(self, soup: BeautifulSoup, data: dict) -> None:
        section = soup.find(id="profit-loss")
        if not section:
            return
        table = section.find("table")
        if not table:
            return

        has_ttm = False
        rows = table.find_all("tr")
        if rows:
            hdrs = [c.get_text(strip=True) for c in rows[0].find_all(["td", "th"])]
            has_ttm = bool(hdrs) and hdrs[-1].upper() == "TTM"

        for row in rows:
            cells = row.find_all(["td", "th"])
            if not cells:
                continue
            label = cells[0].get_text(strip=True).lower()
            vals = [c.get_text(strip=True) for c in cells[1:]]
            vals = [v for v in vals if v and v not in ("-", "—")]
            if not vals:
                continue
            annual_vals = vals[:-1] if has_ttm and len(vals) > 1 else vals
            latest = vals[-1]
            latest_ann = annual_vals[-1] if annual_vals else latest

            if ("sales" in label or "revenue" in label) and "growth" not in label and "revenue_cr" not in data:
                data["revenue_cr"] = self._num(latest)
            elif "operating profit" in label and "%" not in label and "opm" not in label:
                data["operating_profit_cr"] = self._num(latest_ann)
            elif "financing profit" in label and "%" not in label:
                data["financing_profit_cr"] = self._num(latest_ann)
            elif "other income" in label:
                data["other_income_cr"] = self._num(latest_ann)
            elif "depreciation" in label:
                data["depreciation_cr"] = self._num(latest_ann)
            elif (
                label.strip() == "eps"
                or ("eps" in label and "growth" not in label and "eps_ttm" not in data and "dilut" not in label)
            ):
                data["eps_ttm"] = self._num(latest)
                hist = []
                for v in annual_vals:
                    n = self._num(v)
                    if n is not None and n > 0:
                        hist.append(n)
                if hist:
                    data["_eps_history"] = hist

    def _extract_balance_sheet(self, soup: BeautifulSoup, data: dict) -> None:
        section = soup.find(id="balance-sheet")
        if not section:
            return
        table = section.find("table")
        if not table:
            return
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"])
            if not cells:
                continue
            label = cells[0].get_text(strip=True).lower()
            vals = [c.get_text(strip=True) for c in cells[1:]]
            vals = [v for v in vals if v and v not in ("-", "—")]
            if not vals:
                continue
            latest = vals[-1]
            if "borrowing" in label:
                data["borrowings_cr"] = self._num(latest)
            elif label.strip() in ("equity capital", "share capital"):
                data["equity_capital_cr"] = self._num(latest)
            elif "reserves" in label and "revaluation" not in label:
                data["reserves_cr"] = self._num(latest)

    def _extract_quarterly(self, soup: BeautifulSoup, data: dict) -> None:
        section = soup.find(id="quarters")
        if not section:
            return
        table = section.find("table")
        if not table:
            return
        rows = table.find_all("tr")
        for row in rows:
            cells = row.find_all(["td", "th"])
            if not cells:
                continue
            label = cells[0].get_text(strip=True).lower()
            if "net profit" in label and "npa" not in label:
                vals = []
                for c in cells[1:]:
                    n = self._num(c.get_text(strip=True))
                    if n is not None:
                        vals.append(n)
                if len(vals) >= 5:
                    latest = vals[-1]
                    year_ago = vals[-5]
                    if year_ago != 0:
                        data["qtr_profit_var"] = round((latest - year_ago) / abs(year_ago) * 100, 2)
                    data["qtr_net_profit_cr"] = latest
                break

    def _calculate_derived(self, data: dict) -> None:
        price = data.get("current_price")
        bv = data.get("book_value")
        roe = data.get("roe")
        mcap = data.get("market_cap_cr")
        rev = data.get("revenue_cr")

        if price and bv and bv > 0 and "pb_ratio" not in data:
            data["pb_ratio"] = round(price / bv, 2)

        net_profit = data.get("net_profit_cr")
        net_worth = data.get("net_worth_cr")
        if net_profit is not None and net_worth and net_worth > 0:
            data["ronw"] = round(net_profit / net_worth, 4)
        elif not data.get("ronw") and roe:
            data["ronw"] = roe
        ronw = data.get("ronw")

        if price and ronw and ronw > 0:
            data["pronw"] = round(price / ronw, 2)

        if mcap and rev and rev > 0:
            data["price_to_sales"] = round(mcap / rev, 2)

        if price and mcap and rev and mcap > 0 and "nsps" not in data:
            data["nsps"] = round(rev * price / mcap, 2)

        nsps = data.get("nsps")
        if price and nsps and nsps > 0 and "pnsps" not in data:
            data["pnsps"] = round(price / nsps, 2)

        if not data.get("peg_ratio"):
            stock_pe = data.get("stock_pe")
            eps_hist = data.get("_eps_history", [])
            if stock_pe and stock_pe > 0 and len(eps_hist) >= 4:
                e_latest = eps_hist[-1]
                e_3yr_ago = eps_hist[-4]
                if e_latest > 0 and e_3yr_ago > 0:
                    cagr = (e_latest / e_3yr_ago) ** (1 / 3) - 1
                    if cagr > 0.001:
                        data["peg_ratio"] = round(stock_pe / (cagr * 100), 2)

        if not data.get("ev_ebitda"):
            mcap_cr = data.get("market_cap_cr")
            borrowings_cr = data.get("borrowings_cr") or 0
            op_profit = data.get("operating_profit_cr")
            fin_profit = data.get("financing_profit_cr")
            other_income = data.get("other_income_cr") or 0
            depreciation = data.get("depreciation_cr") or 0

            if op_profit is not None:
                ebitda = op_profit + depreciation
            elif fin_profit is not None:
                ebitda = fin_profit + other_income + depreciation
            else:
                ebitda = None

            if ebitda and ebitda > 0 and mcap_cr and mcap_cr > 0:
                data["ev_ebitda"] = round((mcap_cr + borrowings_cr) / ebitda, 1)

        if mcap:
            data["enterprise_value_cr"] = round(mcap + (data.get("borrowings_cr") or 0), 2)

    def _num(self, text: str) -> Optional[float]:
        if not text:
            return None
        try:
            c = re.sub(r"[₹,\s]", "", str(text))
            c = re.sub(r"(?i)(cr\.?|l\.?|lakh|crore|%|\+)", "", c)
            if "/" in c:
                c = c.split("/")[0]
            c = c.strip()
            if not c or c in ("-", "—", "N/A", "NA"):
                return None
            return float(c)
        except (ValueError, TypeError):
            return None

    def _parse_cr(self, text: str) -> Optional[float]:
        if not text:
            return None
        try:
            c = re.sub(r"[₹,\s]", "", text)
            c = re.sub(r"(?i)cr\.?", "", c).strip()
            return float(c) if c else None
        except (ValueError, TypeError):
            return None

    def _fetch_pledging(self, data: dict) -> None:
        if not self._is_authenticated:
            return
        company_id = data.get("_company_id")
        if not company_id:
            return
        try:
            resp = self._get_session().get(
                f"https://www.screener.in/api/3/{company_id}/investors/pledging/quarterly/",
                timeout=10,
            )
            if resp.status_code == 200:
                pledging_data = resp.json()
                if pledging_data:
                    pct = self._extract_latest_pledging(pledging_data)
                    if pct is not None:
                        data["pledged_pct"] = pct
        except Exception as exc:
            logger.debug("Pledging fetch failed for company %s: %s", company_id, exc)

    def _extract_latest_pledging(self, pledging_data: Any) -> Optional[float]:
        try:
            if isinstance(pledging_data, list) and pledging_data:
                items = pledging_data
                if isinstance(items[0], dict):
                    for date_key in ("date", "period", "quarter", "as_of"):
                        if date_key in items[0]:
                            items = sorted(items, key=lambda x: x.get(date_key, ""), reverse=True)
                            break
                    latest = items[0]
                    for key in (
                        "pledged_percentage",
                        "pledged_pct",
                        "pledged",
                        "pct_pledged",
                        "promoter_pledged_percentage",
                        "pctPledged",
                    ):
                        val = latest.get(key)
                        if val is not None:
                            return round(float(val), 2)
                    for k, v in latest.items():
                        if "pledg" in k.lower():
                            try:
                                return round(float(v), 2)
                            except (TypeError, ValueError):
                                pass
            elif isinstance(pledging_data, dict):
                for container_key in ("data", "results", "pledging", "quarterly"):
                    inner = pledging_data.get(container_key)
                    if isinstance(inner, list) and inner:
                        return self._extract_latest_pledging(inner)
                values = []
                for k, v in pledging_data.items():
                    if isinstance(v, (int, float)):
                        values.append((k, float(v)))
                    elif isinstance(v, dict):
                        for kk in ("pledged_percentage", "pledged_pct", "pledged"):
                            if kk in v:
                                try:
                                    values.append((k, float(v[kk])))
                                except (TypeError, ValueError):
                                    pass
                if values:
                    values.sort(key=lambda x: x[0], reverse=True)
                    return round(values[0][1], 2)
        except Exception:
            pass
        return None
