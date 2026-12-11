# Tasks

## 1. Pure scoring and ranking

- [x] 1.1 Add `score_symbol(frame, lookback)` in `us_invest/watchlist.py` returning price, average traded value, momentum, 6-month return, volatility and distance from the 200-day average; verify tests with a fake frame, and with too few rows, zero volume and a non-positive first close (all return None)
- [x] 1.2 Add `rank_symbols(rows, min_traded_value, top)` that marks liquidity, sorts by momentum with a symbol tie-break, and keeps non-liquid rows flagged; verify tests for the liquidity floor, ordering, ties, and an empty input
- [x] 1.3 Add the "price above budget" note; verify a test where one price is above and one below the budget

## 2. Universe and prices

- [x] 2.1 Add `fetch_universe(name)` for `sp500` and `nasdaq100` that fixes class-share symbols (`BRK.B` to `BRK-B`) and returns `(symbols, used_fallback)`; verify tests with a fake table, a failed fetch using the fallback, and an unknown universe name
- [x] 2.2 Add a batched price download that returns one frame per symbol and skips symbols with no data; verify a test with a fake download that has one empty symbol and reports scored versus total

## 3. Output

- [x] 3.1 Render the terminal table, the footer reminder (backward-looking, survivorship, not advice) and the fallback-used line; verify text tests, including "data missing" cells
- [x] 3.2 Write the full ranked list to a CSV (`watchlist.csv` in the data folder); verify a test with a temp directory, including a non-liquid row marked as such
- [x] 3.3 Add a `write_watchlist` helper in `us_invest/sheet.py` that rewrites the `Watchlist` tab in one update with numeric cells and the run date, creating the tab if missing; verify a fake-worksheet test that nothing is written when ranking fails and that other tabs are never touched

## 4. CLI and docs

- [x] 4.1 Add the `watchlist` command with `--universe`, `--top`, `--lookback-days`, `--min-traded-value-musd` and `--dry-run`; verify tests that `--dry-run` writes no CSV or sheet, a sheet failure still leaves the CSV, and `Targets`, `Holdings` and `Settings` are never written
- [x] 4.2 Document the command and the `Watchlist` tab in `README.md`; verify the commands in the README run as written

## 5. Real-data check

- [x] 5.1 Run `python -m us_invest watchlist --dry-run` against live data; verify the top rows have real momentum, the liquidity floor removed thin names, and the scored count is close to the universe size
- [ ] 5.2 Run without `--dry-run` with the sheet configured; verify the `Watchlist` tab shows numbers (not text) and the other tabs are unchanged
