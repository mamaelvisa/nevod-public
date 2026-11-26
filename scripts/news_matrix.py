# -*- coding: utf-8 -*-
"""T-205 criterion 2: one table - every symbol against ITS central banks.

WHY A MATRIX AND NOT A PILE OF PROFILES. scripts/news_profile.py prints a
15-row profile per (symbol, calendar); across a dozen symbols and three banks
that is forty tables nobody reads to the end, and the question being asked is
small: WHICH day is dangerous for this pair, how big is it, and is it an
effect or an episode.

THE EPISODE TEST IS THE POINT, not decoration. Measured 2026-09-03: offset +5
after an FOMC decision showed monster-swing rates of x6.27 (GBPJPY), x4.87
(GBPCHF) and x2.52 (CADJPY) - larger than the decision day itself, and it
looked like a calendar effect on all three. It was two crisis Mondays that
happened to land there: 2022-09-26 (sterling's mini-budget collapse) and
2024-08-05 (the yen carry unwind). With a tail index near 1.35 a handful of
episodes paints any ratio, so a row is only reported as REAL when several
DIFFERENT events contribute and none of them dominates.

    REAL     >= MIN_EVENTS distinct events AND top contributor <= MAX_TOP%
    эпизод   otherwise - printed, but marked, never recommended as a pause

AND A NULL CONTROL, which the first version of this table did not have and
badly needed. Taking the MAXIMUM lift over fifteen offsets finds a peak every
time - that is what multiple comparisons do. The first run duly reported
"GBPJPY / BoE / day -7 / x3.50 over eight different meetings" as an effect,
seven days BEFORE the meeting, where nothing causal can live.
So the table now reports a fixed causal window (0, +1, +2 - chosen because the
decision lands mid-session and the reaction runs into the next one) beside the
best PRE-event offset (-7..-1), which is pure noise by construction. A pair
whose pre-event control is as large as its causal window has told you the
method cannot resolve it - that row is not a finding, it is a warning.

Usage:
    python -X utf8 scripts/news_matrix.py
    python -X utf8 scripts/news_matrix.py --symbols GBPJPY,CADJPY --to 2026-07-15
"""
import argparse
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from news_profile import profile                       # noqa: E402
from python_bridge import news_windows                 # noqa: E402

#: пара порогов, отделяющая эффект от эпизода - см. шапку
MIN_EVENTS = 4
MAX_TOP = 50.0

DEFAULT_SYMBOLS = ["GBPJPY", "GBPCHF", "GBPCAD", "CADJPY", "EURUSD",
                   "AUDCAD", "CADCHF", "NZDUSD"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    ap.add_argument("--to", default="2026-07-15")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T205_news_matrix.txt"))
    a = ap.parse_args()
    d_to = datetime.strptime(a.to, "%Y-%m-%d")

    L = ["T-205: ОПАСНЫЕ ДНИ ПО СИМВОЛАМ И ИХ ЦЕНТРАЛЬНЫМ БАНКАМ",
         "",
         "Лента 2022-06-01..%s. Метрика - доля дней, где НАЧИНАЕТСЯ чудовищный" % a.to,
         "свинг (>2 процентов), к фону (дни дальше +-7 от любого события этого",
         "календаря).",
         "",
         "ПРИЧИННОЕ ОКНО ФИКСИРОВАНО ЗАРАНЕЕ: дни 0, +1, +2. Брать максимум по",
         "пятнадцати смещениям нельзя - максимум находится всегда, и первая",
         "редакция этой таблицы честно объявила эффектом день -7 (за неделю ДО",
         "заседания, x3.50 на восьми разных событиях). Поэтому рядом стоит",
         "НУЛЕВОЙ КОНТРОЛЬ - сильнейшее смещение ДО события (-7..-1), где",
         "причинно ничего быть не может. Контроль не слабее причинного окна",
         "означает, что метод эту пару не разрешает: строка не находка, а",
         "предупреждение.",
         "",
         "СИСТЕМАТИЧНЫМ считается смещение, где вклад дали >= %d РАЗНЫХ событий" % MIN_EVENTS,
         "и крупнейшее даёт <= %.0f процентов свингов. Иначе ЭПИЗОД: при хвосте" % MAX_TOP,
         "alpha~1.35 два кризисных дня рисуют любую кратность - именно так",
         "выглядел мнимый пик на +5 после ФРС (26.09.2022 и 05.08.2024).",
         "",
         "%-8s %-5s %7s   %-22s   %-22s %s"
         % ("символ", "банк", "событий", "причинное окно 0..+2",
            "контроль до события", "вывод"),
         ]
    skipped = []
    for sym in [s for s in a.symbols.split(",") if s]:
        try:
            res = profile(sym, d_to, "auto")
        except Exception as e:                    # noqa: BLE001
            skipped.append((sym, type(e).__name__))
            continue
        for label, n_ev, base, rows in res:
            _base_rng, _base_sw, base_mon = base
            if not rows or not base_mon:
                continue
            by_off = {r["off"]: r for r in rows}

            def cell(cands):
                got = [by_off[o] for o in cands if o in by_off]
                got = [r for r in got if r["mon"] > 0]
                if not got:
                    return None, "        -             "
                r = max(got, key=lambda r: r["mon"])
                real = r["mon_ev"] >= MIN_EVENTS and r["top"] <= MAX_TOP
                return r, "д%+d %5.2fx %2dсоб %3.0f%% %s" % (
                    r["off"], r["mon"] / base_mon, r["mon_ev"], r["top"],
                    "ЭФ" if real else "эп")

            r_cause, s_cause = cell([0, 1, 2])
            r_ctrl, s_ctrl = cell([-7, -6, -5, -4, -3, -2, -1])
            if r_cause is None:
                verdict = "нет сигнала"
            elif not (r_cause["mon_ev"] >= MIN_EVENTS and r_cause["top"] <= MAX_TOP):
                verdict = "эпизод, не рычаг"
            elif r_ctrl is not None and r_ctrl["mon"] >= r_cause["mon"]:
                verdict = "МЕТОД НЕ РАЗРЕШАЕТ (контроль не слабее)"
            else:
                verdict = "ПРИГОДЕН для паузы"
            L.append("%-8s %-5s %7d   %-22s   %-22s %s"
                     % (sym, label, n_ev, s_cause, s_ctrl, verdict))
    L.append("")
    L.append("ЧИТАТЬ ТАК: «ПРИГОДЕН для паузы» - причинное окно систематично И")
    L.append("сильнее контроля до события. «МЕТОД НЕ РАЗРЕШАЕТ» - до заседания")
    L.append("не тише, чем после: пауза на такой паре опиралась бы на шум.")
    L.append("«эпизод» - подъём есть, но его сделали одно-два событий.")
    L.append("Колонка «соб» это число РАЗНЫХ событий-вкладчиков, top% - доля")
    L.append("крупнейшего; без них таблица подъёмов врёт, что и случилось 03.09.")
    if skipped:
        L.append("")
        L.append("нет ленты: " + ", ".join("%s (%s)" % (s, w) for s, w in skipped))
    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    print("отчёт: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
