from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest

from us_invest.history import Flag, FlagChanges, diff_flags, look_through_weights, pe_status
from us_invest.indicators import IndicatorRow
from us_invest.metrics import (
    BusinessMetrics,
    EarningsSurprise,
    PriceMetrics,
    _optional_business_data,
    fetch_business_metrics,
    parse_earnings_surprises,
    parse_next_earnings_date,
    parse_top_holdings,
    price_metrics_from_history,
)
from us_invest.plan import Settings
from us_invest.report import (
    PortfolioReport,
    ReportRow,
    _display_flags,
    _earnings_surprise_summary,
    build_report,
    render_html,
    render_text,
)
from us_invest.sheet import (
    HEADERS,
    SheetDataError,
    init_sheet,
    parse_holdings,
    parse_inputs,
    parse_settings,
    parse_targets,
    read_inputs,
    read_report_history,
    write_report_history,
)


def test_price_metrics_keep_the_last_history_date_and_handle_empty_history():
    frame = pd.DataFrame(
        {"Close": [10.0, 11.0], "High": [10.5, 11.5]},
        index=pd.to_datetime(["2026-12-07", "2026-12-08"]),
    )
    assert price_metrics_from_history("ABC", frame).as_of == date(2026, 12, 8)
    assert price_metrics_from_history("ABC", frame.iloc[0:0]).as_of is None


def test_diff_flags_groups_new_continuing_and_cleared_by_key():
    previous = [Flag("old", "old text"), Flag("same", "before")]
    current = [Flag("same", "after"), Flag("new", "new text")]

    changes = diff_flags(previous, current)

    assert [(item.key, item.text) for item in changes.new] == [("new", "new text")]
    assert [(item.key, item.text) for item in changes.continuing] == [("same", "after")]
    assert [(item.key, item.text) for item in changes.cleared] == [("old", "old text")]
    assert len(diff_flags([], current).new) == 2


def test_pe_status_requires_60_days_and_flags_more_than_30_percent_above_median():
    today = date(2026, 12, 9)
    rows = [
        {"date": (today - timedelta(days=days)).isoformat(), "symbol": "MSFT", "forward_pe": 10}
        for days in range(1, 61)
    ]
    assert pe_status("MSFT", 14, False, rows[:59], today=today).text == "building history (59 days)"
    status = pe_status("MSFT", 13, False, rows, today=today)
    assert not status.is_high  # exactly 30% is within the threshold
    status = pe_status("MSFT", 13.01, False, rows, today=today)
    assert status.is_high and "above 365-day median" in status.text
    assert pe_status("SPY", 20, True, rows, today=today).text == "not applicable (ETF)"
    assert pe_status("MSFT", None, False, rows, today=today).text == "data missing"


def test_look_through_adds_direct_and_known_etf_exposure():
    weights = look_through_weights(
        {"SPY": 40, "MSFT": 10},
        {"SPY": {"MSFT": 7.0}},
    )
    assert weights["MSFT"] == pytest.approx(12.8)
    assert weights["SPY"] == 40


def test_look_through_does_not_turn_missing_etf_data_into_zero():
    weights = look_through_weights({"SPY": 40, "MSFT": 10}, {"SPY": None})
    assert weights["MSFT"] is None


def test_optional_yahoo_data_parses_etf_holdings_and_earnings_shapes():
    holdings = pd.DataFrame(
        {"Name": ["Microsoft", "NVIDIA"], "Holding Percent": [0.08, 0.04]},
        index=pd.Index(["MSFT", "NVDA"], name="symbol"),
    )
    assert parse_top_holdings(holdings) == {"MSFT": 8.0, "NVDA": 4.0}
    today = date(2026, 12, 9)
    assert parse_next_earnings_date(
        {"Earnings Date": ["2026-12-01", "2026-12-15"]}, today=today
    ) == date(2026, 12, 15)
    assert parse_next_earnings_date({"Earnings Date": "2026-12-10"}, today=today) == date(2026, 12, 10)
    assert parse_next_earnings_date({"Earnings Date": ["2026-12-01"]}, today=today) is None
    assert parse_next_earnings_date({}, today=today) is None


def test_parse_earnings_surprises_keeps_latest_four_reported_results():
    frame = pd.DataFrame(
        {
            "EPS Estimate": [1.0, 2.0, 1.8, 1.6, 1.4, 1.2, 1.0],
            "Reported EPS": [None, 2.2, 1.7, 1.8, 1.3, 1.1, 0.9],
            "Surprise (%)": [None, 10.0, -5.56, 12.5, -7.14, -8.33, -10.0],
        },
        index=pd.to_datetime([
            "2026-12-20", "2026-10-20", "2026-07-20", "2026-04-20",
            "2026-01-20", "2025-10-20", "2025-07-20",
        ]),
    )

    results = parse_earnings_surprises(frame)

    assert results is not None
    assert [item.date for item in results] == [
        date(2026, 10, 20), date(2026, 7, 20), date(2026, 4, 20), date(2026, 1, 20),
    ]
    assert results[0].eps_estimate == 2.0
    assert results[0].reported_eps == 2.2
    assert results[0].surprise_pct == 10.0


def test_optional_yahoo_fetch_failures_do_not_escape():
    class BrokenTicker:
        @property
        def funds_data(self):
            raise RuntimeError("provider unavailable")

        @property
        def calendar(self):
            raise RuntimeError("provider unavailable")

    assert _optional_business_data(BrokenTicker()) == (None, None)


def test_business_cache_persists_etf_holdings_and_earnings_date(tmp_path):
    cache = tmp_path / "business.json"

    class FakeTicker:
        info = {"forwardPE": 20, "quoteType": "ETF"}
        funds_data = type("Funds", (), {"top_holdings": pd.DataFrame(
            {"Name": ["Microsoft"], "Holding Percent": [0.08]},
            index=pd.Index(["MSFT"], name="symbol"),
        )})()
        calendar = {"Earnings Date": ["2030-01-02"]}

    first, fetched_at = fetch_business_metrics(
        ["SPY"], cache, now=pd.Timestamp("2026-12-01", tz="UTC").to_pydatetime(),
        ticker_factory=lambda _symbol: FakeTicker(), sleep=lambda _seconds: None,
    )
    second, second_fetched_at = fetch_business_metrics(
        ["SPY"], cache, now=pd.Timestamp("2026-12-02", tz="UTC").to_pydatetime(),
        ticker_factory=lambda _symbol: (_ for _ in ()).throw(AssertionError("cache was ignored")),
        sleep=lambda _seconds: None,
    )
    assert first["SPY"].top_holdings == {"MSFT": 8.0}
    assert second["SPY"].next_earnings_date == date(2030, 1, 2)
    assert second == first and second_fetched_at == fetched_at


def test_business_cache_round_trips_analyst_target_and_earnings_surprises(tmp_path):
    cache = tmp_path / "business.json"
    earnings = pd.DataFrame(
        {
            "EPS Estimate": [2.0, 1.5],
            "Reported EPS": [2.2, 1.4],
            "Surprise (%)": [10.0, -6.67],
        },
        index=pd.to_datetime(["2026-10-20", "2026-07-20"]),
    )

    class FakeTicker:
        info = {"targetMeanPrice": 140.0, "quoteType": "EQUITY"}

        def get_earnings_dates(self, *, limit, offset):
            assert limit == 4 and offset == 1
            return earnings

    now = pd.Timestamp("2026-12-09", tz="UTC").to_pydatetime()
    first, _ = fetch_business_metrics(
        ["MSFT"], cache, now=now,
        ticker_factory=lambda _symbol: FakeTicker(), sleep=lambda _seconds: None,
    )
    second, _ = fetch_business_metrics(
        ["MSFT"], cache, now=now + pd.Timedelta(days=1),
        ticker_factory=lambda _symbol: (_ for _ in ()).throw(AssertionError("cache was ignored")),
        sleep=lambda _seconds: None,
    )

    assert first["MSFT"].analyst_target_price == 140.0
    assert first["MSFT"].earnings_surprises == (
        EarningsSurprise(date(2026, 10, 20), 2.0, 2.2, 10.0),
        EarningsSurprise(date(2026, 7, 20), 1.5, 1.4, -6.67),
    )
    assert second == first
    cached = json.loads(cache.read_text())
    assert cached["symbols"]["MSFT"]["earnings_surprises"][0]["date"] == "2026-10-20"


def test_legacy_business_cache_is_refreshed_for_new_optional_metrics(tmp_path):
    cache = tmp_path / "business.json"
    cache.write_text(json.dumps({
        "fetched_at": "2026-12-09T00:00:00+00:00",
        "symbols": {"SPY": {"symbol": "SPY", "forward_pe": 20, "is_etf": True}},
    }))

    class FakeTicker:
        info = {"forwardPE": 20, "quoteType": "ETF"}
        funds_data = type("Funds", (), {"top_holdings": pd.DataFrame(
            {"Name": ["Microsoft"], "Holding Percent": [0.08]},
            index=pd.Index(["MSFT"], name="symbol"),
        )})()
        calendar = {"Earnings Date": ["2026-12-20"]}

    calls = []
    metrics, _fetched_at = fetch_business_metrics(
        ["SPY"], cache, now=pd.Timestamp("2026-12-09", tz="UTC").to_pydatetime(),
        ticker_factory=lambda symbol: (calls.append(symbol) or FakeTicker()), sleep=lambda _seconds: None,
    )
    assert calls == ["SPY"]
    assert metrics["SPY"].top_holdings == {"MSFT": 8.0}
    assert metrics["SPY"].next_earnings_date == date(2026, 12, 20)


def test_sheet_parsers_accept_clean_rows_and_build_synthetic_holdings_date():
    targets, budget, settings, holdings = parse_inputs(
        [["symbol", "weight_pct"], ["SPY", "70"], ["CASH", "30"]],
        [["symbol", "shares"], ["SPY", "1.25"]],
        [["key", "value"], ["cash_usd", "200"], ["monthly_budget_usd", "50"],
         ["holdings_updated_on", "2026-12-08"], ["max_orders", "1"]],
    )
    assert targets == {"SPY": 70, "CASH": 30}
    assert budget == 50
    assert settings.max_orders == 1
    assert holdings["positions"] == {"SPY": 1.25}
    assert holdings["trades"] == [{"date": "2026-12-08", "type": "SHEET_UPDATE"}]


def test_sheet_read_inputs_uses_fake_google_client_and_reports_history_read_failure():
    book = FakeBook([
        FakeWorksheet("Targets", [["symbol", "weight_pct"], ["SPY", "80"], ["CASH", "20"]]),
        FakeWorksheet("Holdings", [["symbol", "shares"], ["SPY", "2"]]),
        FakeWorksheet("Settings", [["key", "value"], ["cash_usd", "100"], ["monthly_budget_usd", "50"]]),
    ])
    targets, budget, _settings, holdings = read_inputs(FakeClient(book), "sheet")
    assert targets["SPY"] == 80 and budget == 50 and holdings["positions"]["SPY"] == 2
    history, flags, available, has_run = read_report_history(FakeClient(book), "sheet")
    assert history == [] and flags == [] and not available and not has_run


@pytest.mark.parametrize(
    "rows, expected",
    [
        ([["symbol"], ["SPY"]], "Targets row 1 field weight_pct"),
        ([["symbol", "weight_pct"], ["SPY", "50"], ["CASH", "40"]], "Targets row 1 field weight_pct"),
        ([["symbol", "weight_pct"], ["SPY", ""], ["CASH", "100"]], "Targets row 2 field weight_pct"),
        ([["symbol", "weight_pct"], ["SPY", "$50"], ["CASH", "50"]], "Targets row 2 field weight_pct"),
        ([["symbol", "weight_pct"], ["SPY", "50,000"], ["CASH", "50"]], "Targets row 2 field weight_pct"),
    ],
)
def test_target_parser_is_strict(rows, expected):
    with pytest.raises(SheetDataError, match=expected):
        parse_targets(rows)


def test_holdings_and_settings_reject_negative_shares_and_blank_numbers():
    with pytest.raises(SheetDataError, match="Holdings row 2 field shares"):
        parse_holdings([["symbol", "shares"], ["SPY", "-1"]])
    with pytest.raises(SheetDataError, match="Settings row 2 field cash_usd"):
        parse_settings([["key", "value"], ["cash_usd", ""], ["monthly_budget_usd", "1"]])


def test_settings_accept_google_sheets_date_serial():
    serial = (date(2026, 12, 9) - date(1899, 12, 30)).days
    _cash, _budget, _settings, updated = parse_settings([
        ["key", "value"],
        ["cash_usd", "0"],
        ["monthly_budget_usd", "1"],
        ["holdings_updated_on", str(serial)],
    ])
    assert updated == date(2026, 12, 9)


def test_settings_reject_ambiguous_slash_dates_and_accept_unambiguous_ones():
    base = [["key", "value"], ["cash_usd", "0"], ["monthly_budget_usd", "1"]]
    with pytest.raises(SheetDataError, match="ambiguous slash-form date"):
        parse_settings([*base, ["holdings_updated_on", "05/12/2026"]])

    _cash, _budget, _settings, updated = parse_settings(
        [*base, ["holdings_updated_on", "13/05/2026"]]
    )
    assert updated == date(2026, 5, 13)


def test_report_shows_price_date_inr_exposure_earnings_and_grouped_flags():
    today = date(2026, 12, 9)
    history = [
        {"date": (today - timedelta(days=days)).isoformat(), "symbol": "MSFT", "forward_pe": 10}
        for days in range(1, 61)
    ]
    report = build_report(
        {"SPY": 50, "MSFT": 40, "OLD": 0, "CASH": 10},
        {"cash_usd": 0, "positions": {"SPY": 2, "MSFT": 2}, "trades": [{"date": today.isoformat()}]},
        50,
        Settings(),
        {
            "SPY": PriceMetrics("SPY", 100, as_of=today),
            "MSFT": PriceMetrics("MSFT", 100, as_of=today),
            "OLD": PriceMetrics("OLD", 50, as_of=today),
        },
        {
            "SPY": BusinessMetrics("SPY", is_etf=True, top_holdings={"MSFT": 5}),
            "MSFT": BusinessMetrics("MSFT", forward_pe=14, next_earnings_date=today + timedelta(days=7)),
            "OLD": BusinessMetrics("OLD", next_earnings_date=today - timedelta(days=1)),
        },
        18,
        today=today,
        history=history,
        has_previous_run=True,
        previous_flags=[Flag("old", "previous issue"), Flag("overweight:MSFT", "older overweight wording")],
        inr_metrics=PriceMetrics("INR=X", 84, week_change_pct=1.2, as_of=today),
    )
    text = render_text(report)
    html = render_html(report)
    row = next(row for row in report.rows if row.symbol == "MSFT")
    expired_earnings_row = next(row for row in report.rows if row.symbol == "OLD")

    assert report.prices_as_of == today
    assert report.total_value_inr == 33_600
    assert row.look_through_weight_pct == pytest.approx(52.5)
    assert row.pe_history_status.startswith("14.0, 40% above")
    assert any(flag.key == "pe_high:MSFT" for flag in report.flag_changes.new)
    assert any(flag.key == "earnings_soon:MSFT" for flag in report.flag_changes.new)
    assert expired_earnings_row.next_earnings_date is None
    assert "New since last run" in text and "Still active" in text and "Cleared" in text
    assert "Prices as of: 2026-12-09" in text and "Portfolio value in INR" in text
    assert "At least incl. ETFs" in html and "Earnings" in html
    assert "previous issue" in html
    assert "older overweight wording" not in html


def test_active_flags_prioritize_overweights_and_group_repeated_200_day_warnings():
    flags = (
        Flag("below_200dma:SPY", "SPY is below its 200-day average."),
        Flag("overweight:QQQ", "QQQ is 39.5% of the portfolio, more than 5 points above target."),
        Flag("below_200dma:MSFT", "MSFT is below its 200-day average."),
        Flag("below_200dma:GOOGL", "GOOGL is below its 200-day average."),
        Flag("overweight:NVDA", "NVDA is 20.2% of the portfolio, more than 5 points above target."),
        Flag("below_200dma:NVDA", "NVDA is below its 200-day average."),
        Flag("below_200dma:QQQ", "QQQ is below its 200-day average."),
    )
    report = PortfolioReport(
        report_date=date(2026, 12, 14),
        holdings_last_updated=None,
        total_value_usd=100,
        vix=None,
        rows=(),
        flags=flags,
        plan=None,
        flag_changes=FlagChanges(continuing=flags),
        has_previous_run=True,
    )

    text = render_text(report)
    rendered_html = render_html(report)
    active = text.split("Still active:\n", 1)[1].split("\nCleared:", 1)[0]

    assert active.splitlines() == [
        "- NVDA is 20.2% of the portfolio, more than 5 points above target.",
        "- QQQ is 39.5% of the portfolio, more than 5 points above target.",
        "- All 5 tracked symbols are below their 200-day average: GOOGL, MSFT, NVDA, QQQ, SPY.",
    ]
    assert rendered_html.index("NVDA is 20.2%") < rendered_html.index("QQQ is 39.5%")
    assert "All 5 tracked symbols are below their 200-day average" in rendered_html


def _row(symbol):
    return ReportRow(
        symbol=symbol, price=10.0, day_change_pct=0.0, week_change_pct=0.0,
        moving_average_200=None, high_52week=None, drawdown_pct=None, forward_pe=None,
        revenue_growth_pct=None, profit_margin_pct=None, debt_to_equity=None,
        is_etf=False, current_value_usd=10.0, current_weight_pct=20.0, target_weight_pct=20.0,
    )


def _below_200dma(*symbols):
    return tuple(Flag(f"below_200dma:{s}", f"{s} is below its 200-day average.") for s in symbols)


def test_grouped_200_day_warning_says_all_only_when_every_symbol_is_flagged():
    flags = _below_200dma("GOOGL", "MSFT")
    assert _display_flags(flags, 6) == [
        "2 of 6 tracked symbols are below their 200-day average: GOOGL, MSFT."
    ]
    assert _display_flags(flags, 2) == [
        "All 2 tracked symbols are below their 200-day average: GOOGL, MSFT."
    ]


def _below_high(**drops):
    return tuple(
        Flag(f"below_52w_high:{s}", f"{s} is {pct:.1f}% below its 52-week high.")
        for s, pct in drops.items()
    )


def test_52_week_high_warnings_are_grouped_biggest_drop_first():
    flags = _below_high(GOOGL=35.7, MSFT=24.5, NVDA=51.0)
    assert _display_flags(flags, 5) == [
        "Below their 52-week high: NVDA 51.0%, GOOGL 35.7%, MSFT 24.5%."
    ]


def test_single_52_week_high_warning_is_not_grouped():
    assert _display_flags(_below_high(NVDA=51.0), 5) == ["NVDA is 51.0% below its 52-week high."]


def test_52_week_group_with_unreadable_size_is_left_as_separate_lines():
    flags = (
        Flag("below_52w_high:AAA", "AAA is 30.0% below its 52-week high."),
        Flag("below_52w_high:BBB", "BBB dropped a lot."),
    )
    assert _display_flags(flags, 5) == ["AAA is 30.0% below its 52-week high.", "BBB dropped a lot."]


def test_both_groups_keep_priority_order_and_other_flags_stay_separate():
    flags = (
        *_below_200dma("GOOGL", "MSFT"),
        *_below_high(GOOGL=35.7, MSFT=24.5),
        Flag("overweight:NVDA", "NVDA is 19.6% of the portfolio, more than 5 points above target."),
        Flag("holdings_date_missing", "Holdings have no recorded trade date."),
    )
    assert _display_flags(flags, 5) == [
        "NVDA is 19.6% of the portfolio, more than 5 points above target.",
        "Holdings have no recorded trade date.",
        "Below their 52-week high: GOOGL 35.7%, MSFT 24.5%.",
        "2 of 5 tracked symbols are below their 200-day average: GOOGL, MSFT.",
    ]


def test_52_week_group_shows_in_both_text_and_html_email():
    flags = _below_high(GOOGL=35.7, MSFT=24.5, NVDA=51.0)
    report = PortfolioReport(
        report_date=date(2026, 12, 15), holdings_last_updated=None, total_value_usd=100,
        vix=None, rows=(), flags=flags, plan=None,
        flag_changes=FlagChanges(continuing=flags), has_previous_run=True,
    )
    for output in (render_text(report), render_html(report)):
        assert "Below their 52-week high: NVDA 51.0%, GOOGL 35.7%, MSFT 24.5%." in output
        assert "GOOGL is 35.7% below" not in output


def test_single_200_day_warning_is_not_grouped():
    assert _display_flags(_below_200dma("MSFT"), 5) == ["MSFT is below its 200-day average."]


def test_each_flag_group_is_counted_against_the_portfolio_size_in_the_email():
    rows = tuple(_row(symbol) for symbol in ("AAA", "BBB", "CCC", "DDD", "EEE"))
    flags = _below_200dma("AAA", "BBB")
    report = PortfolioReport(
        report_date=date(2026, 12, 14),
        holdings_last_updated=None,
        total_value_usd=100,
        vix=None,
        rows=rows,
        flags=flags,
        plan=None,
        flag_changes=FlagChanges(new=_below_200dma("AAA", "BBB"), cleared=_below_200dma("CCC", "DDD")),
        has_previous_run=True,
    )
    for output in (render_text(report), render_html(report)):
        assert "2 of 5 tracked symbols are below their 200-day average: AAA, BBB." in output
        assert "2 of 5 tracked symbols are below their 200-day average: CCC, DDD." in output
        assert "All 2 tracked symbols" not in output


def test_report_marks_old_prices_and_shows_nothing_needs_attention():
    report = build_report(
        {"SPY": 90, "CASH": 10},
        {"cash_usd": 100, "positions": {}, "trades": [{"date": "2026-12-09"}]},
        10,
        Settings(),
        {"SPY": PriceMetrics("SPY", 100, as_of=date(2026, 12, 8))},
        {},
        None,
        today=date(2026, 12, 9),
    )
    assert any(flag.key == "stale_prices" for flag in report.flags)
    assert "Nothing needs attention." not in render_text(report)

    no_flags = build_report(
        {"SPY": 90, "CASH": 10},
        {"cash_usd": 100, "positions": {}, "trades": [{"date": "2026-12-09"}]},
        10,
        Settings(),
        {"SPY": PriceMetrics("SPY", 100, as_of=date(2026, 12, 9))},
        {},
        None,
        today=date(2026, 12, 9),
        has_previous_run=True,
    )
    assert "Nothing needs attention." in render_text(no_flags)
    assert "Nothing needs attention." in render_html(no_flags)


def test_report_uses_history_unavailable_without_stopping_render():
    report = build_report(
        {"SPY": 100}, {"cash_usd": 0, "positions": {}, "trades": []}, 0,
        Settings(), {"SPY": PriceMetrics("SPY", 100)}, {}, None,
        history_available=False,
    )
    assert report.rows[0].pe_history_status == "history unavailable"
    assert "history unavailable" in render_text(report)


def test_data_quality_counts_missing_symbol_and_metric_and_inr_can_be_missing():
    report = build_report(
        {"SPY": 50, "MSFT": 40, "CASH": 10},
        {"cash_usd": 20, "positions": {"MSFT": 1}, "trades": [{"date": "2026-12-09"}]},
        0,
        Settings(),
        {"SPY": PriceMetrics("SPY", 100), "MSFT": PriceMetrics("MSFT", error="missing")},
        {"SPY": BusinessMetrics("SPY", is_etf=True), "MSFT": BusinessMetrics("MSFT")},
        None,
        today=date(2026, 12, 9),
    )
    text = render_text(report)
    assert "Price data: 1/2 symbols" in report.data_quality
    assert "missing displayed fields" in report.data_quality
    assert "Portfolio value: data missing" in text
    assert "Portfolio value in INR: data missing" in text


def test_data_quality_does_not_count_etf_earnings_as_missing():
    today = date(2026, 12, 9)
    report = build_report(
        {"SPY": 100, "CASH": 0},
        {"cash_usd": 0, "positions": {"SPY": 1}, "trades": []},
        0,
        Settings(),
        {
            "SPY": PriceMetrics(
                "SPY", price=100, day_change_pct=0, week_change_pct=0,
                moving_average_50=100, moving_average_200=100, high_52week=100,
                as_of=today,
            ),
        },
        {"SPY": BusinessMetrics("SPY", is_etf=True, top_holdings={"MSFT": 5})},
        18,
        today=today,
        inr_metrics=PriceMetrics("INR=X", price=84, week_change_pct=0, as_of=today),
        vix_metrics=PriceMetrics("^VIX", price=18, day_change=0, day_change_pct=0, as_of=today),
        ten_year_metrics=PriceMetrics("^TNX", price=4.2, day_change=0, as_of=today),
    )

    text = render_text(report)
    etf_rows = [line for line in text.splitlines() if line.startswith("SPY |")]

    assert "missing displayed fields: 0" in report.data_quality
    assert len(etf_rows) == 2
    assert all("n/a (ETF)" in line for line in etf_rows)
    assert all("data missing" not in line for line in etf_rows)


def test_new_market_and_stock_metrics_render_in_compact_email_tables():
    today = date(2026, 12, 9)
    surprise = EarningsSurprise(today - timedelta(days=30), 2.0, 2.2, 10.0)
    partial_surprise = EarningsSurprise(today - timedelta(days=60), None, 1.2, None)
    report = build_report(
        {"MSFT": 100},
        {"cash_usd": 0, "positions": {"MSFT": 1}, "trades": []},
        0,
        Settings(),
        {
            "MSFT": PriceMetrics(
                "MSFT", price=110, day_change_pct=1.0, week_change_pct=2.0,
                moving_average_50=100, moving_average_200=120, high_52week=150,
                as_of=today,
            ),
        },
        {"MSFT": BusinessMetrics(
            "MSFT", analyst_target_price=132,
            earnings_surprises=(surprise, partial_surprise),
        )},
        20,
        today=today,
        inr_metrics=PriceMetrics("INR=X", price=84, week_change_pct=0, as_of=today),
        vix_metrics=PriceMetrics("^VIX", price=20, day_change=1.2, day_change_pct=6.4, as_of=today),
        ten_year_metrics=PriceMetrics("^TNX", price=4.2, day_change=0.04, as_of=today),
    )

    text = render_text(report)
    rendered_html = render_html(report)
    assert "50d avg / distance" in text and "$100.00 (+10.0%)" in text
    assert "$120.00 (-8.3%)" in text and "$132.00 (+20.0%)" in text
    assert "VIX 20.00 (+1.20 pts, +6.4%)" in text
    assert "US 10-year yield 4.20% (+0.04 pts)" in text
    assert "Recent earnings EPS surprise summary:" in text
    assert "MSFT: average EPS surprise +10.0% over the last 1 quarter; beat 1 of 1" in text
    assert "actual EPS" not in text
    assert "$data missing" not in text and "$data missing" not in rendered_html
    assert "<thead>" not in rendered_html
    assert "50-day average" in rendered_html and "200-day average" in rendered_html
    assert "Price, trend, and target metrics" in rendered_html
    assert "Portfolio and business metrics" in rendered_html


def test_earnings_surprise_summary_flags_large_moves_and_reports_four_quarter_average():
    today = date(2026, 12, 14)
    surprises = (
        EarningsSurprise(date(2026, 10, 28), 3.01, 2.12, -29.5),
        EarningsSurprise(date(2026, 7, 22), 2.90, 9.11, 214.2),
        EarningsSurprise(date(2026, 4, 29), 2.67, 5.11, 91.6),
        EarningsSurprise(date(2026, 2, 4), 2.64, 2.82, 7.0),
    )
    report = build_report(
        {"GOOGL": 100},
        {"cash_usd": 0, "positions": {"GOOGL": 1}, "trades": []},
        0,
        Settings(),
        {"GOOGL": PriceMetrics("GOOGL", price=100)},
        {"GOOGL": BusinessMetrics("GOOGL", earnings_surprises=surprises)},
        None,
        today=today,
    )

    text = render_text(report)
    rendered_html = render_html(report)
    summary = (
        "GOOGL: average EPS surprise -11.2% over 2 of the last 4 quarters "
        "(excluding 2 check-source outliers); beat 3 of 4; "
        "check source: 2026-07-22 (+214.2%), 2026-04-29 (+91.6%)"
    )

    assert summary in text
    assert summary in rendered_html
    assert "actual EPS" not in text and "2026-07-22: actual" not in rendered_html


def test_earnings_surprise_summary_has_no_average_when_all_quarters_need_source_check():
    row = replace(
        _row("GOOGL"),
        earnings_surprises=(
            EarningsSurprise(date(2026, 10, 28), 1.0, 2.0, 100.0),
            EarningsSurprise(date(2026, 7, 22), 1.0, 0.4, -60.0),
        ),
    )

    summary = _earnings_surprise_summary(row)

    assert "average EPS surprise unavailable; all 2 known quarters need source checks" in summary
    assert "; beat 1 of 2; " in summary
    assert "check source: 2026-10-28 (+100.0%), 2026-07-22 (-60.0%)" in summary


def test_indicator_summary_and_event_flags_use_saved_history():
    today = date(2026, 12, 24)
    current = IndicatorRow(
        date=today,
        symbol="MSFT",
        close=90.0,
        sma50=95.0,
        sma200=100.0,
        rsi14=75.0,
        macd=2.2,
        macd_signal=1.8,
        volume_ratio=2.5,
        beta=1.1,
        drawdown_60d=-12.0,
        volatility_20d=25.0,
    )
    previous_rows = []
    for days_ago in range(1, 13):
        previous_rows.append({
            "date": today - timedelta(days=days_ago),
            "symbol": "MSFT",
            "close": 100.0 if days_ago == 1 else 98.0,
            "sma200": 95.0,
            "rsi14": 61.0 if days_ago == 10 else 58.0,
        })
    report = build_report(
        {"MSFT": 100.0},
        {"cash_usd": 0.0, "positions": {"MSFT": 1.0}, "trades": [{"date": today.isoformat()}]},
        0.0,
        Settings(),
        {"MSFT": PriceMetrics("MSFT", price=90.0, moving_average_200=100.0, as_of=today)},
        {},
        None,
        today=today,
        indicator_values={"MSFT": current},
        indicator_history=previous_rows,
        indicator_history_status="available",
    )

    row = report.rows[0]
    assert row.rsi14_10d_ago == 61.0
    compact_line = "RSI 75 (61 10d) · below 200d · MACD +2.20/+1.80"
    assert compact_line in render_text(report)
    assert compact_line in render_html(report)
    assert "volume 2.5x · beta 1.1 · DD60 -12% · vol20 25% ann." in render_html(report)
    assert {
        "rsi_overbought:MSFT",
        "volume_spike:MSFT",
        "cross_below_200dma:MSFT",
    }.issubset({flag.key for flag in report.flags})


def test_indicator_history_building_and_short_history_are_explicit():
    today = date(2026, 12, 24)
    report = build_report(
        {"ANT": 100.0},
        {"cash_usd": 0.0, "positions": {}, "trades": [{"date": today.isoformat()}]},
        0.0,
        Settings(),
        {"ANT": PriceMetrics("ANT", price=20.0, as_of=today)},
        {},
        None,
        today=today,
        indicator_values={"ANT": IndicatorRow(
            date=today, symbol="ANT", close=20.0, sma50=None, sma200=None,
            rsi14=None, macd=None, macd_signal=None, volume_ratio=None, beta=None,
            drawdown_60d=None, volatility_20d=None,
        )},
        indicator_history_status="available",
    )

    rendered = render_text(report)
    assert "RSI n/a" in rendered
    assert "200d n/a" in rendered


class FakeWorksheet:
    def __init__(self, title, values=None):
        self.title = title
        self.values = values or []
        self.book = None

    def get_all_values(self, **_kwargs):
        return self.values

    def clear(self):
        self.values = []

    def update(self, values, range_name=None):
        self.values = values

    def append_row(self, row, value_input_option=None):
        self.values.append(row)

    def update_cell(self, row, column, value):
        while len(self.values) < row:
            self.values.append([])
        while len(self.values[row - 1]) < column:
            self.values[row - 1].append("")
        self.values[row - 1][column - 1] = value

    def update_title(self, title):
        if self.book is not None:
            self.book.tabs.pop(self.title, None)
            self.book.tabs[title] = self
        self.title = title


class FakeBook:
    def __init__(self, worksheets=None):
        self.tabs = {ws.title: ws for ws in (worksheets or [])}
        for ws in self.tabs.values():
            ws.book = self

    def worksheets(self):
        return list(self.tabs.values())

    def worksheet(self, title):
        return self.tabs[title]

    def add_worksheet(self, title, rows, cols):
        ws = FakeWorksheet(title)
        ws.book = self
        self.tabs[title] = ws
        return ws


class FakeClient:
    def __init__(self, book):
        self.book = book

    def open_by_key(self, _sheet_id):
        return self.book


def test_sheet_init_creates_all_six_tabs_from_local_files(tmp_path):
    config = tmp_path / "portfolio.yaml"
    config.write_text("targets:\n  SPY: 80\n  CASH: 20\nmonthly_budget_usd: 50\n")
    holdings = tmp_path / "holdings.json"
    holdings.write_text(json.dumps({"cash_usd": 100, "positions": {"SPY": 1}, "trades": []}))
    book = FakeBook()

    init_sheet(FakeClient(book), "sheet", config, holdings)

    assert set(HEADERS) <= set(book.tabs)
    assert len(book.tabs) == 6
    assert book.tabs["Targets"].values[1] == ["SPY", 80]
    assert book.tabs["Settings"].values[1] == ["cash_usd", 100]


def test_sheet_init_reuses_blank_default_tab_as_targets(tmp_path):
    config = tmp_path / "portfolio.yaml"
    config.write_text("targets:\n  SPY: 80\n  CASH: 20\n")
    holdings = tmp_path / "holdings.json"
    holdings.write_text('{"cash_usd": 0, "positions": {}}')
    book = FakeBook([FakeWorksheet("Sheet1")])

    init_sheet(FakeClient(book), "sheet", config, holdings)

    assert len(book.tabs) == 6
    assert "Sheet1" not in book.tabs
    assert book.tabs["Targets"].values[0] == HEADERS["Targets"]


def test_sheet_init_refuses_existing_tab_data_without_force(tmp_path):
    config = tmp_path / "portfolio.yaml"
    config.write_text("targets:\n  SPY: 80\n  CASH: 20\n")
    holdings = tmp_path / "holdings.json"
    holdings.write_text('{"cash_usd": 0, "positions": {}}')
    book = FakeBook([FakeWorksheet("Targets", [["symbol", "weight_pct"], ["MSFT", "100"]])])

    with pytest.raises(SheetDataError, match="Targets already has data"):
        init_sheet(FakeClient(book), "sheet", config, holdings)


def test_history_write_upserts_same_day_and_replaces_flags():
    book = FakeBook([
        FakeWorksheet("PE_History", [
            [*HEADERS["PE_History"], "note"],
            ["2026-12-09", "MSFT", "10", "keep this manual note"],
        ]),
        FakeWorksheet("Flags_Last", [HEADERS["Flags_Last"], ["old", "old flag", "2026-12-08"]]),
        FakeWorksheet("Run_Log", [HEADERS["Run_Log"]]),
    ])
    client = FakeClient(book)
    business = {
        "MSFT": BusinessMetrics("MSFT", forward_pe=12.0),
        "NVDA": BusinessMetrics("NVDA", forward_pe=18.5),
    }
    for _ in range(2):
        write_report_history(client, "sheet", date(2026, 12, 9), business, (Flag("new", "new flag"),), "quality")

    assert book.tabs["PE_History"].values == [
        [*HEADERS["PE_History"], "note"],
        ["2026-12-09", "MSFT", 12.0, "keep this manual note"],
        ["2026-12-09", "NVDA", 18.5, ""],
    ]
    assert book.tabs["Flags_Last"].values[1] == ["new", "new flag", "2026-12-09"]
    assert len(book.tabs["Run_Log"].values) == 3
    assert book.tabs["Run_Log"].values[-1][1] == 1
    assert type(book.tabs["Run_Log"].values[-1][1]) is int


def test_failed_pe_history_cell_write_keeps_existing_history():
    original = [HEADERS["PE_History"], ["2026-12-09", "MSFT", "10"]]

    class FailingWorksheet(FakeWorksheet):
        def update_cell(self, _row, _column, _value):
            raise RuntimeError("simulated Sheets write failure")

    book = FakeBook([
        FailingWorksheet("PE_History", [row[:] for row in original]),
        FakeWorksheet("Flags_Last", [HEADERS["Flags_Last"]]),
        FakeWorksheet("Run_Log", [HEADERS["Run_Log"]]),
    ])
    with pytest.raises(SheetDataError, match="report email was already sent"):
        write_report_history(
            FakeClient(book), "sheet", date(2026, 12, 9),
            {"MSFT": BusinessMetrics("MSFT", forward_pe=12)},
            (Flag("new", "new flag"),), "quality",
        )
    assert book.tabs["PE_History"].values == original


def test_google_sheet_client_errors_do_not_echo_credentials(monkeypatch):
    from us_invest import sheet

    secret = "sensitive-private-key-sentinel"
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", secret)
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_FILE", raising=False)
    with pytest.raises(RuntimeError) as exc:
        sheet.build_google_client()
    assert secret not in str(exc.value)

    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    with pytest.raises(RuntimeError, match="Set GOOGLE_SERVICE_ACCOUNT_JSON"):
        sheet.build_google_client()


def _patch_sheet_cli(monkeypatch, *, send=None, write=None, history_available=True):
    from us_invest import cli

    targets = {"SPY": 90, "CASH": 10}
    holdings = {"cash_usd": 100, "positions": {}, "trades": [{"date": "2026-12-09"}]}
    monkeypatch.setenv("GOOGLE_SHEET_ID", "sheet-id-sentinel")
    monkeypatch.setattr(cli.sheet, "build_google_client", lambda: object())
    monkeypatch.setattr(cli.sheet, "read_inputs", lambda *args: (targets, 20, Settings(), holdings))
    monkeypatch.setattr(cli.sheet, "read_report_history", lambda *args: ([], [], history_available, False))
    writes = []
    monkeypatch.setattr(
        cli.sheet,
        "write_report_history",
        lambda *args: (write(*args) if write else writes.append(args)),
    )
    monkeypatch.setattr(
        cli,
        "fetch_price_metrics",
        lambda symbols: {symbol: PriceMetrics(symbol, 100, as_of=date(2026, 12, 9)) for symbol in symbols},
    )
    monkeypatch.setattr(cli, "fetch_business_metrics", lambda *args: ({}, None))
    if send:
        monkeypatch.setattr(cli, "send_report", send)
    else:
        monkeypatch.setattr(cli, "send_report", lambda *args: None)
    return cli, writes


def test_email_html_preview_requires_dry_run_and_does_not_send_or_write(tmp_path, monkeypatch, capsys):
    emails = []
    cli, writes = _patch_sheet_cli(
        monkeypatch,
        send=lambda report, *_args: emails.append(render_html(report)),
    )
    output_path = tmp_path / "report.html"
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "mail-secret-sentinel")
    monkeypatch.setenv("EMAIL_TO", "recipient@example.com")

    assert cli.main(["email", "--dry-run", "--html-out", str(output_path)]) == 0
    captured = capsys.readouterr()
    assert "HTML preview written to" in captured.out
    assert "<html>" in output_path.read_text()
    assert writes == []
    assert emails == []

    assert cli.main(["email", "--html-out", str(output_path)]) == 2
    failed = capsys.readouterr()
    assert "--html-out requires --dry-run" in failed.err
    assert writes == []
    assert emails == []


def test_sheet_check_and_email_dry_run_are_read_only_and_keep_sheet_values_out_of_logs(monkeypatch, capsys):
    emails = []
    cli, writes = _patch_sheet_cli(monkeypatch, send=lambda report, *_args: emails.append(render_html(report)))
    sentinel = "private-holdings-sentinel"
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", sentinel)
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "mail-secret-sentinel")
    monkeypatch.setenv("EMAIL_TO", "recipient@example.com")

    assert cli.main(["check"]) == 0
    check_capture = capsys.readouterr()
    assert "Source: Google Sheet." in check_capture.err
    assert sentinel not in check_capture.out + check_capture.err
    assert "sheet-id-sentinel" not in check_capture.out + check_capture.err
    assert cli.main(["email", "--dry-run"]) == 0
    dry_capture = capsys.readouterr()
    assert "Dry run: no email was sent." in dry_capture.out
    assert sentinel not in dry_capture.out + dry_capture.err
    assert "mail-secret-sentinel" not in dry_capture.out + dry_capture.err
    assert writes == []

    assert cli.main(["email"]) == 0
    email_capture = capsys.readouterr()
    assert email_capture.out.strip() == "Email sent."
    assert "SPY" not in email_capture.out + email_capture.err
    assert sentinel not in email_capture.out + email_capture.err
    assert len(writes) == 1
    assert len(emails) == 1
    assert sentinel not in emails[0]
    assert "mail-secret-sentinel" not in emails[0]
    assert "sheet-id-sentinel" not in emails[0]


def test_failed_email_does_not_write_sheet_history(monkeypatch):
    from us_invest.mailer import MailerError

    def failed_send(*_args):
        raise MailerError("smtp failure")

    cli, writes = _patch_sheet_cli(monkeypatch, send=failed_send)
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "mail-secret-sentinel")
    monkeypatch.setenv("EMAIL_TO", "recipient@example.com")

    assert cli.main(["email"]) == 2
    assert writes == []


def test_sheet_write_error_after_send_exits_without_resending(monkeypatch):
    sends = []

    def send(*_args):
        sends.append(True)

    def failed_write(*_args):
        raise RuntimeError("write failed")

    cli, _ = _patch_sheet_cli(monkeypatch, send=send, write=failed_write)
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "mail-secret-sentinel")
    monkeypatch.setenv("EMAIL_TO", "recipient@example.com")

    assert cli.main(["email"]) == 2
    assert len(sends) == 1


def test_unreadable_sheet_stops_before_email(monkeypatch):
    from us_invest import cli

    monkeypatch.setenv("GOOGLE_SHEET_ID", "sheet-id-sentinel")
    monkeypatch.setattr(cli.sheet, "build_google_client", lambda: object())
    monkeypatch.setattr(cli.sheet, "read_inputs", lambda *_args: (_ for _ in ()).throw(RuntimeError("unreadable")))
    sent = []
    monkeypatch.setattr(cli, "send_report", lambda *_args: sent.append(True))
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "mail-secret-sentinel")
    monkeypatch.setenv("EMAIL_TO", "recipient@example.com")

    assert cli.main(["email"]) == 2
    assert sent == []


def test_daily_workflow_uses_sheet_credentials_without_printing_secrets():
    from pathlib import Path
    import yaml

    workflow = Path(".github/workflows/us-daily-report.yml").read_text()
    parsed = yaml.safe_load(workflow)
    assert "GOOGLE_SHEET_ID" in workflow
    assert "GOOGLE_SERVICE_ACCOUNT_JSON" in workflow
    assert "US_INVEST_PORTFOLIO_YAML" not in workflow
    assert "US_INVEST_HOLDINGS_JSON" not in workflow
    assert "echo ${{ secrets" not in workflow
    assert "Email report" in workflow
    assert "indicator-history:" in workflow
    assert "needs: indicator-history" in workflow
    assert "if: always()" in workflow
    assert "python -m us_invest history sync" in workflow
    assert "INDICATOR_HISTORY_SYNC_RESULT" in workflow
    assert "SUPABASE_DB_URL" in workflow
    assert 'cron: "15 21 * * 1-5"' in workflow
    assert "Wait until 03:00 IST" in workflow
    assert "github.event_name == 'schedule'" in workflow
    assert 'sleep "$delay"' in workflow
