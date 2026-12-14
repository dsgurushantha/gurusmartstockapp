# NIFTY RSI & EMA Tracker

Multi-strategy Streamlit application to upload stock lists (`.csv`, `.xlsx`, `.txt`), fetch corporate-action-adjusted daily quotes and bars from NSE India (`charting.nseindia.in`), compute **RSI (14)**, **EMA 10**, **EMA 20**, and **current-candle EMA crossover Alerts**, track **Holdings (BUY / SELL)**, and persist data per user.

## Strategies & Holdings

Under **Current Strategies → RSI & EMA tracker**:
- **NIFTY50 RSI & EMA** + **NIFTY50 RSI & EMA Holdings**
- **NIFTYNEXT50 RSI & EMA** + **NIFTYNEXT50 RSI & EMA Holdings**
- **NIFTYLargeCap250 RSI & EMA** + **NIFTYLargeCap250 RSI & EMA Holdings**

## Table Columns

1. `symbol`
2. `company name`
3. `current price`
4. `RSI`
5. `EMA10`
6. `EMA20`
7. `Alert` (`▲ Bullish` / `▼ Bearish` when EMA10 crosses EMA20 on the current candle, else `NONE`)

## Setup & Run Locally

```powershell
.venv\Scripts\streamlit.exe run app.py --server.port 8502
```

Locally, data is saved to SQLite (`data/nifty_rsi.db`) under `admin@local`.

## Cloud Deployment (Supabase / Neon PostgreSQL + OIDC Login)

1. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` (or add the same keys in **Streamlit Community Cloud / Hugging Face Spaces Secrets**).
2. Set `DATABASE_URL` to your free **Supabase** or **Neon** PostgreSQL connection string so watchlists, snapshots, and holdings persist across container restarts.
3. Configure `[auth]` (Google/Microsoft OIDC) and `admin_emails` so each user logs in and sees only their own isolated data, while admins get the **Admin Overview** panel.

## Running Tests

```powershell
.venv\Scripts\pytest.exe -v
```
