# Tasks

## 1. Database read helper
- [x] 1.1 Add `store.list_symbols(conn)` with safe error handling.
- [x] 1.2 Add tests for ordered distinct symbols and safe failures.

## 2. Local dashboard
- [x] 2.1 Add Streamlit dependency and `us_invest/dashboard.py`.
- [x] 2.2 Add symbol picker, latest 60-row table, and sortable columns.
- [x] 2.3 Handle missing configuration, empty history, and database errors without leaking connection details.\n- [x] 2.5 Read the database URL from local environment or hosted Streamlit secrets.
- [x] 2.4 Confirm the app has no database write path.

## 3. Documentation and verification
- [x] 3.1 Document installation, `SUPABASE_DB_URL`, local run command, and private Community Cloud setup.
- [x] 3.2 Run the test suite and verify CI.
