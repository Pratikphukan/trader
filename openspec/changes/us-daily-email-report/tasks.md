# Tasks

## 1. Prerequisites

- [ ] 1.1 Commit the existing `us_invest/`, `tests/test_us_invest.py` and related edits to `requirements.txt`, `README.md` and `.gitignore` (keep `data/us_invest/` ignored); verify `git ls-files us_invest` lists the module and `git check-ignore data/us_invest/holdings.json` still matches

## 2. Metrics and report logic

- [ ] 2.1 Add `us_invest/metrics.py` to fetch price metrics (price, 1-day and 5-day change, 200-day average, 52-week high) and VIX, returning `None` for anything missing; verify unit tests with a fake price series, including a short series and an empty one
- [ ] 2.2 Add business-metric fetch (forward P/E, revenue growth, profit margin, debt-to-equity) with a weekly cache file; verify tests that a fresh cache is reused and a cache older than 7 days refetches
- [ ] 2.3 Add `us_invest/report.py` with pure functions that build per-stock rows and portfolio weights vs targets; verify tests for weights, missing data shown as "data missing", and CASH handled
- [ ] 2.4 Add flag rules (weight over target by more than 5 points, below 200-day average, weekly jump over limit, drawdown over 20%, stale holdings over 35 days, data missing); verify one test per flag and one for "nothing to flag"
- [ ] 2.5 Include the monthly plan in the report using the existing `make_plan`; verify a test that report orders equal `make_plan` output for the same inputs
- [ ] 2.6 Add HTML and plain-text renderers; verify a snapshot-style test that flags appear above the table and the "not financial advice" line is present

## 3. CLI and email

- [ ] 3.1 Add `check` command to `us_invest/cli.py` printing the plain-text report; verify `python -m us_invest check` runs with sample data and a faked quote provider in tests
- [ ] 3.2 Add `us_invest/mailer.py` using `smtplib` SSL on `smtp.gmail.com:465` with env vars `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `EMAIL_TO`; verify tests with a fake SMTP class for a successful send, missing credentials (non-zero exit, password never printed) and an auth failure message
- [ ] 3.3 Add `email` command with `--dry-run`; verify dry run prints and does not call SMTP, and that `holdings.json` is byte-for-byte unchanged after a run
- [ ] 3.4 Document `check` and `email` and the required env vars in `README.md`, including how to create a Gmail app password; verify each documented command runs as written

## 4. Scheduled workflow

- [ ] 4.1 Add `.github/workflows/us-daily-report.yml` with weekday `cron` and `workflow_dispatch`, Python setup, dependency install, `actions/cache` for the business-metric cache; verify with `actionlint` or a manual dispatch that the workflow parses
- [ ] 4.2 In the workflow, write `US_INVEST_PORTFOLIO_YAML` and `US_INVEST_HOLDINGS_JSON` secrets to a folder under `$RUNNER_TEMP`, set `US_INVEST_DIR`, and run `python -m us_invest email`; verify the log shows no holdings or credentials and a failed command fails the job
- [ ] 4.3 Document the five secrets, how to update holdings after a buy, and the 60-day inactivity note in `README.md`; verify the secret names in the doc match the workflow file

## 5. Integration check

- [ ] 5.1 Add the secrets in GitHub, run the workflow by hand, and confirm one email arrives with correct weights, flags and data-missing handling; also confirm the next scheduled weekday run succeeds
