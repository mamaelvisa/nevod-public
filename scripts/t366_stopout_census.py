# -*- coding: utf-8 -*-
"""T-366: перепись СМЕРТЕЙ в архиве карточек - сколько их, где и что уцелело.

ЗАЧЕМ. Вопрос оператора 20.09 дословно: "мы сейчас делаем измерения на 'всё
равно живых' настройках... мы все равно не получаем ответа 'какие действия
спасут депозит/значимую его часть при уходе сетки в штопор', то есть, может
нам стоит изучить случаи, когда сет прибылен, но в какой-то момент он уходит
в SO?"

ПЕРВЫЙ ШАГ ЛЮБОГО ОТВЕТА - УЗНАТЬ, ЕСТЬ ЛИ ПОПУЛЯЦИЯ. Прежде чем строить
правила спасения, надо посчитать, сколько в архиве карточек, которые дошли до
стоп-аута, на каких символах и кампаниях они лежат и сколько денег было живо
в момент пробоя. Всё это уже записано в карточке и не стоит ни одного задания
ферме: payload.stop_out.outcome несёт stopped_out, active_balance_at_breach,
withdrawn_profit_at_breach и total_safe_wealth.

ЧЕСТНОСТЬ ПОКРЫТИЯ - ЧАСТЬ ПРИБОРА, А НЕ ВЕЖЛИВОСТЬ. Карточек в архиве около
243 тысяч, и они большие; полный обход долог. Поэтому прибор ВСЕГДА печатает,
сколько файлов он реально открыл и сколько пропустил, и пишет промежуточный
итог на диск по ходу. Прецедент оплачен 19.09: смена заявила 98 798
проверенных карточек, прочитав 159.

ГРАНИЦА КОРПУСА, которую надо назвать сразу: карточка со стоп-аутом ОБРЕЗАНА
в момент пробоя (флаг --truncate-at-stop-out), поэтому по ней нельзя узнать,
что было бы дальше. Она отвечает на вопрос "сколько уцелело", а не на вопрос
"восстановился бы счёт сам".
"""
import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CAT = os.path.join(ROOT, "run_catalog")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T366_stopout_census.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T366_stopout_census.txt")


def extract(card: dict) -> dict:
    """Вытащить из карточки всё про смерть. Отсутствие поля - это НЕ 'выжил'.

    Различение важное и оплаченное 20.09 на другом приборе: карточка без поля
    издержек была объявлена бесплатной, хотя означала 'проверить нечем'. Здесь
    так же: нет блока stop_out - значит НЕИЗВЕСТНО, а не 'дожил'.
    """
    if not isinstance(card, dict):
        return {"known": False}
    # ДВЕ РАСКЛАДКИ КАРТОЧКИ, И ПЕРВАЯ РЕДАКЦИЯ ЗНАЛА ТОЛЬКО ОДНУ. Часть архива
    # несёт payload, часть - test_runs, и у второй НЕТ ключа payload вовсе
    # (проверено 21.09 на run_catalog/T13R_XAUUSD/fold0_IS/...045293f2.json.gz:
    # ключей верхнего уровня 17, payload среди них нет, а test_runs[0].stop_out
    # даёт margin_level_percent 44.99 и stopped_out true). Из-за этого перепись
    # 20.09 объявила исход НЕИЗВЕСТНЫМ у всех карточек второй раскладки и
    # насчитала 45 смертей там, где их кратно больше.
    pay = card.get("payload")
    if not isinstance(pay, dict):
        pay = {}
    tr0 = (card.get("test_runs") or [{}])
    tr0 = tr0[0] if tr0 and isinstance(tr0[0], dict) else {}
    so = pay.get("stop_out")
    if not isinstance(so, dict):
        so = tr0.get("stop_out")
    m = pay.get("metrics") or tr0.get("metrics") or tr0 or {}
    row = {
        "known": False,
        "stopped": None,
        "symbol": (pay.get("symbol") or card.get("symbol") or "?"),
        "study": card.get("study") or "?",
        "date_from": pay.get("date_from") or tr0.get("date_from"),
        "date_to": pay.get("date_to") or tr0.get("date_to"),
        "npl": m.get("net_profit_liquidation"),
        "withdrawn": m.get("withdrawn_profit"),
    }
    if not isinstance(so, dict):
        return row
    out = so.get("outcome")
    if not isinstance(out, dict) or "stopped_out" not in out:
        return row
    row["known"] = True
    row["stopped"] = bool(out.get("stopped_out"))
    row["balance_at_breach"] = out.get("active_balance_at_breach")
    row["withdrawn_at_breach"] = out.get("withdrawn_profit_at_breach")
    row["safe_wealth"] = out.get("total_safe_wealth")
    return row


def walk(limit: int = 0, budget_s: float = 0.0, quiet: bool = False) -> dict:
    from python_bridge.catalog import cardfile
    t0 = time.time()
    files = []
    for dirpath, _dn, fns in os.walk(CAT):
        for f in fns:
            if f.endswith(".json") or f.endswith(".json.gz"):
                files.append(os.path.join(dirpath, f))
    files.sort()
    total = len(files)
    rows, read, broken = [], 0, 0
    for i, path in enumerate(files):
        if limit and read >= limit:
            break
        if budget_s and (time.time() - t0) > budget_s:
            break
        try:
            card = cardfile.read_json(path)
        except Exception:
            broken += 1
            continue
        r = extract(card)
        if r.get("study") in (None, "?"):
            r["study"] = os.path.basename(os.path.dirname(path))
        r["file"] = os.path.relpath(path, ROOT)
        rows.append(r)
        read += 1
        if not quiet and read % 2000 == 0:
            print("[t366] прочитано %d из %d, смертей %d, время %.0f с"
                  % (read, total, sum(1 for x in rows if x.get("stopped")),
                     time.time() - t0), flush=True)
        # ПРОМЕЖУТОЧНЫЙ ДАМП НЕ ИМЕЕТ ПРАВА РОНЯТЬ СЧЁТ. 21.09 он уронил:
        # OSError Errno 22 на записи в docs/reports убил обход на 18000
        # карточках из 255850, то есть сорок минут работы ради удобства.
        # Та же преходящая ошибка записи на этом дереве ловилась в тот день
        # трижды - похоже на антивирус или на чужое чтение того же файла.
        # Теперь: реже, через временный файл с переименованием, и молча.
        if not quiet and read % 20000 == 0:
            try:
                tmp = OUT_JSON + ".part"
                io.open(tmp, "w", encoding="utf-8").write(
                    json.dumps({"partial": True, "total_files": total,
                                "read": read, "rows": rows},
                               ensure_ascii=False))
                os.replace(tmp, OUT_JSON)
            except OSError as e:
                print("[t366] промежуточный дамп не записался (%s) - счёт идёт"
                      % e, flush=True)
    return {"partial": bool((limit and read >= limit)
                            or (budget_s and (time.time() - t0) > budget_s)),
            "total_files": total, "read": read, "broken": broken,
            "seconds": round(time.time() - t0, 1), "rows": rows}


def campaign_of(r: dict) -> str:
    """Каталог верхнего уровня под run_catalog; без пути - поле study."""
    p = str(r.get("file") or "").replace(chr(92), "/").split("/")
    if len(p) > 2 and p[0] == "run_catalog":
        return p[1]
    return str(r.get("study") or "?")


def render(res: dict) -> str:
    rows = res["rows"]
    known = [r for r in rows if r.get("known")]
    dead = [r for r in known if r.get("stopped")]
    from provenance import stamp
    L = ["T-366: ПЕРЕПИСЬ СМЕРТЕЙ В АРХИВЕ КАРТОЧЕК",
         stamp(profile="свой у каждой карточки (архив смешанный)",
               units={"деньги": "валюта депозита карточки: у большинства 10 000 USD, "
                                "у золотых xau_* до ~1 млн"},
               window="своё у каждой карточки",
               source="run_catalog/**/*.json.gz, payload.stop_out.outcome; "
                      "итог обхода docs/reports/T366_stopout_census.json"),
         "",
         "Вопрос оператора 20.09: изучить случаи, когда сет прибылен, но в какой-то",
         "момент уходит в стоп-аут. Первый шаг - узнать, есть ли такая популяция.",
         "Заданий ферме - ноль, всё уже записано в карточках.", "",
         "ПОКРЫТИЕ (а не заявление): файлов в архиве %d, ПРОЧИТАНО %d, не разобралось %d,"
         % (res["total_files"], res["read"], res["broken"]),
         "секунд %s, обход %s." % (res["seconds"],
                                   "НЕПОЛНЫЙ" if res["partial"] else "полный"),
         "",
         "ИЗ ПРОЧИТАННЫХ: блок стоп-аута есть у %d, нет у %d (у последних исход"
         % (len(known), len(rows) - len(known)),
         "НЕИЗВЕСТЕН - это не 'выжил').",
         "СМЕРТЕЙ: %d из %d карточек с известным исходом (%.2f%%)."
         % (len(dead), len(known), 100.0 * len(dead) / max(1, len(known))),
         ""]
    if dead:
        by_sym = {}
        for r in dead:
            by_sym.setdefault(r["symbol"], []).append(r)
        L += ["СМЕРТИ ПО СИМВОЛАМ (символ, смертей, известных, доля):"]
        kn_sym = {}
        for r in known:
            kn_sym.setdefault(r["symbol"], 0)
            kn_sym[r["symbol"]] += 1
        for s in sorted(by_sym, key=lambda x: -len(by_sym[x])):
            L.append("   %-10s %6d из %6d   %5.1f%%"
                     % (s, len(by_sym[s]), kn_sym.get(s, 0),
                        100.0 * len(by_sym[s]) / max(1, kn_sym.get(s, 0))))
        # Кампания - каталог ВЕРХНЕГО уровня. Поле study у walk-forward
        # карточек - имя фолда, и "fold0_IS" склеивало T13R_XAUUSD, T40A_GBPJPY
        # и ещё десяток серий в одну строку (найдено 27.09).
        L += ["", "СМЕРТИ ПО КАМПАНИЯМ (каталог верхнего уровня, первые 20;",
              "кампания, смертей, известных, доля):"]
        by_st, kn_st = {}, {}
        for r in known:
            c = campaign_of(r)
            kn_st[c] = kn_st.get(c, 0) + 1
            if r.get("stopped"):
                by_st[c] = by_st.get(c, 0) + 1
        for s in sorted(by_st, key=lambda x: -by_st[x])[:20]:
            L.append("   %-40s %6d из %6d   %5.1f%%"
                     % (s[:40], by_st[s], kn_st[s], 100.0 * by_st[s] / kn_st[s]))
        # СКОЛЬКО УЦЕЛЕЛО - это и есть вопрос оператора в деньгах. total_safe_wealth
        # в этом архиве - ВЫВЕДЕННАЯ до пробоя прибыль, а не деньги на счёте:
        # прибор проверяет равенство, а не верит названию поля (27.09).
        sw = [r for r in dead if isinstance(r.get("safe_wealth"), (int, float))]
        if sw:
            vals = sorted(float(r["safe_wealth"]) for r in sw)
            n = len(vals)
            same = sum(1 for r in sw
                       if isinstance(r.get("withdrawn_at_breach"), (int, float))
                       and abs(float(r["safe_wealth"]) - float(r["withdrawn_at_breach"])) < 0.01)
            share = sorted(float(r["safe_wealth"]) / float(r["balance_at_breach"])
                           for r in sw
                           if isinstance(r.get("balance_at_breach"), (int, float))
                           and r["balance_at_breach"] > 0)
            L += ["", "ЧТО УЦЕЛЕЛО В МОМЕНТ ПРОБОЯ (total_safe_wealth, %d карточек):" % n,
                  "   минимум %.0f, медиана %.0f, максимум %.0f"
                  % (vals[0], vals[n // 2], vals[-1]),
                  "   нулевых (уцелело ничего): %d из %d"
                  % (sum(1 for v in vals if v <= 0.0), n),
                  "   равно выведенной до пробоя прибыли (withdrawn_profit_at_breach): %d из %d"
                  % (same, n),
                  "   доля от баланса в момент пробоя: медиана %s"
                  % (("%.2f" % share[len(share) // 2]) if share else "-"),
                  "   ЧИТАТЬ ТАК: уцелело то, что вывод УЖЕ снял со счёта по правилу своей",
                  "   кампании; сам счёт в момент пробоя потерян. Остаток эквити после",
                  "   стоп-аута карточка не пишет."]
        prof = [r for r in dead
                if isinstance(r.get("withdrawn_at_breach"), (int, float))
                and r["withdrawn_at_breach"] > 0]
        L += ["", "СЕТОВ, КОТОРЫЕ УСПЕЛИ ОТДАТЬ ПРИБЫЛЬ ДО СМЕРТИ: %d из %d."
              % (len(prof), len(dead)),
              "Это и есть класс, названный оператором: прибылен, потом штопор."]
    else:
        L += ["СМЕРТЕЙ НЕ НАЙДЕНО СРЕДИ ПРОЧИТАННЫХ. Это НЕ значит, что их нет в",
              "архиве: обход мог не дойти. Смотри строку покрытия выше."]
    L += ["", "ГРАНИЦА КОРПУСА: карточка со стоп-аутом ОБРЕЗАНА в момент пробоя",
          "(--truncate-at-stop-out), поэтому она отвечает 'сколько уцелело' и не",
          "отвечает 'восстановился бы счёт сам'. Второй вопрос требует прогона без",
          "обрезки и в этой переписи не решается."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    bad = []
    # 1. ОТСУТСТВИЕ БЛОКА - ЭТО НЕИЗВЕСТНО, А НЕ ВЫЖИЛ
    r = extract({"payload": {"symbol": "X"}})
    if r.get("known") is not False or r.get("stopped") is not None:
        bad.append("карточка без блока стоп-аута прочитана как выжившая")
    # 2. выживший распознан
    alive = extract({"payload": {"stop_out": {"outcome": {"stopped_out": False,
                                                          "total_safe_wealth": 0.0}}}})
    if not alive.get("known") or alive.get("stopped") is not False:
        bad.append("выживший не распознан")
    # 3. мёртвый распознан вместе с уцелевшим богатством
    dead = extract({"payload": {"stop_out": {"outcome": {
        "stopped_out": True, "active_balance_at_breach": 120.0,
        "withdrawn_profit_at_breach": 55.0, "total_safe_wealth": 175.0}}}})
    if not dead.get("stopped") or dead.get("safe_wealth") != 175.0:
        bad.append("мёртвый разобран неверно: %r" % (dead,))
    # 3а. ВТОРАЯ РАСКЛАДКА КАРТОЧКИ. Первая редакция прибора знала только
    #     payload и объявляла исход НЕИЗВЕСТНЫМ у всех карточек раскладки
    #     test_runs - а у них payload нет вовсе. Перепись 20.09 из-за этого
    #     насчитала 45 смертей там, где их кратно больше (найдено 21.09).
    tr_dead = extract({"test_runs": [{"stop_out": {"outcome": {
        "stopped_out": True, "active_balance_at_breach": 12.0,
        "withdrawn_profit_at_breach": 0.0, "total_safe_wealth": 12.0}}}]})
    if not tr_dead.get("known") or not tr_dead.get("stopped"):
        bad.append("смерть в раскладке test_runs не распознана: %r" % (tr_dead,))
    if tr_dead.get("safe_wealth") != 12.0:
        bad.append("уцелевшее из раскладки test_runs не прочиталось")
    tr_alive = extract({"test_runs": [{"stop_out": {"outcome": {
        "stopped_out": False}}}]})
    if not tr_alive.get("known") or tr_alive.get("stopped") is not False:
        bad.append("выживший в раскладке test_runs не распознан")
    # и карточка БЕЗ обоих блоков по-прежнему НЕИЗВЕСТНА, а не выжила
    if extract({"test_runs": [{"trades": 5}]}).get("known") is not False:
        bad.append("карточка без блока в раскладке test_runs прочтена как выжившая")

    # 4. мусор не роняет прибор
    for junk in (None, [], "нет", {"payload": None}, {"payload": {"stop_out": []}}):
        try:
            extract(junk)
        except Exception as e:
            bad.append("мусор %r роняет разборщик: %s" % (junk, e))
    # 5. ОТЧЁТ ОБЯЗАН НАЗЫВАТЬ ПОКРЫТИЕ ЧИСЛОМ, иначе он повторит инцидент 19.09
    txt = render({"total_files": 1000, "read": 3, "broken": 0, "seconds": 1.0,
                  "partial": True, "rows": [dead, alive, r]})
    if "ПРОЧИТАНО 3" not in txt or "НЕПОЛНЫЙ" not in txt:
        bad.append("отчёт не называет покрытие честно")
    if "1 из 2" not in txt:
        bad.append("смерти считаются не от ИЗВЕСТНЫХ исходов: %r"
                   % [l for l in txt.split(chr(10)) if "СМЕРТЕЙ" in l])
    # 6. ОДИНАКОВОЕ ИМЯ ФОЛДА В РАЗНЫХ СЕРИЯХ - ДВЕ КАМПАНИИ, А НЕ ОДНА
    d1 = dict(dead, study="fold0_IS", symbol="XAUUSD",
              file="run_catalog/T13R_XAUUSD/fold0_IS/a.json.gz")
    d2 = dict(dead, study="fold0_IS", symbol="GBPJPY",
              file="run_catalog\\T40A_GBPJPY\\fold0_IS\\b.json.gz")
    txt2 = render({"total_files": 2, "read": 2, "broken": 0, "seconds": 1.0,
                   "partial": False, "rows": [d1, d2]})
    if "T13R_XAUUSD" not in txt2 or "T40A_GBPJPY" not in txt2:
        bad.append("кампании склеены по имени фолда")
    if "равно выведенной до пробоя прибыли" not in txt2:
        bad.append("отчёт не проверяет, что такое total_safe_wealth")
    if bad:
        print("САМОПРОВЕРКА t366_stopout_census: ПРОВАЛ")
        for b in bad:
            print("  * %s" % b)
        return 1
    print("САМОПРОВЕРКА t366_stopout_census: OK (отсутствие блока не путается с "
          "выживанием, покрытие названо числом, мусор не роняет)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=0, help="сколько карточек прочитать")
    ap.add_argument("--budget", type=float, default=0.0, help="потолок времени, с")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render-json", action="store_true",
                    help="перерисовать отчёт из готового json без нового обхода")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.render_json:
        # Обход стоит два часа; шапку отчёта меняют без него (27.09: строка
        # происхождения добавлена к переписи 21.09).
        res = json.load(io.open(OUT_JSON, encoding="utf-8"))
        txt = render(res)
        io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print(txt, end="")
        return 0
    res = walk(a.limit, a.budget, a.quiet)
    # ФИНАЛЬНАЯ ЗАПИСЬ С ПОВТОРОМ: терять два часа обхода из-за одной
    # преходящей ошибки записи - слишком дорого (урок 21.09).
    for attempt in range(5):
        try:
            tmp = OUT_JSON + ".part"
            io.open(tmp, "w", encoding="utf-8").write(
                json.dumps(res, ensure_ascii=False))
            os.replace(tmp, OUT_JSON)
            break
        except OSError as e:
            if attempt == 4:
                print("[t366] итог НЕ записан в json: %s" % e, flush=True)
            else:
                time.sleep(2.0)
    txt = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
