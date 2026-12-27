# Proposal

## Why

Indicator history now lives in Supabase, but the only way to inspect it is through the database dashboard. A small read-only UI will make it easier to browse the stored history for a tracked symbol from a local browser or an authorized private hosted app.

## What Changes

- Add a Streamlit dashboard that lists symbols present in `indicator_history`.
- Let the user select one symbol and inspect its latest stored rows.
- Display the indicator columns in an interactive table that supports sorting each column.
- Keep the dashboard read-only and private when hosted.
- Keep Streamlit out of the dependencies installed by the daily report workflow.

## Capabilities

### New Capabilities
- `us-indicator-dashboard`: browse stored indicator history by symbol locally or through a private Community Cloud app.

## Impact

- Add a symbol-list query to `us_invest/store.py`.
- Add `us_invest/dashboard.py` and dashboard-only dependency files.
- Add tests for symbol listing and dashboard data behavior.
- Document local setup, private Community Cloud deployment, and the owner-credential risk.
