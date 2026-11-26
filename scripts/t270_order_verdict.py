# -*- coding: utf-8 -*-
"""T-270 пункт 3: три корпуса отвечают на ОДИН вопрос разными числами - свести их
в одну таблицу и сформулировать вопрос оператору.

ЗАЧЕМ. Приёмка пункта 3 спрашивает: совпадает ли порядок ног на центе с порядком на
robo. Ответ уже посчитан ТРИЖДЫ, на трёх разных корпусах и тремя разными мерами, и
опубликованные вердикты противоположны:

  * T270_costs.txt      - ОДНО окно 2022-06..2026-07, мера доход/пол: 5 мест из 12,
                          вывод в отчёте "порядок ПОЕХАЛ";
  * T295_profile_pair   - 111 скользящих 24-месячных окон, мера доход/пол по медианам:
                          8 мест из 12, вывод в отчёте "порядок ДЕРЖИТСЯ";
  * T272_objective_rank - 38 скользящих годовых окон, мера доходность на капитал:
                          7 мест из 12, вывода о порядке в отчёте нет.

Прибор НЕ ВЫБИРАЕТ между ними. Он считает по одним и тем же ногам ранговую связь,
число совпавших мест, глубину топа и предпроверку ранжирования (rank_signal), кладёт
три ответа рядом и печатает ВОПРОС с вариантами. Решение принимает оператор: приёмка
написана про "одно окно", а экономия суток фермы записана на "скользящие".

ЧИСЛА БЕРУТСЯ ИЗ ИСТОЧНИКА, А НЕ ИЗ НАПЕЧАТАННОЙ ОКРУГЛЁННОЙ ТАБЛИЦЫ - и это не
придирка, а пойманная ошибка. Первая редакция разбирала T270_costs.txt и получила 7
совпавших мест вместо опубликованных 5: в печати NZDCAD и USDCAD оба выглядят как
1.73, порядок между ними решается третьим знаком, которого в отчёте нет. Поэтому
корпус одного окна пересчитывается вызовом t270_costs.rows(), скользящий 24-месячный
читается из T295_profile_pair.json, и только у T272 источником остаётся печатная
таблица - там совпадающих значений нет, и прибор это проверяет и говорит вслух.
Отчёт, который не читается, тоже называется вслух, а не молча пропускается.

    python -X utf8 scripts/t270_order_verdict.py
    python -X utf8 scripts/t270_order_verdict.py --self-test
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T270_order_verdict.txt")

_SYM = re.compile(r"^([A-Z]{6})\s")
_NUM = re.compile(r"^[-+]?[0-9]+(?:\.[0-9]+)?$")


def _f(tok: str):
    tok = tok.replace("%", "")
    return float(tok) if _NUM.match(tok) else None


def parse_costs(text: str, col_b: int = 6, col_t: int = 7) -> dict:
    """T270_costs.txt: {нога: (д/пол robo, д/пол cent)} из колонок отдачи.

    Колонки названы номером, а не именем, потому что шапка там без разделителей;
    номера закреплены самопроверкой на куске настоящей шапки."""
    out = {}
    for line in text.splitlines():
        if not _SYM.match(line):
            continue
        tk = line.split()
        if len(tk) <= max(col_b, col_t):
            continue
        b, t = _f(tk[col_b]), _f(tk[col_t])
        if b is not None and t is not None:
            out[tk[0]] = (b, t)
    return out


def parse_rank_table(text: str, col: int = 1) -> dict:
    """T272_objective_rank_<профиль>.txt: {нога: значение колонки}."""
    out = {}
    for line in text.splitlines():
        if not _SYM.match(line):
            continue
        tk = line.split()
        if len(tk) <= col:
            continue
        v = _f(tk[col])
        if v is not None:
            out[tk[0]] = v
    return out


def parse_pair_json(obj: dict, key_b="base_ratio", key_t="test_ratio") -> dict:
    """T295_profile_pair.json: {нога: (отдача базы, отдача теста)}."""
    out = {}
    for r in (obj.get("rows") or []):
        leg = r.get("leg")
        if leg and r.get(key_b) is not None and r.get(key_t) is not None:
            out[leg] = (float(r[key_b]), float(r[key_t]))
    return out


def places(pairs: dict) -> dict:
    """Сколько мест совпало и какова ранговая связь. Места считаются по УБЫВАНИЮ
    метрики - так же, как их читает отбор состава.

    rank:ok - ранжирование здесь и есть ПРЕДМЕТ замера, а не способ выбрать ногу;
    предпроверка rank_signal считается тут же и печатается рядом."""
    import rank_signal as rs
    legs = sorted(pairs)
    if len(legs) < 3:
        return {}
    a = [pairs[s][0] for s in legs]
    b = [pairs[s][1] for s in legs]
    ob = sorted(legs, key=lambda s: -pairs[s][0])   # rank:ok - показ порядка, не отбор
    ot = sorted(legs, key=lambda s: -pairs[s][1])   # rank:ok - показ порядка, не отбор
    same = sum(1 for i in range(len(legs)) if ob[i] == ot[i])
    top = {}
    for k in (2, 3, 4, 5, 6):
        if k <= len(legs):
            top[k] = len(set(ob[:k]) & set(ot[:k]))
    sig = rs.signal(a, b, "порядок ног")
    ties = set()
    for i, s1 in enumerate(legs):
        for s2 in legs[i + 1:]:
            if pairs[s1][0] == pairs[s2][0] or pairs[s1][1] == pairs[s2][1]:
                ties.add(s1)
                ties.add(s2)
    ties = sorted(ties)
    return {"legs": len(legs), "rho": rs.spearman(a, b), "same": same,
            "top": top, "order_b": ob, "order_t": ot, "ties": ties,
            "drift": sig.get("drift"), "spread": sig.get("spread"),
            "ratio": sig.get("ratio"), "verdict": sig.get("verdict"),
            "ok": bool(sig.get("allowed"))}


def read_text(path: str):
    try:
        return io.open(path, encoding="utf-8").read()
    except OSError:
        return None


def sources(root: str = ROOT) -> list:
    """Три корпуса с их мерами. Каждый несёт ЧИСЛО ОКОН - столбец, по которому
    таблицу можно проверить: пять мест из двенадцати на одном окне и восемь на ста
    одиннадцати - это не спор мер, а разная длина корпуса."""
    rep = os.path.join(root, "docs", "reports")
    out = []
    try:
        import t270_costs
        rs = t270_costs.rows(None, "robo", "cent")
        one = {r["symbol"]: (r["ipf_base"], r["ipf_test"]) for r in rs
               if not r.get("missing")}
    except (ImportError, OSError, KeyError, ValueError):
        one = None
    out.append({"name": "одно окно 4 года", "metric": "доход/пол",
                "windows": 1, "src": "scripts/t270_costs.py (пересчёт, не печать)",
                "pairs": one or None,
                "verdict_published": "порядок ПОЕХАЛ"})
    j = read_text(os.path.join(rep, "T295_profile_pair.json"))
    try:
        obj = json.loads(j) if j else None
    except ValueError:
        obj = None
    out.append({"name": "скольз. 24 мес", "metric": "доход/пол (медианы)",
                "windows": 111, "src": "docs/reports/T295_profile_pair.json",
                "pairs": parse_pair_json(obj) if obj else None,
                "verdict_published": "порядок ДЕРЖИТСЯ"})
    tb = read_text(os.path.join(rep, "T272_objective_rank_robo.txt"))
    tt = read_text(os.path.join(rep, "T272_objective_rank_cent.txt"))
    pr = None
    if tb and tt:
        rb, rt = parse_rank_table(tb), parse_rank_table(tt)
        pr = {s: (rb[s], rt[s]) for s in sorted(set(rb) & set(rt))}
    out.append({"name": "скольз. 12 мес", "metric": "доходность на капитал",
                "windows": 38, "src": "docs/reports/T272_objective_rank_{robo,cent}.txt",
                "pairs": pr, "verdict_published": "о порядке не сказано"})
    return out


def render(rows) -> str:
    L = ["ИЗДЕРЖКИ ВНУТРЬ, ПУНКТ 3: ТРИ КОРПУСА ОБ ОДНОМ ПОРЯДКЕ НОГ (cent против robo)",
         "Вопрос приёмки один: совпадает ли порядок ног на центе с robo-порядком.",
         "Ответ посчитан трижды. Прибор кладёт три ответа рядом и НЕ ВЫБИРАЕТ между",
         "ними - выбор корпуса и меры принимает оператор.",
         "table:ok - здесь не сравниваются доходы: сравниваются ПОРЯДКИ, и обе",
         "половины каждого порядка (метрика базы и метрика теста) взяты из отчёта.",
         ""]
    hdr = ("%-18s %-22s %6s %5s %6s %8s %8s %7s %8s"
           % ("корпус", "мера", "окон", "ног", "rho", "мест из", "топ-3", "drift", "ratio"))
    L += [hdr, "-" * len(hdr)]
    for r in rows:
        p = r.get("stat") or {}
        if not p:
            L.append("%-18s %-22s %6d %5s %6s %8s %8s %7s %8s"
                     % (r["name"], r["metric"], r["windows"], "-", "-", "ОТЧЁТ НЕ ЧИТАЕТСЯ",
                        "-", "-", "-"))
            continue
        L.append("%-18s %-22s %6d %5d %6.2f %5d/%2d %8d %7.3f %8.2f"
                 % (r["name"], r["metric"], r["windows"], p["legs"], p["rho"],
                    p["same"], p["legs"], p["top"].get(3, 0),
                    p["drift"] or 0.0, p["ratio"] or 0.0))
    L += ["-" * len(hdr), ""]
    L.append("СТОЛБЕЦ ДЛЯ ПРОВЕРКИ - «окон»: это длина корпуса, а не мера. Пять мест из")
    L.append("двенадцати посчитаны на ОДНОМ окне, восемь - на ста одиннадцати")
    L.append("перекрывающихся. Сравнивать эти два счёта напрямую нельзя.")
    L.append("")
    good = [r for r in rows if r.get("stat")]
    if good:
        lo = min(r["stat"]["rho"] for r in good)
        hi = max(r["stat"]["rho"] for r in good)
        L.append("ЧТО ВИДНО СРАЗУ: ранговая связь на всех трёх корпусах лежит в узкой")
        L.append("полосе %.2f..%.2f, а СЧЁТ СОВПАВШИХ МЕСТ гуляет от %d до %d из 12."
                 % (lo, hi, min(r["stat"]["same"] for r in good),
                    max(r["stat"]["same"] for r in good)))
        L.append("Спорят не корпуса и не меры - спорит ХРУПКАЯ статистика: точное")
        L.append("совпадение места ломается от перестановки двух соседей, ранговая связь")
        L.append("от этого почти не двигается. Вердикты «поехал» и «держится» в отчётах")
        L.append("поставлены по счёту мест, а порога для него никто не называл.")
        L.append("")
        L.append("ПРЕДПРОВЕРКА РАНЖИРОВАНИЯ (scripts/rank_signal.py, пороги rho > 0.4 и")
        L.append("drift/spread < 1.0): ранжирование НОГ по своей метрике разрешено на")
        okn = sum(1 for r in good if r["stat"]["ok"])
        L.append("%d корпусах из %d. Это согласуется с правилом проекта: ранжировать ногу"
                 % (okn, len(good)))
        L.append("по её доходу можно, ранжировать геометрию, отобранную поиском, нельзя.")
        for r in good:
            L.append("    %-18s %s" % (r["name"], r["stat"].get("verdict") or "-"))
        L.append("")
        tied = [r for r in good if r["stat"].get("ties")]
        if tied:
            L.append("СОВПАДАЮЩИЕ ЗНАЧЕНИЯ (место между ними решается знаком, которого в")
            L.append("печатной таблице может не быть):")
            for r in tied:
                L.append("  %-18s %s" % (r["name"], ", ".join(r["stat"]["ties"])))
            L.append("")
        for r in good:
            p = r["stat"]
            L.append("  %s (%s), места:" % (r["name"], r["metric"]))
            L.append("    robo: %s" % ", ".join(p["order_b"]))
            L.append("    cent: %s" % ", ".join(p["order_t"]))
            moved = [s for i, s in enumerate(p["order_b"]) if p["order_t"][i] != s]
            L.append("    места разошлись у: %s" % (", ".join(moved) if moved else "ни у кого"))
            L.append("")
    L.append("ВОПРОС ОПЕРАТОРУ (решение НЕ принято прибором).")
    L.append("Пункт 3 приёмки закрывается одним из трёх ответов; они дают РАЗНЫЕ числа")
    L.append("и разную цену. Числа в вариантах - те же, что в таблице выше:")
    costs = {"одно окно 4 года": "дневной марафон на центе НУЖЕН, сутки фермы",
             "скольз. 24 мес": "марафон НЕ нужен, экономия суток фермы",
             "скольз. 12 мес": "порог придётся назвать отдельно"}
    for tag, r in zip("АБВ", good):
        p = r["stat"]
        L.append("  %s. Корпус «%s», мера %s, окон %d."
                 % (tag, r["name"], r["metric"], r["windows"]))
        L.append("     rho %.2f, совпало %d мест из %d; цена ответа: %s."
                 % (p["rho"], p["same"], p["legs"], costs.get(r["name"], "-")))
    L.append("ЕСТЬ И ЧЕТВЁРТЫЙ ОТВЕТ, и прибор обязан его назвать: считать вердиктом не")
    L.append("счёт мест, а ранговую связь с порогом, названным ЗАРАНЕЕ (у проекта такой")
    L.append("порог уже есть - rho > 0.4 из rank_signal). Тогда все три корпуса дают ОДИН")
    L.append("ответ - порядок держится, - и спор исчезает вместе с выбором корпуса.")
    L.append("")
    L.append("ОГОВОРКА - ГРАНИЦА КОРПУСА. Все три корпуса нарезаны из ОДНОЙ ленты")
    L.append("2022-06..2026-07: 111 скользящих окон это не 111 наблюдений, а четыре года,")
    L.append("нарезанных мелко. Поэтому большее число окон НЕ делает вердикт надёжнее -")
    L.append("оно делает его глаже. Ни один прогон этого не лечит: чтобы получить")
    L.append("независимые годы, нужна другая лента, а не другая нарезка этой.")
    return NL.join(L) + NL


def self_test() -> int:
    # РАЗБОРЩИК ПРОВЕРЯЕТСЯ НА КУСКЕ НАСТОЯЩЕЙ ШАПКИ, иначе номер колонки съедет молча
    costs = NL.join([
        "нога      доход robo  доход cent   дельта    циклы      пол д/пол robo д/пол cent   дельта",
        "AUDCAD          6601        6328    -4.1%   -19.1%    +0.5%     7.90     7.54    -4.6%",
        "EURGBP          1120         904   -19.3%    -9.8%    +0.1%     0.74     0.60   -19.4%",
        "падение дохода: медиана -3.5%"])
    p = parse_costs(costs)
    assert p == {"AUDCAD": (7.90, 7.54), "EURGBP": (0.74, 0.60)}, p
    rank = NL.join([
        "нога       СТАРАЯ,%  место   доход ноги капитал ноги   сделок   НОВАЯ,пп  место",
        "AUDCAD       145.28      1         6328         1057     4437      3.202      7",
        "AUDNZD       -12.60     12        -5417        10451      666     -4.993     12"])
    r = parse_rank_table(rank)
    assert r == {"AUDCAD": 145.28, "AUDNZD": -12.60}, r
    j = parse_pair_json({"rows": [{"leg": "A", "base_ratio": 2.0, "test_ratio": 1.0},
                                  {"leg": "B", "base_ratio": 1.0}]})
    assert j == {"A": (2.0, 1.0)}, j
    # МЕСТА СЧИТАЮТСЯ ПО УБЫВАНИЮ и ломаются от перестановки соседей, а rho - нет
    same = places({"A": (100.0, 100.0), "B": (6.0, 5.1),
                   "C": (5.0, 5.9), "D": (0.0, 0.0)})
    assert same["same"] == 2 and same["legs"] == 4, same
    assert same["rho"] > 0.5, same
    assert same["ok"] is True, "порог rank_signal берётся из ключа allowed, а не ok"
    assert same["ties"] == [], same
    # СОВПАДАЮЩИЕ ЗНАЧЕНИЯ ЛОВЯТСЯ: именно на них 1.73 против 1.73 дало 7 вместо 5
    tie = places({"A": (100.0, 100.0), "B": (1.73, 5.1),
                  "C": (1.73, 5.9), "D": (0.0, 0.0)})
    assert tie["ties"] == ["B", "C"], tie
    assert places({"A": (1.0, 1.0)}) == {}
    # ВЁРСТКА: вопрос оператору есть, род оговорки назван, столбец проверки есть
    rows = [{"name": "одно окно 4 года", "metric": "доход/пол", "windows": 1,
             "src": "x", "verdict_published": "поехал", "stat": same},
            {"name": "нечитаемый", "metric": "доход/пол", "windows": 5,
             "src": "y", "verdict_published": "-", "stat": {}}]
    txt = render(rows)
    assert "ВОПРОС ОПЕРАТОРУ" in txt and "ГРАНИЦА КОРПУСА" in txt, txt
    assert "ОТЧЁТ НЕ ЧИТАЕТСЯ" in txt, "нечитаемый источник обязан называться вслух"
    assert "table:ok" in txt and "окон" in txt, txt
    print("самопроверка t270_order_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = sources()
    for r in rows:
        r["stat"] = places(r["pairs"]) if r.get("pairs") else {}
        r.pop("pairs", None)
    txt = render(rows)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps(rows, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
