"""Tests for US daily report data, rendering, CLI, and email behavior."""
from __future__ import annotations

import json
import smtplib
from datetime import date, datetime, timezone
from email.message import EmailMessage

import pandas as pd
import pytest

from us_invest.cli import main
from us_invest.mailer import MailerError, send_report
from us_invest.metrics import (
    BusinessMetrics,
    PriceMetrics,
    fetch_business_metrics,
    price_metrics_from_history,
)
from us_invest.plan import CASH, Quote, Settings, make_plan
from us_invest.report import build_report, render_html, render_text


TARGETS = {"SPY": 50.0, "QQQ": 40.0, CASH: 10.0}
SETTINGS = Settings(max_week_gain_pct=15, max_orders=2)


def _prices():
    return {
        "SPY": PriceMetrics(
            "SPY", price=120, day_change_pct=1, week_change_pct=20,
            moving_average_200=100, high_52week=150,
        ),
        "QQQ": PriceMetrics(
            "QQQ", price=80, day_change_pct=-1, week_change_pct=2,
            moving_average_200=90, high_52week=100,
        ),
    }


def _holdings():
    return {
        "cash_usd": 1000.0,
        "positions": {"SPY": 2.0, "QQQ": 3.0},
        "trades": [{"date": "2026-12-01", "type": "DEPOSIT", "amount_usd": 1000}],
    }


def _report(prices=None, holdings=None, business=None):
    return build_report(
        TARGETS,
        holdings if holdings is not None else _holdings(),
        100,
        SETTINGS,
        prices if prices is not None else _prices(),
        business if business is not None else {},
        18.5,
        today=date(2026, 12, 7),
        business_fetched_at=datetime(2026, 12, 6, tzinfo=timezone.utc),
    )


def test_price_metrics_from_full_history():
    history = pd.DataFrame({
        "Close": [float(i) for i in range(1, 253)],
        "High": [float(i) + 2 for i in range(1, 253)],
    })

    metric = price_metrics_from_history("SPY", history)

    assert metric.price == 252
    assert metric.day_change_pct == pytest.approx((252 / 251 - 1) * 100)
    assert metric.day_change == pytest.approx(1)
    assert metric.week_change_pct == pytest.approx((252 / 247 - 1) * 100)
    assert metric.moving_average_50 == pytest.approx(sum(range(203, 253)) / 50)
    assert metric.moving_average_200 == pytest.approx(sum(range(53, 253)) / 200)
    assert metric.high_52week == 254


def test_price_metrics_short_history_marks_long_windows_missing():
    history = pd.DataFrame({"Close": [10.0, 11.0, 12.0], "High": [11.0, 12.0, 13.0]})

    metric = price_metrics_from_history("ABC", history)

    assert metric.price == 12
    assert metric.week_change_pct is None
    assert metric.moving_average_200 is None
    assert metric.high_52week == 13


def test_price_metrics_empty_history_returns_missing_fields():
    metric = price_metrics_from_history("ABC", pd.DataFrame())

    assert metric.price is None
    assert metric.day_change_pct is None
    assert metric.error is None


def test_fresh_business_cache_is_reused(tmp_path):
    cache = tmp_path / "business.json"

    class FakeTicker:
        @property
        def info(self):
            return {
                "forwardPE": 22,
                "revenueGrowth": 0.12,
                "profitMargins": 0.2,
                "debtToEquity": 45,
                "quoteType": "EQUITY",
            }

    first, fetched_at = fetch_business_metrics(
        ["MSFT"], cache, now=datetime(2026, 12, 1, tzinfo=timezone.utc),
        ticker_factory=lambda _symbol: FakeTicker(), sleep=lambda _seconds: None,
    )

    def should_not_fetch(_symbol):
        raise AssertionError("fresh cache should be reused")

    second, second_fetched_at = fetch_business_metrics(
        ["MSFT"], cache, now=datetime(2026, 12, 7, tzinfo=timezone.utc),
        ticker_factory=should_not_fetch, sleep=lambda _seconds: None,
    )

    assert first["MSFT"].forward_pe == 22
    assert first["MSFT"].revenue_growth_pct == 12
    assert second == first
    assert second_fetched_at == fetched_at


def test_expired_business_cache_is_refetched(tmp_path):
    cache = tmp_path / "business.json"

    class FakeTicker:
        @property
        def info(self):
            return {"forwardPE": 30, "quoteType": "ETF"}

    fetch_business_metrics(
        ["SPY"], cache, now=datetime(2026, 11, 1, tzinfo=timezone.utc),
        ticker_factory=lambda _symbol: FakeTicker(), sleep=lambda _seconds: None,
    )
    refreshed, fetched_at = fetch_business_metrics(
        ["SPY"], cache, now=datetime(2026, 11, 9, tzinfo=timezone.utc),
        ticker_factory=lambda _symbol: FakeTicker(), sleep=lambda _seconds: None,
    )

    assert refreshed["SPY"].forward_pe == 30
    assert refreshed["SPY"].is_etf
    assert fetched_at == datetime(2026, 11, 9, tzinfo=timezone.utc)


def test_report_reuses_existing_monthly_plan_and_week_jump_wait_rule():
    report = _report()

    expected = make_plan(
        TARGETS,
        _holdings()["positions"],
        _holdings()["cash_usd"],
        {
            "SPY": Quote(120, 20),
            "QQQ": Quote(80, 2),
        },
        100,
        SETTINGS,
    )

    assert report.plan == expected
    assert any("SPY" in flag and "weekly-jump threshold" in flag for flag in report.flags)
    assert any("SPY" in note and "Wait" in note for note in report.plan.notes)
    assert [order.symbol for order in report.plan.orders] == [
        order.symbol for order in expected.orders
    ]


def test_report_flags_weight_trend_drawdown_stale_and_vix():
    holdings = {
        "cash_usd": 0,
        "positions": {"SPY": 10, "QQQ": 1},
        "trades": [{"date": "2026-10-01"}],
    }
    prices = {
        "SPY": PriceMetrics("SPY", 120, 1, 2, 130, 160),
        "QQQ": PriceMetrics("QQQ", 80, 1, 2, 70, 100),
    }
    report = _report(prices=prices, holdings=holdings)

    assert report.total_value_usd == 1280
    assert report.vix == 18.5
    assert any("above its" in flag and "SPY" in flag for flag in report.flags)
    assert any("200-day average" in flag and "SPY" in flag for flag in report.flags)
    assert any("52-week high" in flag and "SPY" in flag for flag in report.flags)
    assert any("days ago" in flag for flag in report.flags)


def test_missing_price_data_is_explicit_and_plan_is_unavailable_if_held_asset_missing():
    prices = {
        "SPY": PriceMetrics("SPY", error="network error"),
        "QQQ": PriceMetrics("QQQ", 80, 0, 0, 75, 90),
    }
    report = _report(prices=prices)

    assert report.total_value_usd is None
    assert report.plan is None
    rendered = render_text(report)
    assert "Data missing for SPY" in rendered
    assert "data missing" in rendered
    assert "Portfolio weights and monthly plan are unavailable" in rendered



def test_report_has_no_attention_flags_when_defaults_are_within_thresholds():
    holdings = {
        "cash_usd": 200.0,
        "positions": {"SPY": 4.0, "QQQ": 5.0},
        "trades": [{"date": "2026-12-07"}],
    }
    prices = {
        "SPY": PriceMetrics("SPY", 100, 0, 0, 90, 100),
        "QQQ": PriceMetrics("QQQ", 80, 0, 0, 75, 80),
    }
    report = _report(prices=prices, holdings=holdings)

    assert report.total_value_usd == 1000
    assert report.flags == ("Nothing needs attention.",)


def test_check_command_renders_report_and_does_not_modify_holdings(tmp_path, monkeypatch, capsys):
    config = tmp_path / "portfolio.yaml"
    config.write_text(
        "targets:\n  SPY: 50\n  QQQ: 40\n  CASH: 10\n"
        "monthly_budget_usd: 100\nsettings:\n  max_week_gain_pct: 15\n"
    )
    holdings_path = tmp_path / "holdings.json"
    holdings_path.write_text(json.dumps(_holdings()))
    original = holdings_path.read_bytes()

    import us_invest.cli as cli

    monkeypatch.setattr(
        cli,
        "fetch_price_metrics",
        lambda symbols: {
            symbol: _prices().get(symbol, PriceMetrics(symbol, 20))
            for symbol in symbols
        },
    )
    monkeypatch.setattr(cli, "fetch_business_metrics", lambda symbols, path: ({}, None))

    result = main(["--dir", str(tmp_path), "check"])
    captured = capsys.readouterr()

    assert result == 0
    assert "US portfolio daily report" in captured.out
    assert holdings_path.read_bytes() == original

def test_etf_business_fields_are_rendered_as_not_applicable():
    report = _report(business={"SPY": BusinessMetrics("SPY", is_etf=True)})
    row = next(row for row in report.rows if row.symbol == "SPY")

    assert row.forward_pe is None
    assert "ETF" in render_text(report)


def test_report_contains_plan_disclaimer_and_html_escapes_flags():
    report = _report()
    text = render_text(report)
    html = render_html(report)

    assert "This is a rule-based portfolio report, not financial advice." in text
    assert "This month's suggested buys" in text
    assert "<table" in html
    assert "Flags" in html


def test_check_cli_dry_run_does_not_modify_holdings_or_send_email(tmp_path, monkeypatch, capsys):
    config = tmp_path / "portfolio.yaml"
    config.write_text(
        "targets:\n  SPY: 50\n  QQQ: 40\n  CASH: 10\n"
        "monthly_budget_usd: 100\nsettings:\n  max_week_gain_pct: 15\n"
    )
    holdings_path = tmp_path / "holdings.json"
    holdings_path.write_text(json.dumps(_holdings()))
    original = holdings_path.read_bytes()

    import us_invest.cli as cli

    monkeypatch.setattr(
        cli,
        "fetch_price_metrics",
        lambda symbols: {
            symbol: _prices().get(symbol, PriceMetrics(symbol, 20))
            for symbol in symbols
        },
    )
    monkeypatch.setattr(cli, "fetch_business_metrics", lambda symbols, path: ({}, None))
    monkeypatch.setattr(
        cli, "send_report",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("dry run sent mail")),
    )

    result = main(["--dir", str(tmp_path), "email", "--dry-run"])
    captured = capsys.readouterr()

    assert result == 0
    assert "Dry run: no email was sent." in captured.out
    assert holdings_path.read_bytes() == original



def test_email_cli_does_not_print_portfolio_to_workflow_logs(tmp_path, monkeypatch, capsys):
    config = tmp_path / "portfolio.yaml"
    config.write_text(
        "targets:\n  SPY: 50\n  QQQ: 40\n  CASH: 10\n"
        "monthly_budget_usd: 100\nsettings:\n  max_week_gain_pct: 15\n"
    )
    holdings_path = tmp_path / "holdings.json"
    holdings_path.write_text(json.dumps(_holdings()))
    import us_invest.cli as cli

    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "sample-secret-value")
    monkeypatch.setenv("EMAIL_TO", "recipient@example.com")
    monkeypatch.setattr(
        cli,
        "fetch_price_metrics",
        lambda symbols: {
            symbol: _prices().get(symbol, PriceMetrics(symbol, 20))
            for symbol in symbols
        },
    )
    monkeypatch.setattr(cli, "fetch_business_metrics", lambda symbols, path: ({}, None))
    sent = []
    monkeypatch.setattr(cli, "send_report", lambda report, *args: sent.append(report))

    result = main(["--dir", str(tmp_path), "email"])
    captured = capsys.readouterr()

    assert result == 0
    assert captured.out.strip() == "Email sent."
    assert "SPY" not in captured.out
    assert "sample-secret-value" not in captured.out
    assert len(sent) == 1

def test_email_requires_credentials_without_printing_password(tmp_path, monkeypatch, capsys):
    for name in ("GMAIL_ADDRESS", "EMAIL_TO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "sample-secret-value")
    result = main(["--dir", str(tmp_path), "email"])
    captured = capsys.readouterr()

    assert result == 2
    assert "Set GMAIL_ADDRESS, GMAIL_APP_PASSWORD, and EMAIL_TO" in captured.err
    assert "sample-secret-value" not in captured.err


def test_send_report_uses_gmail_smtp_and_sends_alternative_message():
    report = _report()
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, **kwargs):
            captured["host"] = host
            captured["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def login(self, sender, password):
            captured["login"] = (sender, password)

        def send_message(self, message: EmailMessage):
            captured["message"] = message

    send_report(
        report, "from@example.com", "app-password", "to@example.com",
        smtp_factory=FakeSMTP,
    )

    assert captured["host"] == "smtp.gmail.com"
    assert captured["port"] == 465
    assert captured["message"]["To"] == "to@example.com"
    assert captured["message"].get_content_type() == "multipart/alternative"


def test_send_report_translates_gmail_auth_failure():
    class FailingSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def login(self, *_args):
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    with pytest.raises(MailerError, match="Gmail rejected the app password"):
        send_report(
            _report(), "from@example.com", "bad-password", "to@example.com",
            smtp_factory=FailingSMTP,
        )
