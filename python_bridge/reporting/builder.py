# -*- coding: utf-8 -*-
"""HTML/PDF report builder (TESTER_CONCEPT §4а, user decisions 10.07):
- ON-DEMAND, for HUMANS (machine processing = the catalog library);
- results/tables/charts FIRST, the .set contents in the footer;
- states explicitly when MT5 verification is impossible for the mode;
- Ядро-5 telemetry surfaced (close reasons, gate denials, min margin);
- PDF via headless Edge (no extra dependencies on this box).

Report text is RUSSIAN (user-facing); code comments English (policy)."""
from __future__ import annotations

import base64
import html
import io
import os
import subprocess
from dataclasses import dataclass, field

import numpy as np


@dataclass
class LegReport:
    """One symbol's outcome. cycles = short+long GridCycleResult lists;
    engines expose Ядро-5 telemetry (gate_denials, min margin, costs)."""
    symbol: str
    set_name: str
    short_cycles: list
    long_cycles: list
    engines: list = field(default_factory=list)
    set_text: str = ""          # verbatim .set contents for the footer

    def closed(self):
        return [c for c in self.short_cycles + self.long_cycles if c.closed]

    def open_snapshot(self):
        return [c for c in self.short_cycles + self.long_cycles if not c.closed]


@dataclass
class ReportData:
    title: str
    window: tuple[str, str]
    deposit: float
    leverage: int
    recipe: dict
    legs: list[LegReport]
    stopped_out_at: str | None = None
    ledger_withdrawn: float | None = None       # piggy mode
    ledger_active_balance: float | None = None
    mt5_verification: dict | None = None        # None -> "impossible" block
    mt5_impossible_reason: str = ""
    notes: list[str] = field(default_factory=list)
    metrics: dict | None = None  # python_bridge.report.compute_metrics output
    #                              over ALL legs' cycles (the account view)


# label rows of the «эквивалент отчёта MT5» table: (label, metrics key,
# format). Mirrors the ReportTester sample (11.07) metric for metric;
# the last block is the user's initial-balance drawdowns (10.07).
_MT5_TABLE: list[tuple[str, str, str]] = [
    ("Чистая прибыль", "net_profit", "money"),
    ("Общая прибыль", "gross_profit", "money"),
    ("Общий убыток", "gross_loss", "money"),
    ("Прибыльность (Profit Factor)", "profit_factor", "num"),
    ("Матожидание выигрыша", "expected_payoff", "num"),
    ("Фактор восстановления", "recovery_factor", "num"),
    ("Коэффициент Шарпа", "sharpe_ratio", "num"),
    ("Z-Счёт", "z_score", "num"),
    ("AHPR", "ahpr", "num"),
    ("GHPR", "ghpr", "num"),
    ("LR Correlation", "lr_correlation", "num"),
    ("LR Standard Error", "lr_std_error", "num"),
    ("Абсолютная просадка по балансу", "balance_absolute_drawdown", "money"),
    ("Максимальная просадка по балансу", "balance_max_drawdown_abs", "dd_abs"),
    ("Относительная просадка по балансу", "balance_max_drawdown_rel_pct", "dd_rel"),
    ("Максимальная просадка по средствам", "equity_max_drawdown", "money"),
    ("Всего трейдов (циклов)", "trades", "int"),
    ("Прибыльные трейды", "win_count", "int"),
    ("Убыточные трейды", "loss_count", "int"),
    ("Самый большой прибыльный трейд", "largest_win", "money"),
    ("Самый большой убыточный трейд", "largest_loss", "money"),
    ("Средний прибыльный трейд", "average_win", "money"),
    ("Средний убыточный трейд", "average_loss", "money"),
    ("Макс. непрерывных выигрышей", "max_consecutive_wins", "streak_w"),
    ("Макс. непрерывных проигрышей", "max_consecutive_losses", "streak_l"),
    ("Макс. непрерывная прибыль", "max_win_streak_profit", "streak_wp"),
    ("Макс. непрерывный убыток", "max_loss_streak_profit", "streak_lp"),
    ("Средний непрерывный выигрыш", "average_win_streak", "num"),
    ("Средний непрерывный проигрыш", "average_loss_streak", "num"),
    ("Мин. время удержания", "holding_hours_min", "hours"),
    ("Макс. время удержания", "holding_hours_max", "hours"),
    ("Среднее время удержания", "holding_hours_mean", "hours"),
    ("МАКСИМАЛЬНАЯ ПРОСАДКА ИЗНАЧАЛЬНОГО БАЛАНСА", "initial_balance_drawdown_max", "money"),
    ("СРЕДНЯЯ ПРОСАДКА ИЗНАЧАЛЬНОГО БАЛАНСА", "initial_balance_drawdown_avg", "money"),
    ("Эпизодов ниже изначального баланса", "initial_balance_drawdown_episodes", "int"),
    # эквити (плавающий P&L) относительно ФИКСИРОВАННОГО стартового депозита,
    # а не растущего пика (как считает свои просадки сам MT5) - деньги на
    # счету "копятся", и просадка от пика смазывает картину (user 2026-07-11)
    ("МАКСИМАЛЬНАЯ ПРОСАДКА ЭКВИТИ К ИЗНАЧАЛЬНОМУ БАЛАНСУ", "initial_equity_drawdown_max", "money"),
    ("СРЕДНЯЯ ПРОСАДКА ЭКВИТИ К ИЗНАЧАЛЬНОМУ БАЛАНСУ", "initial_equity_drawdown_avg", "money"),
    ("Эпизодов эквити ниже изначального баланса", "initial_equity_drawdown_episodes", "int"),
]


def _hours_hms(h: float) -> str:
    total = int(round(h * 3600))
    return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _mt5_table_html(m: dict) -> str:
    rows = []
    for label, key, kind in _MT5_TABLE:
        v = m.get(key)
        if v is None:
            continue
        if kind == "money":
            txt = f"${_fmt(v)}"
        elif kind == "int":
            txt = f"{v}"
        elif kind == "hours":
            txt = _hours_hms(v)
        elif kind == "dd_abs":
            txt = f"${_fmt(v)} ({m.get('balance_max_drawdown_abs_pct', 0):.2f}%)"
        elif kind == "dd_rel":
            txt = f"{v:.2f}% (${_fmt(m.get('balance_max_drawdown_rel_abs', 0))})"
        elif kind == "streak_w":
            txt = f"{v} (${_fmt(m.get('max_consecutive_wins_profit', 0))})"
        elif kind == "streak_l":
            txt = f"{v} (${_fmt(m.get('max_consecutive_losses_profit', 0))})"
        elif kind == "streak_wp":
            txt = f"${_fmt(v)} ({m.get('max_win_streak_count', 0)})"
        elif kind == "streak_lp":
            txt = f"${_fmt(v)} ({m.get('max_loss_streak_count', 0)})"
        else:
            txt = _fmt(v, 4) if isinstance(v, float) else str(v)
        rows.append(f"<tr><td>{label}</td><td class='num'>{txt}</td></tr>")
    return "<table class='kv'>" + "".join(rows) + "</table>" if rows else ""


# --------------------------------------------------------------------------

def _balance_curve_png(data: ReportData) -> str | None:
    """Closed-balance step curve, one line per leg + the account total.
    Returns a base64 PNG or None when matplotlib is unavailable."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    fig, ax = plt.subplots(figsize=(11, 4.2), dpi=110)
    all_events = []
    for leg in data.legs:
        ev = sorted((np.datetime64(c.close_time), c.profit) for c in leg.closed())
        if not ev:
            continue
        t = [e[0].astype("datetime64[ms]").astype(object) for e in ev]
        bal = np.cumsum([e[1] for e in ev])
        ax.step(t, bal, where="post", lw=1.0, alpha=0.55, label=leg.symbol)
        all_events += ev
    if all_events:
        all_events.sort(key=lambda e: e[0])
        t = [e[0].astype("datetime64[ms]").astype(object) for e in all_events]
        total = np.cumsum([e[1] for e in all_events]) + data.deposit
        ax.step(t, total, where="post", lw=1.8, color="black", label="счёт (баланс)")
    ax.axhline(data.deposit, color="grey", lw=0.6, ls="--")
    ax.set_ylabel("USD")
    ax.legend(loc="upper left", fontsize=8, ncol=3)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def _fmt(v, digits=2):
    if v is None:
        return "—"
    return f"{v:,.{digits}f}".replace(",", " ")


def _close_reason_counts(leg: LegReport) -> dict:
    out: dict = {}
    for c in leg.closed():
        out[c.close_reason or "?"] = out.get(c.close_reason or "?", 0) + 1
    return out


def build_html(data: ReportData) -> str:
    closed_all = [c for leg in data.legs for c in leg.closed()]
    open_all = [c for leg in data.legs for c in leg.open_snapshot()]
    closed_pnl = sum(c.profit for c in closed_all)
    open_float = sum(c.profit for c in open_all)
    mm = [e.min_margin_level_percent for leg in data.legs for e in leg.engines
          if getattr(e, "min_margin_level_percent", None) is not None]
    piggy_total = None
    if data.ledger_withdrawn is not None:
        piggy_total = (data.ledger_withdrawn + (data.ledger_active_balance or 0.0)
                       + open_float - data.deposit)

    # ---- headline metrics -------------------------------------------------
    rows = [
        ("Начальный депозит", f"${_fmt(data.deposit)}"),
        ("Чистая прибыль (закрытые)", f"${_fmt(closed_pnl)}"),
        ("Плавающий результат на конец", f"${_fmt(open_float)}"),
        ("Закрытых циклов / открытых", f"{len(closed_all)} / {len(open_all)}"),
        ("Худший уровень маржи", f"{_fmt(min(mm), 1)}%" if mm else "—"),
        ("Стоп-аут", data.stopped_out_at or "не было"),
    ]
    if piggy_total is not None:
        rows[2:2] = [
            ("Выведено в копилку", f"${_fmt(data.ledger_withdrawn)}"),
            ("Активный баланс на конец", f"${_fmt(data.ledger_active_balance)}"),
            ("ИТОГ КОПИЛКИ (на руках − вложено)", f"${_fmt(piggy_total)}"),
        ]
    head_tbl = "".join(f"<tr><td>{k}</td><td class='num'>{v}</td></tr>" for k, v in rows)

    # ---- per-leg table ----------------------------------------------------
    leg_rows = []
    for leg in data.legs:
        closed = leg.closed()
        pnl = sum(c.profit for c in closed)
        fl = sum(c.profit for c in leg.open_snapshot())
        worst = min((c.profit for c in closed), default=0.0)
        max_lv = max((c.levels for c in leg.short_cycles + leg.long_cycles), default=0)
        reasons = ", ".join(f"{k}:{v}" for k, v in sorted(_close_reason_counts(leg).items()))
        leg_rows.append(
            f"<tr><td>{leg.symbol}</td><td>{html.escape(leg.set_name)}</td>"
            f"<td class='num'>{len(closed)}</td><td class='num'>{_fmt(pnl)}</td>"
            f"<td class='num'>{_fmt(fl)}</td><td class='num'>{_fmt(worst)}</td>"
            f"<td class='num'>{max_lv}</td><td>{reasons}</td></tr>")

    # ---- telemetry (Ядро-5) ----------------------------------------------
    telem_rows = []
    for leg in data.legs:
        denials: dict = {}
        swap = comm = 0.0
        for e in leg.engines:
            for k, v in getattr(e, "gate_denials", {}).items():
                denials[k] = denials.get(k, 0) + v
            swap += getattr(e, "swap_paid", 0.0) or 0.0
            comm += getattr(e, "commission_paid", 0.0) or 0.0
        top_denials = ", ".join(f"{k}:{v}" for k, v in
                                sorted(denials.items(), key=lambda kv: -kv[1])[:4]) or "—"
        telem_rows.append(f"<tr><td>{leg.symbol}</td><td class='num'>{_fmt(swap)}</td>"
                          f"<td class='num'>{_fmt(comm)}</td><td>{top_denials}</td></tr>")

    # ---- MT5 verification block -------------------------------------------
    if data.mt5_verification:
        v = data.mt5_verification
        mt5_block = ("<table class='kv'>"
                     + "".join(f"<tr><td>{html.escape(str(k))}</td>"
                               f"<td class='num'>{html.escape(str(val))}</td></tr>"
                               for k, val in v.items())
                     + "</table>")
    else:
        reason = data.mt5_impossible_reason or (
            "для этого режима прогона верификация в реальном MT5 недоступна")
        mt5_block = (f"<p class='warn'>⚠ Верификация MT5: {html.escape(reason)}. "
                     f"Парность ядра подтверждена на одиночных прогонах "
                     f"(CORE_VERIFICATION_REPORT.md, 2026-07-09).</p>")

    png = _balance_curve_png(data)
    chart = (f"<img src='data:image/png;base64,{png}' style='max-width:100%'>"
             if png else "<p class='warn'>график недоступен (нет matplotlib)</p>")

    notes = "".join(f"<li>{html.escape(n)}</li>" for n in data.notes)
    set_footers = "".join(
        f"<details><summary>{html.escape(leg.set_name)} ({leg.symbol})</summary>"
        f"<pre>{html.escape(leg.set_text or '(файл не приложен)')}</pre></details>"
        for leg in data.legs)

    recipe = ", ".join(f"{k}={v}" for k, v in data.recipe.items())
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>{html.escape(data.title)}</title>
<style>
 body {{ font-family: Segoe UI, sans-serif; margin: 24px; color: #1a1a1a; }}
 h1 {{ font-size: 20px; }} h2 {{ font-size: 15px; margin-top: 26px;
      border-bottom: 1px solid #ccc; padding-bottom: 3px; }}
 table {{ border-collapse: collapse; margin: 8px 0; }}
 td, th {{ border: 1px solid #d8d8d8; padding: 3px 9px; font-size: 12.5px; }}
 th {{ background: #f2f2f2; }}
 .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
 .kv td:first-child {{ background: #fafafa; }}
 .warn {{ color: #8a5a00; background: #fff7e0; padding: 6px 10px;
          border: 1px solid #e8d49a; font-size: 12.5px; }}
 pre {{ font-size: 10.5px; background: #f8f8f8; padding: 8px;
        overflow-x: auto; }}
 details {{ margin: 6px 0; }} summary {{ cursor: pointer; font-size: 12.5px; }}
 .meta {{ color: #666; font-size: 12px; }}
</style></head><body>
<h1>{html.escape(data.title)}</h1>
<p class="meta">Окно: {data.window[0]} — {data.window[1]} · плечо 1:{data.leverage}
 · рецепт: {html.escape(recipe)} · Nevod (движок верифицирован против MT5)</p>

<h2>Результаты</h2>
<table class="kv">{head_tbl}</table>

{('<h2>Метрики (эквивалент отчёта MT5, уровень циклов)</h2>'
  + _mt5_table_html(data.metrics)) if data.metrics else ''}

<h2>Кривая баланса</h2>
{chart}

<h2>По инструментам</h2>
<table><tr><th>Символ</th><th>Сет</th><th>Циклов</th><th>Прибыль $</th>
<th>Флоат $</th><th>Худший цикл $</th><th>Макс. колен</th><th>Причины закрытий</th></tr>
{''.join(leg_rows)}</table>

<h2>Телеметрия ядра (Ядро-5)</h2>
<table><tr><th>Символ</th><th>Свопы $</th><th>Комиссия $</th><th>Отказы гейтов (топ)</th></tr>
{''.join(telem_rows)}</table>

<h2>Сверка с MT5</h2>
{mt5_block}

{('<h2>Примечания</h2><ul>' + notes + '</ul>') if notes else ''}

<h2>Содержимое сет-файлов (подвал)</h2>
{set_footers}
</body></html>"""


def save_pdf(html_path: str, pdf_path: str, timeout: int = 120) -> bool:
    """Print the HTML to PDF with a headless Chromium browser. This box
    has Chrome (no full Edge - only EdgeCore/EdgeUpdate stubs, found
    2026-07-11). Returns False when no browser works."""
    for exe in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(exe):
            break
    else:
        return False
    try:
        subprocess.run(
            [exe, "--headless", "--disable-gpu", f"--print-to-pdf={pdf_path}",
             "--no-pdf-header-footer", os.path.abspath(html_path)],
            check=True, capture_output=True, timeout=timeout)
        return os.path.exists(pdf_path)
    except Exception:  # noqa: BLE001
        return False
