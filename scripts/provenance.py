# -*- coding: utf-8 -*-
"""Происхождение числа: профиль, число исходных единиц, окно - в шапке КАЖДОГО отчёта.

ЗАЧЕМ (требование оператора 12.09: «такие ошибки недопустимы, они врут и задают неверное
направление работе»). За один день трижды сломалось не вычисление, а СООТВЕТСТВИЕ между
тем, что прибор думал измеряет, и тем, что реально попало в прогон:

* марафон считался с нулевым спредом, потому что профиль менял флаги, а пад едет полем
  конфига - центовая карточка вышла бит в бит равной robo;
* альфовые карточки лежат под историческим префиксом T215_REALMONEY, и поиск по имени
  профиля находил ноль - это читалось как «прогонов нет»;
* `dr.rows(sym)` брал каталог по модульному умолчанию: планки были центовые, старты
  робовские (1 141 вместо 163), и вердикт отбора вышел посчитанным на смеси.

Каждый раз признак лежал на виду и стоил бы секунды: НЕ ТО ЧИСЛО ИСХОДНЫХ ЕДИНИЦ. Поэтому
здесь общая шапка: отчёт обязан сказать, на каком профиле он построен, сколько единиц
прочитал и какое окно закрывает. Проверка (`--check`) красит любой свежий вывод FINDINGS,
который ссылается на отчёт без такой шапки: непроверяемое происхождение и есть та самая
ошибка, которая врёт молча.

    from provenance import stamp
    L.append(stamp(profile="cent", units={"стартов": 163, "ног": 12},
                   window="2022-06..2026-07"))

    python -X utf8 scripts/provenance.py --check
    python -X utf8 scripts/provenance.py --self-test
"""
import argparse
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = "ПРОИСХОЖДЕНИЕ:"
#: сколько первых строк отчёта считаются шапкой
HEAD_LINES = 8


def stamp(profile: str = "", units: dict = None, window: str = "",
          source: str = "") -> str:
    """Строка происхождения для шапки отчёта. Ставится ВСЕГДА, даже когда кажется лишней."""
    bits = []
    if profile:
        bits.append("профиль %s" % profile)
    for k, v in sorted((units or {}).items()):
        bits.append("%s %s" % (k, v))
    if window:
        bits.append("окно %s" % window)
    if source:
        bits.append("источник %s" % source)
    return "%s %s" % (MARK, "; ".join(bits) if bits else "НЕ НАЗВАНО")


def has_stamp(path: str) -> bool:
    """Есть ли в шапке отчёта строка происхождения."""
    try:
        with io.open(path, encoding="utf-8", errors="replace") as f:
            for i, ln in enumerate(f):
                if i >= HEAD_LINES:
                    break
                if MARK in ln:
                    return True
    except OSError:
        return False
    return False


def fresh_findings(path: str = None) -> list:
    """[(заголовок вывода, [пути отчётов])] по свежей очереди FINDINGS."""
    path = path or os.path.join(ROOT, "docs", "FINDINGS.md")
    txt = io.open(path, encoding="utf-8", errors="replace").read()
    i = txt.find("## СВЕЖИЕ ВЫВОДЫ")
    if i < 0:
        return []
    j = txt.find("## ВЫВОДЫ СМЕН", i)
    body = txt[i:j if j > 0 else len(txt)]
    out = []
    for block in re.split(r"\n(?=\* \*\*)", body):
        if not block.strip().startswith("* **"):
            continue
        head = " ".join(block.split())[:110]
        refs = re.findall(r"`(docs/reports/[^`]+?\.txt)`", block)
        out.append((head, sorted(set(refs))))
    return out


def check(path: str = None) -> list:
    """Претензии: свежий вывод ссылается на отчёт без шапки происхождения."""
    problems = []
    for head, refs in fresh_findings(path):
        for r in refs:
            full = os.path.join(ROOT, r.replace("/", os.sep))
            if not os.path.exists(full):
                problems.append("отчёта нет: %s (вывод: %s)" % (r, head[:70]))
            elif not has_stamp(full):
                problems.append("нет шапки происхождения: %s (вывод: %s)" % (r, head[:70]))
    return problems


def render(problems: list, total: int) -> str:
    L = ["ПРОИСХОЖДЕНИЕ ЧИСЕЛ В СВЕЖИХ ВЫВОДАХ (T-279)",
         "проверено выводов: %d, претензий: %d" % (total, len(problems)), ""]
    if not problems:
        L.append("все отчёты, на которые ссылаются свежие выводы, называют своё происхождение")
    else:
        for p in problems:
            L.append("  " + p)
        L += ["",
              "ЧТО ДЕЛАТЬ: добавить в шапку отчёта provenance.stamp(profile=, units=,",
              "window=). Непроверяемое происхождение - это не мелочь оформления: за один",
              "день 12.09 трижды числа приходили из другого мира, чем заявлено, и признаком",
              "каждый раз было НЕ ТО ЧИСЛО ИСХОДНЫХ ЕДИНИЦ."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    s = stamp(profile="cent", units={"стартов": 163, "ног": 12}, window="2022-06..2026-07")
    assert s.startswith(MARK) and "профиль cent" in s and "стартов 163" in s, s
    assert "окно 2022-06..2026-07" in s
    assert stamp().endswith("НЕ НАЗВАНО"), stamp()
    d = tempfile.mkdtemp()
    good = os.path.join(d, "good.txt")
    io.open(good, "w", encoding="utf-8").write("ЗАГОЛОВОК" + chr(10) + s + chr(10) + "тело")
    bad = os.path.join(d, "bad.txt")
    io.open(bad, "w", encoding="utf-8").write("ЗАГОЛОВОК" + chr(10) + "тело" + chr(10))
    assert has_stamp(good) and not has_stamp(bad)
    # ШАПКА - ЭТО ПЕРВЫЕ СТРОКИ: штамп в подвале не считается
    deep = os.path.join(d, "deep.txt")
    io.open(deep, "w", encoding="utf-8").write(chr(10).join(["x"] * 40 + [s]))
    assert not has_stamp(deep), "штамп в подвале не должен проходить за шапку"
    assert not has_stamp(os.path.join(d, "нет-такого.txt"))
    # РАЗБОР FINDINGS: берётся только свежая очередь, ссылки вынимаются из бэктиков
    f = os.path.join(d, "F.md")
    io.open(f, "w", encoding="utf-8", newline=chr(10)).write(chr(10).join([
        "# шапка", "", "## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ (новые сверху)", "",
        "* **ВЫВОД ОДИН** (12.09; отчёт `docs/reports/good.txt`).", "",
        "* **ВЫВОД ДВА** (12.09; `docs/reports/bad.txt` и `docs/reports/нет.txt`).", "",
        "## ВЫВОДЫ СМЕНЫ 11.09", "", "* **СТАРЫЙ** (`docs/reports/old.txt`).", ""]))
    got = fresh_findings(f)
    assert len(got) == 2, got
    assert got[0][1] == ["docs/reports/good.txt"], got[0]
    assert len(got[1][1]) == 2, got[1]
    assert all("old.txt" not in r for _h, rs in got for r in rs), "старый раздел не берём"
    print("самопроверка provenance: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    problems = check()
    total = len(fresh_findings())
    print(render(problems, total), end="")
    return 1 if (problems and a.check) else 0


if __name__ == "__main__":
    sys.exit(main())
