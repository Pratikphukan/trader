"""Pure report construction and text/HTML rendering for the daily US report."""
from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date, datetime
from collections import Counter

from us_invest.history import Flag, FlagChanges, diff_flags, look_through_weights, pe_status
from us_invest.metrics import BusinessMetrics, EarningsSurprise, PriceMetrics
from us_invest.plan import CASH, Plan, Quote, Settings, make_plan


@dataclass(frozen=True)
class ReportRow:
    symbol: str
    price: float | None
    day_change_pct: float | None
    week_change_pct: float | None
    moving_average_200: float | None
    high_52week: float | None
    drawdown_pct: float | None
    forward_pe: float | None
    revenue_growth_pct: float | None
    profit_margin_pct: float | None
    debt_to_equity: float | None
    is_etf: bool
    current_value_usd: float | None
    current_weight_pct: float | None
    target_weight_pct: float
    look_through_weight_pct: float | None = None
    pe_history_status: str = "history unavailable"
    next_earnings_date: date | None = None
    moving_average_50: float | None = None
    distance_to_50d_pct: float | None = None
    distance_to_200d_pct: float | None = None
    analyst_target_price: float | None = None
    analyst_target_upside_pct: float | None = None
    earnings_surprises: tuple[EarningsSurprise, ...] | None = None


@dataclass(frozen=True)
class PortfolioReport:
    report_date: date
    holdings_last_updated: date | None
    total_value_usd: float | None
    vix: float | None
    rows: tuple[ReportRow, ...]
    flags: tuple[Flag, ...]
    plan: Plan | None
    plan_error: str | None = None
    business_metrics_age_days: int | None = None
    flag_changes: FlagChanges = FlagChanges()
    has_previous_run: bool = False
    prices_as_of: date | None = None
    data_quality: str = ""
    total_value_inr: float | None = None
    usd_inr_rate: float | None = None
    usd_inr_change_pct: float | None = None
    history_available: bool = True
    vix_change: float | None = None
    vix_change_pct: float | None = None
    ten_year_yield: float | None = None
    ten_year_yield_change: float | None = None


def _pct_from_high(price: float | None, high: float | None) -> float | None:
    if price is None or high is None or high <= 0:
        return None
    return (price / high - 1) * 100


def _pct_from_average(price: float | None, average: float | None) -> float | None:
    if price is None or average is None or average <= 0:
        return None
    return (price / average - 1) * 100


def _parse_trade_date(trades: list[dict]) -> date | None:
    dates = []
    for trade in trades:
        if not isinstance(trade, dict):
            continue
        raw = trade.get("date")
        if not isinstance(raw, str):
            continue
        try:
            dates.append(date.fromisoformat(raw[:10]))
        except ValueError:
            continue
    return max(dates) if dates else None


def build_report(
    targets: dict[str, float],
    holdings: dict,
    monthly_budget_usd: float,
    settings: Settings,
    prices: dict[str, PriceMetrics],
    business: dict[str, BusinessMetrics],
    vix: float | None,
    *,
    today: date | None = None,
    business_fetched_at: datetime | None = None,
    history: list[dict] | None = None,
    previous_flags: tuple[Flag, ...] | list[Flag] = (),
    has_previous_run: bool = False,
    history_available: bool = True,
    inr_metrics: PriceMetrics | None = None,
    vix_metrics: PriceMetrics | None = None,
    ten_year_metrics: PriceMetrics | None = None,
) -> PortfolioReport:
    """Build rows and flags without writing holdings or changing plan decisions."""
    report_date = today or date.today()
    positions = {
        str(symbol).upper(): float(shares)
        for symbol, shares in (holdings.get("positions") or {}).items()
    }
    cash = float(holdings.get("cash_usd", 0.0))
    symbols = sorted((set(targets) | set(positions)) - {CASH})
    missing_price = {
        symbol for symbol in positions if positions[symbol] > 0
        and (prices.get(symbol) is None or prices[symbol].price is None)
    }
    all_held_prices_known = not missing_price
    total_value = cash
    if all_held_prices_known:
        total_value += sum(
            shares * (prices[symbol].price or 0.0)
            for symbol, shares in positions.items()
            if shares > 0
        )
    else:
        total_value = None

    rows: list[ReportRow] = []
    flags: list[Flag] = []
    history_rows = history or []
    for symbol in symbols:
        price_metrics = prices.get(symbol, PriceMetrics(symbol=symbol))
        business_metrics = business.get(symbol, BusinessMetrics(symbol=symbol))
        shares = positions.get(symbol, 0.0)
        current_value = (
            shares * price_metrics.price
            if price_metrics.price is not None and all_held_prices_known
            else (0.0 if shares == 0 and all_held_prices_known else None)
        )
        current_weight = (
            current_value / total_value * 100
            if current_value is not None and total_value is not None and total_value > 0
            else (0.0 if current_value == 0 and total_value == 0 else None)
        )
        drawdown = _pct_from_high(price_metrics.price, price_metrics.high_52week)
        distance_to_50d_pct = _pct_from_average(price_metrics.price, price_metrics.moving_average_50)
        distance_to_200d_pct = _pct_from_average(price_metrics.price, price_metrics.moving_average_200)
        target_price = business_metrics.analyst_target_price
        target_upside = (
            (target_price / price_metrics.price - 1) * 100
            if target_price is not None and price_metrics.price is not None and price_metrics.price > 0
            else None
        )
        status = pe_status(
            symbol,
            business_metrics.forward_pe,
            business_metrics.is_etf,
            history_rows,
            today=report_date,
        ) if history_available else None
        next_earnings_date = business_metrics.next_earnings_date
        if next_earnings_date is not None and next_earnings_date < report_date:
            next_earnings_date = None
        rows.append(
            ReportRow(
                symbol=symbol,
                price=price_metrics.price,
                day_change_pct=price_metrics.day_change_pct,
                week_change_pct=price_metrics.week_change_pct,
                moving_average_200=price_metrics.moving_average_200,
                high_52week=price_metrics.high_52week,
                drawdown_pct=drawdown,
                forward_pe=None if business_metrics.is_etf else business_metrics.forward_pe,
                revenue_growth_pct=None if business_metrics.is_etf else business_metrics.revenue_growth_pct,
                profit_margin_pct=None if business_metrics.is_etf else business_metrics.profit_margin_pct,
                debt_to_equity=None if business_metrics.is_etf else business_metrics.debt_to_equity,
                is_etf=business_metrics.is_etf,
                current_value_usd=current_value,
                current_weight_pct=current_weight,
                target_weight_pct=float(targets.get(symbol, 0.0)),
                pe_history_status=status.text if status else "history unavailable",
                next_earnings_date=next_earnings_date,
                moving_average_50=price_metrics.moving_average_50,
                distance_to_50d_pct=distance_to_50d_pct,
                distance_to_200d_pct=distance_to_200d_pct,
                analyst_target_price=target_price,
                analyst_target_upside_pct=target_upside,
                earnings_surprises=business_metrics.earnings_surprises,
            )
        )
        if price_metrics.price is None:
            flags.append(Flag(f"missing_price:{symbol}", f"Data missing for {symbol}: price history unavailable."))
        if current_weight is not None and current_weight - float(targets.get(symbol, 0.0)) > 5:
            flags.append(Flag(
                f"overweight:{symbol}",
                f"{symbol} is {current_weight:.1f}% of the portfolio, "
                f"more than 5 percentage points above its {targets.get(symbol, 0):.1f}% target."
            ))
        if (
            price_metrics.price is not None
            and price_metrics.moving_average_200 is not None
            and price_metrics.price < price_metrics.moving_average_200
        ):
            flags.append(Flag(f"below_200dma:{symbol}", f"{symbol} is below its 200-day average."))
        if (
            price_metrics.week_change_pct is not None
            and price_metrics.week_change_pct > settings.max_week_gain_pct
        ):
            flags.append(Flag(
                f"weekly_jump:{symbol}",
                f"{symbol} rose {price_metrics.week_change_pct:.1f}% in about a week, "
                f"above the plan's {settings.max_week_gain_pct:g}% weekly-jump threshold."
            ))
        if drawdown is not None and drawdown < -20:
            flags.append(Flag(f"below_52w_high:{symbol}", f"{symbol} is {abs(drawdown):.1f}% below its 52-week high."))
        if status is not None and status.is_high:
            flags.append(Flag(f"pe_high:{symbol}", f"{symbol} forward P/E is {status.text}; this is a comparison prompt, not a sell signal."))
        earnings = business_metrics.next_earnings_date
        if earnings is not None and 0 <= (earnings - report_date).days <= 7:
            flags.append(Flag(
                f"earnings_soon:{symbol}",
                f"{symbol} is expected to report earnings on {earnings.isoformat()} (within 7 days).",
            ))
    holdings_updated = _parse_trade_date(holdings.get("trades") or [])
    if holdings_updated is None:
        flags.append(Flag("holdings_date_missing", "Holdings have no recorded trade date; freshness cannot be confirmed."))
    else:
        age = (report_date - holdings_updated).days
        if age > 35:
            flags.append(Flag("stale_holdings", f"Holdings were last updated {age} days ago (over the 35-day threshold)."))
    if not all_held_prices_known:
        flags.append(Flag(
            "portfolio_unavailable",
            "Portfolio weights and monthly plan are unavailable because prices are missing for: "
            + ", ".join(sorted(missing_price))
            + "."
        ))

    price_dates = [metric.as_of for metric in prices.values() if metric.price is not None and metric.as_of]
    date_counts = Counter(price_dates)
    prices_as_of = max(date_counts, key=lambda value: (date_counts[value], value)) if date_counts else None
    if prices_as_of is not None and prices_as_of < report_date:
        flags.append(Flag(
            "stale_prices",
            f"Prices are from {prices_as_of.isoformat()}, before the report date {report_date.isoformat()}; market holidays may explain the gap.",
        ))

    direct_weights = {
        row.symbol: row.current_weight_pct
        for row in rows
        if row.current_weight_pct is not None
    }
    through = look_through_weights(
        direct_weights,
        {symbol: metric.top_holdings for symbol, metric in business.items() if metric.is_etf},
    )
    rows = [
        ReportRow(**{**row.__dict__, "look_through_weight_pct": through.get(row.symbol, row.current_weight_pct)})
        for row in rows
    ]

    quotes = {
        symbol: Quote(price=metric.price, week_change_pct=metric.week_change_pct)
        for symbol, metric in prices.items()
        if metric.price is not None
    }
    plan = None
    plan_error = None
    try:
        plan = make_plan(
            targets,
            positions,
            cash,
            quotes,
            monthly_budget_usd,
            settings,
        )
    except (KeyError, ValueError) as exc:
        plan_error = str(exc)
    if not flags:
        flags.append(Flag("nothing_needs_attention", "Nothing needs attention."))

    flag_changes = diff_flags(previous_flags, flags)
    missing_fields = 0
    for row in rows:
        metric = prices.get(row.symbol, PriceMetrics(row.symbol))
        business_metric = business.get(row.symbol, BusinessMetrics(row.symbol))
        missing_fields += sum(value is None for value in (
            metric.price, metric.day_change_pct, metric.week_change_pct,
            metric.moving_average_50, metric.moving_average_200, metric.high_52week,
        ))
        if not business_metric.is_etf:
            missing_fields += sum(value is None for value in (
                business_metric.forward_pe, business_metric.revenue_growth_pct,
                business_metric.profit_margin_pct, business_metric.debt_to_equity,
                business_metric.analyst_target_price,
            ))
            missing_fields += int(row.next_earnings_date is None)
            missing_fields += int(not row.earnings_surprises)
        missing_fields += int(row.look_through_weight_pct is None)
        missing_fields += int(row.pe_history_status in {"data missing", "history unavailable"})
    missing_fields += int(prices_as_of is None)
    missing_fields += int(inr_metrics is None or inr_metrics.price is None)
    missing_fields += int(vix is None)
    missing_fields += int(vix_metrics is None or vix_metrics.day_change is None)
    missing_fields += int(vix_metrics is None or vix_metrics.day_change_pct is None)
    missing_fields += int(ten_year_metrics is None or ten_year_metrics.price is None)
    missing_fields += int(ten_year_metrics is None or ten_year_metrics.day_change is None)
    price_count = sum(1 for symbol in symbols if prices.get(symbol) and prices[symbol].price is not None)
    business_count = sum(
        1 for symbol in symbols
        if business.get(symbol) and (
            business[symbol].is_etf or any(value is not None for value in (
                business[symbol].forward_pe, business[symbol].revenue_growth_pct,
                business[symbol].profit_margin_pct, business[symbol].debt_to_equity,
                business[symbol].analyst_target_price,
            ))
        )
    )
    data_quality = (
        f"Price data: {price_count}/{len(symbols)} symbols; business data: "
        f"{business_count}/{len(symbols)} symbols; missing displayed fields: {missing_fields}."
    )
    usd_inr_rate = inr_metrics.price if inr_metrics else None
    usd_inr_change = inr_metrics.week_change_pct if inr_metrics else None
    value_inr = total_value * usd_inr_rate if total_value is not None and usd_inr_rate is not None else None

    cache_age = None
    if business_fetched_at is not None:
        cache_age = max(0, (report_date - business_fetched_at.date()).days)
    return PortfolioReport(
        report_date=report_date,
        holdings_last_updated=holdings_updated,
        total_value_usd=total_value,
        vix=vix,
        rows=tuple(rows),
        flags=tuple(flags),
        plan=plan,
        plan_error=plan_error,
        business_metrics_age_days=cache_age,
        flag_changes=flag_changes,
        has_previous_run=has_previous_run,
        prices_as_of=prices_as_of,
        data_quality=data_quality,
        total_value_inr=value_inr,
        usd_inr_rate=usd_inr_rate,
        usd_inr_change_pct=usd_inr_change,
        history_available=history_available,
        vix_change=vix_metrics.day_change if vix_metrics else None,
        vix_change_pct=vix_metrics.day_change_pct if vix_metrics else None,
        ten_year_yield=ten_year_metrics.price if ten_year_metrics else None,
        ten_year_yield_change=ten_year_metrics.day_change if ten_year_metrics else None,
    )


def _fmt_number(value: float | None, digits: int = 2, suffix: str = "") -> str:
    return "data missing" if value is None else f"{value:,.{digits}f}{suffix}"


def _fmt_average(average: float | None, distance_pct: float | None) -> str:
    if average is None:
        return "data missing"
    distance = _fmt_number(distance_pct, 1, "%")
    if distance_pct is not None and distance_pct > 0:
        distance = f"+{distance}"
    return f"${average:,.2f} ({distance})"


def _fmt_target(price: float | None, upside_pct: float | None) -> str:
    if price is None:
        return "data missing"
    upside = _fmt_number(upside_pct, 1, "%")
    if upside_pct is not None and upside_pct > 0:
        upside = f"+{upside}"
    return f"${price:,.2f} ({upside})"


def _market_summary(report: PortfolioReport) -> str:
    vix_change = _fmt_number(report.vix_change, 2, " pts")
    if report.vix_change is not None and report.vix_change > 0:
        vix_change = f"+{vix_change}"
    vix_pct = _fmt_number(report.vix_change_pct, 1, "%")
    if report.vix_change_pct is not None and report.vix_change_pct > 0:
        vix_pct = f"+{vix_pct}"
    yield_change = _fmt_number(report.ten_year_yield_change, 2, " pts")
    if report.ten_year_yield_change is not None and report.ten_year_yield_change > 0:
        yield_change = f"+{yield_change}"
    return (
        f"Market: VIX {_fmt_number(report.vix, 2)} ({vix_change}, {vix_pct}); "
        f"US 10-year yield {_fmt_number(report.ten_year_yield, 2, '%')} ({yield_change})"
    )


def _flag_priority(flag: Flag) -> tuple[int, str]:
    key = flag.key
    if key.startswith("overweight:"):
        return 0, key
    if key in {"portfolio_unavailable", "stale_holdings", "holdings_date_missing", "stale_prices"}:
        return 1, key
    if key.startswith(("weekly_jump:", "earnings_soon:", "pe_high:")):
        return 2, key
    if key.startswith("below_52w_high:"):
        return 3, key
    if key.startswith("below_200dma:"):
        return 4, key
    return 5, key


def _display_flags(flags: tuple[Flag, ...], total_symbols: int) -> list[str]:
    """Prioritize high-impact flags and collapse repeated 200-day warnings."""
    ordered = sorted(flags, key=_flag_priority)
    below_200dma = [flag for flag in ordered if flag.key.startswith("below_200dma:")]
    if len(below_200dma) < 2:
        return [flag.text for flag in ordered]

    symbols = sorted(flag.key.split(":", 1)[1] for flag in below_200dma)
    # Only say "All" when every tracked symbol is flagged; a group can hold a subset
    # (for example the "Cleared" group), so len(symbols) is not the portfolio size.
    total = max(total_symbols, len(symbols))
    scope = f"All {total}" if len(symbols) == total else f"{len(symbols)} of {total}"
    grouped = (
        f"{scope} tracked symbols are below their 200-day average: "
        f"{', '.join(symbols)}."
    )
    displayed: list[str] = []
    group_added = False
    for flag in ordered:
        if flag.key.startswith("below_200dma:"):
            if not group_added:
                displayed.append(grouped)
                group_added = True
        else:
            displayed.append(flag.text)
    return displayed


EARNINGS_SURPRISE_CHECK_THRESHOLD_PCT = 50.0


def _earnings_surprise_pct(surprise: EarningsSurprise) -> float | None:
    if surprise.surprise_pct is not None:
        return surprise.surprise_pct
    if surprise.eps_estimate is None or surprise.reported_eps is None or surprise.eps_estimate == 0:
        return None
    return (surprise.reported_eps - surprise.eps_estimate) / abs(surprise.eps_estimate) * 100


def _earnings_surprise_summary(row: ReportRow) -> str:
    if row.is_etf:
        return f"{row.symbol}: not applicable (ETF)"
    quarters = tuple((row.earnings_surprises or ())[:4])
    if not quarters:
        return f"{row.symbol}: data missing"

    values = [(quarter, _earnings_surprise_pct(quarter)) for quarter in quarters]
    known = [(quarter, pct) for quarter, pct in values if pct is not None]
    if not known:
        return f"{row.symbol}: data missing"

    average = sum(pct for _quarter, pct in known) / len(known)
    quarter_word = "quarter" if len(known) == 1 else "quarters"
    summary = (
        f"{row.symbol}: average EPS surprise {average:+.1f}% over the last "
        f"{len(known)} {quarter_word}"
    )

    beat_results = []
    for quarter, pct in values:
        if quarter.reported_eps is not None and quarter.eps_estimate is not None:
            beat_results.append(quarter.reported_eps > quarter.eps_estimate)
        elif pct is not None:
            beat_results.append(pct > 0)
    if beat_results:
        summary += f"; beat {sum(beat_results)} of {len(beat_results)}"

    outliers = [
        f"{quarter.date.isoformat()} ({pct:+.1f}%)"
        for quarter, pct in known
        if abs(pct) > EARNINGS_SURPRISE_CHECK_THRESHOLD_PCT
    ]
    if outliers:
        summary += "; check source: " + ", ".join(outliers)
    return summary


def _metric_cells(row: ReportRow) -> list[str]:
    return [
        _fmt_number(row.price, 2, "$"),
        _fmt_number(row.day_change_pct, 1, "%"),
        _fmt_number(row.week_change_pct, 1, "%"),
        _fmt_average(row.moving_average_50, row.distance_to_50d_pct),
        _fmt_average(row.moving_average_200, row.distance_to_200d_pct),
        _fmt_number(row.drawdown_pct, 1, "%"),
        "n/a (ETF)" if row.is_etf else _fmt_target(
            row.analyst_target_price, row.analyst_target_upside_pct
        ),
        "ETF" if row.is_etf else _fmt_number(row.forward_pe, 1),
        "ETF" if row.is_etf else _fmt_number(row.revenue_growth_pct, 1, "%"),
        "ETF" if row.is_etf else _fmt_number(row.profit_margin_pct, 1, "%"),
        "ETF" if row.is_etf else _fmt_number(row.debt_to_equity, 1),
        _fmt_number(row.current_weight_pct, 1, "%"),
        _fmt_number(row.target_weight_pct, 1, "%"),
        _fmt_number(row.look_through_weight_pct, 1, "%") if row.look_through_weight_pct is not None else "data missing",
        row.pe_history_status,
        row.next_earnings_date.isoformat() if row.next_earnings_date else (
            "n/a (ETF)" if row.is_etf else "data missing"
        ),
    ]


def _trend_cells(row: ReportRow) -> list[str]:
    cells = _metric_cells(row)
    return [
        row.symbol,
        f"{cells[0]}; day {cells[1]}; week {cells[2]}",
        cells[3],
        cells[4],
        cells[6],
        cells[5],
    ]


def _portfolio_cells(row: ReportRow) -> list[str]:
    cells = _metric_cells(row)
    pe_note = (
        " (check Yahoo forward EPS estimate)"
        if (
            not row.is_etf
            and row.forward_pe is not None
            and row.forward_pe < 10
            and row.revenue_growth_pct is not None
            and row.revenue_growth_pct >= 100
        )
        else ""
    )
    fundamentals = (
        "ETF" if row.is_etf else
        f"P/E {cells[7]}{pe_note}; growth {cells[8]}; margin {cells[9]}; debt/equity {cells[10]}"
    )
    return [row.symbol, f"{cells[11]} / {cells[12]}", cells[13], fundamentals, cells[14], cells[15]]


def render_text(report: PortfolioReport) -> str:
    lines = [
        f"US portfolio daily report — {report.report_date.isoformat()}",
        f"Portfolio value: {_fmt_number(report.total_value_usd, 2, '$')}",
        _market_summary(report),
        f"Prices as of: {report.prices_as_of.isoformat() if report.prices_as_of else 'data missing'}",
        f"Data quality: {report.data_quality or 'data missing'}",
        "",
        "New since last run:",
    ]
    if not report.has_previous_run and any(flag.key != "nothing_needs_attention" for flag in report.flags):
        lines.append("- First saved run; current flags are shown as new.")
    new_flags = report.flag_changes.new
    lines.extend(f"- {text}" for text in _display_flags(new_flags, len(report.rows)))
    if all(flag.key == "nothing_needs_attention" for flag in report.flags):
        lines.append("- Nothing needs attention.")
    lines.append("Still active:")
    lines.extend(f"- {text}" for text in _display_flags(report.flag_changes.continuing, len(report.rows)))
    if not report.flag_changes.continuing:
        lines.append("- None.")
    lines.append("Cleared:")
    lines.extend(f"- {text}" for text in _display_flags(report.flag_changes.cleared, len(report.rows)))
    if not report.flag_changes.cleared:
        lines.append("- None.")
    lines.append("")
    lines.append("Price, trend, and target metrics:")
    lines.append("Symbol | Price (day; week) | 50d avg / distance | 200d avg / distance | Analyst target / upside | From 52w high")
    for row in report.rows:
        lines.append(" | ".join(_trend_cells(row)))
    lines.append("")
    lines.append("Portfolio and business metrics:")
    lines.append("Symbol | Current / target weight | At least incl. ETFs | Fundamentals | P/E history | Next Earnings")
    for row in report.rows:
        lines.append(" | ".join(_portfolio_cells(row)))
    lines.append("")
    lines.append("Recent earnings EPS surprise summary:")
    for row in report.rows:
        lines.append(f"- {_earnings_surprise_summary(row)}")
    lines.append("")
    updated = report.holdings_last_updated.isoformat() if report.holdings_last_updated else "unknown"
    lines.append(f"Holdings last updated: {updated}")
    lines.append(f"History: {'available' if report.history_available else 'history unavailable'}")
    if report.total_value_inr is None:
        lines.append("Portfolio value in INR: data missing")
    else:
        lines.append(
            f"Portfolio value in INR: ₹{report.total_value_inr:,.2f} "
            f"(USD/INR {_fmt_number(report.usd_inr_rate, 2)}; recent change {_fmt_number(report.usd_inr_change_pct, 1, '%')})"
        )
    if report.business_metrics_age_days is not None:
        lines.append(f"Business metrics cache age: {report.business_metrics_age_days} days")
    if report.plan is None:
        lines.append(f"Monthly plan unavailable: {report.plan_error or 'plan could not be built'}")
    else:
        lines.append("This month's suggested buys (place orders yourself; report never trades):")
        if report.plan.orders:
            for order in report.plan.orders:
                lines.append(
                    f"- BUY {order.symbol}: ${order.amount_usd:,.2f}, about "
                    f"{order.shares:.4f} shares at ${order.price:,.2f}; "
                    f"fee ${order.fee_usd:,.2f}"
                )
        else:
            lines.append("- No suggested orders.")
        lines.extend(f"- Note: {note}" for note in report.plan.notes)
    lines.append("")
    lines.append("This is a rule-based portfolio report, not financial advice.")
    return "\n".join(lines)


def render_html(report: PortfolioReport) -> str:
    def group(title: str, values: list[str]) -> str:
        items = values or ["None."]
        return f"<h3>{html.escape(title)}</h3><ul>" + "".join(
            f"<li>{html.escape(item)}</li>" for item in items
        ) + "</ul>"

    new_values = _display_flags(report.flag_changes.new, len(report.rows))
    if all(flag.key == "nothing_needs_attention" for flag in report.flags):
        new_values = ["Nothing needs attention."]
    first_run_note = (
        "<p>First saved run; current flags are shown as new.</p>"
        if not report.has_previous_run and any(flag.key != "nothing_needs_attention" for flag in report.flags)
        else ""
    )
    flags = (
        group("New since last run", new_values)
        + group("Still active", _display_flags(report.flag_changes.continuing, len(report.rows)))
        + group("Cleared", _display_flags(report.flag_changes.cleared, len(report.rows)))
    )
    def table_section(title: str, headers: list[str], rows: list[list[str]]) -> str:
        header_html = "".join(f"<th>{html.escape(item)}</th>" for item in headers)
        row_html = "".join(
            "<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in cells) + "</tr>"
            for cells in rows
        )
        return (
            f"<h3>{html.escape(title)}</h3><table border=\"1\" cellpadding=\"4\" cellspacing=\"0\">"
            f"<thead><tr>{header_html}</tr></thead><tbody>{row_html}</tbody></table>"
        )

    trend_table = table_section(
        "Price, trend, and target metrics",
        ["Symbol", "Price (day; week)", "50d avg / distance", "200d avg / distance", "Analyst target / upside", "From 52w high"],
        [_trend_cells(row) for row in report.rows],
    )
    portfolio_table = table_section(
        "Portfolio and business metrics",
        ["Symbol", "Current / target weight", "At least incl. ETFs", "Fundamentals", "P/E history", "Next Earnings"],
        [_portfolio_cells(row) for row in report.rows],
    )
    plan_items: list[str] = []
    if report.plan is None:
        plan_items.append(report.plan_error or "Plan could not be built.")
    elif report.plan.orders:
        for order in report.plan.orders:
            plan_items.append(
                f"BUY {order.symbol}: ${order.amount_usd:,.2f} "
                f"(about {order.shares:.4f} shares at ${order.price:,.2f}; "
                f"fee ${order.fee_usd:,.2f})"
            )
    else:
        plan_items.append("No suggested orders.")
    if report.plan is not None:
        plan_items.extend(report.plan.notes)
    plan_html = "".join(f"<li>{html.escape(item)}</li>" for item in plan_items)
    holdings_date = (
        report.holdings_last_updated.isoformat() if report.holdings_last_updated else "unknown"
    )
    earnings_surprise_items = [_earnings_surprise_summary(row) for row in report.rows]
    if not earnings_surprise_items:
        earnings_surprise_items = ["No earnings surprise history was available."]
    earnings_surprise_html = "".join(
        f"<li>{html.escape(item)}</li>" for item in earnings_surprise_items
    )
    return f"""<!doctype html>
<html><body>
<h1>US portfolio daily report — {report.report_date.isoformat()}</h1>
<p>Portfolio value: {html.escape(_fmt_number(report.total_value_usd, 2, '$'))}<br>
 {html.escape(_market_summary(report))}<br>
Prices as of: {html.escape(report.prices_as_of.isoformat() if report.prices_as_of else 'data missing')}<br>
Data quality: {html.escape(report.data_quality or 'data missing')}<br>
Portfolio value in INR: {html.escape(_fmt_number(report.total_value_inr, 2, ' INR'))} (USD/INR {html.escape(_fmt_number(report.usd_inr_rate, 2))}; recent change {html.escape(_fmt_number(report.usd_inr_change_pct, 1, '%'))})<br>
Holdings last updated: {html.escape(holdings_date)}<br>
Business metrics cache age: {html.escape(_fmt_number(report.business_metrics_age_days, 0, ' days'))}</p>
<h2>Flags</h2>
{flags}
{first_run_note}
<p>History: {html.escape('available' if report.history_available else 'history unavailable')}</p>
<h2>Portfolio metrics</h2>
{trend_table}
{portfolio_table}
<h2>Recent earnings EPS surprise summary</h2><ul>{earnings_surprise_html}</ul>
<h2>This month's existing plan</h2><ul>{plan_html}</ul>
<p>This is a rule-based portfolio report, not financial advice. The report never places orders.</p>
</body></html>"""
