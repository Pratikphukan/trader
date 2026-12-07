## Context

- `us_invest` already has: `plan.py` (pure planning logic), `prices.py` (yfinance
  quotes), `storage.py` (load/save, folder from `US_INVEST_DIR` or `data/us_invest`),
  and `cli.py` (argparse subcommands: init, status, plan, deposit, record).
- `data/us_invest/` is git-ignored, so holdings and targets exist only on the local Mac.
- The `us_invest` monthly planner is committed in this branch. Portfolio files
  remain local under `data/us_invest/` and are git-ignored.
- `yfinance` is already a dependency and is unofficial; it can return gaps or fail.

## Goals / Non-Goals

**Goals**
- A daily, readable email with a few meaningful metrics and clear flags.
- Runs without the laptop, with no personal data in the repo.

**Non-Goals**
- Trading, automatic rebalancing, Indian holdings, intraday alerts.
- Buy/sell recommendations beyond flags and the existing monthly plan.

## Decisions

1. **Two layers: pure report builder, thin I/O.** Add `us_invest/report.py` with pure
   functions that take quotes, metrics, targets and holdings and return a `Report`
   (rows, flags, plan). Add `us_invest/metrics.py` for yfinance fetches and
   `us_invest/mailer.py` for SMTP. Reason: the logic can be unit-tested with no network,
   the same way `plan.py` is.

2. **Metrics set.** Price-based (daily): last price, 1-day and ~5-day change, 200-day
   average, 52-week high, VIX. Business-based (weekly): forward P/E, revenue growth,
   profit margin, debt-to-equity (ETFs skip business metrics). Use `Ticker.history`
   for price metrics and `Ticker.info` for business metrics.

3. **Weekly refresh via a cache file.** Business metrics are saved to
   `cache/business_metrics.json` with a timestamp. A run older than 7 days refetches.
   In GitHub Actions the cache folder is saved with `actions/cache`. If the cache is
   missing, the run just refetches. Reason: avoids hitting `info` calls daily and keeps
   the email stable.

4. **Missing data is explicit.** Every metric is `float | None`. The renderer shows
   "data missing" for `None`. Flags include a "data missing for X" line when price
   data fails. One failed symbol must not fail the whole report; failure of all price
   data does fail the run.

5. **Flags are informational and do not alter the plan.** Use simple, fixed rules
   (thresholds in `Settings`, with defaults): weight over target by more than
   5 points; price below 200-day average; weekly jump above `max_week_gain_pct`
   (existing setting); drawdown from high over 20%; stale holdings; missing data.
   The report includes the unchanged output of the existing monthly plan alongside
   these flags. The report never adds or removes an order itself. The weekly-jump
   flag uses the plan's `max_week_gain_pct` threshold; the plan emits its "Wait"
   note when that symbol is otherwise an eligible buy. Forward P/E more than 30%
   above its own cached 1-year median is a possible later addition and is NOT in
   version one.

6. **Email.** Standard library `smtplib` with `smtp.gmail.com:465` (SSL), `email.message`
   with plain-text plus HTML. Credentials from env vars `GMAIL_ADDRESS`,
   `GMAIL_APP_PASSWORD`, `EMAIL_TO`. Never log them. `--dry-run` prints and sends nothing.

7. **Holdings and targets from secrets.** The workflow writes
   `US_INVEST_PORTFOLIO_YAML` and `US_INVEST_HOLDINGS_JSON` to a temp folder under
   `$RUNNER_TEMP`, then sets `US_INVEST_DIR` to it (this env var is already supported).
   The report never writes to `holdings.json`.

8. **Schedule.** `cron: "30 21 * * 1-5"` (21:30 UTC, which is 03:00 IST the next
   morning). The US market closes at 21:00 UTC in winter and 20:00 UTC in summer, so
   this time always has end-of-day data, and the email is waiting when you wake up.
   Weekdays in UTC match the Mon-Fri US sessions. Also add `workflow_dispatch`. A failed
   run fails the job, so GitHub emails the owner.

## Risks / Trade-offs

- **Holdings in secrets go stale.** Secrets are updated by hand after each buy, so the
  email's weights can be old. Mitigation: show a "holdings last updated" date (the
  newest trade date) and flag it if older than 35 days. A `us_invest export-secrets`
  helper that prints the two values is a possible later addition.
- **yfinance breaks or rate-limits on shared runner IPs.** Mitigation: retry with
  backoff, explicit "data missing", failed run if nothing was fetched.
- **GitHub disables scheduled workflows after 60 days of repo inactivity.** Mitigation:
  note it in the README; a manual run re-enables it.
- **Gmail app passwords need 2-step verification** and can be revoked. Mitigation:
  clear error message on auth failure.
- **Schedule drift.** GitHub cron can be delayed by several minutes. Acceptable.
- **Secrets are not visible in logs, but the email itself contains holdings-based
  weights.** The recipient is the owner only.

## Open Questions

- None that block the build. Defaults chosen: weekdays only, 5-point weight tolerance,
  20% drawdown flag, email to a single address.
