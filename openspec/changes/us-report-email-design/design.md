# Design

## Approach

Keep `render_html(report)` as the public function, but move the layout into a new module,
`us_invest/email_html.py`. The module formats data the report already holds. In `report.py`, the
shared earnings summary deliberately excludes source-check outliers from its average; the plain-text
and HTML reports use the same updated summary. Other calculations, flags and saved history do not change.

Small pure helpers, each easy to test:

| Helper | Job |
|---|---|
| `esc(text)` | `html.escape` for every dynamic string |
| `badge(text, tone)` | a coloured pill |
| `signed(value, digits, suffix)` | "+1.3%" / "-5.9%" with an arrow and a tone, or "data missing" |
| `bar(pct, scale, tone)` | one weight bar as a nested table with a percent-width cell |
| `action_box(report)` | the action line |
| `holding_card(row, scale)` | one card per symbol |
| `section(title, body)` | a titled block |

## Email-safe rules

Email clients (Gmail, Proton, Outlook) drop or break modern CSS. So:

- Layout uses nested `<table role="presentation">`, not flexbox or grid.
- All styles are inline. No `<style>` block that matters, no CSS variables.
- One column, `max-width: 640px`, centred. Fine on a phone without media queries.
- Declare `<meta charset="utf-8">` so locally saved previews decode arrows, punctuation and currency symbols.
- Keep table markup well-formed: every `<tr>` and `<td>` has a matching closing tag.
- System font stack: `-apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif`.
- No images, fonts or scripts, so nothing is blocked and nothing is tracked.
- Always set both background and text colours, so automatic dark-mode inversion keeps contrast.

## Colours and tones

Badge tones use a background and a text colour:

| Tone | Use | Background / text |
|---|---|---|
| good | gains, "nothing needs attention" | `#dcfce7` / `#166534` |
| warn | overweight, plan orders, earnings soon | `#fef3c7` / `#92400e` |
| bad | losses, data problems | `#fee2e2` / `#991b1b` |
| muted | missing values, 52-week and 200-day warnings | `#f1f5f9` / `#475569` |
| info | neutral weight and trend context | `#dbeafe` / `#1d4ed8` |
| target | target-related badge | `#e2e8f0` / `#475569` |

Bar fills use stronger colors than badges so they stand out from the `#e2e8f0` track: blue
`#2563eb` for current weight, amber `#d97706` for overweight current weight, and grey-blue
`#94a3b8` for target weight. A zero-width bar displays `0%` below the track.

Header band: dark navy `#0f172a` with white text. Page background `#f8fafc`, cards white with a
thin `#e2e8f0` border.

Colour is never the only signal. Every change carries a sign and an arrow (up or down triangle).

## Action line

Built from existing data only:

1. Orders: from `report.plan.orders`, "Plan: BUY SPY $32.86". No orders: "Plan: no purchase suggested".
2. Overweights: symbols whose flag key starts with `overweight:`.
3. Data problem: any of `portfolio_unavailable`, `missing_price:*`, `stale_prices`, `stale_holdings`,
   `holdings_date_missing`.

Tone: bad if a data problem exists, else warn if orders or overweights exist, else good.
If the plan could not be built, show `plan_error` and use the bad tone.
The colored action box contains plain text lines rather than same-color badge pills.

## Weight bars

- One shared scale for all cards: the largest of every current and target weight, rounded up,
  so bars are comparable between cards.
- Width = value / scale, clamped to 0 to 100 percent. A missing value shows no bar and "data missing".
- Two thin bars per card: "Now" and "Target". The "Now" bar is warn-coloured when it is more than
  5 points above target (the same limit as the overweight flag), otherwise blue. "Target" is grey.
- A bar is a one-row table with two cells: filled (`width: N%`) and empty. This renders in Outlook too.

## Flags

Same text and grouping as the plain-text email (`_display_flags`). Only the colour changes, chosen
from the flag key with the existing `_flag_priority`:

| Priority | Tone |
|---|---|
| 0 overweight, 1 data problems | bad if data problem, warn if overweight |
| 2 weekly jump, earnings soon, high P/E | warn |
| 3 and 4 (52-week, 200-day) | muted |

## Cards

Each card has a title row (symbol, price, day change, week change), then a two-column grid of
labelled values: weights (with bars), 50-day and 200-day distance, from 52-week high, analyst target,
look-through weight, fundamentals, P/E history, next earnings. The cell values come from the same
`_metric_cells` and helpers the text email uses, so they cannot drift apart. The EPS summary and the
P/E note reuse the existing functions.

## Earnings surprise summary

Use up to the latest four known quarterly surprise percentages. A result whose absolute surprise
is greater than 50% is marked "check source" and excluded from the average. Keep it visible with its
date and value. The beat tally still counts every quarter with an available result. If every known
quarter is a source-check outlier, say the average is unavailable and list the quarters to check.

## Preview

`email --dry-run --html-out FILE` writes `render_html(report)` to FILE. It requires `--dry-run`,
so a preview can never send or write to the sheet.

## Risks and decisions

- **Rendering differs by client.** The layout uses only features that all main clients support, but
  we cannot test every client. The check is your Proton inbox, plus the local preview in a browser.
- **Existing tests assert on HTML text.** They must keep passing, so the same words stay in the
  HTML ("At least incl. ETFs", "Earnings", the grouped flag wording). The table headers can move into
  card labels, so those tests are updated to look for the label text.
- **Dark theme is out of scope.** Explicit colours keep it readable in dark mode, but it is not designed for it.
- **No new investment advice.** The action line restates the plan and existing flags; the outlier
  threshold only qualifies the earnings summary and does not add a buy or sell rule.

## Assumptions

- Cards with a labelled grid are preferred to two wide tables, since you chose the card style.
- 640px is wide enough for desktop and narrow enough for a phone.
- Green and red are the right tones for gains and losses.
