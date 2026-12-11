from __future__ import annotations

import csv

import pandas as pd
import pytest

from us_invest import cli, sheet, watchlist
from us_invest.watchlist import (
    BUDGET_NOTE,
    LIQUID_NOTE,
    MISSING,
    Score,
    fetch_universe,
    rank_symbols,
    render_table,
    score_symbol,
    split_download,
    table_rows,
    write_csv,
)


def frame(n=250, start=100.0, step=1.0, volume=1_000_000):
    closes = [start + step * i for i in range(n)]
    return pd.DataFrame({"Close": closes, "Volume": [volume] * n})


def score(symbol, momentum, traded=500.0, price=50.0):
    return Score(symbol, price, traded, momentum, None, None, None)


# --- 1.1 score_symbol -----------------------------------------------------------------

def test_score_symbol_computes_all_metrics():
    result = score_symbol("AAA", frame(), lookback=90)
    window = frame().tail(90)["Close"]
    assert result.last_price == 349.0
    assert result.momentum_pct == pytest.approx((349.0 / window.iloc[0] - 1) * 100)
    assert result.avg_traded_value_musd == pytest.approx((window * 1_000_000).mean() / 1e6)
    assert result.return_6m_pct == pytest.approx((349.0 / 223.0 - 1) * 100)
    assert result.from_200d_pct is not None
    assert result.volatility_pct is not None


def test_score_symbol_short_history_has_no_6m_or_200d():
    result = score_symbol("AAA", frame(n=100), lookback=90)
    assert result.return_6m_pct is None
    assert result.from_200d_pct is None


@pytest.mark.parametrize("bad", [
    pd.DataFrame({"Close": [1.0] * 10, "Volume": [100] * 10}),            # too few rows
    pd.DataFrame({"Close": [10.0] * 100, "Volume": [0] * 100}),           # zero volume
    pd.DataFrame({"Close": [0.0] + [10.0] * 89, "Volume": [100] * 90}),  # first close not positive
    pd.DataFrame(),
    None,
])
def test_score_symbol_unusable_input_returns_none(bad):
    assert score_symbol("AAA", bad, lookback=90) is None


# --- 1.2 rank_symbols -----------------------------------------------------------------

def test_rank_orders_liquid_by_momentum_and_keeps_thin_rows_unranked():
    rows = rank_symbols(
        [score("LOW", 5), score("HIGH", 50), score("THIN", 90, traded=10.0), score("MID", 20)],
        min_traded_value_musd=100,
    )
    assert [r.score.symbol for r in rows] == ["HIGH", "MID", "LOW", "THIN"]
    assert [r.rank for r in rows] == [1, 2, 3, None]
    assert rows[-1].liquid is False and rows[-1].note == LIQUID_NOTE


def test_rank_ties_break_by_symbol():
    rows = rank_symbols([score("BBB", 10), score("AAA", 10)], 100)
    assert [r.score.symbol for r in rows] == ["AAA", "BBB"]


def test_rank_empty_input():
    assert rank_symbols([], 100) == []


def test_rank_accepts_a_generator():
    rows = rank_symbols((s for s in [score("A", 1), score("B", 2, traded=1.0)]), 100)
    assert [r.score.symbol for r in rows] == ["A", "B"]


# --- 1.3 budget note ------------------------------------------------------------------

def test_budget_note_only_for_prices_above_budget():
    rows = rank_symbols([score("CHEAP", 10, price=40.0), score("DEAR", 5, price=900.0)], 100, budget_usd=150)
    notes = {r.score.symbol: r.note for r in rows}
    assert notes == {"CHEAP": "", "DEAR": BUDGET_NOTE}


def test_budget_unknown_adds_no_note():
    rows = rank_symbols([score("DEAR", 5, price=900.0)], 100, budget_usd=None)
    assert rows[0].note == ""


# --- 2.1 universe ---------------------------------------------------------------------

def _html(symbols, column="Symbol"):
    body = "".join(f"<tr><td>{s}</td></tr>" for s in symbols)
    return f"<table><thead><tr><th>{column}</th></tr></thead><tbody>{body}</tbody></table>"


def test_universe_fixes_class_shares():
    symbols = ["BRK.B", "BF.B"] + [f"S{i}" for i in range(30)]
    result, fallback = fetch_universe("sp500", fetch_html=lambda url: _html(symbols))
    assert fallback is False
    assert "BRK-B" in result and "BF-B" in result


def test_universe_nasdaq_uses_ticker_column():
    symbols = [f"T{i}" for i in range(30)]
    result, fallback = fetch_universe("nasdaq100", fetch_html=lambda url: _html(symbols, "Ticker"))
    assert fallback is False and result[0] == "T0"


def test_universe_failed_fetch_uses_fallback():
    def boom(url):
        raise OSError("down")

    result, fallback = fetch_universe("sp500", fetch_html=boom)
    assert fallback is True and result == list(watchlist.FALLBACK_UNIVERSE)


def test_universe_unusable_page_uses_fallback():
    result, fallback = fetch_universe("sp500", fetch_html=lambda url: _html(["A", "B"]))
    assert fallback is True


def test_universe_unknown_name_raises():
    with pytest.raises(ValueError):
        fetch_universe("dow")


# --- 2.2 prices -----------------------------------------------------------------------

def _multi(symbols_with_data):
    parts = {s: frame(n=120) for s in symbols_with_data}
    return pd.concat(parts, axis=1)


def test_split_download_skips_symbols_without_data():
    raw = _multi(["AAA", "BBB"])
    result = split_download(raw, ["AAA", "BBB", "MISSING"])
    assert set(result) == {"AAA", "BBB"}
    assert list(result["AAA"].columns) == ["Close", "Volume"]


def test_download_prices_continues_after_a_failed_chunk():
    calls = []

    def fake(chunk, **kwargs):
        calls.append(list(chunk))
        if len(calls) == 1:
            raise RuntimeError("rate limited")
        return _multi(chunk)

    result = watchlist.download_prices(["A", "B", "C"], download=fake, chunk_size=2)
    assert calls == [["A", "B"], ["C"]]
    assert set(result) == {"C"}


# --- 3.1 text -------------------------------------------------------------------------

def test_render_table_shows_missing_footer_and_fallback_line():
    rows = rank_symbols([score("AAA", 10)], 100)
    text = render_table(rows, top=5, used_fallback=True, scored=1, total=3)
    assert "Scored 1/3" in text
    assert "fallback list was used" in text
    assert MISSING in text
    assert "not a recommendation" in text


def test_render_table_limits_to_top():
    rows = rank_symbols([score("A", 3), score("B", 2), score("C", 1)], 100)
    text = render_table(rows, top=2, used_fallback=False, scored=3, total=3)
    assert "| A |" in text and "| B |" in text and "| C |" not in text


# --- 3.2 csv --------------------------------------------------------------------------

def test_csv_keeps_non_liquid_rows_marked(tmp_path):
    rows = rank_symbols([score("AAA", 10), score("THIN", 99, traded=1.0)], 100)
    path = tmp_path / "out" / "watchlist.csv"
    write_csv(path, rows)
    data = list(csv.reader(path.open()))
    assert data[0] == watchlist.TABLE_HEADER
    assert data[1][1] == "AAA" and data[1][0] == "1"
    assert data[2][1] == "THIN" and data[2][0] == "" and data[2][-1] == LIQUID_NOTE


# --- 3.3 sheet ------------------------------------------------------------------------

class FakeSheet:
    def __init__(self, existing=True):
        self.cleared = False
        self.resized = None
        self.updates = []

    def clear(self):
        self.cleared = True

    def resize(self, rows, cols):
        self.resized = (rows, cols)

    def update(self, values, range_name):
        self.updates.append((range_name, values))


class FakeBook:
    def __init__(self, has_tab=True):
        self.tab = FakeSheet()
        self.has_tab = has_tab
        self.worksheet_calls = []
        self.added = []

    def worksheet(self, name):
        self.worksheet_calls.append(name)
        if name != "Watchlist" or not self.has_tab:
            WorksheetNotFound = type("WorksheetNotFound", (Exception,), {})
            raise WorksheetNotFound(name)
        return self.tab

    def add_worksheet(self, title, rows, cols):
        self.added.append(title)
        return self.tab


class FakeClient:
    def __init__(self, book):
        self.book = book

    def open_by_key(self, key):
        return self.book


def test_write_watchlist_updates_only_the_watchlist_tab_with_numbers():
    book = FakeBook()
    rows = table_rows(rank_symbols([score("AAA", 10.123)], 100))
    sheet.write_watchlist(FakeClient(book), "id", [["run_date", "2026-12-12"]], watchlist.TABLE_HEADER, rows)
    assert book.worksheet_calls == ["Watchlist"]
    range_name, values = book.tab.updates[0]
    assert range_name == "A1" and book.tab.cleared
    assert values[0] == ["run_date", "2026-12-12"]
    data_row = values[-1]
    assert isinstance(data_row[2], float) and isinstance(data_row[4], float)


def test_write_watchlist_creates_missing_tab():
    book = FakeBook(has_tab=False)
    sheet.write_watchlist(FakeClient(book), "id", [["run_date", "x"]], watchlist.TABLE_HEADER, [])
    assert book.added == ["Watchlist"]


def test_write_watchlist_failure_is_a_clear_error():
    class Broken:
        def open_by_key(self, key):
            raise RuntimeError("secret detail")

    with pytest.raises(sheet.SheetDataError) as error:
        sheet.write_watchlist(Broken(), "id", [["a", "b"]], watchlist.TABLE_HEADER, [])
    assert "secret" not in str(error.value)


# --- 4.1 cli --------------------------------------------------------------------------

@pytest.fixture
def stub_watchlist(monkeypatch):
    monkeypatch.setattr(watchlist, "fetch_universe", lambda name: (["AAA", "BBB"], False))
    monkeypatch.setattr(watchlist, "download_prices", lambda symbols: {s: frame(n=120) for s in symbols})
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)


def test_cli_dry_run_writes_nothing(tmp_path, stub_watchlist, capsys):
    assert cli.main(["--dir", str(tmp_path), "watchlist", "--dry-run", "--min-traded-value-musd", "1"]) == 0
    assert not (tmp_path / "watchlist.csv").exists()
    assert "Scored 2/2" in capsys.readouterr().out


def test_cli_writes_csv_without_a_sheet(tmp_path, stub_watchlist):
    assert cli.main(["--dir", str(tmp_path), "watchlist", "--min-traded-value-musd", "1"]) == 0
    assert (tmp_path / "watchlist.csv").exists()


def test_cli_sheet_failure_still_leaves_the_csv_and_touches_only_watchlist(tmp_path, stub_watchlist, monkeypatch):
    monkeypatch.setenv("GOOGLE_SHEET_ID", "id")
    book = FakeBook()
    monkeypatch.setattr(sheet, "build_google_client", lambda: FakeClient(book))
    monkeypatch.setattr(sheet, "read_inputs", lambda client, sheet_id: ({}, 150.0, None, None))

    def fail(*args, **kwargs):
        raise sheet.SheetDataError("Could not write the Watchlist tab to Google Sheets.")

    monkeypatch.setattr(sheet, "write_watchlist", fail)
    assert cli.main(["--dir", str(tmp_path), "watchlist", "--min-traded-value-musd", "1"]) == 2
    assert (tmp_path / "watchlist.csv").exists()
    assert set(book.worksheet_calls) <= {"Watchlist"}


def test_cli_sheet_success_writes_watchlist_tab_only(tmp_path, stub_watchlist, monkeypatch):
    monkeypatch.setenv("GOOGLE_SHEET_ID", "id")
    book = FakeBook()
    monkeypatch.setattr(sheet, "build_google_client", lambda: FakeClient(book))
    monkeypatch.setattr(sheet, "read_inputs", lambda client, sheet_id: ({}, 150.0, None, None))
    assert cli.main(["--dir", str(tmp_path), "watchlist", "--min-traded-value-musd", "1"]) == 0
    assert book.worksheet_calls == ["Watchlist"]
    assert book.tab.updates
