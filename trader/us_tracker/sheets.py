"""Private Google Sheets output, using the same OAuth flow as MFHelper."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


SHEETS_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
DEFAULT_CREDENTIALS_PATH = Path("config/credentials.json")
DEFAULT_TOKEN_PATH = Path("data/us_tracker/token.json")


def load_credentials(
    credentials_path: Path = DEFAULT_CREDENTIALS_PATH,
    token_path: Path = DEFAULT_TOKEN_PATH,
) -> Credentials:
    """Load and refresh an OAuth token without opening a browser on the runner."""
    if not credentials_path.exists():
        raise FileNotFoundError(
            f"Missing {credentials_path}; provide GCP_CREDENTIALS_JSON in Actions secrets."
        )
    if not token_path.exists():
        raise FileNotFoundError(
            f"Missing {token_path}; authorize Sheets locally, then store the token as "
            "GCP_TOKEN_JSON in Actions secrets."
        )
    try:
        credentials = Credentials.from_authorized_user_file(
            str(token_path), scopes=SHEETS_SCOPES
        )
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Google OAuth token at {token_path} is invalid.") from exc

    if credentials.valid:
        return credentials
    if not credentials.expired or not credentials.refresh_token:
        raise RuntimeError(
            "Google OAuth token cannot be refreshed. Reauthorize Sheets and update "
            "GCP_TOKEN_JSON in GitHub Actions secrets."
        )
    try:
        credentials.refresh(Request())
    except RefreshError as exc:
        raise RuntimeError(
            "Google refresh token is expired or revoked. Reauthorize Sheets locally "
            "and update GCP_TOKEN_JSON in GitHub Actions secrets."
        ) from exc
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")
    return credentials


def authorize_sheets(
    credentials_path: Path = DEFAULT_CREDENTIALS_PATH,
    token_path: Path = DEFAULT_TOKEN_PATH,
) -> None:
    """Run the one-time desktop OAuth consent flow on the user's computer."""
    if not credentials_path.exists():
        raise FileNotFoundError(
            f"Download a Google OAuth Desktop client JSON to {credentials_path} first."
        )
    flow = InstalledAppFlow.from_client_secrets_file(
        str(credentials_path), scopes=SHEETS_SCOPES
    )
    credentials = flow.run_local_server(port=0)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")


def publish_latest(rows: list[dict[str, Any]], *, summary: dict[str, Any]) -> None:
    """Replace the Latest Snapshot worksheet with one complete, private snapshot."""
    spreadsheet_id = os.getenv("US_STOCKS_SPREADSHEET_ID", "").strip()
    if not spreadsheet_id:
        raise ValueError("Set US_STOCKS_SPREADSHEET_ID before publishing to Google Sheets.")
    worksheet_name = os.getenv("US_STOCKS_WORKSHEET", "").strip() or "US Stock Tracker"

    import gspread

    client = gspread.authorize(load_credentials())
    spreadsheet = client.open_by_key(spreadsheet_id)
    try:
        worksheet = spreadsheet.worksheet(worksheet_name)
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(
            title=worksheet_name, rows=max(len(rows) + 8, 100), cols=18
        )

    headers = [
        "Symbol", "Name", "Exchange", "Asset type", "Groww membership",
        "Session date", "Open (USD)", "High (USD)", "Low (USD)", "Close (USD)", "Currency",
        "Volume", "VWAP (USD)", "Daily change %", "Source timestamp (UTC)",
        "Retrieved at (UTC)", "Quote source", "Quote status",
    ]
    metadata = [
        ["US stock tracker", "Read-only; no Groww orders or account access"],
        ["Universe", "Massive US-market reference universe; Groww membership is unverified"],
        ["Session date", summary.get("session_date", "")],
        ["Catalog symbols", summary.get("catalog_count", 0)],
        ["Quotes available", summary.get("available_count", 0)],
        ["Quotes unavailable", summary.get("unavailable_count", 0)],
    ]
    values = metadata + [headers]
    values.extend(
        [
            row.get("symbol"), row.get("name"), row.get("exchange"),
            row.get("asset_type"), row.get("groww_membership"), row.get("session_date"),
            row.get("open"), row.get("high"), row.get("low"), row.get("close"),
            row.get("currency"), row.get("volume"), row.get("vwap"), row.get("daily_change_pct"),
            row.get("source_timestamp"), row.get("retrieved_at"), row.get("source"),
            row.get("status"),
        ]
        for row in rows
    )

    # Google Sheets' request payload has practical size limits; upload in chunks.
    worksheet.clear()
    worksheet.resize(rows=max(len(values), 100), cols=len(headers))
    for start in range(0, len(values), 1000):
        chunk = values[start : start + 1000]
        end_row = start + len(chunk)
        worksheet.update(
            range_name=f"A{start + 1}:R{end_row}",
            values=chunk,
            value_input_option="RAW",
        )

