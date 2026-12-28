"""Tests for chart preparation and axis settings."""
import pandas as pd

from us_invest import dashboard
from us_invest.dashboard import _build_chart, _chart_data


def test_chart_data_sorts_and_breaks_at_missing_stored_values():
    frame = pd.DataFrame({
        "Date": ["2026-12-07", "2026-12-03", "2026-12-04", "bad date"],
        "Close": [12, 10, None, 99],
        "SMA": [9, None, 8, 99],
    })
    data = _chart_data(frame, ["Close", "SMA", "Unknown"])
    close = data[data["Series"] == "Close"]
    assert close["Date"].tolist() == list(pd.to_datetime(["2026-12-03", "2026-12-07"]))
    assert close["Segment"].nunique() == 2
    sma = data[data["Series"] == "SMA"]
    assert sma["Segment"].nunique() == 1
    assert data["Date"].min() == pd.Timestamp("2026-12-03")
    assert data["Date"].max() == pd.Timestamp("2026-12-07")


def test_empty_and_invalid_data():
    frame = pd.DataFrame({"Date": ["bad", "2026-12-04"], "PE": [5, None]})
    assert _chart_data(frame, ["PE", "Unknown"]).empty
    assert _chart_data(pd.DataFrame(), ["PE"]).empty


def test_chart_domain_uses_only_observed_dates_and_rsi_scale():
    frame = pd.DataFrame({"Date": ["2026-12-03", "2026-12-04", "2026-12-07"],
                          "RSI 14": [None, 40, 55]})
    spec = _build_chart(_chart_data(frame, ["RSI 14"]), rsi=True).to_dict()
    line = spec["layer"][0]
    assert line["encoding"]["x"]["scale"]["domain"] == [
        "2026-12-04T00:00:00", "2026-12-07T00:00:00"
    ]
    assert line["encoding"]["y"]["scale"]["domain"] == [0, 100]
    assert spec["layer"][1]["mark"]["type"] == "rule"


def test_single_observation_has_a_point():
    data = _chart_data(pd.DataFrame({"Date": ["2026-12-04"], "PE": [25]}), ["PE"])
    spec = _build_chart(data).to_dict()
    assert spec["mark"]["point"] is True
    assert spec["encoding"]["x"]["axis"]["values"] == [{"year": 2026, "month": 12, "date": 4}]
    assert spec["encoding"]["x"]["scale"]["domain"] == [{"year": 2026, "month": 12, "date": 4}] * 2


def test_empty_chart_shows_message(monkeypatch):
    messages = []
    monkeypatch.setattr(dashboard.st, "info", messages.append)
    dashboard._line_chart(pd.DataFrame({"Date": ["2026-12-04"], "PE": [None]}), ["PE"])
    assert messages == ["No stored data is available for this chart."]
