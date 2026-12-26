# Design

## Approach

Build a local Streamlit app. This repository is Python-only, and the existing history store uses direct Postgres access through `SUPABASE_DB_URL`. A local app avoids adding a hosted service or public database access.

The page will:

1. Connect to the database using the existing safe connection helper.
2. Query distinct symbols from `indicator_history`, ordered alphabetically.
3. Let the user select a symbol.
4. Read at most the latest 60 rows for that symbol and render all stored columns with `st.dataframe`, which supports header-based sorting and search.
5. Close the database connection after each read.

The app must not write to the database or display connection details. If the secret is missing or a database operation fails, show a short safe message.

## Data

Use `store.read_recent(conn, [symbol], days=store.HISTORY_ROWS)` for the history table. Add a `store.list_symbols(conn)` helper using `select distinct symbol from indicator_history order by symbol`.

The table columns are date, symbol, close, SMA 50, SMA 200, RSI 14, MACD, MACD signal, volume ratio, beta, 60-day drawdown, 20-day volatility, forward P/E, and analyst target price. Keep missing values empty.

## Security

This is a local read-only app. It reads the session pooler URL from `SUPABASE_DB_URL`, uses the database owner connection as the existing CLI does, and exposes no write actions. Do not put credentials in source or logs.

## Run

Install project requirements, set `SUPABASE_DB_URL`, then run:

```sh
streamlit run us_invest/dashboard.py
```
