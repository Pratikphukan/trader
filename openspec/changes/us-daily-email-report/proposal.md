# Proposal

## Why

The `us_invest` helper only answers one question: "what should I buy this month?".
It does not show whether the market or a stock looks weak, expensive or broken, so
there is no early signal to pause buying or review a holding. Checking this by hand
every day is easy to forget and easy to overdo.

A short daily email with the few metrics that matter, plus clear flags, gives that
signal without opening a terminal.

## What Changes

- Add a `check` command to `us_invest` that builds a per-stock report: price, day and
  week change, price vs 200-day average, drop from the 52-week high, forward P/E,
  and actual vs target weight. It also shows market context (VIX).
- Add informational flags for things that need attention (for example: weight far
  above target, price below the 200-day average, weekly jump above the existing
  limit, missing data). Flags do not change the existing monthly plan or add or
  remove orders; the user decides what action to take.
- Add an `email` command that sends the same report as an HTML email through
  Gmail SMTP with an app password.
- Add a GitHub Actions workflow that runs the email command on a daily schedule
  (weekdays) and can also be started by hand.
- Holdings and target mix are NOT committed. The workflow reads them from GitHub
  secrets and writes them to a temporary folder for the run.
- Slow numbers (earnings growth, margins, debt) are refreshed weekly, not daily.

No change to the existing `plan`, `record` or `deposit` behavior. The report only
reports and never places orders.

## Capabilities

### New Capabilities
- `us-daily-email-report`: the report content and flags, the email delivery, the
  scheduled run, and the privacy rules for the data used.

### Modified Capabilities
<!-- None. No existing specs for us_invest. -->

## Impact

- New code in `us_invest/` (report builder, email sender, CLI commands) and tests.
- New file `.github/workflows/us-daily-report.yml`.
- New GitHub secrets: `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `EMAIL_TO`,
  `US_INVEST_PORTFOLIO_YAML`, `US_INVEST_HOLDINGS_JSON`.
- Uses `yfinance` (already a dependency). No new Python packages; email uses the
  standard library (`smtplib`, `email`).
- The committed `us_invest/` monthly planner supplies the existing target-weight
  plan; private portfolio files remain outside Git.
- Out of scope: Indian holdings and the Groww MCP (cannot run on a schedule),
  automatic trading, and automatic rebalancing of target weights.
