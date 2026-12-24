"""Email-safe HTML rendering for the daily US portfolio report."""
from __future__ import annotations

import html
import math
from collections.abc import Iterable

from us_invest.report import (
    PortfolioReport,
    ReportRow,
    _display_flags,
    _earnings_surprise_summary,
    _flag_priority,
    _indicator_summary,
    _metric_cells,
    _portfolio_cells,
)


COLORS = {
    "good": ("#dcfce7", "#166534"),
    "warn": ("#fef3c7", "#92400e"),
    "bad": ("#fee2e2", "#991b1b"),
    "muted": ("#f1f5f9", "#475569"),
    "info": ("#dbeafe", "#1d4ed8"),
    "target": ("#e2e8f0", "#475569"),
}
BAR_COLORS = {
    "good": "#15803d",
    "warn": "#d97706",
    "bad": "#dc2626",
    "muted": "#64748b",
    "info": "#2563eb",
    "target": "#94a3b8",
}
PAGE = "#f8fafc"
NAVY = "#0f172a"
BORDER = "#e2e8f0"
TEXT = "#172033"
SUBTLE = "#64748b"
FONT = "-apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif"


def esc(value: object) -> str:
    """Escape dynamic content before placing it in HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def _tone_style(tone: str) -> tuple[str, str]:
    return COLORS.get(tone, COLORS["muted"])


def badge(text: object, tone: str = "muted") -> str:
    background, foreground = _tone_style(tone)
    return (
        f'<span style="display:inline-block;padding:4px 9px;border-radius:14px;'
        f'background:{background};color:{foreground};font-size:12px;font-weight:600;'
        f'line-height:1.4;">{esc(text)}</span>'
    )


def signed(value: float | None, digits: int = 1, suffix: str = "%") -> str:
    """Render a signed change with a text arrow; missing values stay explicit."""
    if value is None:
        return badge("data missing", "muted")
    if value > 0:
        arrow, tone = "▲", "good"
    elif value < 0:
        arrow, tone = "▼", "bad"
    else:
        arrow, tone = "→", "muted"
    return badge(f"{arrow} {value:+.{digits}f}{suffix}", tone)


def shared_weight_scale(rows: Iterable[ReportRow]) -> float:
    """Choose one ceiling for every current and target weight bar."""
    values = [
        value
        for row in rows
        for value in (row.current_weight_pct, row.target_weight_pct)
        if value is not None and math.isfinite(value) and value > 0
    ]
    return float(max(1, math.ceil(max(values, default=0.0))))


def bar(pct: float | None, scale: float, tone: str = "info") -> str:
    """Render a clamped, email-safe horizontal weight bar."""
    if pct is None:
        return badge("data missing", "muted")
    safe_scale = scale if math.isfinite(scale) and scale > 0 else 1.0
    width = max(0.0, min(100.0, pct / safe_scale * 100))
    fill = BAR_COLORS.get(tone, BAR_COLORS["muted"])
    markup = (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'border="0" style="width:100%;height:8px;border-collapse:collapse;'
        'background:#e2e8f0;border-radius:4px;">'
        '<tr><td style="height:8px;width:'
        f'{width:.1f}%;background:{fill};border-radius:4px;"></td>'
        '<td style="height:8px;"></td></tr></table>'
    )
    if pct == 0:
        markup += '<div style="margin-top:2px;color:#64748b;font-size:11px;">0%</div>'
    return markup


def _td(content: str, *, width: str | None = None, style: str = "") -> str:
    width_attr = f' width="{esc(width)}"' if width else ""
    return f'<td{width_attr} style="vertical-align:top;padding:8px;{style}">{content}</td>'


def _table(rows: str, *, style: str = "", width: str = "100%") -> str:
    return (
        f'<table role="presentation" width="{esc(width)}" cellpadding="0" cellspacing="0" '
        f'border="0" style="width:{esc(width)};border-collapse:collapse;{style}">'
        f"<tbody>{rows}</tbody></table>"
    )


def _section(title: str, body: str) -> str:
    return (
        '<tr><td style="padding:14px 0 4px;">'
        f'<h2 style="margin:0 0 8px;color:{NAVY};font-family:{FONT};font-size:18px;'
        f'line-height:1.3;">{esc(title)}</h2>{body}</td></tr>'
    )


def _field(label: str, value: str) -> str:
    return (
        f'<span style="display:block;color:{SUBTLE};font-size:11px;line-height:1.4;">'
        f"{esc(label)}</span>"
        f'<span style="display:block;color:{TEXT};font-size:13px;line-height:1.5;'
        f'overflow-wrap:anywhere;">{value}</span>'
    )


def _header(report: PortfolioReport) -> str:
    usd = "data missing" if report.total_value_usd is None else f"${report.total_value_usd:,.2f}"
    inr = "data missing" if report.total_value_inr is None else f"₹{report.total_value_inr:,.2f}"
    rate = "data missing" if report.usd_inr_rate is None else f"{report.usd_inr_rate:,.2f}"
    change = signed(report.usd_inr_change_pct, 1, "%")
    prices_as_of = report.prices_as_of.isoformat() if report.prices_as_of else "data missing"
    return (
        '<tr><td style="padding:20px;background:#0f172a;color:#ffffff;border-radius:12px;">'
        f'<div style="font-family:{FONT};font-size:12px;letter-spacing:.04em;'
        f'color:#cbd5e1;">US PORTFOLIO DAILY REPORT</div>'
        f'<div style="font-family:{FONT};font-size:22px;font-weight:700;margin:5px 0 14px;'
        f'color:#ffffff;">{esc(report.report_date.isoformat())}</div>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;border-collapse:collapse;font-family:{FONT};"><tbody><tr>'
        f'<td style="width:50%;padding:4px 8px 4px 0;color:#cbd5e1;font-size:12px;">'
        f'Portfolio value<br><strong style="color:#ffffff;font-size:18px;">{esc(usd)}</strong></td>'
        f'<td style="width:50%;padding:4px 0 4px 8px;color:#cbd5e1;font-size:12px;">'
        f'Portfolio value in INR<br><strong style="color:#ffffff;font-size:18px;">{esc(inr)}</strong></td>'
        '</tr></tbody></table>'
        f'<div style="font-family:{FONT};font-size:12px;color:#e2e8f0;margin-top:10px;">'
        f'USD/INR {esc(rate)} · recent change {change} · prices as of {esc(prices_as_of)}'
        '</div></td></tr>'
    )


def _market_chips(report: PortfolioReport) -> str:
    vix_value = "data missing" if report.vix is None else f"{report.vix:,.2f}"
    yield_value = "data missing" if report.ten_year_yield is None else f"{report.ten_year_yield:,.2f}%"
    vix = (
        f'<div style="font-size:11px;color:{SUBTLE};">VIX</div>'
        f'<div style="font-size:17px;font-weight:700;color:{TEXT};">{esc(vix_value)}</div>'
        f'<div style="margin-top:4px;">{signed(report.vix_change, 2, " pts")} '
        f'{signed(report.vix_change_pct, 1, "%")}</div>'
    )
    treasury = (
        f'<div style="font-size:11px;color:{SUBTLE};">US 10-year yield</div>'
        f'<div style="font-size:17px;font-weight:700;color:{TEXT};">{esc(yield_value)}</div>'
        f'<div style="margin-top:4px;">{signed(report.ten_year_yield_change, 2, " pts")}</div>'
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="width:100%;border-collapse:collapse;"><tbody><tr>'
        f'{_td(vix, width="50%", style=f"border:1px solid {BORDER};border-radius:10px;background:#ffffff;")}'
        '<td style="width:10px;padding:0;"></td>'
        f'{_td(treasury, width="50%", style=f"border:1px solid {BORDER};border-radius:10px;background:#ffffff;")}'
        '</tr></tbody></table>'
    )


def _data_problem_flags(report: PortfolioReport):
    prefixes = ("missing_price:",)
    exact = {"portfolio_unavailable", "stale_prices", "stale_holdings", "holdings_date_missing"}
    return tuple(
        flag for flag in report.flags
        if flag.key in exact or flag.key.startswith(prefixes)
    )


def action_box(report: PortfolioReport) -> str:
    """Summarize the existing plan, overweight flags, and data problems."""
    data_problems = _data_problem_flags(report)
    overweights = [flag.key.split(":", 1)[1] for flag in report.flags if flag.key.startswith("overweight:")]
    details: list[str] = []

    if report.plan is None:
        details.append(f"Plan unavailable: {report.plan_error or 'plan could not be built.'}")
    elif report.plan.orders:
        for order in report.plan.orders:
            details.append(f"Plan: BUY {order.symbol} ${order.amount_usd:,.2f}")
    else:
        details.append("Plan: no purchase suggested.")

    if overweights:
        details.append(f"Overweight: {', '.join(overweights)}.")
    if data_problems:
        details.extend(f"Data issue: {flag.text}" for flag in data_problems)

    if not overweights and not data_problems and report.plan is not None and not report.plan.orders:
        details.append("Nothing needs attention.")

    tone = "bad" if report.plan is None or data_problems else (
        "warn" if overweights or (report.plan is not None and report.plan.orders) else "good"
    )
    content = "".join(
        f'<div style="margin:0 0 5px;color:{_tone_style(tone)[1]};font-size:13px;line-height:1.4;">'
        f'{esc(line)}</div>'
        for line in details
    )
    background, foreground = _tone_style(tone)
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;border-collapse:collapse;background:{background};border-radius:10px;">'
        f'<tbody><tr><td style="padding:12px;color:{foreground};font-family:{FONT};">'
        f'<div style="font-size:11px;font-weight:700;text-transform:uppercase;margin-bottom:7px;">'
        f'Action summary</div>{content}</td></tr></tbody></table>'
    )


def _group_tone(text: str, raw_flags) -> str:
    if text == "Nothing needs attention.":
        return "good"
    matching = [flag for flag in raw_flags if flag.text == text]
    if matching:
        priority = min(_flag_priority(flag)[0] for flag in matching)
        if any(flag.key in {"portfolio_unavailable", "stale_prices", "stale_holdings", "holdings_date_missing"}
               or flag.key.startswith(("missing_price:",)) for flag in matching):
            return "bad"
        return {0: "warn", 1: "bad", 2: "warn", 3: "muted", 4: "muted"}.get(priority, "muted")
    if "200-day average" in text or "52-week high" in text:
        return "muted"
    return "muted"


def _flag_sections(report: PortfolioReport) -> str:
    groups = (
        ("New since last run", report.flag_changes.new),
        ("Still active", report.flag_changes.continuing),
        ("Cleared", report.flag_changes.cleared),
    )
    rows: list[str] = []
    for title, flags in groups:
        texts = _display_flags(flags, len(report.rows))
        if title == "New since last run" and all(flag.key == "nothing_needs_attention" for flag in report.flags):
            texts = ["Nothing needs attention."]
        if not texts:
            texts = ["None."]
        items = "".join(
            f'<div style="display:inline-block;margin:2px 4px 2px 0;">'
            f'{badge(text, _group_tone(text, flags))}</div>'
            for text in texts
        )
        rows.append(
            f'<tr><td style="padding:5px 0;">{_field(title, items)}</td></tr>'
        )
    if not report.has_previous_run and any(flag.key != "nothing_needs_attention" for flag in report.flags):
        rows.insert(
            0,
            f'<tr><td style="padding:4px 0 8px;color:{SUBTLE};font-size:12px;">'
            'First saved run; current flags are shown as new.</td></tr>',
        )
    return _table("".join(rows))


def holding_card(row: ReportRow, scale: float) -> str:
    """Render one holding without relying on modern CSS layout features."""
    cells = _metric_cells(row)
    portfolio_cells = _portfolio_cells(row)
    price = "data missing" if row.price is None else f"${row.price:,.2f}"
    day = signed(row.day_change_pct, 1, "%")
    week = signed(row.week_change_pct, 1, "%")
    current_tone = (
        "warn"
        if row.current_weight_pct is not None
        and row.current_weight_pct - row.target_weight_pct > 5
        else "info"
    )

    values = (
        ("50-day average", cells[3]),
        ("200-day average", cells[4]),
        ("From 52-week high", cells[5]),
        ("Analyst target / upside", cells[6]),
        ("At least incl. ETFs", portfolio_cells[2]),
        ("Fundamentals", portfolio_cells[3]),
        ("P/E history", portfolio_cells[4]),
        ("Next earnings", portfolio_cells[5]),
    )
    # Pair the labelled fields in a compact two-column table.
    paired: list[str] = []
    for index in range(0, len(values), 2):
        left = values[index]
        right = values[index + 1] if index + 1 < len(values) else ("", "")
        paired.append(
            '<tr>'
            f'<td style="width:50%;vertical-align:top;padding:6px 8px 6px 0;">{_field(left[0], esc(left[1]))}</td>'
            f'<td style="width:50%;vertical-align:top;padding:6px 0 6px 8px;">{_field(right[0], esc(right[1]))}</td>'
            '</tr>'
        )
    details = _table("".join(paired))
    return (
        '<tr><td style="padding:0 0 12px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;border-collapse:separate;border-spacing:0;background:#ffffff;'
        f'border:1px solid {BORDER};border-radius:12px;"><tbody>'
        '<tr><td style="padding:13px 14px 4px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="width:100%;border-collapse:collapse;"><tbody><tr>'
        f'<td style="font-family:{FONT};font-size:18px;font-weight:700;color:{NAVY};">{esc(row.symbol)}</td>'
        f'<td align="right" style="font-family:{FONT};font-size:20px;font-weight:700;color:{TEXT};">{esc(price)}</td>'
        '</tr><tr>'
        f'<td style="padding-top:5px;">Day {day}</td><td align="right" style="padding-top:5px;">Week {week}</td>'
        '</tr></tbody></table></td></tr>'
        f'<tr><td style="padding:4px 14px 10px;">'
        f'<div style="font-size:11px;color:{SUBTLE};">Now</div>{bar(row.current_weight_pct, scale, current_tone)}'
        f'<div style="font-size:11px;color:{SUBTLE};margin-top:7px;">Target</div>'
        f'{bar(row.target_weight_pct, scale, "target")}</td></tr>'
        f'<tr><td style="padding:4px 14px 12px;">{details}</td></tr>'
        '</tbody></table></td></tr>'
    )


def _earnings_section(report: PortfolioReport) -> str:
    summaries = [_earnings_surprise_summary(row) for row in report.rows]
    if not summaries:
        summaries = ["No earnings surprise history was available."]
    items = (
        '<tr><td style="padding:0 0 4px;color:#64748b;font-size:12px;">'
        'Recent earnings EPS surprise summary</td></tr>'
        + "".join(
        f'<tr><td style="padding:4px 0;">{badge(summary, "muted")}</td></tr>'
        for summary in summaries
        )
    )
    return _section("Earnings", _table(items))


def _indicator_section(report: PortfolioReport) -> str:
    items = [
        '<tr><td style="padding:0 0 6px;color:#64748b;font-size:12px;">'
        f'{esc("History status: " + report.indicator_history_status)}</td></tr>'
    ]
    items.extend(
        f'<tr><td style="padding:5px 0;border-top:1px solid {BORDER};">'
        f'<span style="display:block;color:{SUBTLE};font-size:11px;line-height:1.3;">{esc(row.symbol)}</span>'
        f'<span style="display:block;color:{TEXT};font-size:12px;line-height:1.4;overflow-wrap:anywhere;">'
        f'{esc(_indicator_summary(row))}</span></td></tr>'
        for row in report.rows
    )
    return _section("Indicator trends", _table("".join(items)))


def _plan_section(report: PortfolioReport) -> str:
    items: list[str] = []
    if report.plan is None:
        items.append(report.plan_error or "Plan could not be built.")
    elif report.plan.orders:
        for order in report.plan.orders:
            items.append(
                f"BUY {order.symbol}: ${order.amount_usd:,.2f} "
                f"(about {order.shares:.4f} shares at ${order.price:,.2f}; "
                f"fee ${order.fee_usd:,.2f})"
            )
    else:
        items.append("No suggested orders.")
    if report.plan is not None:
        items.extend(report.plan.notes)
    items.append("Place orders yourself; this report never trades.")
    rows = "".join(
        f'<tr><td style="padding:4px 0;">{badge(item, "warn" if item.startswith("BUY ") else "muted")}</td></tr>'
        for item in items
    )
    return _section("This month's existing plan", _table(rows))


def render_html(report: PortfolioReport) -> str:
    """Render the report as a single-column email-safe HTML page."""
    scale = shared_weight_scale(report.rows)
    cards = "".join(holding_card(row, scale) for row in report.rows)
    if not cards:
        cards = (
            '<tr><td style="padding:12px;background:#ffffff;border:1px solid #e2e8f0;'
            'color:#64748b;">No tracked holdings are available.</td></tr>'
        )

    report_meta = _table(
        '<tr>'
        f'<td style="padding:10px 0 2px;">{_field("Data quality", esc(report.data_quality or "data missing"))}</td>'
        '</tr><tr>'
        f'<td style="padding:4px 0;">{_field("Holdings last updated", esc(report.holdings_last_updated.isoformat() if report.holdings_last_updated else "unknown"))}</td>'
        '</tr><tr>'
        f'<td style="padding:4px 0;">{_field("History", esc("available" if report.history_available else "history unavailable"))}</td>'
        '</tr><tr>'
        f'<td style="padding:4px 0;">{_field("Indicator history", esc(report.indicator_history_status))}</td>'
        '</tr><tr>'
        f'<td style="padding:4px 0;">{_field("Business metrics cache age", esc("data missing" if report.business_metrics_age_days is None else f"{report.business_metrics_age_days} days"))}</td>'
        '</tr>'
    )

    flag_content = _section("Flags", _flag_sections(report))
    card_content = _section(
        "Portfolio metrics",
        '<div style="padding:0 0 8px;color:#64748b;font-size:12px;">'
        'Price, trend, and target metrics · Portfolio and business metrics</div>'
        + _table(cards),
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background:#f8fafc;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;background:{PAGE};border-collapse:collapse;"><tbody>'
        '<tr><td align="center" style="padding:12px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;max-width:640px;border-collapse:collapse;font-family:{FONT};color:{TEXT};">'
        '<tbody>'
        f'{_header(report)}'
        f'<tr><td style="padding:12px 0 4px;">{action_box(report)}</td></tr>'
        f'<tr><td style="padding:4px 0 8px;">{_market_chips(report)}</td></tr>'
        f'{flag_content}'
        f'{card_content}'
        f'{_indicator_section(report)}'
        f'{_section("Report details", report_meta)}'
        f'{_earnings_section(report)}'
        f'{_plan_section(report)}'
        '<tr><td style="padding:18px 0 8px;color:#64748b;font-size:11px;line-height:1.5;">'
        'This is a rule-based portfolio report, not financial advice. The report never places orders.'
        '</td></tr>'
        '</tbody></table></td></tr></tbody></table></body></html>'
    )
