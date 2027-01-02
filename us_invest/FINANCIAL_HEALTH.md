# US financial health

The collector reads a frozen S&P 500 snapshot and retrieves annual SEC
Company Facts for one manually selected block of up to 50 securities.
It stores annual observations in `us_company_financials` and never places orders.

## Configure

Add `SEC_USER_AGENT` and `SUPABASE_DB_URL` to the repository's GitHub Actions
secrets. The user agent must identify your application and a contact email,
for example `TraderFinancialCollector contact@example.com`. The email is sent
to the SEC in the HTTP User-Agent header. The database role needs permission
to create and write the financials table. The table has row level security
enabled. Use a separate read-only role for the Streamlit app where possible.

After merging the workflow to the default branch, open **US financial health**
in GitHub Actions, choose **Run workflow**, and
select a batch such as 1-50. The workflow has no schedule. Failed companies
are reported in the job log and successful writes are retained. Rerun the
same batch to retry. The last batch may contain fewer than 50 securities.
Issuers with no annual 10-K/10-K/A facts are logged as Unknown and do not
fail the workflow. SEC request and database errors still fail the run. Existing
stored records are preserved when no annual facts are available.

## Local use

From the repository root, with the same environment variables set:

```bash
python -m us_invest.financial_health --list-batches
python -m us_invest.financial_health --batch 1-50 --preview
python -m us_invest.financial_health --batch 1-50
```

Preview needs no credentials and makes no network requests. The collector
creates the table if needed. The SQL is in `us_invest/sql/us_company_financials.sql`.
Open the Streamlit dashboard and select **Financial health** in the sidebar
to view stored results. **Passing stocks** lists securities that meet the
existing rules, with sector and text filters and sortable columns. Select
**Company details** to inspect annual figures and filing sources. The shortlist
uses stored records only and includes each passing share class.

## Rules and limits

The latest five consecutive annual US GAAP periods are assessed. For nonfinancial companies, Pass needs
positive net income in 5/5 years, positive operating cash flow in at least
4/5, positive free cash flow in at least 4/5, and positive latest free cash
flow. Free cash flow is operating cash flow less payments for property,
plant and equipment. Missing values remain unknown.

Financial companies use the snapshot's sub-industry:

- Banks require positive income and book equity/assets of at least 5% in
  four of five years, including the latest year. Book equity/assets is a
  screening proxy and does not measure regulatory capital or loan quality.
- Insurers require positive income and income/year-end book equity of at
  least 5% in four of five years, including the latest year, with positive
  equity in all five. Property and casualty insurers also require claims
  below earned premiums in four of five years, including the latest year.
  This ratio excludes expenses and is not a combined ratio.
- Asset managers, insurance brokers, exchanges and payment processors use
  the existing cash flow rules. Other financial industries receive Separate
  review.

These thresholds are screening heuristics. Missing required facts produce
Unknown. The checks do not assess valuation. After deploying the sector
checks, rerun the relevant batches to populate the new metrics in Supabase.

The collector supports USD 10-K and 10-K/A facts with standard tags. Foreign
issuers, unusual tags, short histories and fiscal year changes may require
manual review. A failed fetch leaves prior records in place. The view shows
the latest stored fiscal year and filing sources, so check the date before
using a result. The snapshot source and license are in `data/README.md`.

## Valuation screening

Run **US valuation snapshots** manually in GitHub Actions after merging.
Select a batch such as `1-50`. It uses the existing `SUPABASE_DB_URL` secret
and creates `us_valuation_snapshots` if needed. There is no schedule.
Locally, run

```bash
python -m us_invest.valuation_collect --batch 1-50 --preview
python -m us_invest.valuation_collect --batch 1-50
```

Open **Financial health → Valuation** in Streamlit. The view uses trailing
and forward P/E from Yahoo Finance via yfinance, an unofficial source.
Trailing P/E drives the valuation label. Forward P/E is a supporting check.
Both medians use the same issuers with fresh, positive trailing and forward
P/E. Industry peers are preferred, with sector fallback if fewer than five
paired issuers qualify. Both company values must also be fresh and positive
for comparison. Peer count and full group size show coverage.
The 20% bands are screening heuristics. A lower multiple can reflect risk or
weak expected growth. Estimates can change or be wrong.

Only the latest observation per metric and symbol is stored. If Yahoo
temporarily omits a multiple, its previous value keeps its original date and
becomes stale after 14 days. Nonpositive multiples are Not meaningful.
The next collection run adds the trailing P/E columns to the existing table.
Rerun the desired batches to populate them. The view never writes data or
places orders.
