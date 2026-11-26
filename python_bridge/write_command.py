"""Reference writer for the Setka supervisor command file.

Matches the schema documented at the top of logic/bridge/bridge_command.mqh.
The EA only reads this file; this module is the only thing that should ever
write it. Import write_command() from the actual supervisor loop instead of
copy-pasting the atomic-write logic elsewhere.

NOTE: `symbol` here must match CURRENT_SYMBOL as seen by the EA (i.e. the
exact chart symbol string, including any broker suffix like "EURUSD.a") —
bridge_command_file_path() on the MQL side derives the same file name from
that same string. A mismatch means the EA silently never sees the file.
"""

from __future__ import annotations

import json
import os
import tempfile
import time

SCHEMA_VERSION = 1


def common_files_dir() -> str:
    """The MT5 "Common\\Files" folder, shared by every terminal instance on this machine."""
    return os.path.join(os.environ["APPDATA"], "MetaQuotes", "Terminal", "Common", "Files")


def command_path(symbol: str, file_name: str | None = None) -> str:
    name = file_name or f"setka_supervisor_{symbol}.json"
    return os.path.join(common_files_dir(), name)


def write_command(
    symbol: str,
    long_overrides: dict,
    short_overrides: dict,
    ttl_sec: int = 30,
    seq: int = 0,
    file_name: str | None = None,
) -> None:
    """Atomically publish a command: write to a temp file, then replace the
    target in one step so the EA never observes a partially written file."""
    payload = {
        "schema_version": SCHEMA_VERSION,
        "seq": seq,
        "issued_at": int(time.time()),
        "ttl_sec": ttl_sec,
        "long": long_overrides,
        "short": short_overrides,
    }

    target = command_path(symbol, file_name)
    directory = os.path.dirname(target)
    os.makedirs(directory, exist_ok=True)

    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            json.dump(payload, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)  # atomic on Windows and POSIX alike
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


if __name__ == "__main__":
    # Example: cut exposure symmetrically on both sides (the ADX-regime
    # kill-switch), refreshed once. A real supervisor calls write_command()
    # in a loop with a period well under ttl_sec.
    write_command(
        symbol="EURUSD",
        long_overrides={"open_positions": False, "open_first_order": False},
        short_overrides={"open_positions": False, "open_first_order": False},
        ttl_sec=30,
        seq=1,
    )
