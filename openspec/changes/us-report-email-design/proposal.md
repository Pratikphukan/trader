# Proposal

## Why

The daily US report email is correct but hard to scan. It is a white page with bare black-border
tables and one font size. The things that matter (what to do, what is overweight, what changed) look
the same as the things that do not. You said it is "not that interesting". Your MFHelper emails
already use cards, colour badges and a clear header, so you know what better looks like.

## What Changes

- **New HTML layout for the email** (the plain-text part stays exactly as it is):
  - **Header band:** report date, portfolio value in USD, the INR value, and the recent change.
  - **Action line:** one coloured box that says what the plan suggests and which holdings are
    overweight. It is built only from data the report already has, so it adds no new advice.
  - **Market chips:** VIX and the 10-year yield as small stat chips with up/down arrows.
  - **Flags as badges:** grouped by importance, each group with its own colour.
  - **One card per holding:** price with day and week change in green or red, weight bars for
    "now" and "target", trend and fundamentals in a small grid.
  - **Earnings and plan sections** in the same card style.
- **Colour is never the only signal.** Gains and losses also carry a sign and an arrow.
- **Email-safe HTML only:** table layout, inline styles, no scripts, no external images or fonts.
  A single column about 600px wide, so it reads on a phone.
- **Preview without sending:** `email --dry-run --html-out FILE` writes the HTML so you can open
  it in a browser before any email goes out.

All numbers, flags, rules and the plain-text email are unchanged.

## Capabilities

### New Capabilities
- `us-report-email-design`: how the HTML version of the daily US report is laid out and styled.

### Modified Capabilities

None. What the report calculates does not change, only how the HTML shows it.

## Impact

- `us_invest/report.py`: `render_html` hands off to a new module and keeps its signature.
- New `us_invest/email_html.py` with the layout helpers.
- `us_invest/cli.py`: one new option, `--html-out`, on `email --dry-run`.
- Tests for the HTML. Existing report tests must keep passing.
- Not in scope: new metrics, charts as images, a dark theme, or any change to the sheet or workflow.
