"""Regression tests for Groww holdings reconciliation edge cases."""
from __future__ import annotations

import json

from scripts.reconcile_holdings import load_snapshot, main


def test_zero_quantity_snapshot_rows_are_not_positions(tmp_path, capsys):
    snapshot = tmp_path / "holdings.json"
    snapshot.write_text(json.dumps([
        {"symbol": "SOLD", "quantity": 0, "average_price": 125},
    ]))
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"mode": "paper", "broker": {"positions": []}}))

    account = load_snapshot(snapshot)
    result = main(["--snapshot", str(snapshot), "--state", str(state)])

    captured = capsys.readouterr()
    assert account == []
    assert result == 0
    assert "Only in Groww account (not tracked by bot): none" in captured.out
    assert "SOLD" not in captured.out


def test_malformed_bot_quantity_returns_cli_error_code_2(tmp_path, capsys):
    snapshot = tmp_path / "holdings.json"
    snapshot.write_text(json.dumps([
        {"symbol": "HELD", "quantity": 1, "average_price": 50},
    ]))
    state = tmp_path / "state.json"
    state.write_text(json.dumps({
        "mode": "paper",
        "broker": {
            "positions": [
                {"symbol": "HELD", "quantity": None, "average_price": 50},
            ],
        },
    }))

    result = main(["--snapshot", str(snapshot), "--state", str(state)])

    captured = capsys.readouterr()
    assert result == 2
    assert captured.err.startswith("Error: invalid bot state position at index 0:")
    assert "Traceback" not in captured.err
