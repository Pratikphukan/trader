# Tasks

## 1. Database read helper
- [ ] 1.1 Add `store.list_symbols(conn)` with safe error handling.
- [ ] 1.2 Add tests for ordered distinct symbols and safe failures.

## 2. Local dashboard
- [ ] 2.1 Add Streamlit dependency and `us_invest/dashboard.py`.
- [ ] 2.2 Add symbol picker, latest 60-row table, and sortable columns.
- [ ] 2.3 Handle missing configuration, empty history, and database errors without leaking connection details.
- [ ] 2.4 Confirm the app has no database write path.

## 3. Documentation and verification
- [ ] 3.1 Document installation, `SUPABASE_DB_URL`, and the local run command.
- [ ] 3.2 Run the test suite and verify CI.
