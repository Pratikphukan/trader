"""State persistence for paper trading.

Saves the paper broker + risk-manager state to a JSON file so a paper-trading
session survives restarts and crashes. This is what makes multi-day paper runs
possible.

IMPORTANT: persistence is for PAPER mode only. In LIVE mode the real Groww
account is the source of truth — restoring positions from a local file would be
dangerous if it disagreed with reality. Live restart-safety (reconcile against
Groww on boot) is a separate, not-yet-built feature.

Design:
- Atomic writes (write to .tmp then os.replace) so a crash mid-write can't
  corrupt the state file.
- A PID lock file prevents two engines from sharing one state file and
  clobbering each other. Stale locks (process no longer alive) are reclaimed.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

STATE_VERSION = 1


def state_path(logs_dir: Path, mode: str, strategy: str) -> Path:
    """One state file per (mode, strategy) so different runs don't collide."""
    return logs_dir / f"state_{mode}_{strategy}.json"


def save_state(path: Path, broker, risk, *, strategy: str, mode: str,
               starting_equity: float | None = None) -> None:
    """Atomically write broker + risk state to `path`."""
    payload = {
        "version": STATE_VERSION,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "strategy": strategy,
        "starting_equity": starting_equity,
        "broker": broker.snapshot(),
        "risk": risk.snapshot(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str))
    os.replace(tmp, path)  # atomic on POSIX


def load_state(path: Path) -> Optional[dict]:
    """Load and lightly validate a state file. Returns None if missing/unreadable."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError) as e:
        log.warning("Could not read state file %s: %s. Ignoring it.", path, e)
        return None
    if data.get("version") != STATE_VERSION:
        log.warning("State file %s has version %s (expected %s); ignoring.",
                    path, data.get("version"), STATE_VERSION)
        return None
    return data


def clear_state(path: Path) -> None:
    """Delete the state file (used by --reset)."""
    try:
        path.unlink()
        log.info("Cleared state file %s", path)
    except FileNotFoundError:
        pass


# ----------------- lock file -----------------

def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists but owned by another user
    return True


class StateLock:
    """Best-effort single-writer lock via a PID file next to the state file."""

    def __init__(self, path: Path) -> None:
        self.lock_path = path.with_suffix(path.suffix + ".lock")

    def acquire(self) -> None:
        if self.lock_path.exists():
            try:
                existing = int(self.lock_path.read_text().strip())
            except (ValueError, OSError):
                existing = -1
            if existing > 0 and _pid_alive(existing):
                raise RuntimeError(
                    f"Another engine (pid {existing}) is already running with this "
                    f"state file. Stop it first, or use a different strategy/mode. "
                    f"Lock: {self.lock_path}"
                )
            log.warning("Reclaiming stale lock from dead pid %s.", existing)
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path.write_text(str(os.getpid()))

    def release(self) -> None:
        try:
            # Only remove if it's still ours.
            if self.lock_path.exists() and self.lock_path.read_text().strip() == str(os.getpid()):
                self.lock_path.unlink()
        except OSError:
            pass

    def __enter__(self) -> "StateLock":
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()
