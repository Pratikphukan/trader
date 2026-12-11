"""Google Sheets input and history adapter; row parsers stay pure for testing."""
from __future__ import annotations

import json
import math
import os
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from us_invest.history import Flag, FlagChanges
from us_invest.plan import CASH, Settings, validate_targets

SHEETS_SCOPE = ["https://www.googleapis.com/auth/spreadsheets"]
HEADERS = {
    "Targets": ["symbol", "weight_pct"],
    "Holdings": ["symbol", "shares"],
    "Settings": ["key", "value"],
    "PE_History": ["date", "symbol", "forward_pe"],
    "Flags_Last": ["key", "text", "run_date"],
    "Run_Log": ["run_date", "flag_count", "data_quality", "sent"],
}


class SheetDataError(ValueError):
    """A sheet is missing or contains an invalid input value."""


def _columns(tab: str, rows: list[list[Any]], required: list[str]) -> dict[str, int]:
    if not rows:
        raise SheetDataError(f"{tab} row 1 field header: missing header row.")
    headers = [str(value).strip().lower() for value in rows[0]]
    columns = {name: headers.index(name) for name in required if name in headers}
    missing = [name for name in required if name not in columns]
    if missing:
        raise SheetDataError(f"{tab} row 1 field {missing[0]}: missing required header.")
    return columns


def _cell(row: list[Any], index: int) -> str:
    return str(row[index]).strip() if index < len(row) and row[index] is not None else ""


def _parse_sheet_date(value: Any) -> date | None:
    """Parse ISO dates and Google Sheets' unformatted date serials."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    raw = str(value).strip()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        pass

    # Sheets returns date-formatted cells as serial numbers when read with
    # UNFORMATTED_VALUE. Its epoch is 1899-12-30; fractions represent time.
    try:
        serial = float(raw)
        if 1 <= serial <= 100000:
            return (datetime(1899, 12, 30) + timedelta(days=serial)).date()
    except (ValueError, OverflowError):
        pass

    # A slash date can be interpreted safely only when its order is clear.
    parts = raw.split("/")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        first, second, _year = (int(part) for part in parts)
        if len(parts[0]) == 4:
            patterns = ("%Y/%m/%d",)
        elif first <= 12 and second <= 12:
            raise ValueError(
                "ambiguous slash-form date; use YYYY-MM-DD or enter a Google Sheets date cell"
            )
        elif first > 12 and second <= 12:
            patterns = ("%d/%m/%Y",)
        elif second > 12 and first <= 12:
            patterns = ("%m/%d/%Y",)
        else:
            patterns = ()
    else:
        patterns = ()

    # Accept unambiguous numeric strings and named-month strings as a fallback
    # for manually supplied values and fake clients without UNFORMATTED_VALUE.
    patterns += ("%b %d, %Y", "%d %b %Y")
    for pattern in patterns:
        try:
            return datetime.strptime(raw, pattern).date()
        except ValueError:
            continue
    raise ValueError("expected an ISO date, Google Sheets date, or common date string")


def _number(tab: str, row_number: int, field: str, value: str) -> float:
    if not value:
        raise SheetDataError(f"{tab} row {row_number} field {field}: value is blank.")
    if "," in value or "$" in value:
        raise SheetDataError(f"{tab} row {row_number} field {field}: use a plain number without commas or $. ")
    try:
        number = float(value)
    except ValueError as exc:
        raise SheetDataError(f"{tab} row {row_number} field {field}: expected a number.") from exc
    if not math.isfinite(number):
        raise SheetDataError(f"{tab} row {row_number} field {field}: expected a finite number.")
    return number


def parse_targets(rows: list[list[Any]]) -> dict[str, float]:
    columns = _columns("Targets", rows, ["symbol", "weight_pct"])
    targets: dict[str, float] = {}
    for row_number, row in enumerate(rows[1:], start=2):
        symbol = _cell(row, columns["symbol"]).upper()
        raw_weight = _cell(row, columns["weight_pct"])
        if not symbol and not raw_weight:
            continue
        if not symbol:
            raise SheetDataError(f"Targets row {row_number} field symbol: value is blank.")
        if symbol in targets:
            raise SheetDataError(f"Targets row {row_number} field symbol: duplicate {symbol}.")
        weight = _number("Targets", row_number, "weight_pct", raw_weight)
        if weight < 0:
            raise SheetDataError(f"Targets row {row_number} field weight_pct: cannot be negative.")
        targets[symbol] = weight
    if CASH not in targets:
        raise SheetDataError("Targets row 1 field symbol: a CASH row is required (use 0 if unused).")
    try:
        validate_targets(targets)
    except ValueError as exc:
        raise SheetDataError(f"Targets row 1 field weight_pct: {exc}") from exc
    return targets


def parse_holdings(rows: list[list[Any]]) -> dict[str, float]:
    columns = _columns("Holdings", rows, ["symbol", "shares"])
    positions: dict[str, float] = {}
    for row_number, row in enumerate(rows[1:], start=2):
        symbol = _cell(row, columns["symbol"]).upper()
        raw_shares = _cell(row, columns["shares"])
        if not symbol and not raw_shares:
            continue
        if not symbol:
            raise SheetDataError(f"Holdings row {row_number} field symbol: value is blank.")
        if symbol in positions:
            raise SheetDataError(f"Holdings row {row_number} field symbol: duplicate {symbol}.")
        shares = _number("Holdings", row_number, "shares", raw_shares)
        if shares < 0:
            raise SheetDataError(f"Holdings row {row_number} field shares: cannot be negative.")
        positions[symbol] = shares
    return positions


def parse_settings(rows: list[list[Any]]) -> tuple[float, float, Settings, date | None]:
    columns = _columns("Settings", rows, ["key", "value"])
    values: dict[str, str] = {}
    for row_number, row in enumerate(rows[1:], start=2):
        key = _cell(row, columns["key"]).lower()
        value = _cell(row, columns["value"])
        if not key and not value:
            continue
        if not key:
            raise SheetDataError(f"Settings row {row_number} field key: value is blank.")
        if key in values:
            raise SheetDataError(f"Settings row {row_number} field key: duplicate {key}.")
        values[key] = value

    cash = _number("Settings", values_row(rows, columns, "cash_usd"), "cash_usd", values.get("cash_usd", ""))
    budget = _number(
        "Settings", values_row(rows, columns, "monthly_budget_usd"), "monthly_budget_usd",
        values.get("monthly_budget_usd", ""),
    )
    if cash < 0 or budget < 0:
        raise SheetDataError("Settings row 1 field value: cash and monthly budget cannot be negative.")
    defaults = asdict(Settings())
    parsed_settings: dict[str, Any] = {}
    for key, raw in values.items():
        if key in {"cash_usd", "monthly_budget_usd", "holdings_updated_on"}:
            continue
        if key not in defaults:
            raise SheetDataError(f"Settings row {values_row(rows, columns, key)} field key: unknown setting {key}.")
        number = _number("Settings", values_row(rows, columns, key), key, raw)
        if key == "max_orders":
            if not number.is_integer():
                raise SheetDataError(f"Settings row {values_row(rows, columns, key)} field {key}: expected an integer.")
            parsed_settings[key] = int(number)
        else:
            parsed_settings[key] = number
    updated: date | None = None
    raw_updated = values.get("holdings_updated_on", "")
    if raw_updated:
        try:
            updated = _parse_sheet_date(raw_updated)
        except ValueError as exc:
            raise SheetDataError(
                f"Settings row {values_row(rows, columns, 'holdings_updated_on')} field holdings_updated_on: {exc}."
            ) from exc
    return cash, budget, Settings(**parsed_settings), updated


def values_row(rows: list[list[Any]], columns: dict[str, int], key: str) -> int:
    for row_number, row in enumerate(rows[1:], start=2):
        if _cell(row, columns["key"]).lower() == key:
            return row_number
    return 1


def parse_inputs(
    targets_rows: list[list[Any]],
    holdings_rows: list[list[Any]],
    settings_rows: list[list[Any]],
) -> tuple[dict[str, float], float, Settings, dict[str, Any]]:
    targets = parse_targets(targets_rows)
    positions = parse_holdings(holdings_rows)
    cash, budget, settings, updated = parse_settings(settings_rows)
    trades = [{"date": updated.isoformat(), "type": "SHEET_UPDATE"}] if updated else []
    return targets, budget, settings, {"cash_usd": cash, "positions": positions, "trades": trades}


def build_google_client():
    """Create a Sheets-only service-account client without exposing credentials."""
    raw_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    file_name = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
    if not raw_json and not file_name:
        raise RuntimeError("Set GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_FILE to use Google Sheets.")
    try:
        import gspread
        from google.oauth2.service_account import Credentials

        if raw_json:
            info = json.loads(raw_json)
            credentials = Credentials.from_service_account_info(info, scopes=SHEETS_SCOPE)
        else:
            credentials = Credentials.from_service_account_file(file_name, scopes=SHEETS_SCOPE)
        return gspread.authorize(credentials)
    except Exception as exc:
        # Authentication exceptions can contain request details; never echo credential material.
        raise RuntimeError("Could not authenticate to Google Sheets; check the service-account credential.") from None


def _open(client: Any, sheet_id: str):
    try:
        return client.open_by_key(sheet_id)
    except Exception:
        raise RuntimeError("Could not open Google Sheet; check GOOGLE_SHEET_ID and sharing permissions.") from None


def read_inputs(client: Any, sheet_id: str):
    book = _open(client, sheet_id)
    try:
        rows = [
            book.worksheet(name).get_all_values(value_render_option="UNFORMATTED_VALUE")
            for name in ("Targets", "Holdings", "Settings")
        ]
    except Exception as exc:
        raise SheetDataError("Could not read Targets, Holdings, or Settings tab; check tab names and sharing.") from None
    return parse_inputs(*rows)


def _read_tab(book: Any, name: str) -> list[list[str]]:
    return book.worksheet(name).get_all_values()


def read_report_history(client: Any, sheet_id: str) -> tuple[list[dict], list[Flag], bool, bool]:
    """History is optional; input tabs are strict, but history outages don't stop a report."""
    try:
        book = _open(client, sheet_id)
        pe_rows = _read_tab(book, "PE_History")
        flags_rows = _read_tab(book, "Flags_Last")
        run_log_rows = _read_tab(book, "Run_Log")
        pe_columns = _columns("PE_History", pe_rows, ["date", "symbol", "forward_pe"])
        flag_columns = _columns("Flags_Last", flags_rows, ["key", "text", "run_date"])
        history = []
        for row in pe_rows[1:]:
            history.append({
                "date": _cell(row, pe_columns["date"]),
                "symbol": _cell(row, pe_columns["symbol"]).upper(),
                "forward_pe": _cell(row, pe_columns["forward_pe"]),
            })
        flags = [
            Flag(_cell(row, flag_columns["key"]), _cell(row, flag_columns["text"]))
            for row in flags_rows[1:] if _cell(row, flag_columns["key"])
        ]
        return history, flags, True, len(run_log_rows) > 1
    except Exception:
        return [], [], False, False


def _write_rows(worksheet: Any, rows: list[list[Any]]) -> None:
    worksheet.clear()
    worksheet.update(rows, range_name="A1")


def write_report_history(
    client: Any,
    sheet_id: str,
    run_date: date,
    business: dict,
    flags: tuple[Flag, ...],
    data_quality: str,
) -> None:
    """Persist history only after email send succeeds."""
    try:
        book = _open(client, sheet_id)
        pe_sheet = book.worksheet("PE_History")
        current = pe_sheet.get_all_values()
        columns = _columns("PE_History", current, ["date", "symbol", "forward_pe"])
        width = max(len(current[0]), max(columns.values()) + 1)
        rows_by_key: dict[tuple[str, str], int] = {}
        for row_number, row in enumerate(current[1:], start=2):
            day = _cell(row, columns["date"])
            symbol = _cell(row, columns["symbol"]).upper()
            if day and symbol:
                rows_by_key[(day, symbol)] = row_number

        for symbol, metric in business.items():
            if metric.is_etf or metric.forward_pe is None:
                continue
            key = (run_date.isoformat(), symbol.upper())
            value = metric.forward_pe
            row_number = rows_by_key.get(key)
            if row_number is not None:
                # Update only the P/E cell; preserve other columns and notes.
                pe_sheet.update_cell(row_number, columns["forward_pe"] + 1, value)
            else:
                row = [""] * width
                row[columns["date"]] = key[0]
                row[columns["symbol"]] = key[1]
                row[columns["forward_pe"]] = value
                pe_sheet.append_row(row, value_input_option="RAW")

        flags_sheet = book.worksheet("Flags_Last")
        _write_rows(
            flags_sheet,
            [HEADERS["Flags_Last"], *[[flag.key, flag.text, run_date.isoformat()] for flag in flags if flag.key != "nothing_needs_attention"]],
        )
        log_sheet = book.worksheet("Run_Log")
        log_sheet.append_row(
            [run_date.isoformat(), sum(f.key != "nothing_needs_attention" for f in flags), data_quality, "true"],
            value_input_option="RAW",
        )
    except SheetDataError:
        raise
    except Exception:
        raise SheetDataError(
            "Could not save report history to Google Sheets; the report email was already sent."
        ) from None


WATCHLIST_TAB = "Watchlist"


def write_watchlist(
    client: Any,
    sheet_id: str,
    meta: list[list[Any]],
    header: list[str],
    rows: list[list[Any]],
) -> None:
    """Replace only the Watchlist tab, in one update, after the full table is built."""
    values = [*meta, [], header, *rows]  # build everything before touching the sheet
    width = max(len(header), *(len(r) for r in meta), 2)
    try:
        book = _open(client, sheet_id)
        try:
            worksheet = book.worksheet(WATCHLIST_TAB)
        except Exception as exc:
            if type(exc).__name__ != "WorksheetNotFound":
                raise
            worksheet = book.add_worksheet(title=WATCHLIST_TAB, rows=len(values) + 5, cols=width)
        worksheet.clear()
        worksheet.resize(rows=len(values) + 5, cols=width)
        worksheet.update(values, range_name="A1")
    except Exception:
        raise SheetDataError("Could not write the Watchlist tab to Google Sheets.") from None


def _local_seed_rows(config_path: Path, holdings_path: Path) -> dict[str, list[list[Any]]]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    holdings = json.loads(holdings_path.read_text(encoding="utf-8"))
    targets = [[symbol, weight] for symbol, weight in (config.get("targets") or {}).items()]
    positions = [[symbol, shares] for symbol, shares in (holdings.get("positions") or {}).items()]
    settings = {**asdict(Settings()), **(config.get("settings") or {})}
    trades = holdings.get("trades") or []
    dates = [trade.get("date", "")[:10] for trade in trades if isinstance(trade, dict) and trade.get("date")]
    settings_rows = [
        ["cash_usd", holdings.get("cash_usd", 0)],
        ["monthly_budget_usd", config.get("monthly_budget_usd", 0)],
        ["holdings_updated_on", max(dates) if dates else ""],
        *[[key, value] for key, value in settings.items()],
    ]
    return {
        "Targets": [HEADERS["Targets"], *targets],
        "Holdings": [HEADERS["Holdings"], *positions],
        "Settings": [HEADERS["Settings"], *settings_rows],
        "PE_History": [HEADERS["PE_History"]],
        "Flags_Last": [HEADERS["Flags_Last"]],
        "Run_Log": [HEADERS["Run_Log"]],
    }


def init_sheet(client: Any, sheet_id: str, config_path: Path, holdings_path: Path, *, force: bool = False) -> None:
    book = _open(client, sheet_id)
    seed = _local_seed_rows(config_path, holdings_path)
    existing = {ws.title: ws for ws in book.worksheets()}
    if "Targets" not in existing and "Sheet1" in existing:
        default_sheet = existing["Sheet1"]
        if not any(any(str(cell).strip() for cell in row) for row in default_sheet.get_all_values()):
            default_sheet.update_title("Targets")
            existing.pop("Sheet1")
            existing["Targets"] = default_sheet
    for title, rows in seed.items():
        worksheet = existing.get(title)
        if worksheet is None:
            worksheet = book.add_worksheet(title=title, rows=max(100, len(rows)), cols=max(4, len(rows[0])))
        current = worksheet.get_all_values()
        has_data = any(any(str(cell).strip() for cell in row) for row in current[1:])
        if has_data and not force:
            raise SheetDataError(f"{title} already has data; pass --force to overwrite it.")
        _write_rows(worksheet, rows)
