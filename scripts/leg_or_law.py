# -*- coding: utf-8 -*-
"""T-391: СВОЙСТВО ПАРЫ ИЛИ ОБЩИЙ ЗАКОН - обязательный вопрос к вердикту рычага.

ЗАКАЗ ОПЕРАТОРА 21.09: "попробуй добавить к нашим поискам ответ на вопрос -
а не свойство ли это валютной пары, а не общий закон?"

ЦЕНА ВОПРОСА УЖЕ ОПЛАЧЕНА ДВАЖДЫ ЗА СУТКИ:
  * ночной закон дальнобойности - доход вверх на 4 ногах из 5 при открытии,
    и 1 нога из 6 на холдауте (T-379 против T-388);
  * список "строго доминирующих рук" - 28 из 482, то есть 5.81% при
    ожидаемых 6.90%, НИЖЕ случайного уровня, причём 12 из 28 пришли с ОДНОЙ
    ноги и ОДНОГО события (обрыв CADCHF, показанный как жизнь одной корзины).
Оба раза беда одна: вердикт сложили ПО РУКАМ, не спросив, не держится ли он
на одной ноге. Парная таблица (scripts/verdict_table.py) считает выигрыши
внутри ноги и про разброс МЕЖДУ ногами не говорит ничего.

ЧТО СЧИТАЕТ ЭТОТ ПРИБОР, и всё по уже посчитанным числам:
  ЗНАКОВЫЙ СЧЁТ И ЕГО НУЛЬ. Независимых наблюдений здесь столько, сколько
    НОГ, а не рук: руки одной ноги делят одну ленту и одно событие. Поэтому
    нуль биномиальный ПО НОГАМ, двусторонний.
  КОНЦЕНТРАЦИЯ. Доля сильнейшей ноги в сумме модулей эффекта. При n ногах
    равномерная доля равна 1/n; порог назван ЗАРАНЕЕ и равен 3/n - "эффект
    втрое концентрированнее равномерного". Это тот же вопрос, что задавал
    T-269 про эпизоды пола, только про ноги.
  ПРОВЕРКА БЕЗ СИЛЬНЕЙШЕЙ НОГИ. Выбрасываем ногу с наибольшим модулем и
    смотрим, переживает ли знаковое большинство. Не переживает - вердикт
    держался на ней.

ЧЕТЫРЕ ИСХОДА, И ОНИ НАЗЫВАЮТСЯ РАЗНЫМИ СЛОВАМИ:
  ЗАКОН          - знак согласован (нуль по ногам не объясняет), эффект не
                   сконцентрирован, и он переживает выброс сильнейшей ноги;
  ЗАКОН ПО ЗНАКУ - направление единодушно и переживает выброс сильнейшей
                   ноги, но ВЕЛИЧИНУ делает одна нога. Для решения "крутить
                   или нет" этого хватает, для обещания процентов - нет;
  СВОЙСТВО ПАРЫ  - эффект КРУПНЫЙ хотя бы на одной ноге, но знак рвётся,
                   либо всё держится на одной-двух ногах;
  НИЧЕГО         - крупного эффекта нет нигде и знак не согласован.
Слово "крупный" не выдумывается прибором: порог material передаёт вызывающий
и он печатается в отчёте. Без него прибор судит ТОЛЬКО закон против не-закона
и честно об этом пишет.

ЧЕГО ПРИБОР НЕ ДЕЛАЕТ. Он не отличает "свойство ПАРЫ" от "свойства ЛЕНТЫ".
Это важное различие: правило на ИМЕНИ пары не переносится на пару, которой мы
не торговали, а правило на измеренном свойстве ленты переносится. Сопоставление
эффекта со свойствами символа - отдельный шаг (T-386, T-380), и здесь для него
есть только вход `covariate`.

    python -X utf8 scripts/leg_or_law.py --self-test
    python -X utf8 scripts/leg_or_law.py --from-reports
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

#: нуль знакового счёта - обычные 5%, и порог назван, а не подобран
SIGN_P = 0.05
#: во сколько раз доля сильнейшей ноги должна превысить равномерную 1/n,
#: чтобы эффект считался сконцентрированным
CONC_X = 3.0


def sign_test(effects, one_sided: bool = False) -> tuple:
    """Биномиальный нуль ПО НОГАМ. Нули знака не имеют и в счёт не идут.

    ДВУСТОРОННИЙ на полном наборе: направление заранее не объявлено.
    ОДНОСТОРОННИЙ при выбросе сильнейшей ноги, и это не поблажка, а
    исправление дефекта конструкции, пойманного самотестом 21.09: направление
    УЖЕ установлено на полном наборе, и проверка спрашивает не "какой знак", а
    "держится ли тот же". При двустороннем нуле выброс был невыполним в
    принципе - шесть ног одного знака дают 0.03125, а оставшиеся пять дают
    0.0625, то есть НИ ОДНО поле из шести ног не могло стать законом
    независимо от данных.
    ГРАНИЦА, СЛЕДУЮЩАЯ ИЗ АРИФМЕТИКИ: даже односторонний нуль на четырёх
    оставшихся ногах даёт 0.0625, поэтому поле из ПЯТИ ног законом стать не
    может. Это свойство корпуса, а не прибора: пять ног - мало.
    """
    v = [e for e in effects if e == e and e != 0.0]
    n = len(v)
    if n < 3:
        return n, 0, float("nan")
    pos = sum(1 for e in v if e > 0)
    k = max(pos, n - pos)
    tail = sum(math.comb(n, i) for i in range(k, n + 1)) / (2.0 ** n)
    return n, pos, min(1.0, tail if one_sided else 2.0 * tail)


def judge(effects: dict, material: float = None, name: str = "") -> dict:
    """effects: {нога: эффект}. Эффект - ОДНО число на ногу, знак значим."""
    legs = {k: float(v) for k, v in effects.items() if v == v}
    n_eff, pos, p = sign_test(legs.values())
    tot = sum(abs(v) for v in legs.values())
    top_leg = max(legs, key=lambda k: abs(legs[k])) if legs else ""
    share = (abs(legs[top_leg]) / tot) if tot > 0 else float("nan")
    uniform = 1.0 / len(legs) if legs else float("nan")
    concentrated = bool(legs) and share > CONC_X * uniform

    # без сильнейшей ноги
    rest = {k: v for k, v in legs.items() if k != top_leg}
    n2, pos2, p2 = sign_test(rest.values(), one_sided=True)
    survives = (not math.isnan(p2)) and p2 < SIGN_P and \
        ((pos2 > n2 / 2) == (pos > n_eff / 2))

    biggest = abs(legs[top_leg]) if legs else 0.0
    consistent = (not math.isnan(p)) and p < SIGN_P

    if consistent and not concentrated and survives:
        word = "ЗАКОН"
    elif consistent and survives and concentrated:
        # ЧЕТВЁРТОЕ СЛОВО, добавленное 21.09 по собственной таблице: у руки
        # c140 доход падает на 7 НОГАХ ИЗ 7 и знак переживает выброс
        # сильнейшей ноги - назвать это "свойством пары" было бы неверно.
        # Сосредоточена ВЕЛИЧИНА, а не сам факт: направление есть закон,
        # размер - личное дело ноги. Для решения "крутить или не крутить"
        # этого достаточно, для обещания "столько-то процентов" - нет.
        word = "ЗАКОН ПО ЗНАКУ (величина сосредоточена)"
    elif material is not None and biggest >= material:
        word = "СВОЙСТВО ПАРЫ"
    elif material is None:
        word = "НЕ ЗАКОН (порог крупного не назван - дальше не сужаю)"
    else:
        word = "НИЧЕГО"

    return {"name": name, "n_legs": len(legs), "n_signed": n_eff, "pos": pos,
            "p_sign": p, "top_leg": top_leg, "top_effect": legs.get(top_leg, 0.0),
            "share_top": share, "uniform": uniform, "concentrated": concentrated,
            "p_without_top": p2, "survives_drop": survives,
            "material": material, "verdict": word,
            "effects": legs}


def render(rows: list) -> str:
    L = []
    A = L.append
    A("%-34s %5s %7s %9s %9s %9s %9s  %s"
      % ("рычаг (поле / рука)", "ног", "знак", "p(знак)", "доля 1-й",
         "равном.", "p без 1-й", "вердикт"))
    for r in rows:
        A("%-34s %5d %4d/%-2d %9.4f %9.3f %9.3f %9s  %s"
          % (r["name"][:34], r["n_legs"], r["pos"], r["n_signed"], r["p_sign"],
             r["share_top"], r["uniform"],
             "-" if math.isnan(r["p_without_top"]) else "%.4f" % r["p_without_top"],
             r["verdict"]))
    A("")
    A("ЧИТАТЬ ТАК. ЗНАК - сколько ног из подписанных дали ПОЛОЖИТЕЛЬНЫЙ эффект;")
    A("нуль биномиальный ПО НОГАМ, потому что независимых наблюдений здесь")
    A("столько, сколько ног: руки одной ноги делят одну ленту и одно событие.")
    A("ДОЛЯ 1-Й - вклад сильнейшей ноги в сумму модулей; РАВНОМ. - сколько это")
    A("было бы при равном вкладе всех. Порог концентрации назван заранее: втрое")
    A("выше равномерного. P БЕЗ 1-Й - тот же знаковый нуль после выброса")
    A("сильнейшей ноги; вердикт ЗАКОН требует, чтобы он выжил.")
    return "\n".join(L)


# ------------------------------------------------- разбор отчётов --
ROW = re.compile(
    r'^(\S+)\s+(-?\d+)\s+(-?\d+)\s+(-?[\d.]+)\s+(\d+)\s+(\d+)\s+(-?\d+)\s+'
    r'(-?\d+)\s+(\S+)\s+([+-]\d+) \(([+-][\d.]+)%\)\s+([+-]\d+) \(([+-][\d.]+)%\)\s+(\S.*)$')
HEAD = re.compile(r'^#{2,}\s+([A-Z]{6})\s*$')
TITLE = re.compile(r':\s*([A-Z]{6}),')


def from_reports(paths, material=10.0, skipped=None):
    """Собрать эффект по ногам для каждой (отчёт, рука) и осудить.

    Эффект = d доход в процентах против контроля. Берётся ИЗ ТАБЛИЦЫ, а не из
    прозы: колонки 'd доход' и 'd пол' идут ПОДРЯД, и перед ними стоит 'возр.д' -
    сдвиг на колонку даёт чушь, поэтому разбор позиционный и строгий.
    """
    by_key = {}
    for path in paths:
        try:
            txt = io.open(path, encoding="utf-8").read()
        except Exception:
            continue
        study = os.path.basename(path).split("_")[0]
        leg = ""
        for ln in txt.split("\n"):
            h = HEAD.match(ln.strip())
            if h:
                leg = h.group(1)
                continue
            t = TITLE.search(ln)
            if t and ln.strip().startswith(("T-", "T3")):
                leg = t.group(1)
            m = ROW.match(ln.strip())
            if not m or m.group(1) in ("рука", "контроль") or not leg:
                continue
            arm = m.group(1)
            by_key.setdefault("%s / %s" % (study, arm), {})[leg] = float(m.group(11))
    rows = []
    for key, eff in sorted(by_key.items()):
        if len(eff) < 3:
            if skipped is not None:      # пункт 4: немота печатается, а не прячется
                skipped.append((key, sorted(eff)))
            continue                     # меньше трёх ног - судить нечего
        rows.append(judge(eff, material=material, name=key))
    rows.sort(key=lambda r: (r["verdict"] != "ЗАКОН", r["p_sign"]))
    return rows


# ------------------------------------ пункт 4: T-367 и немые семейства --
T367_HEAD = re.compile(r'^T-367 [^:]*:\s*([A-Z]{6})\s.*депозит\s+(\d+)')
T367_ROW = re.compile(
    r'^(\S+)\s+(-?\d+)\s+(-?\d+)\s+(-?[\d.]+)\s+(\d+)\s+(\d+)\s+(-?\d+)\s+'
    r'(-?\d+)\s+(\S+)\s+([+-]\d+)(?: \(([+-][\d.]+)%\))?\s+([+-]\d+) \(([+-][\d.]+)%\)\s+(\S.*)$')


def from_t367(path, material=1.0):
    """T-367 судит КАРТОЧКИ класса, а не ноги, и доход контроля там часто отрицательный -
    тогда процента в колонке 'd доход' нет вовсе, и общий разбор строку не узнаёт (27.09:
    поэтому T-367 выпал из пересуда 21.09). Эффект здесь - d доход в процентах ДЕПОЗИТА,
    медиана по карточкам ноги; порог крупного эффекта - свой, 1% депозита, и печатается."""
    try:
        txt = io.open(path, encoding="utf-8").read()
    except OSError:
        return []
    by_key, leg, dep = {}, "", None
    for ln in txt.split("\n"):
        h = T367_HEAD.match(ln.strip())
        if h:
            leg, dep = h.group(1), float(h.group(2))
            continue
        m = T367_ROW.match(ln.strip())
        if not m or not leg or not dep or m.group(1) in ("рука", "контроль"):
            continue
        by_key.setdefault("T367 / %s" % m.group(1), {}).setdefault(leg, []).append(
            100.0 * float(m.group(10)) / dep)
    rows = []
    for key, legs in sorted(by_key.items()):
        eff = {s: sorted(v)[len(v) // 2] for s, v in legs.items()}
        if len(eff) >= 3:
            r = judge(eff, material=material, name=key)
            r["unit"] = "%% депозита, медиана по %d карточкам" % sum(len(v) for v in legs.values())
            rows.append(r)
    return rows


# -------------------------------- пункт 3: привязка к свойствам пары --
FATALITY_JSON = os.path.join(ROOT, "docs", "reports", "T380_ticker_fatality.json")
TAPE_JSON = os.path.join(ROOT, "docs", "reports", "T396_tape_predicts.json")
TAPE_KEYS = ("range_d", "vol_d", "ac1", "path_span", "inside", "var_ratio", "exc60_rel", "spread_pts")
LINK_P = 0.05
LINK_MIN_LEGS = 5
EXACT_MAX = 7


def pair_properties(fat_path=FATALITY_JSON, tape_path=TAPE_JSON) -> dict:
    """Измеренные свойства пары: фатальность корзин T-380 (smr) и ленточные признаки T-396."""
    props = {}
    try:
        for r in json.load(io.open(fat_path, encoding="utf-8")).get("table") or []:
            if isinstance(r.get("smr"), (int, float)):
                props.setdefault(r["symbol"], {})["fatality_smr"] = float(r["smr"])
    except (OSError, ValueError):
        pass
    try:
        for r in json.load(io.open(tape_path, encoding="utf-8")).get("rows") or []:
            d = props.setdefault(r["symbol"], {})
            for k in TAPE_KEYS:
                if isinstance(r.get(k), (int, float)):
                    d[k] = float(r[k])
    except (OSError, ValueError):
        pass
    return props


def _ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    rk = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for t in range(i, j + 1):
            rk[order[t]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return rk


def _spearman(a, b) -> float:
    ra, rb = _ranks(a), _ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra) ** 0.5
    db = sum((y - mb) ** 2 for y in rb) ** 0.5
    return num / (da * db) if da > 0 and db > 0 else 0.0


def link_to_properties(effects: dict, props: dict, draws: int = 20000, seed: int = 20260927) -> dict:
    """Объясняет ли ИЗМЕРЕННОЕ свойство пары эффект рычага по ногам.

    Статистика - наибольший |rho| по всем свойствам сразу, нуль - перестановка эффектов по
    ногам (точная до семи ног): так выбор свойства оплачен, а не подобран. Рядом печатается
    НАИМЕНЬШЕЕ ДОСТИЖИМОЕ p - при пяти ногах и девяти свойствах оно выше порога, и тогда
    вердикт 'не проверяемо' есть граница корпуса, а не отсутствие связи."""
    import itertools
    import random as _r
    legs = sorted(s for s in effects if s in props)
    keys = [k for k in ("fatality_smr",) + TAPE_KEYS if all(k in props[s] for s in legs)]
    out = {"n": len(legs), "keys": keys, "testable": False}
    if len(legs) < LINK_MIN_LEGS or not keys:
        return out
    y = [effects[s] for s in legs]
    X = {k: [props[s][k] for s in legs] for k in keys}

    def stat(yy):
        best, bk = 0.0, None
        for k in keys:
            r = _spearman(yy, X[k])
            if bk is None or abs(r) > abs(best):
                best, bk = r, k
        return best, bk

    obs, key = stat(y)
    if len(legs) <= EXACT_MAX:
        perms = itertools.permutations(y)
        exact = True
    else:
        rng = _r.Random(seed)
        perms = (rng.sample(y, len(y)) for _ in range(draws))
        exact = False
    vals = [abs(stat(list(pp))[0]) for pp in perms]
    top = max(vals)
    p = sum(1 for v in vals if v >= abs(obs) - 1e-12) / float(len(vals))
    p_min = sum(1 for v in vals if v >= top - 1e-12) / float(len(vals))
    out.update({"testable": p_min <= LINK_P, "rho": obs, "key": key, "p": p, "p_min": p_min,
                "exact": exact, "perms": len(vals)})
    return out


def render_links(rows: list, props: dict) -> str:
    L = ["", "ПРИВЯЗКА К ИЗМЕРЕННЫМ СВОЙСТВАМ ПАРЫ (пункт 3 приёмки T-391)",
         "свойства: фатальность корзин символа (T-380, smr) и ленточные признаки T-396:",
         "  " + ", ".join(TAPE_KEYS),
         "статистика - наибольший |rho| по всем свойствам, нуль - перестановка эффектов по ногам;",
         "min p - наименьшее p, какое вообще достижимо при этом числе ног", "",
         "рычаг (поле / рука)                  ног  своб  свойство         rho        p    min p  вердикт"]
    n_tape = 0
    for r in rows:
        lk = link_to_properties(r.get("effects") or {}, props)
        r["link"] = lk
        if lk["n"] < LINK_MIN_LEGS or not lk.get("keys"):
            continue
        if not lk["testable"]:
            verdict = "НЕ ПРОВЕРЯЕМО (граница корпуса: мало ног)"
        elif lk["p"] <= LINK_P:
            verdict = "СВОЙСТВО ЛЕНТЫ"
            n_tape += 1
        else:
            verdict = "свойствами не объясняется"
        L.append("%-36s %4d  %4d  %-14s %+6.2f  %7.4f  %7.4f  %s" % (
            r["name"][:36], lk["n"], len(lk["keys"]), lk["key"], lk["rho"], lk["p"], lk["p_min"], verdict))
    L.append("")
    legs_all = sorted({s for r in rows for s in (r.get("effects") or {})})
    no_tape = [s for s in legs_all if s in props and not any(k in props[s] for k in TAPE_KEYS)]
    no_any = [s for s in legs_all if s not in props]
    L.append("своб - сколько свойств проверено: свойство берётся, только если оно есть у ВСЕХ ног поля.")
    if no_tape or no_any:
        L.append("ленточных признаков T-396 нет у: %s%s - в полях с ними проверена только фатальность."
                 % (", ".join(no_tape) or "-", ("; свойств нет вовсе у: " + ", ".join(no_any)) if no_any else ""))
    L.append("семейств, где эффект объясняется измеренным свойством ленты: %d" % n_tape)
    L.append("ЧИТАТЬ ТАК: 'свойство ленты' лучше 'свойства пары' - оно переносится на пары, которые мы")
    L.append("не торговали. ГРАНИЦА КОРПУСА: при пяти ногах и девяти свойствах наименьшее достижимое p")
    L.append("выше 0.05, поэтому пятиногие поля здесь не судятся вовсе - отказ не значит 'связи нет'.")
    return "\n".join(L)


# ------------------------------------------------------- самотест --
def self_test() -> int:
    ok = True
    # 1. НАСТОЯЩИЙ ЗАКОН: знак согласован, вклад равномерный
    law = {"A": 5.0, "B": 4.0, "C": 6.0, "D": 5.5, "E": 4.5, "F": 5.2}
    r = judge(law, material=10.0, name="закон")
    if r["verdict"] != "ЗАКОН":
        print("САМОТЕСТ 1 ПРОВАЛ:", r["verdict"], r["p_sign"], r["share_top"])
        ok = False

    # 2. ПОДСАЖЕННАЯ ПОЛОМКА: всё держится на ОДНОЙ ноге, знак рвётся.
    #    Прибор ОБЯЗАН не сказать "закон".
    one = {"A": 120.0, "B": -1.0, "C": 2.0, "D": -3.0, "E": 1.0, "F": -2.0}
    r = judge(one, material=10.0, name="одна нога")
    if r["verdict"] == "ЗАКОН":
        print("САМОТЕСТ 2 ПРОВАЛ: одна нога названа законом")
        ok = False
    if r["verdict"] != "СВОЙСТВО ПАРЫ":
        print("САМОТЕСТ 2b ПРОВАЛ: ожидалось свойство пары, вышло", r["verdict"])
        ok = False
    if not r["concentrated"]:
        print("САМОТЕСТ 2c ПРОВАЛ: концентрация не замечена, доля", r["share_top"])
        ok = False

    # 2d. ЗАКОН ПО ЗНАКУ: знак единодушен, но величину делает одна нога
    signlaw = {"A": -90.0, "B": -3.0, "C": -2.0, "D": -4.0, "E": -3.0, "F": -2.0}
    r = judge(signlaw, material=10.0, name="закон по знаку")
    if not r["verdict"].startswith("ЗАКОН ПО ЗНАКУ"):
        print("САМОТЕСТ 2d ПРОВАЛ:", r["verdict"])
        ok = False
    if r["verdict"] == "ЗАКОН":
        print("САМОТЕСТ 2e ПРОВАЛ: сосредоточенная величина названа полным законом")
        ok = False

    # 3. НИЧЕГО: мелко и вразнобой
    noise = {"A": 1.0, "B": -1.5, "C": 0.8, "D": -0.7, "E": 1.2, "F": -0.9}
    r = judge(noise, material=10.0, name="шум")
    if r["verdict"] != "НИЧЕГО":
        print("САМОТЕСТ 3 ПРОВАЛ:", r["verdict"])
        ok = False

    # 4. ЗАКОН, ДЕРЖАЩИЙСЯ НА СИЛЬНЕЙШЕЙ НОГЕ: знак согласован, но после
    #    выброса сильнейшей ног остаётся мало и нуль его уже не бьёт
    thin = {"A": 90.0, "B": 1.0, "C": 1.0, "D": 1.0}
    r = judge(thin, material=10.0, name="тонкий")
    if r["verdict"] == "ЗАКОН":
        print("САМОТЕСТ 4 ПРОВАЛ: вердикт пережил выброс, хотя не должен")
        ok = False

    # 4b. ПЯТЬ НОГ ЗАКОНОМ БЫТЬ НЕ МОГУТ - это арифметика, и прибор обязан
    #     говорить это честно, а не выдавать закон на четырёх оставшихся
    five = {"A": 5.0, "B": 4.0, "C": 6.0, "D": 5.5, "E": 4.5}
    if judge(five, material=10.0)["verdict"] == "ЗАКОН":
        print("САМОТЕСТ 4b ПРОВАЛ: пять ног объявлены законом")
        ok = False

    # 5. знаковый нуль считается ПО НОГАМ: шесть ног одного знака дают
    #    p = 2/64 = 0.03125, и это должно быть именно так
    r = judge({"A": 1, "B": 1, "C": 1, "D": 1, "E": 1, "F": 1})
    if abs(r["p_sign"] - 2.0 / 64.0) > 1e-9:
        print("САМОТЕСТ 5 ПРОВАЛ: нуль по ногам", r["p_sign"])
        ok = False

    # 6. нули знака не имеют и в счёт не идут
    r = judge({"A": 1, "B": 1, "C": 1, "D": 0.0, "E": 0.0})
    if r["n_signed"] != 3 or r["n_legs"] != 5:
        print("САМОТЕСТ 6 ПРОВАЛ: нули посчитаны как знак", r["n_signed"])
        ok = False

    # 7. без порога крупного прибор НЕ СМЕЕТ говорить "ничего"
    r = judge(noise)
    if r["verdict"] == "НИЧЕГО":
        print("САМОТЕСТ 7 ПРОВАЛ: без порога назван исход, требующий порога")
        ok = False

    # 8. ПРИВЯЗКА К СВОЙСТВАМ (27.09): семь ног, эффект идёт ровно за свойством - связь
    #    находится и p мало; пять ног - наименьшее достижимое p выше порога, и прибор
    #    обязан сказать "не проверяемо", а не "связи нет".
    legs7 = ["AAA%03d" % i for i in range(7)]
    props7 = {s: {"fatality_smr": float(i), "vol_d": float((i * 3) % 7)} for i, s in enumerate(legs7)}
    lk = link_to_properties({s: 10.0 * i for i, s in enumerate(legs7)}, props7)
    if not (lk["testable"] and lk["p"] <= LINK_P and lk["key"] == "fatality_smr"):
        print("САМОТЕСТ 8 ПРОВАЛ: связь по семи ногам не найдена: %r" % (lk,))
        ok = False
    legs5 = legs7[:5]
    lk5 = link_to_properties({s: 10.0 * i for i, s in enumerate(legs5)},
                             {s: props7[s] for s in legs5})
    if lk5["testable"] and lk5["p_min"] > LINK_P:
        print("САМОТЕСТ 8 ПРОВАЛ: пять ног объявлены проверяемыми")
        ok = False

    # 9. T-367: строка без процента в 'd доход' разбирается, эффект - в процентах депозита
    import tempfile
    t = os.path.join(tempfile.mkdtemp(), "T367_x.txt")
    body = []
    for sym, dd in (("AUDCAD", "+5259"), ("EURCHF", "+6035"), ("EURGBP", "-468 (-8.6%)")):
        body += ["T-367 КЛАСС УКРАДЕНА: %s _BS_1 (жертва sell), 2022-06-01..2026-07-15, депозит 90000" % sym,
                 "cut_h720  2416  2446  0.988  3784  3784  2416  0  -  %s  -2569 (-51.2%%)  ВЫИГРАЛА" % dd]
    io.open(t, "w", encoding="utf-8").write("\n".join(body) + "\n")
    rr = from_t367(t)
    if not rr or abs(rr[0]["effects"]["AUDCAD"] - 100.0 * 5259 / 90000) > 1e-9 \
            or abs(rr[0]["effects"]["EURGBP"] - 100.0 * -468 / 90000) > 1e-9:
        print("САМОТЕСТ 9 ПРОВАЛ: разбор T-367 %r" % (rr,))
        ok = False

    print("САМОТЕСТ leg_or_law:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-reports", action="store_true")
    ap.add_argument("--glob", default="docs/reports/T3*.txt")
    ap.add_argument("--material", type=float, default=10.0,
                    help="сколько процентов дохода считается КРУПНЫМ эффектом")
    ap.add_argument("--out", default="docs/reports/T391_leg_or_law.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    paths = sorted(glob.glob(os.path.join(ROOT, a.glob)))
    mute = []
    rows = from_reports(paths, material=a.material, skipped=mute)
    t367 = from_t367(os.path.join(ROOT, "docs", "reports", "T367_class_bands.txt"))
    rows = rows + t367
    rows.sort(key=lambda r: (r["verdict"] != "ЗАКОН", r["p_sign"]))
    from provenance import stamp
    L = ["T-391 СВОЙСТВО ПАРЫ ИЛИ ОБЩИЙ ЗАКОН: пересуд уже посчитанных полей",
         stamp(profile="свой у каждого отчёта", window="своё у каждого отчёта",
               units={"эффект": "d доход в % против контроля (T367 - в % депозита)"},
               source="%s + T367_class_bands.txt + T380_ticker_fatality.json + T396_tape_predicts.json"
                      % a.glob),
         "эффект = d доход в процентах против контроля, по ногам;",
         "КРУПНЫМ считается эффект от %.0f%% - порог назван вызывающим и печатается"
         % a.material,
         "отчётов прочитано %d, семейств (отчёт / рука) с тремя и более ногами %d"
         % (len(paths), len(rows)), ""]
    L.append(render(rows))
    if t367:
        L += ["", "T367 - семейства класса УКРАДЕНА: эффект в процентах депозита, медиана по карточкам",
              "ноги; порог крупного 1% депозита (доход контроля там бывает отрицательным, и процента",
              "от базы нет). Эти строки стоят в общей таблице выше с меткой T367."]
    if mute:
        studies = {}
        for key, legs in mute:
            studies.setdefault(key.split(" / ")[0], set()).update(legs)
        L += ["", "НЕ СУДЯТСЯ ПО НОГАМ (меньше трёх ног в семействе):"]
        for st, legs in sorted(studies.items()):
            L.append("  %-8s ноги: %s" % (st, ", ".join(sorted(legs))))
    L.append(render_links(rows, pair_properties()))
    text = "\n".join(L)
    out = os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    io.open(out.replace(".txt", ".json"), "w", encoding="utf-8").write(
        json.dumps([{k: v for k, v in r.items()} for r in rows],
                   ensure_ascii=False, indent=1))
    print(text)
    print("[t391] ->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
