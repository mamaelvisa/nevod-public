# -*- coding: utf-8 -*-
"""Старик's MultiCur portfolio over 6 months -> full Nevod report
(HTML + PDF to the Desktop), user task 2026-07-11 («как договаривались»:
basket spec of TESTER_CONCEPT §4а: piggy run + non-piggy run + singles;
MT5 validation of singles is a separate, hours-long tester campaign -
the report states that explicitly).

Legs (conversion feeds per portfolio.ConversionFeed):
  EURUSD - none | EURGBP - GBPUSD | USDJPY/EURJPY - USDJPY inverse |
  USDCAD/EURCAD - USDCAD inverse.

Usage:
    python -X utf8 scripts/multicur_report.py [--judged-to 2025-07-01]
        [--skip-singles] [--piggy-only]
"""
import argparse
import dataclasses
import glob
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from python_bridge import symbol_spec, tick_cache  # noqa: E402
from python_bridge.addon_grids import candle_bars_from_ticks, make_engine_pair  # noqa: E402
from python_bridge.basket_builder import conversion_rule_for_currency  # noqa: E402
from python_bridge.engine.portfolio import ConversionFeed, PortfolioLeg, run_portfolio  # noqa: E402
from python_bridge.reporting import LegReport, ReportData, build_html, save_pdf  # noqa: E402
from python_bridge.set_converter import convert_file  # noqa: E402

DATE_FROM = datetime(2025, 1, 1)
FETCH_TO = datetime(2025, 8, 30)
DEPOSIT = 10000.0
LEVERAGE = 500
DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
SETS_DIR = os.path.join(ROOT, "sets")

# symbol -> (conversion symbol, inverse); None = USD-profit leg
CONVERSIONS: dict[str, tuple[str, bool] | None] = {
    "EURUSD": None,
    "EURGBP": ("GBPUSD", False),
    "USDJPY": ("USDJPY", True),
    "EURJPY": ("USDJPY", True),
    "USDCAD": ("USDCAD", True),
    "EURCAD": ("USDCAD", True),
}


def find_multicur_sets() -> dict[str, str]:
    out: dict[str, str] = {}
    for p in glob.glob(os.path.join(SETS_DIR, "**", "*MultiCur*.set"), recursive=True):
        name = os.path.basename(p).lower()
        for sym in CONVERSIONS:
            if sym.lower() in name:
                out.setdefault(sym, p)
    return out


def load_conv(path: str, judged_to: datetime):
    conv = convert_file(path, strict=False)
    final = np.datetime64(judged_to.isoformat())
    conv.short_settings = dataclasses.replace(conv.short_settings, final_stop_trading=final)
    conv.long_settings = dataclasses.replace(conv.long_settings, final_stop_trading=final)
    return conv


def build_legs(sets: dict[str, str], judged_to: datetime, tape_to: datetime):
    """PortfolioLeg list + LegReport skeletons (engines filled after run).
    tape_to < FETCH_TO slices the mmap tape (smoke runs; the full report
    keeps the whole grace tail)."""
    from python_bridge.addon_grids import _slice_ticks
    tick_frames: dict[str, object] = {}

    def ticks_of(sym: str):
        if sym not in tick_frames:
            frame = tick_cache.load_or_fetch_mmap(
                sym, DATE_FROM, FETCH_TO, require_cache=True)
            if tape_to < FETCH_TO:
                frame = _slice_ticks(frame, np.datetime64(DATE_FROM.isoformat()),
                                     np.datetime64(tape_to.isoformat()))
            tick_frames[sym] = frame
        return tick_frames[sym]

    legs, reports = [], []
    for sym, path in sorted(sets.items()):
        conv = load_conv(path, judged_to)
        ticks = ticks_of(sym)
        bars = (candle_bars_from_ticks(ticks, conv.candle_filter_tf_minutes)
                if conv.short_settings.candles_for_open_first_order else None)
        cinfo = CONVERSIONS[sym]
        se, le = make_engine_pair(conv, sym, leverage=LEVERAGE,
                                  first_order_bars=bars,
                                  native_units=cinfo is not None)
        feed = None
        if cinfo is not None:
            feed = ConversionFeed(ticks=ticks_of(cinfo[0]), inverse=cinfo[1])

        # Margin-currency feed (task #62/#65 core fix, 2026-07-18) - see
        # engine/portfolio.py's PortfolioLeg.margin_conversion docstring
        # and basket_builder.build_legs_from_configs' identical wiring:
        # real MT5 margin converts through the symbol's BASE currency
        # (spec.currency_margin), not its profit/quote currency (the
        # hardcoded CONVERSIONS table above) - they differ for every
        # cross/JPY leg in this basket (EURGBP/EURJPY/EURCAD margin in
        # EUR, not GBP/JPY/CAD). Only built when cinfo is not None (a
        # profit feed IS attached) - EURUSD's native_units=False path
        # never calls _prepare_conversion at all, a separate, already
        # bit-exact-verified code path this fix does not touch.
        margin_feed = None
        if cinfo is not None:
            margin_rule = conversion_rule_for_currency(symbol_spec.load(sym).currency_margin)
            if margin_rule is not None:
                margin_conv_symbol, margin_inverse = margin_rule
                margin_feed = ConversionFeed(ticks=ticks_of(margin_conv_symbol), inverse=margin_inverse)

        legs.append(PortfolioLeg(symbol=sym, short_engine=se, long_engine=le,
                                 ticks=ticks, account_guards=conv.guards,
                                 conversion=feed, margin_conversion=margin_feed))
        with open(path, "rb") as f:
            blob = f.read()
        try:
            set_text = blob.decode("utf-16") if blob[:2] in (b"\xff\xfe", b"\xfe\xff") \
                else blob.decode("cp1251")
        except UnicodeDecodeError:
            set_text = "(бинарный файл)"
        reports.append(LegReport(symbol=sym, set_name=os.path.basename(path),
                                 short_cycles=[], long_cycles=[],
                                 engines=[se, le], set_text=set_text))
    return legs, reports


def run_mode(sets, judged_to, tape_to, ledger_sweep: bool):
    t0 = time.time()
    legs, reports = build_legs(sets, judged_to, tape_to)
    results = run_portfolio(legs, deposit=DEPOSIT, stop_out_level_percent=50.0,
                            ledger_sweep=ledger_sweep)
    for rep, (sc, lc) in zip(reports, results):
        rep.short_cycles, rep.long_cycles = sc, lc
    se0 = legs[0].short_engine
    mode = "копилка" if ledger_sweep else "без копилки"
    print(f"[multicur] {mode}: {time.time() - t0:.0f}s, "
          f"cycles={sum(len(sc) + len(lc) for sc, lc in results)}, "
          f"SO={se0.stopped_out_at}", flush=True)
    return reports, se0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--judged-to", default="2025-07-01")
    ap.add_argument("--fetch-to", default=None,
                    help="slice the tape here (smoke); default = full grace tail")
    ap.add_argument("--piggy-only", action="store_true")
    ap.add_argument("--plain-only", action="store_true")
    args = ap.parse_args()
    judged_to = datetime.fromisoformat(args.judged_to)
    tape_to = datetime.fromisoformat(args.fetch_to) if args.fetch_to else FETCH_TO

    sets = find_multicur_sets()
    print(f"[multicur] {len(sets)} sets: {', '.join(sorted(sets))}", flush=True)
    missing = [s for s in sets if not os.path.exists(
        tick_cache._cache_path(s, DATE_FROM, FETCH_TO, tick_cache._DEFAULT_CACHE_DIR))]
    if missing:
        raise SystemExit(f"no tick cache for: {missing} - run scripts/fetch_multicur_ticks.py")

    reason = ("портфельный (мультивалютный) проход: тестер MT5 не исполняет один сет-файл "
              "по нескольким символам одновременно; валидация одиночных прогонов каждой пары "
              "в MT5 — отдельная кампания (~10 мин/пара на реальном тестере), в этом отчёте "
              "не выполнялась")

    ts = datetime.now().strftime("%Y%m%d_%H%M")
    outputs = []
    if args.plain_only:
        modes = [(False, "без копилки")]
    else:
        modes = [(True, "с копилкой")] + ([] if args.piggy_only else [(False, "без копилки")])
    from python_bridge.report import compute_metrics
    for sweep, label in modes:
        reports, se0 = run_mode(sets, judged_to, tape_to, sweep)
        all_cycles = [c for rep in reports for c in rep.short_cycles + rep.long_cycles]
        account_metrics = compute_metrics(all_cycles, reference_deposit=DEPOSIT)
        data = ReportData(
            title=f"Nevod: мультивалютный портфель Старика (MultiCur), {label}",
            window=(DATE_FROM.strftime("%Y-%m-%d"), args.judged_to),
            deposit=DEPOSIT, leverage=LEVERAGE,
            recipe={"Model": "реальные тики", "swap": "on", "commission": "on",
                    "delay": "0/0", "SO": "50%", "копилка": "on" if sweep else "off",
                    "grace": "до 2025-08-30"},
            legs=reports,
            stopped_out_at=(str(se0.stopped_out_at)
                            if se0.stopped_out_at is not None else None),
            ledger_withdrawn=se0.ledger_withdrawn if sweep else None,
            ledger_active_balance=se0.ledger_active_balance if sweep else None,
            mt5_verification=None, mt5_impossible_reason=reason,
            metrics=account_metrics,
            notes=[
                "Двухсторонние сетки всех 6 пар на одном счёте (Старик: «в реале работают "
                "2 бота параллельно» — здесь 12 односторонних движков, маржа и стоп-аут общие).",
                "FinalGridDate сетов заменён на конец судимого окна (архивные даты 2017 года).",
            ])
        html_path = os.path.join(DESKTOP, f"Nevod_MultiCur_{ts}_{'piggy' if sweep else 'plain'}.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(build_html(data))
        pdf_path = html_path.replace(".html", ".pdf")
        ok = save_pdf(html_path, pdf_path)
        print(f"[multicur] report -> {html_path}" + (f" + PDF" if ok else " (PDF FAILED)"),
              flush=True)
        outputs.append(pdf_path if ok else html_path)
    print(json.dumps({"outputs": outputs}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
