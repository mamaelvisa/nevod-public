# -*- coding: utf-8 -*-
"""T-356: книга издержек не записана у большинства карточек - что на этом стоит.

ВОПРОС ОПЕРАТОРА ДОСЛОВНО: "стоит ли сделать перепрогоны для всех карточек,
чтобы привести базу к соответствию? И как быть с выводами, сделанными на базе
этих карточек - не попадают? А если попадают, как понять какой вывод
выродился?"

ПОЧЕМУ ПЕРЕПИСЬ ИДЁТ ПО КАТАЛОГАМ, А НЕ ПО КАРТОЧКАМ. Книга издержек есть
свойство ПРОГОНА, а не отдельной карточки: все карточки каталога посчитаны
одним воркером с одними флагами. Поэтому достаточно взять несколько карточек
на каталог и посмотреть флаги, а число карточек взять из листинга. Перепись по
всем 200 тысячам карточек стоила бы часы (сравнимая перепись смертей шла 6857
секунд) и не дала бы ни одного нового бита.

ЧТО СЧИТАЕТСЯ КНИГОЙ. Флаги воркера --enable-swap и --enable-commission плюс
пад спреда. Карточка, у которой worker_flags нет НИ наверху, НИ внутри
test_runs, МОЛЧИТ: по ней нельзя сказать, платила она издержки или нет.

ЖИВОЙ ДОЛГ - НЕ ВЕСЬ КОРПУС. Перепрогон, если он нужен, нужен тем каталогам,
на которые ссылаются ЖИВЫЕ сущности: открытые задачи, свежая очередь выводов,
реестр чемпионов. Отработанный поисковый свип, на который никто не ссылается,
перепрогонять незачем - он своё сказал и в решениях не участвует.

ПРАВИЛО РАЗДЕЛЕНИЯ ВЫВОДОВ, и оно проверяемое:
  ПЕРЕЖИВАЕТ  - утверждение вида "A лучше B", где A и B посчитаны В ОДНОМ
                каталоге одним воркером. Неизвестная книга у обоих одна и та
                же, и в разности она сокращается. Сюда же переносы, ранги и
                любые сравнения внутри одного прогона.
  НЕ ПЕРЕЖИВАЕТ - АБСОЛЮТНАЯ величина: пол капитала, порог депозита, факт
                выживания, доходность в процентах годовых, любое число,
                которое кладут в решение "хватит ли денег".
  ПОД ВОПРОСОМ - сравнение МЕЖДУ каталогами: книги могут быть разными, и
                разность тогда несёт разницу книг, а не рычага.

    python -X utf8 scripts/t356_costbook_census.py --self-test
    python -X utf8 scripts/t356_costbook_census.py
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile        # noqa: E402

SAMPLE = 3          # карточек на каталог: книга - свойство прогона


def book_of(card) -> dict:
    """Книга издержек карточки: (молчит | платная | бесплатная) и чем доказано.

    В run_catalog лежат не только карточки: есть json-списки и состояния
    (wf_state, реестры). Такой файл не карточка и в перепись не идёт - иначе
    он посчитался бы как "молчащая карточка" и раздул бы долг.
    """
    if not isinstance(card, dict):
        return {"state": "НЕ КАРТОЧКА", "swap": None, "comm": None, "pad": None}
    pay = card.get("payload")
    if not isinstance(pay, dict) or not pay:
        tr = card.get("test_runs") or []
        pay = tr[0] if tr and isinstance(tr[0], dict) else {}
    wf = card.get("worker_flags") or pay.get("worker_flags")
    pad = pay.get("spread_pad_pips")
    if pad is None:
        pad = card.get("spread_pad_pips")
    if wf:
        # СТАРШИНСТВО: флаги воркера и пад ПРОГОНА бьют конфиг. У платной
        # карточки в config.spread_pad_pips может лежать устаревший ноль -
        # это значение ПО УМОЛЧАНИЮ, а не то, с чем считали.
        flags = [str(x) for x in wf]
        return {"state": "ПЛАТНАЯ" if ("--enable-swap" in flags and
                                       "--enable-commission" in flags) else "БЕСПЛАТНАЯ",
                "swap": "--enable-swap" in flags,
                "comm": "--enable-commission" in flags,
                "pad": pad, "why": "флаги воркера"}
    # ТРЕТИЙ ИСТОЧНИК, НАЙДЕННЫЙ 21.09 И СНАЧАЛА ПРОПУЩЕННЫЙ. Флагов нет, но в
    # САМОМ КОНФИГЕ карточки стоит spread_pad_pips. Это не молчание: карточка
    # прямо говорит, с каким падом её считали. У V6-V9 там НОЛЬ - значит спред
    # НЕ ПЛАТИЛСЯ, и это знание, а не пробел. Про своп и комиссию карточка
    # по-прежнему молчит: они задаются флагами, а флагов нет.
    cpad = (card.get("config") or {}).get("spread_pad_pips")
    if cpad is not None:
        return {"state": "БЕЗ СПРЕДА" if float(cpad) == 0.0 else "ПАД БЕЗ ФЛАГОВ",
                "swap": None, "comm": None, "pad": float(cpad),
                "why": "config.spread_pad_pips без флагов воркера"}
    return {"state": "МОЛЧИТ", "swap": None, "comm": None, "pad": pad,
            "why": "нет ни флагов, ни пада в конфиге"}


def engine_seconds(card) -> float:
    """Сколько стоил счёт ОДНОЙ карточки, в секундах.

    У карточек, записывающих книгу, есть прямое поле engine_seconds. У
    МОЛЧАЩИХ его нет - а цену перепрогона надо назвать именно для них, иначе
    приёмка "решать вопрос ценой, а не ощущением" не выполнима. Резерв:
    tested_at минус created_at, то есть время от постановки задания до
    записи результата. Это ВЕРХНЯЯ оценка (в неё попадает ожидание в
    очереди), и так она и называется в отчёте.
    """
    import datetime as _dt
    if not isinstance(card, dict):
        return 0.0
    pay = card.get("payload")
    if not isinstance(pay, dict) or not pay:
        tr = card.get("test_runs") or []
        pay = tr[0] if tr and isinstance(tr[0], dict) else {}
    v = pay.get("engine_seconds") or pay.get("total_seconds")
    if v:
        return float(v)
    a, b = card.get("created_at"), pay.get("tested_at") or card.get("tested_at")
    if a and b:
        try:
            ta = _dt.datetime.fromisoformat(str(a).replace("Z", "+00:00"))
            tb = _dt.datetime.fromisoformat(str(b).replace("Z", "+00:00"))
            d = (tb - ta).total_seconds()
            return d if 0 < d < 86400 else 0.0
        except ValueError:
            return 0.0
    return 0.0


def scan(limit_dirs: int = 0) -> list:
    base = os.path.join(ROOT, "run_catalog")
    out = []
    dirs = sorted(d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d)))
    if limit_dirs:
        dirs = dirs[:limit_dirs]
    for d in dirs:
        fs = [f for f in glob.glob(os.path.join(base, d, "*.json*"))
              if "_manifest" not in f]
        if not fs:
            continue
        states, secs = set(), []
        for f in fs[:SAMPLE]:
            try:
                c = cardfile.read_json(f)
            except Exception:
                continue
            b = book_of(c)
            if b["state"] == "НЕ КАРТОЧКА":
                continue
            states.add(b["state"])
            s = engine_seconds(c)
            if s:
                secs.append(s)
        if not states:
            continue
        st = "СМЕШАННАЯ" if len(states) > 1 else states.pop()
        out.append({"catalog": d, "cards": len(fs), "state": st,
                    "sec_per_card": (sum(secs) / len(secs)) if secs else 0.0})
    return out


def live_catalogs() -> dict:
    """Каталоги, на которые ссылаются ЖИВЫЕ сущности. Кто ссылается - назван."""
    ref = {}

    def add(name, who):
        ref.setdefault(name, set()).add(who)

    # открытые задачи и свежие выводы
    for path, who in ((os.path.join(ROOT, "docs", "tasks.yaml"), "задачник"),
                      (os.path.join(ROOT, "docs", "FINDINGS.md"), "FINDINGS")):
        try:
            txt = io.open(path, encoding="utf-8").read()
        except Exception:
            continue
        for m in re.finditer(r'run_catalog[\\/]([A-Za-z0-9_.-]+)', txt):
            add(m.group(1), who)
    # реестр чемпионов
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from champions import all_effective
        for e in all_effective():
            if e.get("catalog"):
                add(str(e["catalog"]).split("/")[-1].split("\\")[-1], "чемпионы")
    except Exception:
        pass
    return ref


def report(limit_dirs: int = 0) -> int:
    rows = scan(limit_dirs)
    live = live_catalogs()
    L = []
    A = L.append
    A("T-356 КНИГА ИЗДЕРЖЕК ПО КАТАЛОГАМ: что доказуемо платило, а что молчит")
    A("книга - свойство ПРОГОНА, поэтому берутся %d карточки на каталог, а число"
      % SAMPLE)
    A("карточек - из листинга. Перепись по всем карточкам стоила бы часы и не")
    A("дала бы ни одного нового бита.")
    A("")
    tot = {}
    cards = {}
    for r in rows:
        tot[r["state"]] = tot.get(r["state"], 0) + 1
        cards[r["state"]] = cards.get(r["state"], 0) + r["cards"]
    A("ИТОГ ПО КОРПУСУ: каталогов %d, карточек %d"
      % (len(rows), sum(r["cards"] for r in rows)))
    A("   %-14s %10s %12s %9s" % ("книга", "каталогов", "карточек", "доля карт"))
    allc = sum(cards.values()) or 1
    for st in sorted(tot, key=lambda k: -cards.get(k, 0)):
        A("   %-14s %10d %12d %8.1f%%"
          % (st, tot[st], cards.get(st, 0), 100.0 * cards.get(st, 0) / allc))
    A("")

    A("ЖИВОЙ ДОЛГ: каталоги, на которые ССЫЛАЮТСЯ живые сущности, и чья книга молчит")
    A("   %-30s %9s %-12s %s" % ("каталог", "карточек", "книга", "кто ссылается"))
    debt_cards = debt_dirs = 0
    by = {r["catalog"]: r for r in rows}
    for name in sorted(live):
        r = by.get(name)
        if r is None:
            continue
        if r["state"] != "МОЛЧИТ":
            continue
        debt_dirs += 1
        debt_cards += r["cards"]
        A("   %-30s %9d %-12s %s"
          % (name[:30], r["cards"], r["state"], ", ".join(sorted(live[name]))))
    if not debt_dirs:
        A("   (ни одного: все каталоги, на которые ссылаются живые сущности,")
        A("    книгу записывают)")
    A("   ЖИВОЙ ДОЛГ: %d каталогов, %d карточек - против %d молчащих карточек всего."
      % (debt_dirs, debt_cards, cards.get("МОЛЧИТ", 0)))
    A("")

    A("ЦЕНА ПЕРЕПРОГОНА, чтобы вопрос решался ЦЕНОЙ, а не ощущением.")
    A("У молчащих карточек прямого времени счёта нет, поэтому берётся tested_at")
    A("минус created_at - ВЕРХНЯЯ оценка, в неё попадает ожидание в очереди:")
    silent = [r for r in rows if r["state"] == "МОЛЧИТ" and r["sec_per_card"] > 0]
    if silent:
        core_h_all = sum(r["cards"] * r["sec_per_card"] for r in silent) / 3600.0
        A("   ВЕСЬ молчащий корпус: %.0f ядро-часов, это %.1f суток фермы на 100 ядрах"
          % (core_h_all, core_h_all / 100.0 / 24.0))
        dl = [by[n] for n in live if n in by and by[n]["state"] == "МОЛЧИТ"
              and by[n]["sec_per_card"] > 0]
        core_h_debt = sum(r["cards"] * r["sec_per_card"] for r in dl) / 3600.0
        A("   ТОЛЬКО ЖИВОЙ ДОЛГ:    %.0f ядро-часов, это %.1f часа фермы на 100 ядрах"
          % (core_h_debt, core_h_debt / 100.0))
        A("   Разница между этими двумя числами и есть ответ на вопрос оператора:")
        A("   перепрогонять надо не корпус, а долг.")
    else:
        A("   (не из чего считать: у молчащих каталогов нет времени счёта)")
    A("")

    A("ПРАВИЛО РАЗДЕЛЕНИЯ ВЫВОДОВ, проверяемое и применённое к живым выводам:")
    A("   ПЕРЕЖИВАЕТ   - сравнение ВНУТРИ одного каталога: книга у обеих рук одна")
    A("                  и та же, и в разности она сокращается;")
    A("   НЕ ПЕРЕЖИВАЕТ - абсолютная величина (пол капитала, порог депозита, факт")
    A("                  выживания, годовые проценты);")
    A("   ПОД ВОПРОСОМ  - сравнение МЕЖДУ каталогами с разными книгами.")
    A("")
    A("   %-46s %-14s %s" % ("живой вывод", "книга", "приговор"))
    for name, book, verdict in VERDICTS:
        A("   %-46s %-14s %s" % (name[:46], book, verdict))
    A("")
    A("ЧИТАТЬ ТАК: список живых выводов ведётся РУКАМИ в самом приборе (константа")
    A("VERDICTS) и потому подотчётен: строку можно оспорить, увидев её рядом с")
    A("правилом. Автоматически такой список не строится - определить, опирается ли")
    A("вывод на абсолютную величину, может только чтение самого вывода.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T356_costbook_census.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    io.open(out.replace(".txt", ".json"), "w", encoding="utf-8").write(
        json.dumps(rows, ensure_ascii=False, indent=1))
    print(text)
    print("[t356] ->", out)
    return 0


#: ЖИВЫЕ ВЫВОДЫ И ПРИГОВОР ИМ. Ведётся руками и потому подотчётен.
VERDICTS = (
    ("T-387: отношение переносится хуже обеих половин",
     "V9, БЕЗ СПРЕДА",
     "ПЕРЕЖИВАЕТ - сравнение кандидатов ВНУТРИ каталога"),
    ("T-389: чем отбирать конфиги в кампании",
     "V9, БЕЗ СПРЕДА",
     "ПЕРЕЖИВАЕТ - там же, ранги внутри одного прогона"),
    ("T-380: фатальность есть свойство тикера, 154 раза",
     "весь архив, смешанная",
     "ПОД ВОПРОСОМ - сравнение МЕЖДУ каталогами разных книг"),
    ("T-388: полоса по дальнобойности, вердикты рук",
     "T388_*, ПЛАТНАЯ",
     "ПЕРЕЖИВАЕТ - книга записана и одна на все руки"),
    ("T-391: единственный закон корпуса есть подъём лота",
     "T3*, ПЛАТНАЯ",
     "ПЕРЕЖИВАЕТ - книга записана"),
    ("T-358: глубина EURGBP и ставка переноса",
     "T379_*, ПЛАТНАЯ",
     "ПЕРЕЖИВАЕТ - книга записана, своп включён"),
    ("Пол капитала чемпионов и планка депозита",
     "разная",
     "НЕ ПЕРЕЖИВАЕТ - величина абсолютная, книга входит в неё прямо"),
    ("Доходность в процентах годовых для оператора",
     "разная",
     "НЕ ПЕРЕЖИВАЕТ - величина абсолютная"),
)


def self_test() -> int:
    ok = True
    paid = {"worker_flags": ["--enable-swap", "--enable-commission"],
            "payload": {"spread_pad_pips": 0.3}}
    free = {"worker_flags": ["--interleaved"], "payload": {}}
    mute = {"payload": {"deposit": 10000.0}}
    mute2 = {"test_runs": [{"deposit": 10000.0}]}
    if book_of(paid)["state"] != "ПЛАТНАЯ":
        print("САМОТЕСТ 1 ПРОВАЛ:", book_of(paid))
        ok = False
    if book_of(free)["state"] != "БЕСПЛАТНАЯ":
        print("САМОТЕСТ 2 ПРОВАЛ:", book_of(free))
        ok = False
    # ПОДСАЖЕННАЯ ПОЛОМКА: карточка БЕЗ флагов не смеет читаться как бесплатная -
    # "не знаем" и "знаем, что не платила" это РАЗНЫЕ утверждения, и путать их
    # значит выдать незнание за факт
    for m in (mute, mute2):
        if book_of(m)["state"] != "МОЛЧИТ":
            print("САМОТЕСТ 3 ПРОВАЛ: молчащая карточка прочтена как", book_of(m))
            ok = False
    # оба расклада карточки
    if book_of({"test_runs": [{"worker_flags": ["--enable-swap",
                                                "--enable-commission"]}]})["state"] != "ПЛАТНАЯ":
        print("САМОТЕСТ 4 ПРОВАЛ: флаги внутри test_runs не найдены")
        ok = False
    # половина книги - это не книга
    if book_of({"worker_flags": ["--enable-swap"]})["state"] != "БЕСПЛАТНАЯ":
        print("САМОТЕСТ 5 ПРОВАЛ: своп без комиссии назван платной книгой")
        ok = False
    # 5b. РЕЗЕРВНОЕ ВРЕМЯ: у молчащей карточки цена берётся из меток времени
    if abs(engine_seconds({"created_at": "2026-08-31T03:46:48+00:00",
                           "test_runs": [{"tested_at": "2026-08-31T03:48:38+00:00"}]})
           - 110.0) > 1e-6:
        print("САМОТЕСТ 5b ПРОВАЛ: резервное время не посчиталось")
        ok = False
    #     и абсурдная разница отбрасывается, а не выдаётся за цену
    if engine_seconds({"created_at": "2020-01-01T00:00:00+00:00",
                       "test_runs": [{"tested_at": "2026-01-01T00:00:00+00:00"}]}) != 0.0:
        print("САМОТЕСТ 5c ПРОВАЛ: шестилетняя разница принята за время счёта")
        ok = False

    # 5d. ТРЕТИЙ ИСТОЧНИК: пад в САМОМ КОНФИГЕ при отсутствии флагов - это
    #     ЗНАНИЕ, а не молчание. Найдено 21.09 и сначала пропущено.
    cz = {"config": {"spread_pad_pips": 0.0}, "test_runs": [{"deposit": 1.0}]}
    if book_of(cz)["state"] != "БЕЗ СПРЕДА":
        print("САМОТЕСТ 5d ПРОВАЛ: записанный ноль прочтён как", book_of(cz))
        ok = False
    cp = {"config": {"spread_pad_pips": 0.3}, "test_runs": [{"deposit": 1.0}]}
    if book_of(cp)["state"] != "ПАД БЕЗ ФЛАГОВ":
        print("САМОТЕСТ 5e ПРОВАЛ: ненулевой пад без флагов прочтён как", book_of(cp))
        ok = False
    # 5f. СТАРШИНСТВО: флаги бьют конфиг. Иначе платная карточка со старым
    #     нулём в конфиге была бы записана в бесспредовые.
    both = {"worker_flags": ["--enable-swap", "--enable-commission"],
            "config": {"spread_pad_pips": 0.0},
            "payload": {"spread_pad_pips": 0.3}}
    b = book_of(both)
    if b["state"] != "ПЛАТНАЯ" or b["pad"] != 0.3:
        print("САМОТЕСТ 5f ПРОВАЛ: конфиг перебил флаги", b)
        ok = False

    # 6. НЕ КАРТОЧКА не смеет попасть в перепись как молчащая: в run_catalog
    #    лежат и списки, и состояния прогонов
    for junk in ([], [1, 2], "строка", 7):
        if book_of(junk)["state"] != "НЕ КАРТОЧКА":
            print("САМОТЕСТ 6 ПРОВАЛ: не-карточка прочтена как", book_of(junk))
            ok = False
    print("САМОТЕСТ T-356:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit-dirs", type=int, default=0)
    a = ap.parse_args()
    return self_test() if a.self_test else report(a.limit_dirs)


if __name__ == "__main__":
    raise SystemExit(main())
