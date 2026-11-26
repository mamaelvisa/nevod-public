# -*- coding: utf-8 -*-
"""КНИГА ИЗДЕРЖЕК КАРТОЧКИ - одна функция на весь проект.

ЗАЧЕМ ЭТОТ МОДУЛЬ СУЩЕСТВУЕТ, и это заказ оператора 21.09 дословно: "часть
карточек без спреда, часть без свопов и комиссий, это смущает и меня, и
постоянно заезжает в эксперименты и заново переоткрывается как новость".

ПРИЧИНА ПЕРЕОТКРЫТИЙ СТРУКТУРНАЯ: книга не является частью личности карточки.
Она размазана по ТРЁМ местам, и каждый прибор выводил её заново:
    card["worker_flags"]                 - флаги воркера наверху карточки
    card["test_runs"][0]["worker_flags"] - они же во втором раскладе
    payload["spread_pad_pips"]           - пад ПРОГОНА
    card["config"]["spread_pad_pips"]    - пад, записанный в САМОМ КОНФИГЕ
21.09 это стоило двух ошибок за час в одном приборе: сначала 84% корпуса
объявлено "молчащими", потом нашёлся третий источник и стало 3.9%.

СТАРШИНСТВО ИСТОЧНИКОВ, теперь названное раз и навсегда:
  1. ФЛАГИ ВОРКЕРА бьют всё. Если они есть, книга известна точно:
     --enable-swap и --enable-commission вместе значат ПЛАТНАЯ.
  2. Если флагов нет, но в САМОМ КОНФИГЕ стоит spread_pad_pips - это знание,
     а не пробел: карточка говорит, с каким падом её считали. Ноль там значит
     БЕЗ СПРЕДА. Про своп и комиссию она при этом молчит: их задают флаги.
  3. Нет ни того, ни другого - МОЛЧИТ, и это ЧЕСТНОЕ "не знаю", которое
     нельзя подменять словом "бесплатная".
Обратный порядок был бы ловушкой: у ПЛАТНОЙ карточки в config.spread_pad_pips
лежит устаревший ноль по умолчанию (проверено: T388_REACH_AUDCAD имеет
config.pad НЕТ, payload.pad 0.3 и оба флага; V9_EURCAD_CONS имеет config.pad
0.0, payload.pad НЕТ и флагов нет).

ЧТО С ЭТИМ ДЕЛАТЬ ЧИТАТЕЛЮ. Правило разделения выводов измерено в T-356:
  ПЕРЕЖИВАЕТ неизвестную или нулевую книгу сравнение ВНУТРИ одного каталога -
    книга у обеих рук одна и та же и в разности сокращается;
  НЕ ПЕРЕЖИВАЕТ абсолютная величина: пол капитала, порог депозита, факт
    выживания, годовые проценты;
  ПОД ВОПРОСОМ сравнение МЕЖДУ каталогами, у которых книги разные.
И отдельно: бесспредовый мир - это НЕ пропорциональный налог, а ДРУГОЙ ПУТЬ
(T-335): тот же конфиг в двух мирах давал от -2% до +8%, знак неустойчив, и
часть колен не открывается вовсе.

    from costbook import book_of, header_line
    print(header_line(cards))          # строка в шапку вердиктной таблицы

    python -X utf8 scripts/costbook.py --self-test
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

#: состояния книги, от самого знающего к самому незнающему
#: НУЛЕВАЯ РУКА БЕРЁТСЯ ЭТИМ ПАДОМ, А НЕ НУЛЁМ (T-448, 24.09.2026).
#: Движок пропускает ВЕСЬ конвейер пада при точном нуле
#: (tick_core.py:3419), а любой положительный пад пересчитывает каждую
#: цену как mid +- half. Пересчёт не нейтрален: при нулевой надбавке он
#: изменил бы 51% цен на последний бит, при 1e-9 меняет все 100% на
#: 5e-14. Измерено на AUDCHF: пад ноль даёт доход 7147.13, а ВСЕ пады от
#: 1e-9 до 0.2 пипса - полосу 2388..2403, то есть на 66% меньше.
#: Экономика самой надбавки при этом мала: от 1e-9 до 0.2 пипса доход
#: падает на 14 долларов против 4744 у артефакта входа.
#: ПОЭТОМУ: сравнивая руку с падом против руки "без пада", НЕЛЬЗЯ брать
#: ноль - обе руки обязаны пройти конвейер, иначе разность несёт артефакт,
#: а не издержки. Экономически этот пад - миллионная доля цента за четыре
#: года.
ZERO_ARM_PAD = 1e-9

PAID = "ПЛАТНАЯ"
FREE_FLAGS = "БЕСПЛАТНАЯ"
NO_SPREAD = "БЕЗ СПРЕДА"
PAD_NO_FLAGS = "ПАД БЕЗ ФЛАГОВ"
MUTE = "МОЛЧИТ"
NOT_CARD = "НЕ КАРТОЧКА"
NO_RUN = "НЕТ ПРОГОНА"


def _no_run(card) -> str:
    """Причина, по которой у карточки НЕТ книги, или пустая строка.

    Добавлено 21.09.2026 и оплачено ложной тревогой. Сторож T-409 объявил
    семь паспортных каталогов смешанными по книге; разбор показал, что
    "бесспредовые" карточки - это УПАВШИЕ попытки: test_runs пуст либо несёт
    один traceback, worker_flags там null, и book_of честно падал на
    запасной источник config.spread_pad_pips = 0.0. Логика была права,
    вывод - нет: карточка, которая ничего не считала, не платила издержек
    не потому, что книга бесплатная, а потому, что счёта не было.
    Незнание уже отделено от знания (состояние МОЛЧИТ); теперь от них обоих
    отделено ОТСУТСТВИЕ СЧЁТА.
    """
    tr = card.get("test_runs")
    if isinstance(tr, list):
        if not tr:
            return "test_runs пуст - прогон не состоялся"
        if isinstance(tr[0], dict) and tr[0].get("error"):
            head = str(tr[0]["error"]).strip().splitlines()
            last = head[-1][:120] if head else ""
            return "прогон упал: %s" % last
    return ""


def _payload(card):
    pay = card.get("payload")
    if isinstance(pay, dict) and pay:
        return pay
    tr = card.get("test_runs") or []
    return tr[0] if tr and isinstance(tr[0], dict) else {}


def book_of(card) -> dict:
    """Книга издержек одной карточки. Возвращает state / swap / comm / pad / why.

    state - одно из PAID, FREE_FLAGS, NO_SPREAD, PAD_NO_FLAGS, MUTE, NOT_CARD.
    why   - ЧЕМ доказано; без него вердикт нечем оспорить.
    """
    if not isinstance(card, dict):
        return {"state": NOT_CARD, "swap": None, "comm": None, "pad": None,
                "why": "не словарь - в run_catalog лежат и списки, и состояния"}
    why = _no_run(card)
    if why:
        return {"state": NO_RUN, "swap": None, "comm": None, "pad": None,
                "why": why}
    pay = _payload(card)
    wf = card.get("worker_flags") or pay.get("worker_flags")
    pad = pay.get("spread_pad_pips")
    if pad is None:
        pad = card.get("spread_pad_pips")
    if wf:
        flags = [str(x) for x in wf]
        swap = "--enable-swap" in flags
        comm = "--enable-commission" in flags
        return {"state": PAID if (swap and comm) else FREE_FLAGS,
                "swap": swap, "comm": comm, "pad": pad,
                "why": "флаги воркера"}
    cpad = (card.get("config") or {}).get("spread_pad_pips")
    if cpad is not None:
        return {"state": NO_SPREAD if float(cpad) == 0.0 else PAD_NO_FLAGS,
                "swap": None, "comm": None, "pad": float(cpad),
                "why": "config.spread_pad_pips, флагов воркера нет"}
    return {"state": MUTE, "swap": None, "comm": None, "pad": pad,
            "why": "ни флагов воркера, ни пада в конфиге"}


def books_of(cards) -> dict:
    """{состояние: сколько карточек}. cards - итерируемое карточек."""
    out = {}
    for c in cards:
        s = book_of(c)["state"]
        out[s] = out.get(s, 0) + 1
    return out


def header_line(cards=None, counts=None) -> str:
    """Строка для ШАПКИ вердиктной таблицы. Её задача - не дать забыть.

    Без книги таблица читается как будто издержки уплачены, а в 79% корпуса
    они не уплачены. Поэтому отсутствие сведений печатается ГРОМКО, а не
    опускается.
    """
    if counts is None:
        counts = books_of(cards or [])
    if not counts:
        return ("КНИГА ИЗДЕРЖЕК НЕ НАЗВАНА: вызывающий не передал карточки. "
                "Читать таблицу как платную НЕЛЬЗЯ.")
    # УПАВШИЕ ПОПЫТКИ НЕ ДЕЛАЮТ КНИГУ СМЕШАННОЙ, но и не исчезают: каталог из
    # 99 платных и одной упавшей - однокнижный, и говорить о нём "смешана"
    # значило бы пугать ложной тревогой (21.09.2026, семь каталогов подряд).
    dead = counts.get(NO_RUN, 0)
    counts = {k: v for k, v in counts.items() if k != NO_RUN}
    note = (" Плюс %d карточек упавших попыток - без книги, в счёт не идут."
            % dead) if dead else ""
    if not counts:
        return "КНИГА ИЗДЕРЖЕК: %s (все %d карточек - упавшие попытки)" \
               % (NO_RUN, dead)
    parts = ", ".join("%s %d" % (k, v)
                      for k, v in sorted(counts.items(), key=lambda x: -x[1]))
    if len(counts) == 1:
        state = next(iter(counts))
        tail = {
            PAID: "своп и комиссия включены, пад прогона записан",
            NO_SPREAD: "СПРЕД НЕ ПЛАТИЛСЯ (записано в конфиге); про своп и "
                       "комиссию карточка молчит",
            FREE_FLAGS: "флаги есть, но своп и комиссия НЕ включены",
            PAD_NO_FLAGS: "пад записан в конфиге, флагов нет",
            MUTE: "НЕИЗВЕСТНА - ни флагов, ни пада; сравнивать можно только "
                  "ВНУТРИ этого каталога",
            NOT_CARD: "это не карточки",
            NO_RUN: "СЧЁТА НЕ БЫЛО - карточки упавших попыток; книги у них "
                    "нет и в сравнение они не идут",
        }.get(state, "")
        base = "КНИГА ИЗДЕРЖЕК: %s (%s)" % (state, tail) if tail else \
               "КНИГА ИЗДЕРЖЕК: %s" % state
        return base + note
    return ("КНИГА ИЗДЕРЖЕК СМЕШАНА В ОДНОЙ ТАБЛИЦЕ: %s. Разность рук несёт "
            "разницу КНИГ, а не только рычага - вердикт читать нельзя.%s"
            % (parts, note))


def self_test() -> int:
    ok = True
    paid = {"worker_flags": ["--enable-swap", "--enable-commission"],
            "payload": {"spread_pad_pips": 0.3}}
    mute = {"test_runs": [{"deposit": 10000.0}]}
    nospread = {"config": {"spread_pad_pips": 0.0}, "test_runs": [{"deposit": 1.0}]}
    padnf = {"config": {"spread_pad_pips": 0.3}, "test_runs": [{"deposit": 1.0}]}

    for card, want in ((paid, PAID), (mute, MUTE), (nospread, NO_SPREAD),
                       (padnf, PAD_NO_FLAGS)):
        if book_of(card)["state"] != want:
            print("САМОТЕСТ 1 ПРОВАЛ: ждали %s, вышло %s" % (want, book_of(card)))
            ok = False
    # 2. СТАРШИНСТВО: флаги бьют конфиг. Иначе платная карточка со старым нулём
    #    в конфиге уехала бы в бесспредовые - ровно та ловушка, ради которой
    #    порядок здесь и зафиксирован.
    both = dict(paid)
    both["config"] = {"spread_pad_pips": 0.0}
    b = book_of(both)
    if b["state"] != PAID or b["pad"] != 0.3:
        print("САМОТЕСТ 2 ПРОВАЛ: конфиг перебил флаги", b)
        ok = False
    # 3. половина книги - НЕ книга
    if book_of({"worker_flags": ["--enable-swap"]})["state"] != FREE_FLAGS:
        print("САМОТЕСТ 3 ПРОВАЛ: своп без комиссии назван платной")
        ok = False
    # 4. ПОДСАЖЕННАЯ ПОЛОМКА: молчание НЕ СМЕЕТ читаться как бесплатность -
    #    "не знаем" и "знаем, что не платила" разные утверждения
    if book_of(mute)["state"] in (FREE_FLAGS, NO_SPREAD):
        print("САМОТЕСТ 4 ПРОВАЛ: незнание выдано за знание")
        ok = False
    # 5. каждый вердикт обязан нести ЧЕМ доказан
    for card in (paid, mute, nospread, padnf, []):
        if not book_of(card).get("why"):
            print("САМОТЕСТ 5 ПРОВАЛ: вердикт без основания", book_of(card))
            ok = False
    # 6. шапка: смешанная книга обязана кричать, пустая - тоже
    if "СМЕШАНА" not in header_line([paid, nospread]):
        print("САМОТЕСТ 6 ПРОВАЛ: смешанная книга не названа")
        ok = False
    if "НЕ НАЗВАНА" not in header_line([]):
        print("САМОТЕСТ 6b ПРОВАЛ: отсутствие карточек прошло молча")
        ok = False
    if "СПРЕД НЕ ПЛАТИЛСЯ" not in header_line([nospread, nospread]):
        print("САМОТЕСТ 6c ПРОВАЛ: бесспредовая книга не названа прямо")
        ok = False
    # 6d. УПАВШАЯ ПОПЫТКА - НЕ КНИГА. Оплачено ложной тревогой 21.09.2026:
    #     сторож объявил семь каталогов смешанными, а это были карточки, у
    #     которых прогон не состоялся. Проверяем оба признака - пустой
    #     test_runs и прогон с traceback - и то, что каталог из платных с
    #     одной упавшей ОСТАЁТСЯ однокнижным.
    dead_empty = {"config": {"spread_pad_pips": 0.0}, "test_runs": []}
    dead_err = {"config": {"spread_pad_pips": 0.0},
                "test_runs": [{"error": "Traceback\nUnverifiedDataError: дыры"}]}
    for card in (dead_empty, dead_err):
        b = book_of(card)
        if b["state"] != NO_RUN:
            print("САМОТЕСТ 6d ПРОВАЛ: упавшая попытка названа книгой", b)
            ok = False
        if not b.get("why"):
            print("САМОТЕСТ 6d ПРОВАЛ: нет основания", b)
            ok = False
    h = header_line([paid] * 99 + [dead_err])
    if "СМЕШАНА" in h:
        print("САМОТЕСТ 6e ПРОВАЛ: одна упавшая попытка смешала книгу", h)
        ok = False
    if "упавш" not in h:
        print("САМОТЕСТ 6e ПРОВАЛ: упавшие попытки исчезли из шапки", h)
        ok = False
    # 7. не-карточка не ломает счёт
    if book_of([])["state"] != NOT_CARD or book_of(7)["state"] != NOT_CARD:
        print("САМОТЕСТ 7 ПРОВАЛ: не-карточка")
        ok = False
    print("САМОТЕСТ costbook:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--catalog", default="")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.catalog:
        import glob
        from python_bridge.catalog import cardfile
        d = os.path.join(ROOT, "run_catalog", a.catalog)
        fs = [f for f in glob.glob(os.path.join(d, "*.json*"))
              if "_manifest" not in f]
        cards = []
        for f in fs[:5]:
            try:
                cards.append(cardfile.read_json(f))
            except Exception:
                pass
        print(header_line(cards))
        return 0
    print("укажи --self-test или --catalog <имя>")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
