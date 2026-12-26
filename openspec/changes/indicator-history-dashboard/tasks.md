# Tasks

## 1. Database read helper
- [x] 1.1 Add `store.list_symbols(conn)` with safe error handling.
- [x] 1.2 Add tests for ordered distinct symbols and safe failures.

## 2. Dashboard
- [x] 2.1 Add Streamlit only to dashboard-specific dependency files.
- [x] 2.2 Add `us_invest/dashboard.py` with a symbol picker and latest 60-row sortable table.
- [x] 2.3 Handle missing configuration, empty history, and database errors without leaking connection details.
- [x] 2.4 Keep the app read-only and read hosted credentials from Streamlit secrets.
- [x] 2.5 Keep Community Cloud's auto-detected `us_invest/requirements.txt` pointed at `requirements-dashboard.txt`.

## 3. Documentation and verification
- [x] 3.1 Document local installation, private Cloud setup, and the owner-role credential risk.
- [x] 3.2 Run the test suite and verify CI.
- [ ] 3.3 Deploy the private Community Cloud app and verify it loads.
