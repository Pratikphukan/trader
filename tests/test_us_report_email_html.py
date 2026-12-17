"""Tests for the styled, email-safe US report renderer."""
from __future__ import annotations

from datetime import date
import re

from us_invest.email_html import (
    action_box,
    bar,
    esc,
    holding_card,
    render_html,
    shared_weight_scale,
    signed,
)
from us_invest.history import Flag, FlagChanges
from us_invest.metrics import EarningsSurprise
from us_invest.plan import Order, Plan
from us_invest.report import PortfolioReport, ReportRow, render_text

_DEFAULT_PLAN = object()


def _row(symbol: str = "MSFT", **overrides) -> ReportRow:
    values = {
        "symbol": symbol,
        "price": 100.0,
        "day_change_pct": 1.2,
        "week_change_pct": -2.5,
        "moving_average_200": 95.0,
        "high_52week": 120.0,
        "drawdown_pct": -16.7,
        "forward_pe": 18.0,
        "revenue_growth_pct": 12.0,
        "profit_margin_pct": 25.0,
        "debt_to_equity": 20.0,
        "is_etf": False,
        "current_value_usd": 20.0,
        "current_weight_pct": 20.0,
        "target_weight_pct": 15.0,
        "look_through_weight_pct": 20.0,
        "pe_history_status": "within range (365-day median 19.0)",
        "next_earnings_date": date(2027, 1, 20),
        "moving_average_50": 98.0,
        "distance_to_50d_pct": 2.0,
        "distance_to_200d_pct": 5.3,
        "analyst_target_price": 120.0,
        "analyst_target_upside_pct": 20.0,
        "earnings_surprises": (
            EarningsSurprise(date(2026, 10, 1), 2.0, 2.2, 10.0),
        ),
    }
    values.update(overrides)
    return ReportRow(**values)


def _report(
    *,
    rows=(),
    flags=(),
    plan=_DEFAULT_PLAN,
    plan_error=None,
    total_value_usd=100.0,
    total_value_inr=8400.0,
    usd_inr_rate=84.0,
    usd_inr_change_pct=0.5,
    prices_as_of=date(2026, 12, 17),
    vix=18.2,
    vix_change=0.4,
    vix_change_pct=2.3,
    ten_year_yield=4.2,
    ten_year_yield_change=-0.03,
    report_date=date(2026, 12, 17),
    data_quality="Price data: 1/1 symbols; missing displayed fields: 0.",
    history_available=True,
    business_metrics_age_days=1,
    holdings_last_updated=date(2026, 12, 10),
    flag_changes=None,
) -> PortfolioReport:
    flags = tuple(flags)
    if flag_changes is None:
        flag_changes = FlagChanges(new=flags)
    return PortfolioReport(
        report_date=report_date,
        holdings_last_updated=holdings_last_updated,
        total_value_usd=total_value_usd,
        vix=vix,
        rows=tuple(rows),
        flags=flags,
        plan=Plan(total_usd=100, budget_usd=0) if plan is _DEFAULT_PLAN else plan,
        plan_error=plan_error,
        business_metrics_age_days=business_metrics_age_days,
        flag_changes=flag_changes,
        has_previous_run=True,
        prices_as_of=prices_as_of,
        data_quality=data_quality,
        total_value_inr=total_value_inr,
        usd_inr_rate=usd_inr_rate,
        usd_inr_change_pct=usd_inr_change_pct,
        history_available=history_available,
        vix_change=vix_change,
        vix_change_pct=vix_change_pct,
        ten_year_yield=ten_year_yield,
        ten_year_yield_change=ten_year_yield_change,
    )


def test_escape_and_signed_formatters_cover_special_and_boundary_values():
    assert esc("<tag>&'") == "&lt;tag&gt;&amp;&#x27;"
    assert "▲ +1.3%" in signed(1.26, 1)
    assert "▼ -5.9%" in signed(-5.9, 1)
    assert "→ +0.0%" in signed(0, 1)
    assert "data missing" in signed(None)


def test_weight_bars_clamp_widths_handle_missing_and_share_one_scale():
    rows = (
        _row("A", current_weight_pct=31.2, target_weight_pct=40.0),
        _row("B", current_weight_pct=None, target_weight_pct=12.2),
    )
    assert shared_weight_scale(rows) == 40.0
    assert shared_weight_scale((_row("A", current_weight_pct=0, target_weight_pct=0),)) == 1.0
    assert "width:100.0%" in bar(200, 100)
    assert "width:0.0%" in bar(-20, 100)
    assert "data missing" in bar(None, 100)
    assert "background:#2563eb" in bar(25, 100, "info")
    assert "background:#94a3b8" in bar(25, 100, "target")
    assert "0%" in bar(0, 100, "info")
    assert "<img" not in bar(25, 100)


def test_action_box_covers_orders_overweights_no_orders_data_problems_and_plan_error():
    order = Order("SPY", 32.86, 1.0, 500.0, 0.0657)
    ordered = action_box(_report(
        plan=Plan(total_usd=100, budget_usd=35, orders=[order]),
        flags=(Flag("overweight:NVDA", "NVDA is overweight."),),
    ))
    assert "Plan: BUY SPY $32.86" in ordered
    assert "Overweight: NVDA." in ordered
    assert "background:#fef3c7" in ordered
    assert "border-radius:14px" not in ordered
    assert "<span" not in ordered

    no_orders = action_box(_report())
    assert "Plan: no purchase suggested." in no_orders
    assert "Nothing needs attention." in no_orders
    assert "background:#dcfce7" in no_orders

    data_problem = action_box(_report(
        flags=(Flag("missing_price:MSFT", "Data missing for MSFT: price history unavailable."),)
    ))
    assert "Data issue: Data missing for MSFT" in data_problem
    assert "background:#fee2e2" in data_problem

    plan_error = action_box(_report(plan=None, plan_error="targets are invalid"))
    assert "Plan unavailable: targets are invalid" in plan_error
    assert "background:#fee2e2" in plan_error


def test_header_and_market_chips_render_available_and_missing_data():
    available = render_html(_report())
    assert "$100.00" in available and "₹8,400.00" in available
    assert "USD/INR 84.00" in available and "▲ +0.5%" in available
    assert "prices as of 2026-12-17" in available

    report = _report(total_value_usd=None, total_value_inr=None, usd_inr_rate=None)
    rendered = render_html(report)
    assert "2026-12-17" in rendered
    assert "Portfolio value" in rendered
    assert "Portfolio value in INR" in rendered
    assert "USD/INR data missing" in rendered
    assert "recent change" in rendered
    assert "prices as of 2026-12-17" in rendered
    assert "VIX" in rendered and "▲ +0.40 pts" in rendered
    assert "US 10-year yield" in rendered and "▼ -0.03 pts" in rendered

    missing = render_html(_report(
        total_value_inr=None,
        usd_inr_rate=None,
        usd_inr_change_pct=None,
        vix=None,
        vix_change=None,
        vix_change_pct=None,
        ten_year_yield=None,
        ten_year_yield_change=None,
        prices_as_of=None,
    ))
    assert "data missing" in missing
    assert "prices as of data missing" in missing


def test_flags_use_existing_plain_text_wording_and_priority_tones():
    overweight = Flag("overweight:NVDA", "NVDA is above target.")
    trend = Flag("below_200dma:MSFT", "MSFT is below its 200-day average.")
    report = _report(
        rows=(_row(),),
        flags=(overweight, trend),
        flag_changes=FlagChanges(new=(overweight,), continuing=(trend,)),
    )
    html = render_html(report)
    plain = render_text(report)
    assert overweight.text in plain and overweight.text in html
    assert trend.text in plain and trend.text in html
    assert "New since last run" in html and "Still active" in html and "Cleared" in html
    assert "#fef3c7" in html
    assert "#f1f5f9" in html

    no_flags = Flag("nothing_needs_attention", "Nothing needs attention.")
    quiet = render_html(_report(flags=(no_flags,)))
    assert "Nothing needs attention." in quiet
    assert "#dcfce7" in quiet


def test_holding_cards_render_stock_etf_missing_values_and_overweight_tone():
    stock = _row(
        "NVDA",
        current_weight_pct=20.2,
        target_weight_pct=10.0,
        forward_pe=7.7,
        revenue_growth_pct=103.0,
    )
    card = holding_card(stock, 40)
    assert "NVDA" in card and "$100.00" in card
    assert "▲ +1.2%" in card and "▼ -2.5%" in card
    assert "P/E 7.7 (check Yahoo forward EPS estimate)" in card
    assert "background:#d97706" in card
    assert "50-day average" in card and "200-day average" in card
    assert "At least incl. ETFs" in card and "Next earnings" in card

    etf = _row(
        "SPY",
        is_etf=True,
        analyst_target_price=None,
        analyst_target_upside_pct=None,
        forward_pe=None,
        revenue_growth_pct=None,
        profit_margin_pct=None,
        debt_to_equity=None,
        next_earnings_date=None,
    )
    etf_card = holding_card(etf, 40)
    assert "SPY" in etf_card and "n/a (ETF)" in etf_card
    assert "Fundamentals" in etf_card and "ETF" in etf_card

    missing = holding_card(_row("MISS", price=None, current_weight_pct=None, day_change_pct=None), 40)
    assert "data missing" in missing


def test_full_html_is_email_safe_inline_and_keeps_report_information():
    flag = Flag("custom", "Flag says <check> & review.")
    report = _report(
        rows=(_row(),),
        flags=(flag,),
        plan=Plan(
            total_usd=100,
            budget_usd=35,
            orders=[Order("SPY", 32.86, 1.0, 500.0, 0.0657)],
            notes=["Wait for a calmer week."],
        ),
        flag_changes=FlagChanges(new=(flag,)),
    )
    output = render_html(report)

    assert '<meta charset="utf-8">' in output
    assert output.count("<tr") == output.count("</tr>")
    assert output.count("<td") == output.count("</td>")
    assert "<script" not in output.lower()
    assert "<link" not in output.lower()
    assert "<img" not in output.lower()
    assert "<style" not in output.lower()
    assert "@import" not in output.lower()
    assert "http" not in output.lower()
    assert "style=" in output.lower()
    assert re.search(r"<table[^>]*max-width:640px", output)
    assert "&lt;check&gt; &amp; review." in output
    assert "Recent earnings EPS surprise summary" in output
    assert "Data quality" in output
    assert "Holdings last updated" in output
    assert "History" in output
    assert "Business metrics cache age" in output
    assert "Wait for a calmer week." in output
    assert "This month&#x27;s existing plan" in output
    assert "Place orders yourself; this report never trades." in output
    assert "This is a rule-based portfolio report, not financial advice." in output
