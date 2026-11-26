# -*- coding: utf-8 -*-
"""Пересчитать УЖЕ ПОСЧИТАННЫЕ окна фермы новым кодом и сверить бит в бит.

ТРЕБОВАНИЕ ОПЕРАТОРА 14.09.2026, дословно: «И проверку на детерминизм со старым кодом
обязательно».

ЗАЧЕМ ОТДЕЛЬНЫЙ ПРИБОР, если есть два других. scripts/verify_engine_determinism.py -
ЛОКАЛЬНЫЕ ворота: один эталонный конфиг, жёстко зашитые ожидаемые числа, считается на
этой машине. Он проверяет ДВИЖОК и ничего не знает про ферму. scripts/t281_card_parity.py
сверяет КОРПУС карточек со слепком, но только тех, кого кто-то пересчитал: если ничего не
пересчитывали, он зелёный и не доказывает ничего. Между ними дыра ровно того размера, в
котором жили правки 13-14.09: предел памяти воркера, пересинк кода, прогрев ленты, замок
на слой спреда, семафор preflight, перекрытие ног. Все они меняют, КАК считается, и не
должны менять, ЧТО получилось.

ЧТО ДЕЛАЕТ: берёт существующие карточки ноги, пересчитывает ТЕ ЖЕ окна тем же чемпионским
конфигом и теми же флагами в ОТДЕЛЬНЫЙ каталог (корпус кампании не трогается), и сверяет
двухслойным отпечатком t281_card_parity: сперва ВХОД (символ, окно, число тиков, sha
ленты, пад, флаги воркера), потом ВЫХОД. Порядок слоёв не косметика: при разъехавшемся
входе совпадение или расхождение выхода не значит ничего (урок T-241).

    python -X utf8 scripts/t291_farm_determinism.py --symbol AUDCAD --months 24 --count 3
    python -X utf8 scripts/t291_farm_determinism.py --symbol AUDCAD --cards d20220601,d20220615
    python -X utf8 scripts/t291_farm_determinism.py --self-test
"""
# pad:ok - обе руки это ОДИН И ТОТ ЖЕ конфиг, посчитанный на двух машинах: опыт про
# совпадение чисел бит в бит, а не про деньги. Пад одинаков у обеих рук по построению и
# сократился бы в сравнении; оборот тоже одинаков, а именно оборот и делает бесплатную
# ленту опасной (T-335, замер 17.09: пад робо стоит 0.6% дохода, и переворачивает только
# то, что решается процентом).
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T291_farm_determinism.txt")


def pick_cards(catalog: str, count: int, oldest: bool = True) -> list:
    """Имена карточек ноги: самые СТАРЫЕ по времени записи - они от прежнего кода."""
    paths = glob.glob(os.path.join(catalog, "d*.json")) + \
        glob.glob(os.path.join(catalog, "d*.json.gz"))
    paths.sort(key=os.path.getmtime, reverse=not oldest)
    names = []
    for p in paths:
        n = os.path.basename(p).split(".")[0]
        if n not in names:
            names.append(n)
        if len(names) >= count:
            break
    return names


def start_of(card: str) -> str:
    """d20220601 -> 2022-06-01."""
    d = card[1:]
    return "%s-%s-%s" % (d[0:4], d[4:6], d[6:8])


def verdict(pairs: list) -> tuple:
    """(строки отчёта, код возврата). pairs: [(имя, отпечаток до, отпечаток после)]."""
    L = ["СВЕРКА ДЕТЕРМИНИЗМА: ТЕ ЖЕ ОКНА, НОВЫЙ КОД ФЕРМЫ (T-291)",
         "%-12s %-11s %-11s %12s %7s  %s" % ("окно", "вход", "выход", "доход", "циклов", "вердикт"),
         "-" * 78]
    moved_out, moved_in, same = 0, 0, 0
    for name, a, b in pairs:
        if a["input_sha"] != b["input_sha"]:
            moved_in += 1
            v = "ВХОД РАЗЪЕХАЛСЯ - о выходе говорить нельзя"
        elif a["output_sha"] != b["output_sha"]:
            moved_out += 1
            v = "ПРОВАЛ: выход сдвинулся при том же входе (%s -> %s)" % (a["net"], b["net"])
        else:
            same += 1
            v = "бит в бит"
        L.append("%-12s %-11s %-11s %12s %7s  %s"
                 % (name, b["input_sha"][:10], b["output_sha"][:10],
                    b["net"], b["cycles"], v))
    L += ["-" * 78,
          "окон сверено: %d, бит в бит: %d, вход разъехался: %d, ВЫХОД сдвинулся: %d"
          % (len(pairs), same, moved_in, moved_out)]
    if moved_out:
        L.append("ВЫВОД: правки фермы ИЗМЕНИЛИ результат - кампанию считать нельзя")
    elif moved_in:
        L.append("ВЫВОД: вход разъехался (другая лента или флаги) - сверка не состоялась")
    elif same:
        L.append("ВЫВОД: новый код фермы даёт ТЕ ЖЕ числа - правки невидимы в результате")
    return L, (1 if (moved_out or moved_in or not same) else 0)


def self_test() -> int:
    assert start_of("d20220601") == "2022-06-01"
    assert pick_cards(os.path.join(ROOT, "run_catalog", "НЕТ_ТАКОГО"), 3) == []
    f = {"input_sha": "a" * 16, "output_sha": "b" * 16, "net": 1.0, "cycles": 2, "ticks": 3}
    g = dict(f)
    L, code = verdict([("d1", f, g)])
    assert code == 0 and "бит в бит" in "\n".join(L), L
    # ВЫХОД СДВИНУЛСЯ - обязан быть провалом
    h = dict(f, output_sha="c" * 16, net=2.0)
    L, code = verdict([("d1", f, h)])
    assert code == 1 and "ПРОВАЛ" in "\n".join(L), L
    # ВХОД РАЗЪЕХАЛСЯ - не провал детерминизма, но и не сверка (урок T-241)
    i = dict(f, input_sha="z" * 16)
    L, code = verdict([("d1", f, i)])
    assert code == 1 and "ВХОД РАЗЪЕХАЛСЯ" in "\n".join(L), L
    # ПУСТАЯ СВЕРКА - НЕ УСПЕХ: нечего сверять значит нечего утверждать
    L, code = verdict([])
    assert code == 1, L
    print("самопроверка t291_farm_determinism: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--count", type=int, default=3, help="сколько окон взять (самые старые)")
    ap.add_argument("--cards", default="", help="явный список: d20220601,d20220615")
    ap.add_argument("--newest", action="store_true", help="брать самые свежие, а не старые")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    import t260_daily_runner as dr
    from t281_card_parity import fingerprint
    from python_bridge.catalog import cardfile
    from python_bridge.study import dispatch_configs

    # ДЛИНА ОКНА ПЕРЕДАЁТСЯ ЯВНО В window_end (урок 12.09: модульное умолчание MONTHS
    # связывалось при импорте и оставалось 12, а каталог честно получал суффикс _M24)
    dr.PROFILE, dr.MONTHS_USED = a.profile, a.months
    src_cat = dr.catalog_dir(a.symbol, a.profile, a.months)
    names = [x.strip() for x in a.cards.split(",") if x.strip()] or \
        pick_cards(src_cat, a.count, oldest=not a.newest)
    if not names:
        print("в каталоге %s нет карточек - сверять нечего" % os.path.relpath(src_cat, ROOT))
        return 1
    cfg, rid = dr.champion_config(a.symbol)
    if not cfg:
        print("у %s нет чемпиона" % a.symbol)
        return 2
    fl = dr.flags()
    dst_cat = os.path.join(ROOT, "run_catalog", "T291_PARITY_%s_M%d" % (a.symbol.upper(), a.months))
    os.makedirs(dst_cat, exist_ok=True)
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    print("сверка %s: окон %d, чемпион %s, окно %d мес, каталог сверки %s"
          % (a.symbol, len(names), rid, a.months, os.path.relpath(dst_cat, ROOT)), flush=True)

    pairs = []
    for name in names:
        start = start_of(name)
        end = dr.window_end(start, a.months)
        before = None
        for ext in (".json", ".json.gz"):
            p = os.path.join(src_cat, name + ext)
            if os.path.exists(p):
                before = fingerprint(cardfile.read_json(p))
                break
        if before is None:
            print("  %s: карточки прежнего кода нет - пропускаю" % name, flush=True)
            continue
        # ТОТ ЖЕ ПУТЬ, ЧТО У КАМПАНИИ: подача на ферму, местный полк выключен НАСОВСЕМ.
        # local_cap=0 - это НЕ то же самое, что стоящий рядом allow_local_fallback=False,
        # и одного второго ключа здесь не хватало. Тот ключ про случай, когда фермы НЕТ:
        # он срабатывает в ветке фоллбэка, а местный полк считается ДО неё, вызовом
        # _size_local_workers по СВОБОДНОЙ памяти, и каждый клиент считает его ЗА СЕБЯ, не
        # видя остальных. Отсюда две расплаты (T-333): 17.09 в 21:45 пять одновременных
        # подач увидели одну и ту же пустую машину и взяли по семь слотов - 16 воркеров на
        # 37 ГБ, а шедший рядом годовой прогон получил 11 процессорных минут за 40 минут
        # календарных, то есть был задушен вчетверо; 18.09 то же повторилось на ОДНОЙ
        # подаче - семь воркеров при потолке четыре, и снимали их руками. Второй раз это
        # случилось РЯДОМ С ЭТИМИ ВОРОТАМИ: душили именно сверку детерминизма.
        # ДЛЯ ЭТОГО ПРИБОРА ПОЛК ВРЕДЕН И ПО СУЩЕСТВУ, а не только по соседству. Опыт
        # спрашивает, даёт ли НОВЫЙ КОД ФЕРМЫ те же числа на тех же окнах; "после"
        # обязано быть посчитано ТАМ ЖЕ, ГДЕ "до". Карточка, тихо посчитанная дома,
        # отвечает на другой вопрос (совпадают ли две МАШИНЫ), и её расхождение прочтётся
        # как провал детерминизма - ровно та подмена входа, от которой прибор и защищает
        # двухслойным отпечатком (урок T-241). Ферма и есть предмет замера.
        res, fail = dispatch_configs(dr.STUDY, {name: cfg}, a.symbol.upper(), start, end,
                                     fl, dst_cat, mem_per_worker_mb=int(dr.SLOT_MB or 4500),
                                     remote_max_workers=4, local_per_worker_gb=3.0,
                                     job_timeout=10800, allow_local_fallback=False,
                                     local_cap=0)
        if fail or not res:
            print("  %s: пересчёт НЕ вышел: %s" % (name, list((fail or {}).values())[:1]), flush=True)
            continue
        after = None
        for ext in (".json", ".json.gz"):
            p = os.path.join(dst_cat, name + ext)
            if os.path.exists(p):
                after = fingerprint(cardfile.read_json(p))
                break
        if after is None:
            print("  %s: новая карточка не появилась" % name, flush=True)
            continue
        pairs.append((name, before, after))
        print("  %s: посчитано, доход %s -> %s" % (name, before["net"], after["net"]), flush=True)

    L, code = verdict(pairs)
    txt = "\n".join(L) + "\n"
    io.open(OUT_TXT, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(OUT_TXT, ROOT))
    return code


if __name__ == "__main__":
    sys.exit(main())
