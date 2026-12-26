# Proposal

## Why

Indicator history now lives in Supabase, but the only way to inspect it is through the database dashboard. A small read-only UI will make it easier to browse the stored history for a tracked symbol.

## What Changes

- Add a Streamlit dashboard that lists symbols present in `indicator_history`.
- Let the user select one symbol and inspect its latest stored rows.
- Display the indicator columns in an interactive table that supports sorting each column.
- Keep the dashboard read-only and private when hosted and use the existing `SUPABASE_DB_URL` connection.

## Capabilities

### New Capabilities
- `us-indicator-dashboard`: locally browse stored indicator history by symbol.

## Impact

- Add a symbol-list query to `us_invest/store.py`.
- Add `us_invest/dashboard.py` and the Streamlit dependency.
- Add tests for symbol listing and dashboard data behavior.
- Document local setup and Community Cloud deployment.
