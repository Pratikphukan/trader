from datetime import date
from decimal import Decimal

import pytest

from us_invest import financial_store
from us_invest.financial_data import Company, FinancialError
from us_invest.financial_screen import screen_companies


def annual_rows():
    return [{"fiscal_end": date(y, 12, 31), "net_income": Decimal(20),
             "operating_cash_flow": Decimal(30), "capex": Decimal(10)}
            for y in range(2021, 2026)]


def test_screen_only_returns_pass_and_counts_missing_and_review():
    companies = [
        Company("PASS", "Passing", "Industrials", "1"),
        Company("CLASS", "Share class", "Industrials", "1"),
        Company("FAIL", "Review", "Industrials", "2"),
        Company("EMPTY", "No data", "Industrials", "3"),
        Company("OTHER", "Other financial", "Financials", "4", "Investment Banking & Brokerage"),
    ]
    bad = annual_rows()
    bad[-1]["net_income"] = Decimal(-1)
    passing, counts = screen_companies(companies, {"1": annual_rows(), "2": bad, "4": annual_rows()})
    assert [row["Symbol"] for row in passing] == ["PASS", "CLASS"]
    assert passing[0]["Latest fiscal year"] == date(2025, 12, 31)
    assert "Positive income 5/5" in passing[0]["Checks"]
    assert counts == {"Pass": 2, "Review": 1, "Unknown": 1, "Separate review": 1}


def test_screen_uses_existing_bank_profile():
    data = annual_rows()
    for row in data:
        row["sector_metrics"] = {"assets": {"value": "1000"}, "equity": {"value": "100"}}
    companies = [Company("BANK", "Bank", "Financials", "1", "Regional Banks")]
    passing, counts = screen_companies(companies, {"1": data})
    assert counts == {"Pass": 1}
    assert "Book equity/assets" in passing[0]["Checks"]
    del data[0]["sector_metrics"]["equity"]
    assert screen_companies(companies, {"1": data}) == ([], {"Unknown": 1})


def test_bulk_read_groups_rows_and_uses_one_query():
    class Cursor:
        description = [(name,) for name in ("cik", "fiscal_end", "net_income", "sector_metrics")]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params):
            self.sql, self.params = sql, params

        def fetchall(self):
            return [("1", date(2025, 12, 31), 20, {}), ("2", date(2024, 12, 31), 10, {})]

    class Connection:
        cur = Cursor()

        def cursor(self):
            return self.cur

    conn = Connection()
    grouped = financial_store.read_screen_rows(conn, ["1", "1", "2"])
    assert list(grouped) == ["1", "2"]
    assert grouped["1"][0]["net_income"] == 20
    assert conn.cur.params == (["1", "2"],)
    assert "rn <= 5" in conn.cur.sql


def test_bulk_read_errors_are_safe():
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, *args):
            raise RuntimeError("private connection details")

    class Connection:
        def cursor(self):
            return Cursor()

    with pytest.raises(FinancialError, match="Could not read the financial health shortlist") as exc:
        financial_store.read_screen_rows(Connection(), ["1"])
    assert "private connection details" not in str(exc.value)


def test_streamlit_shortlist_filters(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from us_invest import financial_view

    companies = [Company("AAA", "Alpha", "Industrials", "1"),
                 Company("BBB", "Beta", "Technology", "2")]
    monkeypatch.setattr(financial_view, "load_universe", lambda: companies)
    monkeypatch.setattr(financial_view.store, "connect", lambda _: type("Conn", (), {"close": lambda self: None})())
    monkeypatch.setattr(financial_view.financial_store, "read_screen_rows",
                        lambda conn, ciks: {"1": annual_rows(), "2": annual_rows()})
    app = AppTest.from_string(
        'from us_invest.financial_view import show_financial_health\nshow_financial_health("test")'
    ).run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 2
    app.multiselect[0].set_value(["Technology"]).run()
    assert app.dataframe[0].value["Symbol"].tolist() == ["BBB"]
    app.text_input[0].set_value("Alpha").run()
    assert app.dataframe[0].value.empty
