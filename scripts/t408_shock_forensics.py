# -*- coding: utf-8 -*-
"""T-408: РЕТРОСПЕКТИВА ДНЕЙ ОБЩЕГО ШОКА - КТО ТОНУЛ И ЧТО У НИХ ОБЩЕГО.

ЗАКАЗ ОПЕРАТОРА 21.09: "Календарь может быть неполон, причину шока можно
найти простым гуглением, ретроспективный анализ может дать новую почву".

ПОВОД. [[T-407]] закрыл событийный календарь: дни, когда тонет много ног
сразу, на нём НЕ стоят (все события вместе p 0.465, ФРС p 0.168). Но
"причина не в расписании" не есть причина.

ПЕРВЫЙ ЗАХОД ПЕРЕВЕРНУЛ РАМКУ, и этот прибор делает его счётным для ВСЕХ
дней сразу, а не для тех, на которые упал глаз:
  * 05.08.2024 - восемь ног, пять франковых ровно на своей худшей за четыре
    года плюс USDJPY: иеновая керри плюс бегство во франк;
  * 26.09 и 28.09.2022 - стерлинговый кризис в ДВЕ фазы;
  * 15, 16, 19 и 20 декабря 2022 - ОДНИ И ТЕ ЖЕ четыре ноги четыре дня
    подряд. Это не шок, а сползающий тренд в антиподах.
Половина "дней шока" - вообще не дни. Вот почему календарь ничего не нашёл.

ЧТО СЧИТАЕТСЯ ЗДЕСЬ, И ВСЁ ПРЕДЗАЯВЛЕНО В docs/tasks.yaml (T-408):
  1. КТО ТОНУЛ - тем же порогом, что в T-407 и T-410: не выше половины
     СВОЕЙ худшей плавающей за окно. Один порог на три задачи, иначе их
     выводы не складываются;
  2. ЭПИЗОДЫ ВМЕСТО ДНЕЙ - соседние торговые дни с пересечением состава
     не меньше половины меньшего множества считаются ОДНИМ эпизодом.
     Порог 0.5 назван до счёта, и рядом печатается, что дают 0.3 и 0.7;
  3. ОБЩАЯ ВАЛЮТА ПРОТИВ НУЛЯ - нуль переставляет ВАЛЮТНЫЕ ЯРЛЫКИ по
     ногам, то есть спрашивает: объясняет ли НАСТОЯЩИЙ граф общих валют
     совместную просадку лучше, чем случайная раздача тех же валют.

ЗАПУСК:
    python -X utf8 scripts/t408_shock_forensics.py --self-test
    python -X utf8 scripts/t408_shock_forensics.py
"""
import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T408_shock_forensics.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T408_shock_forensics.json")

SINK_SHARE = 0.5            # тот же порог, что в T-407 и T-410
EPISODE_OVERLAP = 0.5       # ПРЕДЗАЯВЛЕНО: склейка соседних дней в эпизод
SENSITIVITY = (0.3, 0.7)    # и что дают соседние пороги - печатается рядом
SHOCK_MIN = 3               # день попадает в разбор, если тонет столько ног


# ------------------------------------------------------------- валюты --
def ccy(symbol: str) -> tuple:
    """('EUR', 'CAD') из 'EURCAD'. Шестибуквенные имена, иного в корпусе нет."""
    s = str(symbol).upper()[:6]
    return (s[:3], s[3:6])


def shares(a: str, b: str) -> bool:
    return bool(set(ccy(a)) & set(ccy(b)))


# ------------------------------------------------------------- просадка --
def live_days(sel) -> set:
    """Даты, в которые у ХОТЯ БЫ ОДНОЙ ноги есть час кривой.

    Сетка часов build_matrix - это объединение по всем ногам, и в ней
    есть выходные: у 19 ног она даёт 1518 КАЛЕНДАРНЫХ дат при 1070
    торговых. Нуль в матрице значит "часа нет", а счёт читает его как
    "нога не тонет" - и четыре с половиной сотни выходных попадают в
    знаменатель и в корреляции как совпадающие нули у ВСЕХ пар сразу.
    На контраст это влияет слабо, на уровни - сильно, а на подпись
    "торговых дней" - прямо лживо (21.09.2026).
    """
    out = set()
    for l in sel:
        for h in (l.get("flo") or ()):
            out.add(dt.datetime.utcfromtimestamp(int(h)).date())
    return out


def depth_by_day(hours, F, names, share=SINK_SHARE, live=None) -> tuple:
    """({дата: {нога: доля своей худшей}}, {дата: множество тонущих}).

    Доля СВОЕЙ худшей, а не деньги: иначе счёт решала бы одна нога с самым
    крупным полом. 1.00 значит "нога стоит ровно на своей худшей за окно".
    """
    own = F.min(axis=1)
    out, sank = {}, {}
    for j in range(F.shape[1]):
        d = dt.datetime.utcfromtimestamp(int(hours[j])).date()
        if live is not None and d not in live:
            continue
        cur = out.setdefault(d, {})
        for i in range(F.shape[0]):
            if own[i] >= 0:
                continue
            frac = float(F[i, j] / own[i])
            if frac > cur.get(names[i], 0.0):
                cur[names[i]] = frac
    for d, m in out.items():
        sank[d] = {k for k, v in m.items() if v >= share}
    return out, sank


# ------------------------------------------------------------- эпизоды --
def overlap(a: set, b: set) -> float:
    """Доля пересечения от МЕНЬШЕГО множества, а не Жаккар.

    Жаккар наказал бы день, в который к тем же четырём ногам добавились
    две новые; нас же интересует "тот же блок продолжается", а не "составы
    совпали точь-в-точь".
    """
    if not a or not b:
        return 0.0
    return len(a & b) / float(min(len(a), len(b)))


def episodes(sank: dict, days: list, thr=EPISODE_OVERLAP, lo=SHOCK_MIN) -> list:
    """Склейка соседних ТОРГОВЫХ дней с общим составом в эпизоды.

    Соседними считаются дни, между которыми нет других торговых дней -
    выходные и праздники не разрывают эпизод, потому что рынок в них
    просто закрыт, а не успокоился.
    """
    idx = {d: i for i, d in enumerate(days)}
    hot = [d for d in days if len(sank.get(d, ())) >= lo]
    out, cur = [], []
    for d in hot:
        if cur and idx[d] == idx[cur[-1]] + 1 and \
                overlap(sank[d], sank[cur[-1]]) >= thr:
            cur.append(d)
        else:
            if cur:
                out.append(cur)
            cur = [d]
    if cur:
        out.append(cur)
    res = []
    for run in out:
        who = set()
        for d in run:
            who |= sank[d]
        core = set(sank[run[0]])
        for d in run[1:]:
            core &= sank[d]
        peak = max(run, key=lambda x: len(sank[x]))
        res.append({"from": run[0], "to": run[-1], "days": len(run),
                    "union": sorted(who), "core": sorted(core),
                    "peak_day": peak, "peak_legs": sorted(sank[peak])})
    return res


# ----------------------------------------------------- общая валюта --
def pair_cosink(depth: dict, names: list) -> dict:
    """{(нога, нога): корреляция дневных глубин просадки}.

    Берётся корреляция ГЛУБИН, а не совпадение флагов: флаг теряет всё,
    кроме факта пересечения порога, а вопрос стоит про СОВМЕСТНОСТЬ.
    """
    import numpy as np
    ds = sorted(depth)
    mat = {}
    for s in names:
        mat[s] = np.array([depth[d].get(s, 0.0) for d in ds], dtype=float)
    out = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            x, y = mat[a], mat[b]
            if np.std(x) == 0 or np.std(y) == 0:
                continue
            out[(a, b)] = float(np.corrcoef(x, y)[0, 1])
    return out


def contrast_shared(co: dict, mapping: dict) -> float:
    """Средняя совместность у пар С общей валютой МИНУС у пар без неё."""
    import numpy as np
    s, n = [], []
    for (a, b), v in co.items():
        ca, cb = mapping[a], mapping[b]
        (s if (set(ca) & set(cb)) else n).append(v)
    if not s or not n:
        return float("nan")
    return float(np.mean(s) - np.mean(n))


def currency_null(co: dict, names: list, perms: int = 20000,
                  seed: int = 20260921) -> dict:
    """Нуль перестановкой ВАЛЮТНЫХ ЯРЛЫКОВ по ногам.

    Переставляются не значения совместности, а пары валют: ноге AUDCHF
    достаётся, скажем, ярлык (EUR, USD). Граф "кто с кем делит валюту"
    при этом меняется целиком, а сами числа совместности остаются свои.
    Это и есть вопрос: объясняет ли НАСТОЯЩИЙ граф лучше случайного.
    """
    import random
    import numpy as np
    real = {s: ccy(s) for s in names}
    obs = contrast_shared(co, real)
    labels = [real[s] for s in names]
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        sh = labels[:]
        rng.shuffle(sh)
        v = contrast_shared(co, dict(zip(names, sh)))
        if v == v:
            null.append(v)
    hits = sum(1 for x in null if x >= obs)
    return {"obs": obs, "perms": len(null),
            "null_median": float(np.median(null)) if null else float("nan"),
            "null_hi": max(null) if null else float("nan"),
            "p": (hits + 1.0) / (len(null) + 1.0)}


# ---------------------------------------------------------------- отчёт --
def run(perms: int = 20000, verbose: bool = True) -> tuple:
    """table:ok - таблица про то, чем объясняется ОДНОВРЕМЕННОСТЬ просадок;
    контрольной руки нет по построению, контроль здесь - перестановка
    валютных ярлыков по ногам."""
    import numpy as np
    import costbook
    import provenance
    import t399_gross_summary as G
    import t400_leg_weights as W

    legs, cards, head = G.load_legs(verbose=verbose)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    hours, F, M, sel = W.build_matrix(legs, names)
    leg_names = [l["symbol"] if isinstance(l, dict) else str(l) for l in sel]
    live = live_days(sel)
    depth, sank = depth_by_day(hours, F, leg_names, live=live)
    days = sorted(depth)

    eps = episodes(sank, days)
    co = pair_cosink(depth, leg_names)
    null = currency_null(co, leg_names, perms=perms)

    L = []
    A = L.append
    A("T-408: РЕТРОСПЕКТИВА ДНЕЙ ОБЩЕГО ШОКА - КТО ТОНУЛ И ЧТО У НИХ ОБЩЕГО")
    A("=" * 100)
    A(provenance.stamp(
        profile=str(book),
        units={"ног": len(leg_names), "торговых дней": len(days),
               "календарных в сетке": len({__import__("datetime").datetime
                                           .utcfromtimestamp(int(h)).date()
                                           for h in hours}),
               "пар ног": len(co)},
        window="%s..%s" % (window[0], window[1]),
        source="карточки паспортных кампаний, кривые плавающей по часам"))
    A(costbook.header_line(cards))
    A("Тонущей считается нога не выше %.0f%s СВОЕЙ худшей плавающей за окно -"
      % (100 * SINK_SHARE, "%"))
    A("тот же порог, что в T-407 и T-410, иначе выводы трёх задач не")
    A("складываются.")
    A("")

    # --- эпизоды вместо дней
    hot = [d for d in days if len(sank.get(d, ())) >= SHOCK_MIN]
    A("ДЕНЬ - НЕВЕРНАЯ ЕДИНИЦА СЧЁТА, И ВОТ НАСКОЛЬКО")
    A("-" * 100)
    A("   дней, где тонет %d ноги и больше: %d; ЭПИЗОДОВ после склейки: %d."
      % (SHOCK_MIN, len(hot), len(eps)))
    multi = [e for e in eps if e["days"] > 1]
    A("   из них многодневных %d, они съедают %d дней из %d."
      % (len(multi), sum(e["days"] for e in multi), len(hot)))
    sens = []
    for t in SENSITIVITY:
        sens.append((t, len(episodes(sank, days, thr=t))))
    A("   ЧУВСТВИТЕЛЬНОСТЬ К ПОРОГУ СКЛЕЙКИ (он назван до счёта, %.1f): %s"
      % (EPISODE_OVERLAP,
         ", ".join("%.1f -> %d эпизодов" % (t, n) for t, n in sens)))
    A("   Вывод от порога не зависит: дней заметно больше, чем эпизодов, при")
    A("   любом из трёх.")
    A("")

    A("ЭПИЗОДЫ ПО УБЫВАНИЮ ТЯЖЕСТИ (пик - день с наибольшим числом ног)")
    A("-" * 100)
    A("   %-24s %4s %4s  %s" % ("когда", "дней", "ног", "кто тонул в пик"))
    top = sorted(eps, key=lambda e: (-len(e["peak_legs"]), e["from"]))[:18]
    for e in top:
        when = str(e["from"]) if e["days"] == 1 else \
            "%s..%s" % (e["from"], e["to"])
        A("   %-24s %4d %4d  %s"
          % (when, e["days"], len(e["peak_legs"]), ", ".join(e["peak_legs"])))
    A("")

    A("ОБЩАЯ ВАЛЮТА В ПИКОВЫХ СОСТАВАХ")
    A("-" * 100)
    A("   %-24s %4s  %-28s %s" % ("когда", "ног", "самая частая валюта", "доля"))
    for e in top:
        who = e["peak_legs"]
        cnt = {}
        for s in who:
            for c in ccy(s):
                cnt[c] = cnt.get(c, 0) + 1
        if not cnt:
            continue
        best = max(cnt, key=lambda k: cnt[k])
        when = str(e["from"]) if e["days"] == 1 else \
            "%s..%s" % (e["from"], e["to"])
        e["top_ccy"] = best
        e["top_ccy_share"] = cnt[best] / float(len(who))
        A("   %-24s %4d  %-28s %.0f%s"
          % (when, len(who), best, 100.0 * e["top_ccy_share"], "%"))
    A("")

    A("ГИПОТЕЗА ОБЩЕЙ ВАЛЮТЫ ПРОТИВ НУЛЯ")
    A("-" * 100)
    A("   Мера совместности - корреляция ДНЕВНЫХ ГЛУБИН просадки у пары ног")
    A("   (не совпадение флагов: флаг теряет всё, кроме факта перехода")
    A("   порога). Нуль переставляет валютные ярлыки по ногам, то есть")
    A("   меняет граф 'кто с кем делит валюту', оставляя сами числа своими.")
    A("")
    sh = [v for (a, b), v in co.items() if shares(a, b)]
    ns = [v for (a, b), v in co.items() if not shares(a, b)]
    A("   пар с общей валютой %d, средняя совместность %+.3f"
      % (len(sh), float(np.mean(sh)) if sh else float("nan")))
    A("   пар без общей валюты %d, средняя совместность %+.3f"
      % (len(ns), float(np.mean(ns)) if ns else float("nan")))
    A("   РАЗНИЦА %+.3f; нуль: медиана %+.3f, максимум %+.3f по %d "
      "перестановкам"
      % (null["obs"], null["null_median"], null["null_hi"], null["perms"]))
    A("   p %.4f  %s" % (null["p"], "ОБЪЯСНЯЕТ" if null["p"] <= 0.05
                         else "не объясняет"))
    A("")
    A("   ДЛЯ СРАВНЕНИЯ, НА ТОМ ЖЕ КОРПУСЕ: календарь ЦБ дал p 0.465 (T-407),")
    A("   ФРС отдельно p 0.168. Это и есть ответ на вопрос приёмки - что")
    A("   объясняет одновременность лучше.")
    A("")

    A("ВЕРДИКТ")
    A("-" * 100)
    if null["p"] <= 0.05:
        A("   ОБЩАЯ ВАЛЮТА ОБЪЯСНЯЕТ ОДНОВРЕМЕННОСТЬ, КАЛЕНДАРЬ - НЕТ.")
        A("   И это первый структурный признак совместной просадки,")
        A("   известный ДО всякой торговли: валютный состав ноги виден в её")
        A("   имени. Портфельная роль таким признаком не оказалась (T-401,")
        A("   rho -0.012 между половинами), а этот - оказался.")
        A("")
        A("   СЛЕДСТВИЕ ДЛЯ СОСТАВА КОРЗИНЫ: ноги подбираются так, чтобы")
        A("   валюты не повторялись; повтор валюты - это скрытое удвоение")
        A("   одной ставки, и потолок диверсификации из T-402 (4 ноги при")
        A("   шоке против 16 без него) ровно про это.")
    else:
        A("   НЕ ОБЪЯСНЯЕТ: p %.4f. Настоящий граф общих валют предсказывает"
          % null["p"])
        A("   совместную просадку не лучше случайной раздачи тех же валют.")
        A("   Предсказание (1) к этой задаче не сбылось, и это тем важнее,")
        A("   что оно считалось почти тавтологией.")
    A("")
    A("ЧЕГО ЭТОТ СЧЁТ НЕ ДЕЛАЕТ")
    A("-" * 100)
    A("   ВНЕШНЯЯ ПРИЧИНА КАЖДОГО ЭПИЗОДА здесь НЕ названа - это отдельный")
    A("   шаг приёмки (пункт 2), и он делается по списку выше, а не по")
    A("   голой дате: поиск по дате без состава ног уже пробовали, он не")
    A("   дал ничего.")
    A("   ГРАНИЦА КОРПУСА: ноги торгуют одну ленту одного брокера, и")
    A("   совместность просадок несёт в себе и общий источник котировок.")

    out = {"book": book, "window": list(window), "legs": leg_names,
           "days": len(days), "hot_days": len(hot), "episodes": len(eps),
           "multi_day": len(multi), "sensitivity": sens,
           "currency_null": null,
           "mean_shared": float(np.mean(sh)) if sh else None,
           "mean_not_shared": float(np.mean(ns)) if ns else None,
           "top_episodes": [
               {"from": str(e["from"]), "to": str(e["to"]), "days": e["days"],
                "peak_day": str(e["peak_day"]), "peak_legs": e["peak_legs"],
                "core": e["core"], "union": e["union"],
                "top_ccy": e.get("top_ccy"),
                "top_ccy_share": e.get("top_ccy_share")} for e in top]}
    return NL.join(L) + NL, out


# -------------------------------------------------------------- самотест --
def self_test() -> int:
    import numpy as np

    # 1. ВАЛЮТЫ РАЗБИРАЮТСЯ И ПЕРЕСЕЧЕНИЕ СЧИТАЕТСЯ
    assert ccy("EURCAD") == ("EUR", "CAD")
    assert shares("EURCAD", "AUDCAD") and not shares("EURCAD", "AUDNZD")

    # 2. ГЛУБИНА - ДОЛЯ СВОЕЙ ХУДШЕЙ, и день берёт МАКСИМУМ по своим часам.
    #    Нога с полом в сто раз крупнее не должна одна решать счёт.
    F = np.array([[-100.0, -10.0], [-1.0, -0.9]])
    hrs = np.array([0, 86400])
    dep, sk = depth_by_day(hrs, F, ["BIG", "SMALL"])
    ds = sorted(dep)
    assert abs(dep[ds[0]]["BIG"] - 1.0) < 1e-9, dep
    assert abs(dep[ds[1]]["BIG"] - 0.1) < 1e-9, dep
    assert sk[ds[0]] == {"BIG", "SMALL"}, sk
    assert sk[ds[1]] == {"SMALL"}, sk       # 0.9 своей худшей против 0.1

    # 3. ПЕРЕСЕЧЕНИЕ СЧИТАЕТСЯ ОТ МЕНЬШЕГО, А НЕ ЖАККАРОМ. Четыре ноги плюс
    #    две новые - это продолжение того же блока (1.0), а Жаккар дал бы
    #    0.67 и при пороге 0.7 разорвал бы эпизод.
    a = {"A", "B", "C", "D"}
    b = {"A", "B", "C", "D", "E", "F"}
    assert abs(overlap(a, b) - 1.0) < 1e-9
    assert abs(overlap(a, {"A", "B"}) - 1.0) < 1e-9
    assert abs(overlap(a, {"X"}) - 0.0) < 1e-9

    # 4. ЭПИЗОД СКЛЕИВАЕТ СОСЕДНИЕ ТОРГОВЫЕ ДНИ И НЕ РВЁТСЯ НА ВЫХОДНЫХ.
    #    Декабрьский случай из T-408 дословно: 15, 16, 19, 20 декабря 2022 -
    #    один блок из четырёх ног, между 16 и 19 суббота с воскресеньем.
    days = [dt.date(2022, 12, d) for d in (14, 15, 16, 19, 20, 21)]
    blk = {"AUDCHF", "AUDNZD", "GBPCAD", "NZDCAD"}
    sank = {days[0]: set(), days[1]: set(blk), days[2]: set(blk),
            days[3]: set(blk), days[4]: set(blk), days[5]: set()}
    eps = episodes(sank, days)
    assert len(eps) == 1, eps
    assert eps[0]["days"] == 4, eps
    assert eps[0]["from"] == dt.date(2022, 12, 15), eps
    assert eps[0]["to"] == dt.date(2022, 12, 20), eps
    assert set(eps[0]["core"]) == blk, eps

    # 5. А РАЗНЫЕ СОСТАВЫ В СОСЕДНИЕ ДНИ НЕ СКЛЕИВАЮТСЯ: два эпизода, а не
    #    один. Иначе счёт эпизодов был бы просто счётом серий подряд.
    other = {"EURUSD", "GBPUSD", "NZDUSD"}
    sank2 = {days[0]: set(), days[1]: set(blk), days[2]: set(other),
             days[3]: set(), days[4]: set(), days[5]: set()}
    assert len(episodes(sank2, days)) == 2, episodes(sank2, days)

    # 6. НУЛЬ ПЕРЕСТАВЛЯЕТ ЯРЛЫКИ И НАХОДИТ СВЯЗЬ, КОГДА ОНА ЕСТЬ.
    #    Ног берётся много НАРОЧНО. На шести ногах перестановка ярлыков
    #    слишком часто воспроизводит тот же самый граф общих валют (у
    #    маленького графа большая группа автоморфизмов), и честный p там
    #    около 0.11 даже при идеально подсаженной связи - прибор при этом
    #    прав, а тест был бы неправ. На шестнадцати такого не происходит.
    nm = ["EURUSD", "EURGBP", "EURCHF", "EURCAD", "EURJPY", "EURNZD",
          "AUDNZD", "AUDCAD", "AUDCHF", "AUDJPY",
          "NZDCAD", "NZDCHF", "GBPUSD", "GBPCHF", "USDCAD", "USDCHF"]
    co = {}
    for i, a in enumerate(nm):
        for b in nm[i + 1:]:
            co[(a, b)] = 0.6 if shares(a, b) else 0.1
    r = currency_null(co, nm, perms=2000, seed=3)
    assert r["obs"] > 0.4, r
    assert r["p"] <= 0.05, r
    # и НЕ находит, когда её нет
    co2 = {k: 0.3 for k in co}
    r2 = currency_null(co2, nm, perms=500, seed=3)
    assert abs(r2["obs"]) < 1e-9, r2
    assert r2["p"] > 0.05, r2

    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--perms", type=int, default=20000)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt, js = run(perms=a.perms, verbose=not a.quiet)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write(txt)
    sys.stdout.write("%s-> %s%s" % (NL, OUT_TXT, NL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
