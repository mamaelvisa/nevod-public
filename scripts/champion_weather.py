#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-579: THREE NUMBERS FOR THE REPORT OF EVERY CHAMPION - GOOD WEATHER OR GOOD SETTING (09.10.2026). ZERO engine runs: the FINISHED reports of T-576 are parsed and never recomputed.

WHY. Operator, 09.10 (chat): the report of every champion gets three new numbers that tell a good SETTING from good WEATHER. T-576 found that the ratio of our era is made of the setting (fitting), of the
market's weather and of a part nobody can name yet; a report that prints only the champion's own ratio cannot tell them apart. The three numbers, each already measured by an instrument of T-576:

    1. the place among the unselected settings    the percentile of the champion's yearly ratio among the 100 (60 for three pairs) UNSELECTED settings of the pair on the same tape (T-576 E1, table 3), on our
                                                  tape and on the two old ones. High on ours and low on the old tapes = the setting is fitted to this tape.
    2. the place of its capital among old windows our floor against the floors of the rolling 4.1-year windows of T-531 of the SAME leg (T-576 E5, table 5): place k of n+1, 1 = cheaper than every old window.
    3. the time under water                       the share of hours at which the close is at least 8 daily ranges from its own extreme of the previous 2880 hours (T-576 E3b, uw_8_2880) on early / mid /
                                                  ours: a property of the TAPE, not of the setting. Lower on ours than on the old tapes = milder weather.

THE NUMBERS BELONG TO ONE CARD. logs/t509/fresh_<SYM>.json records `champion_ref.run_id`, the champion the T-576 reports were computed for. A report asked about a card with another run id (or about a pair with no
such file) prints NOTHING from the tables and says why: a number of the previous champion under the new champion's name is the failure this refuses. The numbers are INFORMATION: they are never a criterion of the
passport (champion_judge.JUDGE_VERSION does not change, no certificate becomes stale).

    python -X utf8 scripts/champion_weather.py --symbol EURCAD [--run-id 402c713f]   # the three lines of one champion
    python -X utf8 scripts/champion_weather.py --all                                 # every pair the E1 report knows
    python -X utf8 scripts/champion_weather.py --check                               # preflight: sources present and parsable, champion_ref equal to the T215 registry
    python -X utf8 scripts/champion_weather.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import era_decomposition as ED                                                               # noqa: E402

REPORTS = os.path.join(ROOT, "docs", "reports")
PATHS = {"e1": os.path.join(REPORTS, "T576_selection_share.txt"), "e3b": os.path.join(REPORTS, "T576_underwater.txt"),
         "t508": ED.SRC_PORTFOLIO, "t531": ED.SRC_WINDOWS, "t509": os.path.join(ROOT, "logs", "t509"),
         "registry": os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")}
ERAS = ("early", "mid", "ours")          # the order of the columns of the E3b report
PCT_KEYS = ("ours_cache", "ours_t508", "early", "mid")
INDENT = "    "

_RE_N = re.compile(r"^\s+([A-Z]{6})\s+(early|mid|ours)\s+(\d+)\s")
_RE_PCT = re.compile(r"^\s+([A-Z]{6})\s+(-|\d+)\s+(-|\d+)\s+(-|\d+)\s+(-|\d+)(?:\s|$)")
_RE_UW = re.compile(r"^\s+([A-Z]{6})\s+(-|-?\d+\.\d+)/(-|-?\d+\.\d+)/(-|-?\d+\.\d+)(?:\s|$)")
_RE_RUN_ID = re.compile(r"([0-9a-f]{8})\.json(?:\.gz)?$")


# ---------------------------------------------------------------------------------------------------------------- parsing
def section(text: str, start: str, stop: str) -> list:
    """The lines after the line that begins with `start`, up to (not including) the line that begins with `stop`; the end of the text when there is none."""
    out, on = [], False
    for ln in text.split("\n"):
        if not on:
            on = ln.startswith(start)
            continue
        if ln.startswith(stop):
            break
        out.append(ln)
    return out


def parse_places(text: str) -> dict:
    """{pair: {n: {era: unselected settings}, pct: {ours_cache, ours_t508, early, mid}}} from tables 1 and 3 of the E1 report; '-' is None."""
    out = {}
    for ln in section(text, "1. НЕОТОБРАННЫЕ", "2. "):
        m = _RE_N.match(ln)
        if m:
            out.setdefault(m.group(1), {"n": {}, "pct": {}})["n"][m.group(2)] = int(m.group(3))
    for ln in section(text, "3. МЕСТО ЧЕМПИОНА", "4. "):
        m = _RE_PCT.match(ln)
        if m:
            out.setdefault(m.group(1), {"n": {}, "pct": {}})["pct"] = dict(zip(PCT_KEYS, (None if g == "-" else float(g) for g in m.groups()[1:5])))
    return out


def parse_uw(text: str) -> dict:
    """{pair: {early, mid, ours}}: the primary feature uw_8_2880 (the first column group) from table 1 of the E3b report; '-' is None."""
    out = {}
    for ln in section(text, "1. ПРИЗНАКИ ПО ЭПОХАМ", "2. "):
        m = _RE_UW.match(ln)
        if m:
            out[m.group(1)] = dict(zip(ERAS, (None if g == "-" else float(g) for g in m.groups()[1:4])))
    return out


def capital(sym: str, portfolio_text: str, windows_text: str):
    """(row, reason): our floor against the T-531 windows of the same leg, by the very function that prints table 5 of the T-576 shares report. place = windows at least as cheap as ours + 1, of n + 1."""
    import t576_attribution as AT
    eras = ED.parse_portfolio(portfolio_text)
    if "ours" not in eras or sym not in eras["ours"]["legs"]:
        return None, "в таблице T-508 нет ноги %s на нашей ленте" % sym
    rows = AT.window_table(ED.parse_windows(windows_text), {sym: eras["ours"]["legs"][sym]}, eras["ours"]["years"])
    if not rows:
        return None, "в отчёте T-531 нет старых окон ноги %s" % sym
    r = rows[0]
    return {"n": r["n"], "floor_ours": r["floor_ours"], "floor_min": r["floor_min"], "floor_med": r["floor_med"], "n_le": r["n_floor_le"], "place": r["n_floor_le"] + 1, "of": r["n"] + 1}, ""


def run_id_of_path(path: str):
    """The 8-hex run id at the end of a card file name ('..._402c713f.json', '..._402c713f.json.gz', 'X__passport_90ca23f6.json'); None when there is none."""
    m = _RE_RUN_ID.search(os.path.basename(path or ""))
    return m.group(1) if m else None


def champion_ref(sym: str, t509_dir: str):
    """The run id of the champion the T-576 reports were computed for (logs/t509/fresh_<SYM>.json, champion_ref); None when the file or the field is missing."""
    try:
        with io.open(os.path.join(t509_dir, "fresh_%s.json" % sym), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    rid = str(((d.get("champion_ref") if isinstance(d, dict) else None) or {}).get("run_id") or "")[:8]
    return rid or None


def registry_ids(path: str) -> dict:
    """{pair: run id (8)} of the passported champions list T215; {} when it cannot be read."""
    try:
        with io.open(path, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return {}
    return {(r.get("symbol") or "").upper(): str(r.get("run_id"))[:8] for r in rows if isinstance(r, dict) and r.get("symbol")}


def _read(path: str):
    try:
        with io.open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _rel(path: str) -> str:
    """The path relative to the repository for a message; the path itself when it lies on another drive."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


# ---------------------------------------------------------------------------------------------------------------- the numbers
def numbers(sym: str, run_id=None, paths=None) -> dict:
    """The three numbers of one pair, or the reason each is missing. run_id (the card being reported) is checked against champion_ref: a different card, or no way to check, gives foreign=True and no numbers."""
    P = dict(PATHS, **(paths or {}))
    ref = champion_ref(sym, P["t509"])
    out = {"sym": sym, "ref": ref, "run_id": run_id, "foreign": False, "selection": None, "capital": None, "underwater": None, "why": {}}
    if run_id is not None:
        if ref is None:
            out["foreign"] = True
            out["why"]["all"] = "нет logs/t509/fresh_%s.json: чьи это числа, не проверить" % sym
            return out
        if str(run_id)[:8] != ref:
            out["foreign"] = True
            out["why"]["all"] = "числа посчитаны для чемпиона %s, а в отчёте карточка %s" % (ref, str(run_id)[:8])
            return out
    t1, t3, t5, t6 = _read(P["e1"]), _read(P["e3b"]), _read(P["t508"]), _read(P["t531"])
    if t1 is None:
        out["why"]["selection"] = "нет отчёта T576_selection_share.txt"
    else:
        row = parse_places(t1).get(sym)
        if not row or not row["pct"]:
            out["why"]["selection"] = "в таблице 3 отчёта E1 нет пары %s" % sym
        else:
            n = row["n"].get("ours")
            out["selection"] = dict(row["pct"], n=n)
    if t5 is None or t6 is None:
        out["why"]["capital"] = "нет отчёта %s" % ("T508_portfolio_duka9.txt" if t5 is None else "T531_rolling_floor.txt")
    else:
        row, why = capital(sym, t5, t6)
        out["capital"] = row
        if why:
            out["why"]["capital"] = why
    if t3 is None:
        out["why"]["underwater"] = "нет отчёта T576_underwater.txt"
    else:
        row = parse_uw(t3).get(sym)
        if not row:
            out["why"]["underwater"] = "в таблице 1 отчёта E3b нет пары %s" % sym
        else:
            out["underwater"] = row
    return out


# ---------------------------------------------------------------------------------------------------------------- the lines
def _pct(v) -> str:
    return "нет" if v is None else "%.0f%%" % v


def _n(v) -> str:
    return "{:,.0f}".format(v).replace(",", " ")


def _uw(v) -> str:
    return "нет" if v is None else "%.3f" % v


def weather_word(uw: dict) -> str:
    """Where our value sits against the two old eras: '' when any of the three is missing."""
    e, m, o = uw.get("early"), uw.get("mid"), uw.get("ours")
    if e is None or m is None or o is None:
        return ""
    if o < min(e, m):
        return "на ours ниже обеих старых эпох: погода мягче"
    if o > max(e, m):
        return "на ours выше обеих старых эпох: погода тяжелее"
    return "на ours между старыми эпохами"


def lines(nums: dict) -> list:
    """The report lines of one champion (empty list only never: a missing number is a line that says why)."""
    head = INDENT + "погода или настройка (готовые отчёты T-576, чемпион %s; в паспорт не входит):" % (nums["ref"] or nums["run_id"] or "?")
    if nums["foreign"]:
        return [head, INDENT + "  НЕ ПЕЧАТАЮ: %s (пересчитать E1 и E3b для этой карточки)" % nums["why"].get("all", "числа чужие")]
    out = [head]
    s, c, u = nums["selection"], nums["capital"], nums["underwater"]
    if s:
        out.append(INDENT + "  место среди неотобранных настроек: лучше неотобранных на ours %s, на early %s, на mid %s (неотобранных на ours %s)"
                   % (_pct(s["ours_cache"] if s["ours_cache"] is not None else s["ours_t508"]), _pct(s["early"]), _pct(s["mid"]), s["n"] if s["n"] is not None else "нет"))
    else:
        out.append(INDENT + "  место среди неотобранных настроек: нет данных (%s)" % nums["why"].get("selection", "?"))
    if c:
        out.append(INDENT + "  место капитала среди старых окон: на ours %d-е из %d%s (пол %s; старых окон не дороже нашего %d из %d; самое малое %s, медиана %s)"
                   % (c["place"], c["of"], " - дешевле любого старого" if c["place"] == 1 else "", _n(c["floor_ours"]), c["n_le"], c["n"], _n(c["floor_min"]), _n(c["floor_med"])))
    else:
        out.append(INDENT + "  место капитала среди старых окон: нет данных (%s)" % nums["why"].get("capital", "?"))
    if u:
        w = weather_word(u)
        out.append(INDENT + "  время под водой (uw_8_2880): ours %s, early %s, mid %s%s" % (_uw(u["ours"]), _uw(u["early"]), _uw(u["mid"]), (" - " + w) if w else ""))
    else:
        out.append(INDENT + "  время под водой (uw_8_2880): нет данных (%s)" % nums["why"].get("underwater", "?"))
    return out


def reading() -> list:
    """The paragraph printed once under the champions: how to read the three lines, and the limit of the corpus."""
    return ["ЧИТАТЬ ТАК (погода или настройка, T-579). Место среди неотобранных: чемпион подобран на нашей ленте, поэтому на ней он почти всегда в верхних процентах; если на старых лентах (early, mid) его место",
            "заметно ниже, его сила держится на нашей ленте, а не на настройке. Место капитала: 1-е из n значит, что на нашей ленте нужный капитал меньше, чем в любом из старых окон той же ноги. Время под водой:",
            "доля часов, когда цена далеко от своего экстремума (долгие висяки): чем выше, тем тяжелее погода; ниже на ours, чем на старых лентах, - погода мягче. Числа не критерий паспорта и ничего не решают сами.",
            "ГРАНИЦА КОРПУСА: независимых кусков истории около четырёх (early, две половины mid, ours), ноги связаны общими валютами; чемпион подобран на ours, на старых лентах он вне выборки, на ours внутри."]


def report_lines(sym: str, card_path=None, profile: str = "lab-4y", champions_mode: bool = False, paths=None) -> list:
    """What champion_judge appends under a champion: the three lines, nothing for the fold profile, and for a card that is not the champion of the T-576 reports nothing unless every champion is listed."""
    if profile != "lab-4y":
        return []
    nums = numbers(sym, run_id_of_path(card_path) if card_path else None, paths)
    if nums["foreign"] and not champions_mode:
        return []
    return lines(nums)


def check(paths=None) -> list:
    """The problems of the sources (preflight): a missing or unparsable report, a champion_ref that differs from the T215 registry. Empty list = in order."""
    P = dict(PATHS, **(paths or {}))
    problems = []
    texts = {k: _read(P[k]) for k in ("e1", "e3b", "t508", "t531")}
    for k, t in texts.items():
        if t is None:
            problems.append("нет отчёта %s" % _rel(P[k]))
    places = parse_places(texts["e1"]) if texts["e1"] is not None else {}
    if texts["e1"] is not None and not any(v["pct"] for v in places.values()):
        problems.append("отчёт E1 не разобран: в таблице 3 нет ни одной строки (формат изменился?)")
    if texts["e3b"] is not None and not parse_uw(texts["e3b"]):
        problems.append("отчёт E3b не разобран: в таблице 1 нет ни одной строки (формат изменился?)")
    if texts["t508"] is not None and "ours" not in ED.parse_portfolio(texts["t508"]):
        problems.append("отчёт T-508 не разобран: нет эпохи ours")
    if texts["t531"] is not None and not ED.parse_windows(texts["t531"]):
        problems.append("отчёт T-531 не разобран: нет ни одного окна")
    reg = registry_ids(P["registry"])
    for sym in sorted(places):
        ref, cur = champion_ref(sym, P["t509"]), reg.get(sym)
        if ref and cur and ref != cur:
            problems.append("%s: числа T-576 посчитаны для чемпиона %s, а в реестре T215 теперь %s - числа этой пары устарели" % (sym, ref, cur))
        if ref is None:
            problems.append("%s: нет logs/t509/fresh_%s.json с champion_ref - чьи числа в отчётах T-576, не проверить" % (sym, sym))
    return problems


# ---------------------------------------------------------------------------------------------------------------- self-test
_SAMPLE_E1 = """T-576 / E1: sample
1. НЕОТОБРАННЫЕ НАСТРОЙКИ ПО ЭПОХАМ (годовое отношение)
   пара     эпоха  n    медиана  q10     q90     прибыльных  >=0.8   доход/год   пол        сделок
   AAABBB   early  100    0.038  -0.068   0.284         65%      0%         316      9 078     744
   AAABBB   ours    60    0.130  -0.059   0.756         85%     10%         448      2 000     704
   CCCDDD   ours   100    0.010  -0.110   0.178         57%      0%          62      5 299     668
   TTTTTT   ours   100    0.010  -0.110   0.178         57%      0%          62      5 299     668

2. ПАРНО ПО НОМЕРУ НАСТРОЙКИ
   AAABBB   early   77                        0.146                           1.441                  99       1       0

3. МЕСТО ЧЕМПИОНА СРЕДИ НЕОТОБРАННЫХ (процентиль)
   пара     ours_cache  ours(T-508)  early    mid     премия пула: ours  early   mid
   AAABBB          94           95      40       8             +0.660  +0.055  -0.082
   CCCDDD         100            -       -       -             +0.447  +0.030       -
   GGGHHH          50           51      52       -             -

4. РАЗРЫВ ЧЕМПИОНА ours - эпоха
   AAABBB          11           12      13      14             +0.000  +0.000  +0.000
"""

_SAMPLE_E3B = """T-576 / E3b: sample
1. ПРИЗНАКИ ПО ЭПОХАМ (early / mid / ours): доля часов под водой
   пара     uw_8_2880                     uw_4_2880                     uw_8_480                      ep_8_2880
   AAABBB   0.282/0.197/0.118             0.600/0.540/0.478             0.005/0.007/0.001             180/183/81
   CCCDDD   -/0.257/0.132                 0.605/0.603/0.413             0.017/0.023/0.005             168/163/178
   EEEFFF   0.189/0.160/0.542             0.525/0.556/0.717             0.018/0.024/0.094             220/260/210
   у скольких пар наш период НИЖЕ

2. МОДЕЛИ НА ОКНАХ T-531
   AAABBB   0.999/0.999/0.999             0.600/0.540/0.478
"""

_SAMPLE_PORT = """ЭПОХА early, общее окно 2010-01-01..2014-01-01 (4.0 лет), ног 2
  нога          доход        пол  год д/п   циклов  старт окна
  AAABBB          300       2000     0.04      20  чистый
  EEEFFF          100       1000     0.02      10  чистый
  ПОРТФЕЛЬ ВСЕХ 2: доход 400, пол 3000, год д/п 0.03, сделок 30; сумма собственных полов 3000

ЭПОХА ours, общее окно 2020-01-01..2024-01-01 (4.0 лет), ног 2
  нога          доход        пол  год д/п   циклов  старт окна
  AAABBB          400        700     0.50      25  чистый
  EEEFFF          800        100     2.00      15  чистый
  ПОРТФЕЛЬ ВСЕХ 2: доход 1200, пол 800, год д/п 1.00, сделок 40; сумма собственных полов 800
"""

_SAMPLE_WIN = """AAABBB: окон 4 из 4 спланированных
   старт      конец           доход        пол      год  сделок  события в окне
   2015-01-20 2019-02-25        400        500     0.20     100  -
   2015-07-20 2019-08-25        800        700     0.30     110  -
   2016-01-20 2020-02-25       6000       5000     0.40     130  -
   2016-07-20 2020-08-25        600       9999     0.10     120  2011-08 евро-кризис
"""


def self_test() -> int:
    import tempfile
    n = [0]
    bad = []

    def check_(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    # section: stops at the next heading, an unknown start gives nothing, no stop reads to the end
    sec = section("a\n1. X\nrow1\nrow2\n2. Y\nrow3\n", "1. ", "2. ")
    check_(sec == ["row1", "row2"], "section: the lines between the heading and the next heading, the heading lines themselves excluded")
    check_(section("a\nb\n", "1. ", "2. ") == [] and section("1. X\nr1\nr2", "1. ", "2. ") == ["r1", "r2"], "section: no start gives nothing, no stop reads to the end of the text")
    # parse_places
    pl = parse_places(_SAMPLE_E1)
    check_(set(pl) == {"AAABBB", "CCCDDD", "GGGHHH", "TTTTTT"} and pl["TTTTTT"]["pct"] == {}, "parse_places: the pairs of tables 1 and 3 (a pair only in table 3 or only in table 1 counts, the latter with no percentiles)")
    check_(pl["AAABBB"]["n"] == {"early": 100, "ours": 60}, "parse_places: n per era from table 1 and NOT from the same-shaped row of table 2 (early 100, not 77)")
    check_(pl["AAABBB"]["pct"] == {"ours_cache": 94.0, "ours_t508": 95.0, "early": 40.0, "mid": 8.0}, "parse_places: the four percentiles of table 3 in the order ours_cache, ours(T-508), early, mid")
    check_(pl["CCCDDD"]["pct"] == {"ours_cache": 100.0, "ours_t508": None, "early": None, "mid": None}, "parse_places: a dash is None, not zero")
    check_(pl["GGGHHH"]["pct"]["early"] == 52.0 and pl["GGGHHH"]["pct"]["mid"] is None, "parse_places: a row whose premium columns are cut short still parses its four percentiles")
    check_(pl["AAABBB"]["pct"]["ours_cache"] != 11.0, "parse_places: table 4 (same shape, other numbers) is not read")
    check_(parse_places("nothing here\n") == {}, "parse_places: a text with no tables gives an empty dict")
    # parse_uw
    uw = parse_uw(_SAMPLE_E3B)
    check_(set(uw) == {"AAABBB", "CCCDDD", "EEEFFF"}, "parse_uw: the three pairs of table 1; the decoy row of table 2 adds none")
    check_(uw["AAABBB"] == {"early": 0.282, "mid": 0.197, "ours": 0.118}, "parse_uw: the FIRST column group (uw_8_2880) in the order early, mid, ours")
    check_(uw["CCCDDD"]["early"] is None and uw["CCCDDD"]["ours"] == 0.132, "parse_uw: a dash is None")
    check_(uw["AAABBB"]["ours"] != 0.999, "parse_uw: table 2 is not read")
    # capital
    row, why = capital("AAABBB", _SAMPLE_PORT, _SAMPLE_WIN)
    check_(row is not None and why == "", "capital: a pair with an ours leg and windows gives a row")
    check_(row["n"] == 4 and row["floor_ours"] == 700 and row["floor_min"] == 500 and row["floor_med"] == 2850.0, "capital: n, our floor, the smallest and the median floor of the old windows")
    check_(row["n_le"] == 2 and row["place"] == 3 and row["of"] == 5, "capital: windows as cheap as ours (500 and 700 against 700) are counted, place = 2 + 1 of 4 + 1")
    row2, why2 = capital("EEEFFF", _SAMPLE_PORT, _SAMPLE_WIN)
    check_(row2 is None and "EEEFFF" in why2 and "T-531" in why2, "capital: a leg with no windows is named, not zero")
    row3, why3 = capital("ZZZZZZ", _SAMPLE_PORT, _SAMPLE_WIN)
    check_(row3 is None and "T-508" in why3, "capital: a pair with no leg in ours is named")
    row4, _w = capital("AAABBB", "ЭПОХА early, общее окно 2010-01-01..2014-01-01 (4.0 лет), ног 0\n", _SAMPLE_WIN)
    check_(row4 is None, "capital: a T-508 text without the era ours gives no row")
    # run_id_of_path
    check_(run_id_of_path("run_catalog/V9_EURCAD_CONS/EURCAD_NA_NA_NA_BS_402c713f.json") == "402c713f", "run_id_of_path: the last 8 hex before .json")
    check_(run_id_of_path("a/b/EURCAD_NA_NA_NA_BS_402c713f.json.gz") == "402c713f" and run_id_of_path("x/AUDCAD__passport_90ca23f6.json") == "90ca23f6", "run_id_of_path: .json.gz and a result card name")
    check_(run_id_of_path("card.json") is None and run_id_of_path(None) is None and run_id_of_path("") is None, "run_id_of_path: no id gives None")
    # weather_word
    check_(weather_word({"early": 0.3, "mid": 0.2, "ours": 0.1}).startswith("на ours ниже"), "weather_word: below both old eras is milder weather")
    check_(weather_word({"early": 0.2, "mid": 0.1, "ours": 0.5}).startswith("на ours выше"), "weather_word: above both old eras is heavier weather")
    check_("между" in weather_word({"early": 0.3, "mid": 0.1, "ours": 0.2}) and "между" in weather_word({"early": 0.3, "mid": 0.1, "ours": 0.3}), "weather_word: in between, and an equal value is in between too")
    check_(weather_word({"early": 0.3, "mid": 0.1, "ours": None}) == "" and weather_word({"early": 0.3, "mid": None, "ours": 0.2}) == "", "weather_word: a missing ours or mid gives no sentence either")
    check_("между" in weather_word({"early": 0.3, "mid": 0.1, "ours": 0.1}), "weather_word: a value equal to the smaller old era is in between too (not milder)")
    check_(weather_word({"early": None, "mid": 0.1, "ours": 0.2}) == "", "weather_word: a missing era gives no sentence")
    # numbers() on files: a temp tree with every source
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "t509"))
        def put(name, text):
            p = os.path.join(td, name)
            with io.open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            return p
        P = {"e1": put("e1.txt", _SAMPLE_E1), "e3b": put("e3b.txt", _SAMPLE_E3B), "t508": put("t508.txt", _SAMPLE_PORT), "t531": put("t531.txt", _SAMPLE_WIN), "t509": os.path.join(td, "t509"),
             "registry": put("reg.json", json.dumps([{"symbol": "AAABBB", "run_id": "abcd1234xx"}, {"symbol": "CCCDDD", "run_id": "11112222"}]))}
        put(os.path.join("t509", "fresh_AAABBB.json"), json.dumps({"symbol": "AAABBB", "champion_ref": {"catalog": "X", "run_id": "abcd1234"}}))
        put(os.path.join("t509", "fresh_CCCDDD.json"), json.dumps({"symbol": "CCCDDD", "champion_ref": {"catalog": "X", "run_id": "99998888"}}))
        check_(champion_ref("AAABBB", P["t509"]) == "abcd1234" and champion_ref("NOFILE", P["t509"]) is None, "champion_ref: the run id of fresh_<SYM>.json, None for a missing file")
        put(os.path.join("t509", "fresh_BROKEN.json"), "{not json")
        put(os.path.join("t509", "fresh_NOREF.json"), json.dumps({"symbol": "NOREF"}))
        check_(champion_ref("BROKEN", P["t509"]) is None and champion_ref("NOREF", P["t509"]) is None, "champion_ref: unreadable JSON and a missing field give None")
        check_(registry_ids(P["registry"]) == {"AAABBB": "abcd1234", "CCCDDD": "11112222"} and registry_ids(os.path.join(td, "none.json")) == {}, "registry_ids: 8 characters of the run id per pair, {} for a missing file")
        nm = numbers("AAABBB", "abcd1234", P)
        check_(not nm["foreign"] and nm["ref"] == "abcd1234", "numbers: the card equal to champion_ref is not foreign")
        check_(nm["selection"]["ours_cache"] == 94.0 and nm["selection"]["early"] == 40.0 and nm["selection"]["mid"] == 8.0 and nm["selection"]["n"] == 60, "numbers: selection = the percentiles and n of ours (60, not the early 100)")
        check_(nm["capital"]["place"] == 3 and nm["capital"]["of"] == 5, "numbers: capital place 3 of 5")
        check_(nm["underwater"] == {"early": 0.282, "mid": 0.197, "ours": 0.118}, "numbers: underwater = early, mid, ours")
        check_(nm["why"] == {}, "numbers: nothing missing, nothing explained")
        check_(not numbers("AAABBB", "abcd1234ffff", P)["foreign"], "numbers: only the first 8 characters of the card's run id count")
        nf = numbers("AAABBB", "ffff0000", P)
        check_(nf["foreign"] and nf["selection"] is None and nf["capital"] is None and nf["underwater"] is None and "abcd1234" in nf["why"]["all"] and "ffff0000" in nf["why"]["all"],
               "numbers: another card gives foreign, NO numbers, and both ids in the reason")
        nu = numbers("GGGHHH", "abcd1234", P)
        check_(nu["foreign"] and "fresh_GGGHHH.json" in nu["why"]["all"], "numbers: a pair with no fresh file cannot be verified: foreign, with the file named")
        nt = numbers("TTTTTT", None, P)
        check_(nt["selection"] is None and "TTTTTT" in nt["why"]["selection"], "numbers: a pair in table 1 but not in table 3 has no selection numbers and is named in the reason")
        check_("чемпион abcd1234;" in lines(numbers("AAABBB", "abcd1234ffff", P))[0], "lines: the header names the 8-character id of champion_ref even when the card id is longer")
        na = numbers("AAABBB", None, P)
        check_(not na["foreign"] and na["selection"] is not None, "numbers: no run id means no claim about a card: the numbers of champion_ref are given")
        nc = numbers("CCCDDD", "99998888", P)
        check_(nc["selection"] is not None and nc["selection"]["ours_cache"] == 100.0 and nc["capital"] is None and "CCCDDD" in nc["why"]["capital"] and nc["underwater"]["early"] is None,
               "numbers: a pair with a selection row but no ours leg: the capital is missing WITH a reason, the dash of the underwater stays None")
        nz = numbers("EEEFFF", None, dict(P, e1=os.path.join(td, "gone.txt")))
        check_(nz["selection"] is None and "T576_selection_share" in nz["why"]["selection"] and nz["underwater"]["ours"] == 0.542, "numbers: a missing E1 report is named and the other two numbers still come")
        nz2 = numbers("EEEFFF", None, dict(P, t508=os.path.join(td, "gone.txt")))
        check_(nz2["capital"] is None and "T508" in nz2["why"]["capital"], "numbers: a missing T-508 report is named")
        nz3 = numbers("EEEFFF", None, dict(P, t531=os.path.join(td, "gone.txt")))
        check_(nz3["capital"] is None and "T531" in nz3["why"]["capital"], "numbers: a missing T-531 report is named")
        nz4 = numbers("EEEFFF", None, dict(P, e3b=os.path.join(td, "gone.txt")))
        check_(nz4["underwater"] is None and "T576_underwater" in nz4["why"]["underwater"], "numbers: a missing E3b report is named")
        # lines
        ln = lines(nm)
        check_(len(ln) == 4 and ln[0].startswith(INDENT + "погода или настройка") and "abcd1234" in ln[0] and "в паспорт не входит" in ln[0], "lines: a header with the champion's id and the words 'не входит в паспорт', then three lines")
        check_("лучше неотобранных на ours 94%, на early 40%, на mid 8% (неотобранных на ours 60)" in ln[1], "lines: the selection line prints the three percentiles and n of ours")
        check_("3-е из 5" in ln[2] and "пол 700" in ln[2] and "не дороже нашего 2 из 4" in ln[2] and "самое малое 500, медиана 2 850" in ln[2] and "дешевле любого" not in ln[2], "lines: the capital line prints place, floor, windows as cheap as ours, the smallest floor")
        check_("ours 0.118, early 0.282, mid 0.197" in ln[3] and "ниже обеих" in ln[3], "lines: the underwater line prints ours, early, mid (in that order) and the milder-weather words")
        first = dict(nm, capital=dict(nm["capital"], place=1, n_le=0))
        check_("дешевле любого старого" in lines(first)[2] and "1-е из 5" in lines(first)[2], "lines: place 1 is called cheaper than any old window")
        lf = lines(nf)
        check_(len(lf) == 2 and "НЕ ПЕЧАТАЮ" in lf[1] and "ffff0000" in lf[1] and "94%" not in "".join(lf), "lines: a foreign card prints the refusal and none of the numbers")
        lc = lines(nc)
        check_("нет данных (" in lc[2] and "CCCDDD" in lc[2] and "early нет" in lc[3], "lines: a missing number is a line that says why, a dash is the word 'нет'")
        lz = lines(nz)
        check_("нет данных (" in lz[1] and "T576_selection_share" in lz[1], "lines: a missing selection number is a line that says why")
        lo = lines(dict(nm, selection=dict(nm["selection"], ours_cache=None, ours_t508=95.0)))
        check_("на ours 95%" in lo[1], "lines: the T-508 percentile stands in when the cache one is missing")
        # report_lines
        card = "run_catalog/X/AAABBB_NA_NA_NA_BS_abcd1234.json"
        check_(report_lines("AAABBB", card, "lab-4y", False, P) == ln, "report_lines: the champion's own card prints the block")
        check_(report_lines("AAABBB", card, "fold", True, P) == [], "report_lines: the fold profile prints nothing")
        other = "run_catalog/X/AAABBB_NA_NA_NA_BS_ffff0000.json"
        check_(report_lines("AAABBB", other, "lab-4y", False, P) == [], "report_lines: a card that is not the champion prints nothing in single-card mode")
        check_("НЕ ПЕЧАТАЮ" in "".join(report_lines("AAABBB", other, "lab-4y", True, P)), "report_lines: in champions mode a foreign card is reported, not hidden")
        check_(report_lines("AAABBB", None, "lab-4y", False, P) == ln, "report_lines: no card path means no claim, the numbers are printed")
        # check()
        pr = check(P)
        check_(len(pr) == 3, "check: on the sample tree exactly three problems (CCCDDD differs from the registry, GGGHHH and TTTTTT have no fresh file)")
        check_(any("CCCDDD" in p and "11112222" in p and "99998888" in p for p in pr), "check: a champion_ref that differs from the T215 registry is named with both ids (CCCDDD)")
        check_(not any("AAABBB" in p for p in pr), "check: AAABBB agrees with the registry on the first 8 characters and is not reported")
        check_(any("GGGHHH" in p and "fresh_GGGHHH.json" in p for p in pr) and any("TTTTTT" in p and "fresh_TTTTTT.json" in p for p in pr), "check: a pair of the E1 report with no fresh file is reported, with or without percentiles")
        pm = check(dict(P, e3b=os.path.join(td, "gone.txt")))
        check_(any("нет отчёта" in p and "gone.txt" in p.replace("\\", "/") for p in pm), "check: a missing report is named")
        put("empty_e1.txt", "no tables\n")
        check_(any("E1 не разобран" in p for p in check(dict(P, e1=os.path.join(td, "empty_e1.txt")))), "check: an E1 text with no table 3 rows is an unparsable report")
        put("empty_e3b.txt", "no tables\n")
        check_(any("E3b не разобран" in p for p in check(dict(P, e3b=os.path.join(td, "empty_e3b.txt")))), "check: an E3b text with no table 1 rows is an unparsable report")
        put("empty_508.txt", "no eras\n")
        check_(any("T-508 не разобран" in p for p in check(dict(P, t508=os.path.join(td, "empty_508.txt")))), "check: a T-508 text with no ours era is an unparsable report")
        put("empty_531.txt", "no windows\n")
        check_(any("T-531 не разобран" in p for p in check(dict(P, t531=os.path.join(td, "empty_531.txt")))), "check: a T-531 text with no windows is an unparsable report")
    # reading
    rd = "\n".join(reading())
    check_("ГРАНИЦА КОРПУСА" in rd and "не критерий паспорта" in rd and "T-579" in rd, "reading: the paragraph names the limit of the corpus and says the numbers are not a criterion")
    # every printed line is ASCII-safe around digits: no typographic minus, times, approx, le/ge, plus-minus
    allp = "\n".join(ln + lf + lc + reading())
    check_(not any(ch in allp for ch in "".join(chr(code) for code in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))), "lines: no non-ASCII math glyph (minus, times, approx, le, ge, plus-minus) in anything printed")
    print("champion_weather self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol")
    ap.add_argument("--run-id", help="the card being reported; a different run id than champion_ref prints a refusal")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.check:
        problems = check()
        for p in problems:
            print("[champion_weather] " + p)
        print("[champion_weather] источники T-576 в порядке" if not problems else "[champion_weather] проблем: %d" % len(problems))
        return 1 if problems else 0
    syms = []
    if a.all:
        text = _read(PATHS["e1"])
        syms = sorted(parse_places(text)) if text else []
        if not syms:
            print("[champion_weather] нет отчёта E1 или в нём нет пар: %s" % _rel(PATHS["e1"]))
            return 2
    elif a.symbol:
        syms = [a.symbol.upper()]
    else:
        ap.print_help()
        return 0
    for s in syms:
        print(s)
        print("\n".join(lines(numbers(s, a.run_id if len(syms) == 1 else None))))
    print()
    print("\n".join(reading()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
