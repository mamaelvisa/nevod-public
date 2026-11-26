# -*- coding: utf-8 -*-
"""Persist / prime the MT5 terminal's own config (2026-07-19, user bug:
a maximized terminal came up on the main/welcome view instead of the
Strategy Tester and couldn't start a pass; the maxbars warning also
returned every launch). Root cause: every teardown used taskkill /F, a
hard kill that NEVER triggers MT5's on-exit config save, so the profile
was frozen at whatever was saved once after install. mt5_feed now closes
gracefully (WM_CLOSE) by default; this tool exposes it directly.

  python scripts/mt5_config.py save          # graceful close+relaunch -> persist current layout
  python scripts/mt5_config.py raise-maxbars # set Max bars in chart high, then persist
  python scripts/mt5_config.py check         # report maxbars + whether config is persisting

Arrange the terminal how you want it (Strategy Tester panel open/visible,
single-testing view), then `save` once - from then on every launch, and
every graceful restart, restores that layout instead of the welcome view.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import mt5_feed  # noqa: E402


def cmd_save(_args) -> None:
    print("closing terminal gracefully (WM_CLOSE) so MT5 saves its config...")
    if not mt5_feed.graceful_close_terminal(timeout_sec=40):
        print("  WM_CLOSE did not close it in 40s - the terminal may be showing "
              "a modal dialog (a running pass?). Config NOT saved. Aborting.")
        sys.exit(2)
    print("  closed cleanly (config saved). Relaunching...")
    time.sleep(3)
    import subprocess
    subprocess.Popen([mt5_feed._TERMINAL_EXE, "/portable",
                      f"/config:{mt5_feed._TERMINAL_CONFIG}"], cwd=mt5_feed._TERMINAL_WORKDIR)
    deadline = time.time() + 90
    import MetaTrader5 as mt5
    while time.time() < deadline:
        if mt5.initialize() and mt5.account_info() is not None:
            print(f"  back up, maxbars={mt5.terminal_info().maxbars}")
            return
        time.sleep(2)
    print("  did not come back within 90s")
    sys.exit(2)


def cmd_raise_maxbars(_args) -> None:
    """Raise 'Max bars in chart' via the Options dialog (pywinauto), then
    persist by a graceful save. This is the only lever for maxbars - it
    lives in the binary profile, not any editable config file."""
    try:
        from pywinauto import Application, keyboard
    except ImportError:
        print("pywinauto not installed: pip install pywinauto"); sys.exit(2)
    app = Application(backend="win32").connect(path=mt5_feed._TERMINAL_EXE)
    app.top_window().set_focus()
    time.sleep(0.5)
    keyboard.send_keys("^o")   # Options
    time.sleep(1.5)
    dlg = app.top_window()
    # Explicitly select the Charts tab first (the dialog opens on whatever
    # tab was last used - the earlier version edited a numeric combo on the
    # wrong page). The Max-bars combo carries control_id 10046 (verified
    # against this build's Options dialog), distinct from the snap-distance
    # combo (10273) that also shows a number on the Charts page.
    try:
        tab = dlg.child_window(class_name="SysTabControl32").wrapper_object()
        texts = tab.texts()
        for i, tt in enumerate(texts[1:]):
            if "рафик" in tt or "Chart" in tt:
                tab.select(i)
                time.sleep(1.0)
                break
    except Exception:  # noqa: BLE001
        pass
    target = None
    for c in dlg.descendants(class_name="ComboBox"):
        try:
            if c.control_id() == 10046:  # Max bars in chart
                target = c
                break
        except Exception:  # noqa: BLE001
            pass
    if target is None:
        keyboard.send_keys("{ESC}")
        print("could not find the Max-bars combo (id 10046) - is the Charts tab present?")
        sys.exit(2)
    print(f"maxbars combo before: {target.window_text()!r}")
    edits = target.children(class_name="Edit")
    if edits:
        edits[0].set_edit_text("100000000")
    else:
        target.click_input(); keyboard.send_keys("^a100000000")
    time.sleep(0.3)
    print(f"maxbars combo after: {target.window_text()!r}")
    for b in dlg.descendants(class_name="Button"):
        if b.window_text() in ("OK", "ОК"):
            b.click_input()
            break
    time.sleep(1.0)
    print("maxbars raised to 100000000 - persisting via graceful save...")
    cmd_save(_args)


def cmd_check(_args) -> None:
    import MetaTrader5 as mt5
    mt5_feed.connect()
    info = mt5.terminal_info()
    mb = info.maxbars if info else None
    print(f"maxbars = {mb} ({'OK' if mb and mb >= mt5_feed._MIN_SAFE_MAXBARS else 'BELOW SAFE FLOOR'})")
    print("main window(s) detectable for graceful close:",
          "yes" if mt5_feed._terminal_pids() else "no terminal running")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("save").set_defaults(fn=cmd_save)
    sub.add_parser("raise-maxbars").set_defaults(fn=cmd_raise_maxbars)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
