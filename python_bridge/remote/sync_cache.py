"""Ships the local tick_cache/ directory (ticks, bar/rate parquet files,
pip_sizes.json - see tick_cache.py) to a remote machine via scp, so a
compute-only remote_worker.py running there never needs MT5 access at all.

Uses plain `scp` (OpenSSH client - already present on this Windows machine,
confirmed 2026-07-06) rather than rsync, since rsync isn't installed by
default on Windows and this is a one-way, whole-directory copy, not an
incremental sync that benefits much from rsync's delta algorithm for
Parquet files (which don't diff well anyway - a changed file is a wholly
different byte stream, not a small delta).

Usage:
    python -m python_bridge.remote.sync_cache user@192.0.2.40 /home/user/setka/tick_cache
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

_LOCAL_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tick_cache")


def sync(remote_host: str, remote_path: str, local_cache_dir: str = _LOCAL_CACHE_DIR) -> None:
    if not os.path.isdir(local_cache_dir):
        raise RuntimeError(f"no local cache directory at {local_cache_dir} - run some trials first")

    print(f"copying {local_cache_dir} -> {remote_host}:{remote_path} ...", file=sys.stderr)
    # scp -r copies the SOURCE directory itself under remote_path (i.e.
    # remote_path/tick_cache/*.parquet) - the remote worker's --cache-dir
    # should then point at remote_path + "/tick_cache".
    subprocess.run(["scp", "-r", local_cache_dir, f"{remote_host}:{remote_path}"], check=True)
    print("done.", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("remote_host", help="e.g. user@192.0.2.40")
    parser.add_argument("remote_path", help="destination directory ON the remote host (must already exist)")
    parser.add_argument("--local-cache-dir", default=_LOCAL_CACHE_DIR)
    args = parser.parse_args()
    sync(args.remote_host, args.remote_path, args.local_cache_dir)


if __name__ == "__main__":
    main()
