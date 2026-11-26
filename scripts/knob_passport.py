# -*- coding: utf-8 -*-
"""T-428: ПАСПОРТ РУЧКИ - ЧТО ПРО НЕЁ ИЗВЕСТНО, ОДНОЙ КОМАНДОЙ.

ОТКУДА ЗАДАЧА. Поправка оператора 23.09: "ADX и свечной фильтр мы
протестировали и они показали свою несостоятельность. А вот то, что это
уплыло в архив и теперь никто этого не помнит - плохо, потому что мы можем
заново начать крутить то, что уже себя дискредитировало".

ЧТО ЗДЕСЬ СОБИРАЕТСЯ В ОДНО. Про каждую ручку конфига есть три разных
источника, и до сих пор их никто не складывал:

  ПЕРЕПИСЬ (T-427)  - варьировал ли её корпус хоть раз: сколько разных
                      значений на 169 тысяч карточек и в скольких кампаниях
                      она вообще шевелилась;
  СЛОВАРЬ (T-321)   - рукописный смысл, единица, ловушка, синонимы;
  ВЫВОДЫ (T-323)    - что измерено, включая АРХИВ - тот самый, до которого
                      поиск не доставал до 23.09.

ВЕРДИКТ - ЧЕТВЁРТЫЙ СЛОЙ И ОН РУКОПИСНЫЙ. Автоматически отличить "измерено
и работает" от "измерено и дискредитировано" по тексту нельзя: обе записи
выглядят одинаково. Поэтому вердикт пишется руками в docs/fields.yaml и
ОБЯЗАН нести номер задачи и путь к улике - иначе он такое же "помню, что
где-то мерили", от которого всё и началось.

ЧТО ПРИБОР НАХОДИТ САМ - ПРОТИВОРЕЧИЯ. Вердикт "не проверялось" у ручки,
которую перепись видела шевелящейся в кампаниях, - ошибка одного из двух
источников, и её видно без чтения.

ЗАПУСК:
    python -X utf8 scripts/knob_passport.py --self-test
    python -X utf8 scripts/knob_passport.py --check      # для preflight
    python -X utf8 scripts/knob_passport.py --about min_time_step
    python -X utf8 scripts/knob_passport.py              # отчёт
"""
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись знания о ручках, не вердикт рук.
# netprofit:ok - о доходе не судит вовсе.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FIELDS = os.path.join(ROOT, "docs", "fields.yaml")
CENSUS = os.path.join(ROOT, "docs", "reports", "T427_knob_census.json")
TASKS = os.path.join(ROOT, "docs", "tasks.yaml")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T428_knob_passport.txt")

#: Три рода вердикта и ровно три. "Измерено" без знака бесполезно: вся
#: задача выросла из того, что отрицательный результат забылся.
KINDS = ("измерено", "дискредитировано", "не проверялось")


def verdict_problems(name, v, moved_in_catalogs=None, root=ROOT):
    """Что не так с вердиктом ручки. Пустой список - всё в порядке.

    Требования наложены НЕ из аккуратности: вердикт без задачи и улики -
    это ровно то "где-то мерили", ради которого задача и заведена.
    """
    out = []
    if not isinstance(v, dict):
        return ["%s: вердикт не словарь" % name]
    kind = v.get("род")
    if kind not in KINDS:
        out.append("%s: род «%s» не из трёх (%s)"
                   % (name, kind, ", ".join(KINDS)))
    if kind in ("измерено", "дискредитировано"):
        if not v.get("задача"):
            out.append("%s: вердикт «%s» без номера задачи" % (name, kind))
        ev = v.get("улика")
        if not ev:
            out.append("%s: вердикт «%s» без пути к улике" % (name, kind))
        elif not os.path.exists(os.path.join(root, ev)):
            out.append("%s: улика не найдена: %s" % (name, ev))
    if kind == "не проверялось" and moved_in_catalogs:
        out.append("%s: ПРОТИВОРЕЧИЕ - вердикт «не проверялось», а перепись "
                   "видела её в %d кампаниях" % (name, moved_in_catalogs))
    return out


def load_fields(path=FIELDS):
    import yaml
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    return d.get("поля") or {}


def load_census(path=CENSUS):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return {r["field"]: r for r in (d.get("rows") or [])}


def findings_text():
    import findings
    with open(findings.FINDINGS, encoding="utf-8") as f:
        return f.read()


def evidence(name, entry, text=None):
    """Строки выводов (свежих и архивных), называющие эту ручку.

    Ищется и по имени поля, и по СИНОНИМАМ словаря: в прозе ручку зовут
    "свечной фильтр", а не candles_for_open_first_order, и поиск по одному
    лишь имени поля честно вернул бы ноль там, где знание есть.

    ЗОВЁТСЯ ИМЕННО about(), а не entries_anywhere(): второй принимает ТЕКСТ
    файла, а не запрос, и молча отдаёт пусто, если подсунуть ему слово.
    Ровно так прибор и соврал при первом запуске 23.09 - "выводов нет" у
    ручки, про которую их пять.
    """
    import findings
    txt = text if text is not None else findings_text()
    out = []
    seen = set()
    for k in [name] + list((entry or {}).get("синонимы") or []):
        # КОРОТКОЕ ИМЯ НЕ ИЩЕТСЯ: поиск по подстроке, и "tp", "step", "mult"
        # находят себя в каждом втором предложении прозы. Счёт улик тогда
        # показывает 57 записей про "step" и превращает список "читать
        # целиком" в шум. Специфичным считается имя с подчёркиванием или
        # длиннее семи букв - ровно так выглядят поля конфига.
        k = str(k)
        if "_" not in k and len(k) < 8:
            continue
        try:
            lines = findings.about(txt, k)
        except Exception:                                    # noqa: BLE001
            continue
        for ln in lines:
            # ПЕРВАЯ СТРОКА - ВСЕГДА ШАПКА СЧЁТА («имя»: N записей), она
            # приходит и при нуле. Считать её находкой значило бы объявить
            # знание там, где его нет, - ровно наоборот задаче.
            s = str(ln)
            if s.startswith("«"):
                continue
            key = " ".join(s.split())[:120]
            if key and key not in seen:
                seen.add(key)
                out.append(s)
    return out


def _selftest() -> int:
    import tempfile

    # 1. ВЕРДИКТ БЕЗ ЗАДАЧИ И УЛИКИ - НЕ ВЕРДИКТ. Это вся суть задачи: без
    #    ссылки он неотличим от "помню, что где-то мерили".
    p = verdict_problems("x", {"род": "измерено"})
    assert any("без номера задачи" in s for s in p), p
    assert any("без пути к улике" in s for s in p), p

    # 2. РОД ТОЛЬКО ИЗ ТРЁХ. Свободный текст вернул бы нас к прозе.
    assert any("не из трёх" in s for s in
               verdict_problems("x", {"род": "вроде работает"}))

    # 3. "НЕ ПРОВЕРЯЛОСЬ" ПРИ ШЕВЕЛЕНИИ В КАМПАНИЯХ - ПРОТИВОРЕЧИЕ, и его
    #    прибор обязан находить сам: это единственная проверка, которую не
    #    сделает человек, читая файл глазами.
    p3 = verdict_problems("x", {"род": "не проверялось"}, moved_in_catalogs=7)
    assert any("ПРОТИВОРЕЧИЕ" in s for s in p3), p3
    assert verdict_problems("x", {"род": "не проверялось"},
                            moved_in_catalogs=0) == []

    # 4. НЕСУЩЕСТВУЮЩАЯ УЛИКА ЛОВИТСЯ. Путь, который никуда не ведёт, хуже
    #    отсутствия пути: он выглядит проверенным.
    with tempfile.TemporaryDirectory() as tmp:
        ok = os.path.join(tmp, "e.md")
        open(ok, "w", encoding="utf-8").write("x")
        good = {"род": "измерено", "задача": "T-1", "улика": "e.md"}
        assert verdict_problems("x", good, root=tmp) == []
        bad = dict(good, улика="нет.md")
        assert any("улика не найдена" in s
                   for s in verdict_problems("x", bad, root=tmp))

    # 5. НЕ СЛОВАРЬ - НЕ ПАДАЕМ, А ГОВОРИМ.
    assert verdict_problems("x", "измерено")

    # 6. ПОИСК ВЫВОДОВ ЗОВЁТ ТУ ФУНКЦИЮ, КОТОРАЯ ПРИНИМАЕТ ЗАПРОС. Первый
    #    запуск 23.09 звал entries_anywhere(), а она ждёт ТЕКСТ файла, и
    #    прибор молча отвечал "выводов нет" про ручку, у которой их пять.
    txt = "\n".join([
        "## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ",
        "* **ДРОССЕЛЬ ПО ВРЕМЕНИ min_time_step ЗАКРЫТ** (06.09, `T-169`).",
        "  числа тут",
        ""])
    assert evidence("min_time_step", {}, txt)
    assert not evidence("такой_ручки_нет_совсем", {}, txt)

    # 7. КОРОТКОЕ ИМЯ НЕ ИЩЕТСЯ ВОВСЕ. Поиск идёт по подстроке, и "tp" или
    #    "step" находят себя в каждом втором предложении: первый прогон дал
    #    57 "записей" про step и 47 про tp, и список "читать целиком" стал
    #    шумом. Имя поля конфига либо с подчёркиванием, либо длинное.
    noisy = "\n".join([
        "## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ",
        "* **ШАГ ЛЕСТНИЦЫ И ТЕЙК** (01.01, `T-1`). step и tp тут просто слова.",
        "  числа тут",
        ""])
    assert not evidence("tp", {}, noisy)
    assert not evidence("step", {}, noisy)
    assert not evidence("mult", {}, noisy)
    # ...а длинное имя поля через тот же фильтр проходит и ищется как прежде.
    assert evidence("min_time_step", {}, txt)

    print("knob_passport: 7 самопроверок пройдено")
    return 0


def rows(with_evidence=False):
    flds = load_fields()
    cen = load_census()
    names = sorted(set(cen) | set(flds))
    # ТЕКСТ ВЫВОДОВ ЧИТАЕТСЯ ОДИН РАЗ НА ВЕСЬ ПРОХОД: иначе 223 ручки
    # разбирают один и тот же файл 223 раза, и отчёт становится дороже
    # прогона, ради которого его смотрят.
    txt = findings_text() if with_evidence else None
    out = []
    for n in names:
        c = cen.get(n) or {}
        e = flds.get(n) or {}
        v = e.get("вердикт")
        out.append({
            "field": n,
            "distinct": c.get("distinct"),
            "moved": c.get("moved_in_catalogs"),
            "in_glossary": n in flds,
            "verdict": (v or {}).get("род") if isinstance(v, dict) else None,
            "task": (v or {}).get("задача") if isinstance(v, dict) else None,
            "problems": verdict_problems(n, v, c.get("moved_in_catalogs")) if v
            else [],
            "evidence": len(evidence(n, e, txt)) if with_evidence else None,
        })
    return out


def about(name):
    """Паспорт одной ручки: перепись, словарь, вердикт, выводы."""
    flds = load_fields()
    cen = load_census()
    e = flds.get(name) or {}
    c = cen.get(name) or {}
    L = ["ПАСПОРТ РУЧКИ: %s" % name]
    if c:
        L.append("  ПЕРЕПИСЬ: разных значений %s, шевелилась в %s кампаниях, "
                 "чаще всего %s" % (c.get("distinct"), c.get("moved_in_catalogs"),
                                    c.get("top_value")))
    else:
        L.append("  ПЕРЕПИСЬ: поля нет в корпусе карточек")
    if e.get("смысл"):
        L.append("  СМЫСЛ: %s" % " ".join(str(e["смысл"]).split())[:300])
    if e.get("единица"):
        L.append("  ЕДИНИЦА: %s" % e["единица"])
    if e.get("ловушка"):
        L.append("  ЛОВУШКА: %s" % " ".join(str(e["ловушка"]).split())[:300])
    v = e.get("вердикт")
    if isinstance(v, dict):
        L.append("  ВЕРДИКТ: %s (%s), улика %s"
                 % (v.get("род"), v.get("задача"), v.get("улика")))
        if v.get("итог"):
            L.append("  ИТОГ: %s" % " ".join(str(v["итог"]).split())[:400])
        for pr in verdict_problems(name, v, c.get("moved_in_catalogs")):
            L.append("  ! %s" % pr)
    else:
        L.append("  ВЕРДИКТ: НЕ ЗАПОЛНЕН")
    if e.get("связи"):
        L.append("  СВЯЗИ: %s" % ", ".join(e["связи"]))
    ev = evidence(name, e)
    for ln in ev[:8]:
        L.append("  ВЫВОД: %s" % " ".join(str(ln).split())[:200])
    if not ev:
        L.append("  ВЫВОДОВ НЕ НАЙДЕНО ни в свежих, ни в архиве")
    elif len(ev) > 1 and not isinstance(e.get("вердикт"), dict):
        L.append("  ! ЗАПИСЕЙ НЕСКОЛЬКО (%d), А ВЕРДИКТА НЕТ: читать ВСЕ - "
                 "именно так 23.09 переоткрыли закрытый рычаг." % len(ev))
    return "\n".join(L) + "\n"


def render(rs):
    import provenance
    L = ["T-428: ПАСПОРТ РУЧЕК - ЧТО ПРО НИХ ИЗВЕСТНО"]
    total = len(rs)
    with_v = [r for r in rs if r["verdict"]]
    frozen = [r for r in rs if r["distinct"] == 1]
    dark = [r for r in rs if r["distinct"] == 1 and not r["verdict"]
            and not r["in_glossary"]]
    probs = [p for r in rs for p in r["problems"]]
    L.append(provenance.stamp(
        profile="перепись T-427 + словарь T-321 + выводы со включённым архивом",
        units={"полей": total, "с вердиктом": len(with_v),
               "заморожено": len(frozen)},
        window="весь корпус run_catalog",
        source="docs/fields.yaml, docs/reports/T427_knob_census.json"))
    L.append("")
    L.append("ПОЛЕЙ ВСЕГО:                          %d" % total)
    L.append("С ВЕРДИКТОМ:                          %d" % len(with_v))
    L.append("ЗАМОРОЖЕНО (одно значение на корпус): %d" % len(frozen))
    L.append("ТЁМНЫХ (заморожено, нет ни словаря, ни вердикта): %d" % len(dark))
    if any(r.get("evidence") is not None for r in rs):
        got = [r for r in frozen if (r.get("evidence") or 0) > 0]
        many = [r for r in rs if (r.get("evidence") or 0) > 1
                and not r["verdict"]]
        L.append("")
        L.append("ЗАМОРОЖЕННЫХ С ХОТЯ БЫ ОДНОЙ ЗАПИСЬЮ В ВЫВОДАХ: %d из %d (%.0f%%)"
                 % (len(got), len(frozen),
                    100.0 * len(got) / len(frozen) if frozen else 0.0))
        L.append("НИ ОДНОЙ ЗАПИСИ ВООБЩЕ:                          %d из %d"
                 % (len(frozen) - len(got), len(frozen)))
        L.append("ЗАПИСЕЙ НЕСКОЛЬКО, А ВЕРДИКТА НЕТ:               %d"
                 % len(many))
        L.append("  (последнее - список тех, кого читать ЦЕЛИКОМ, иначе")
        L.append("   повторится 23.09: прочли первую запись и побежали)")
    L.append("")
    if with_v:
        L.append("%-44s %-18s %s" % ("ручка", "вердикт", "задача"))
        for r in sorted(with_v, key=lambda z: (z["verdict"], z["field"])):
            L.append("%-44s %-18s %s"
                     % (r["field"], r["verdict"], r["task"] or "-"))
        L.append("")
    if probs:
        L.append("ПРОБЛЕМЫ ВЕРДИКТОВ (%d):" % len(probs))
        for p in probs:
            L.append("  ! %s" % p)
        L.append("")
    L.append("ТЁМНЫЕ РУЧКИ - ПЕРВЫЕ ДВАДЦАТЬ ПО АЛФАВИТУ:")
    for r in dark[:20]:
        L.append("  %s" % r["field"])
    if len(dark) > 20:
        L.append("  ... и ещё %d" % (len(dark) - 20))
    L.append("")
    L.append("ЧИТАТЬ ТАК: тёмная ручка - это не 'она не работает', а 'про неё")
    L.append("не известно ничего'. Любой вывод, который её не трогал, опирается")
    L.append("на умолчание автора советника. Вердикт заполняется руками в")
    L.append("docs/fields.yaml и обязан нести задачу и путь к улике.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="только проблемы вердиктов, код возврата 1 если есть")
    ap.add_argument("--about", default=None)
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if a.about:
        print(about(a.about))
        return 0
    rs = rows(with_evidence=not a.check)
    if a.check:
        probs = [p for r in rs for p in r["problems"]]
        for p in probs:
            print("[паспорт] %s" % p)
        if not probs:
            print("[паспорт] вердиктов с проблемами нет (%d заполнено из %d)"
                  % (sum(1 for r in rs if r["verdict"]), len(rs)))
        return 1 if probs else 0
    text = render(rs)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
