# -*- coding: utf-8 -*-
"""NEVOD-LIVE control room - the server of the live-bots window (T-541).

    python -X utf8 gui/live_server.py [--port 8790]        # then http://127.0.0.1:8790/
    scripts\\nevod_live_gui.cmd                              # starts it hidden when it is not up and opens the window

A SEPARATE small Flask app, not a part of gui/server.py (the lab GUI): controlling the bots must not depend on the
lab GUI's process, and the lab GUI's crashes (2026-07-28) must not take the bots' window with them. It only serves
gui/static/live.* and the blueprint of gui/live_api.py, bound to 127.0.0.1 and answering only to its own host name.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from flask import Flask, send_from_directory   # noqa: E402

import live_api                                # noqa: E402

STATIC = os.path.join(HERE, "static")


def make_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    app.register_blueprint(live_api.bp)

    @app.get("/")
    def index():
        resp = send_from_directory(STATIC, "live.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/live/<path:filename>")
    def static_file(filename):
        if filename not in ("live.js", "live.css"):
            return ("not found", 404)
        resp = send_from_directory(STATIC, filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    return app


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    if a.host not in ("127.0.0.1", "localhost", "::1"):
        print("отказ: окно управления ботами слушает только 127.0.0.1", flush=True)
        return 2
    make_app().run(host=a.host, port=a.port, debug=False, threaded=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
