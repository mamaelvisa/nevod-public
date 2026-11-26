import sys, traceback
sys.path.insert(0, r"<REPO>")
from datetime import datetime
from python_bridge import tick_cache
try:
    df = tick_cache.load_or_fetch("USDJPY", datetime(2022, 6, 1), datetime(2026, 7, 28))
    print(f"OK: {len(df):,} ticks {df['time'].min()} .. {df['time'].max()}", flush=True)
except Exception:
    traceback.print_exc()
    sys.exit(1)
