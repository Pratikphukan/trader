# Design

## Approach

Build a Streamlit app that runs locally and can be deployed privately to Streamlit Community Cloud. The repository is Python-only, and the existing history store uses direct Postgres access through `SUPABASE_DB_URL`.

The page will:

1. Connect to the database using the existing safe connection helper.
2. Query distinct symbols from `indicator_history`, ordered alphabetically.
3. Let the user select a symbol.
4. Read at most the latest 60 rows for that symbol and render all stored columns with `st.dataframe`, which supports header-based sorting and search.
5. Close the database connection after each read.

The app must not write to the database or display connection details. It reads `SUPABASE_DB_URL` from the local environment when run locally, or from `st.secrets` when hosted. If the secret is missing or a database operation fails, show a short safe message.

## Dependencies

Keep Streamlit out of root `requirements.txt`, because both daily report jobs install that file. Local dashboard setup and test CI use `requirements-dashboard.txt`, which includes root `requirements.txt` plus Streamlit.

Community Cloud only auto-detects standard dependency filenames, not a custom `requirements-dashboard.txt`. Its app entrypoint is `us_invest/dashboard.py`, so Cloud detects `us_invest/requirements.txt`, which includes `../requirements-dashboard.txt`.

## Data

Use `store.read_recent(conn, [symbol], days=store.HISTORY_ROWS)` for the history table. Add a `store.list_symbols(conn)` helper using `select distinct symbol from indicator_history order by symbol`.

The table columns are date, symbol, close, SMA 50, SMA 200, RSI 14, MACD, MACD signal, volume ratio, beta, 60-day drawdown, 20-day volatility, forward P/E, and analyst target price. Keep missing values empty.

## Security

This is a read-only app, but `SUPABASE_DB_URL` currently connects as the Supabase `postgres` owner role. That credential has owner-level privileges even though this app only issues reads. The hosted app must stay private and the URL must be stored only in server-side Streamlit secrets. Running locally is safer because the credential remains on the user's machine. A dedicated read-only Postgres role for the dashboard is a future improvement.

Do not put credentials in source or logs.

## Run locally

Install `requirements-dashboard.txt`, set `SUPABASE_DB_URL`, and run:

```sh
python -m pip install -r requirements-dashboard.txt
streamlit run us_invest/dashboard.py
```
