# -*- coding: utf-8 -*-
"""T-438: ДВА ОТВЕТА ПРО ВЫВОД ПРИБЫЛИ БЫЛИ ОДНИМ - СРАВНИВАЛИ РАЗНЫЕ ДЕПОЗИТЫ.

ЧТО БЫЛО ОПУБЛИКОВАНО 23.09 и оказалось неверно. По карточкам чемпионов
было сказано: "пол при выводе хуже у 13 ног из 20, стоп-аут в руке вывода
у 16 из 20, медиана отношения доходов минус 0.02". Рядом стояла машина
вывода T-276 с НУЛЁМ смертей на 1096 стартов, и противоречие выглядело
необъяснимым.

ГДЕ БЫЛА ОШИБКА. В карточке лежат руки на ДВУХ РАЗНЫХ ДЕПОЗИТАХ. T-411
посчитал для каждой ноги два требуемых капитала: под НАКОПЛЕНИЕ (прибыль
остаётся на счёте и служит подушкой) и под ВЫВОД (подушки нет по
построению), и второй больше первого в 3.45 раза по медиане. Карточка
несёт проверку обоих. Старое сравнение брало руку вывода на депозите под
НАКОПЛЕНИЕ и сравнивало её с базовой - то есть меряло не цену вывода, а
цену недокапитализации, уже названную в T-411.

ПОЭТОМУ ЭТОТ ПРИБОР СВЕРЯЕТ РУКИ ТОЛЬКО ВНУТРИ ОДНОГО ДЕПОЗИТА и
отказывается сравнивать через депозиты. Депозит каждой руки опознаётся по
таблице T-411: накопление, вывод или конфискация, с расстоянием до
ближайшего - чтобы опознание можно было проверить глазом.

ЧЕГО ПРИБОР НЕ МОЖЕТ. Когда вывод НЕ приводит к пробою, метрики руки
вывода совпадают с базовой до цента: доход считается по сделкам, а
просадка эквити - в абсолютных деньгах от своего пика. То есть карточка
показывает цену вывода ТОЛЬКО ЧЕРЕЗ СМЕРТЬ. Это ГРАНИЦА КОРПУСА, а не
долг: чтобы увидеть цену иначе, нужна машина вывода T-276, которая считает
ВЫНУТЫЙ КЭШ, а не итог счёта.

ЗАПУСК:
    python -X utf8 scripts/t438_withdraw_rule.py --self-test
    python -X utf8 scripts/t438_withdraw_rule.py
"""
# netprofit:ok - судит по net_profit_liquidation, берёт его из карточки.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись рук карточки, не вердикт рычага.
# rank:ok - ранжирования нет, ноги не отбираются.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

T411 = os.path.join(ROOT, "docs", "reports", "T411_ledger_floor.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T438_withdraw_rule.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T438_withdraw_rule.json")
#: Депозит руки опознаётся по ближайшему из трёх требуемых капиталов
#: T-411. Допуск в процентах: прогоны идут на депозите, округлённом до
#: десятков, поэтому точного равенства не бывает.
TOL_PCT = 2.0
#: ...и абсолютный допуск: депозит прогона округлён до десятков, поэтому у
#: ноги с требуемым капиталом в 245 долларов пять долларов округления - это
#: уже 2%. Без этого допуска две ноги выпадают из свода молча.
TOL_ABS = 10.0
KINDS = (("need_accum", "накопление"), ("need_wdr", "вывод"),
         ("need_conf", "конфискация"))


def deposit_kind(dep, row):
    """Какому из трёх требуемых капиталов отвечает депозит руки.

    Возвращает (имя, расстояние в процентах) или (None, None), если ни
    один не ближе допуска. Расстояние печатается всегда: опознание по
    близости обязано быть проверяемым глазом, а не приниматься на веру.
    """
    if not row or not dep:
        return None, None
    best, bestd = None, None
    for key, name in KINDS:
        v = row.get(key)
        if not v:
            continue
        d = 100.0 * abs(float(dep) - float(v)) / float(v)
        if bestd is None or d < bestd:
            best, bestd = name, d
    if bestd is None:
        return None, None
    near = dict((name, abs(float(dep) - float(row[key])))
                for key, name in KINDS if row.get(key))
    if bestd > TOL_PCT and near.get(best, 1e9) > TOL_ABS:
        return None, bestd
    return best, bestd


def is_withdraw(run):
    """Рука выводящая? Метка режима сильнее косвенных признаков.

    У старых прогонов поля ledger_mode нет вовсе. Для них признаком
    служит вынутая при пробое прибыль: она не может быть положительной
    у накапливающей руки. Признак НАЗВАН отдельно и в таблице помечен,
    чтобы вывод по метке и вывод по улике не смешивались.
    """
    m = run.get("ledger_mode")
    if m in ("withdraw", "sweep"):
        return True, "метка"
    if m == "none":
        return False, "метка"
    out = (run.get("stop_out") or {}).get("outcome") or {}
    if float(out.get("withdrawn_profit_at_breach") or 0.0) > 0.0:
        return True, "улика"
    return False, "умолчание"


def stopped(run):
    return bool(((run.get("stop_out") or {}).get("outcome") or {})
                .get("stopped_out"))


def same_numbers(a, b):
    """Метрики совпадают до цента - значит вывод НИЧЕГО не изменил в
    записи. Это не признак того, что вывода не было: без пробоя он и не
    может изменить ни доход по сделкам, ни просадку в абсолюте."""
    keys = ("net_profit_liquidation", "equity_max_drawdown", "trades")
    return all(a.get(k) == b.get(k) for k in keys)


def pair_by_deposit(runs, row=None):
    """Пары рук ВНУТРИ одного депозита. Через депозиты не сравниваем.

    Возвращает список записей по депозитам; руки без пары не молчат, а
    получают пометку - непарная рука это половина опыта, и делать вид,
    что её нет, нельзя.
    """
    groups = {}
    for r in runs or []:
        d = r.get("deposit")
        if not d:
            continue
        groups.setdefault(round(float(d), 2), []).append(r)
    out = []
    for dep in sorted(groups):
        base, wdr, how = None, None, None
        for r in groups[dep]:
            w, src = is_withdraw(r)
            if w and wdr is None:
                wdr, how = r, src
            elif not w and base is None:
                base = r
        kind, dist = deposit_kind(dep, row)
        rec = {"deposit": dep, "kind": kind, "kind_dist_pct": dist,
               "how": how, "arms": len(groups[dep])}
        if base:
            rec["base"] = {"income": base.get("net_profit_liquidation"),
                           "floor": base.get("equity_max_drawdown"),
                           "trades": base.get("trades"),
                           "stopped": stopped(base)}
        if wdr:
            o = (wdr.get("stop_out") or {}).get("outcome") or {}
            rec["wdr"] = {"income": wdr.get("net_profit_liquidation"),
                          "floor": wdr.get("equity_max_drawdown"),
                          "trades": wdr.get("trades"),
                          "stopped": stopped(wdr),
                          "withdrawn": o.get("withdrawn_profit_at_breach")}
        if base and wdr:
            rec["identical"] = same_numbers(base, wdr)
        else:
            rec["unpaired"] = "нет базовой" if wdr else "нет выводящей"
        out.append(rec)
    return out


def _selftest() -> int:
    row = {"need_accum": 760.0, "need_wdr": 4950.0, "need_conf": 5640.0}

    # 1. ДЕПОЗИТ ОПОЗНАЁТСЯ ПО БЛИЖАЙШЕМУ, и расстояние возвращается
    #    всегда: опознание по близости обязано быть проверяемым.
    k, d = deposit_kind(770.0, row)
    assert k == "накопление" and d < TOL_PCT, (k, d)
    k2, d2 = deposit_kind(4950.0, row)
    assert k2 == "вывод" and d2 == 0.0, (k2, d2)

    # 2. ДАЛЁКИЙ ДЕПОЗИТ НЕ ОПОЗНАЁТСЯ, а не приписывается ближайшему:
    #    90000 в карточках - это прогон совсем другого замысла.
    k3, d3 = deposit_kind(90000.0, row)
    assert k3 is None and d3 is not None, (k3, d3)

    # 2b. МАЛЫЙ ДЕПОЗИТ ОКРУГЛЁН ДО ДЕСЯТКОВ, и пять долларов округления
    #     на капитале в 245 - это уже больше 2%. Абсолютный допуск держит
    #     такую ногу в своде вместо молчаливого "не опознан".
    small = {"need_accum": 245.0, "need_wdr": 1817.0, "need_conf": 1946.0}
    k4, d4 = deposit_kind(250.0, small)
    assert k4 == "накопление" and d4 > TOL_PCT, (k4, d4)
    #     но ВТРОЕ дальше - уже не округление, и опознания нет.
    assert deposit_kind(275.0, small)[0] is None

    # 3. МЕТКА СИЛЬНЕЕ УЛИКИ. Рука с ledger_mode none не становится
    #    выводящей от того, что в пробое записана вынутая прибыль.
    tricky = {"ledger_mode": "none", "stop_out": {"outcome": {
        "withdrawn_profit_at_breach": 500.0}}}
    assert is_withdraw(tricky) == (False, "метка")
    assert is_withdraw({"stop_out": {"outcome": {
        "withdrawn_profit_at_breach": 500.0}}}) == (True, "улика")
    assert is_withdraw({}) == (False, "умолчание")

    # 4. ЧЕРЕЗ ДЕПОЗИТЫ НЕ СРАВНИВАЕМ - это и есть цена всей задачи.
    #    Две пары на разных депозитах дают ДВЕ записи, а не одну.
    runs = [
        {"deposit": 760, "ledger_mode": "none", "net_profit_liquidation": 100.0,
         "equity_max_drawdown": 50.0, "trades": 10},
        {"deposit": 760, "ledger_mode": "withdraw", "net_profit_liquidation": -5.0,
         "equity_max_drawdown": 80.0, "trades": 3,
         "stop_out": {"outcome": {"stopped_out": True,
                                  "withdrawn_profit_at_breach": 7.0}}},
        {"deposit": 4950, "ledger_mode": "none", "net_profit_liquidation": 100.0,
         "equity_max_drawdown": 50.0, "trades": 10},
        {"deposit": 4950, "ledger_mode": "withdraw", "net_profit_liquidation": 100.0,
         "equity_max_drawdown": 50.0, "trades": 10},
    ]
    got = pair_by_deposit(runs, row)
    assert len(got) == 2, got
    assert got[0]["kind"] == "накопление" and got[1]["kind"] == "вывод"
    assert got[0]["wdr"]["stopped"] is True
    assert got[0]["identical"] is False
    # 5. СОВПАДЕНИЕ ДО ЦЕНТА РАСПОЗНАЁТСЯ: без пробоя вывод не может
    #    изменить ни доход по сделкам, ни просадку в абсолюте.
    assert got[1]["identical"] is True, got[1]
    assert got[1]["wdr"]["stopped"] is False

    # 6. НЕПАРНАЯ РУКА НЕ МОЛЧИТ. Половина опыта, выданная за целый, -
    #    это ровно та ошибка, ради которой прибор написан.
    solo = pair_by_deposit([runs[3]], row)
    assert solo[0].get("unpaired") == "нет базовой", solo

    # 6b. ДЕПОЗИТ ЗОНДА ОКРУГЛЯЕТСЯ ВВЕРХ ДО ДЕСЯТКОВ - так же, как его
    #     округляли, строя руки карточки. Округление ВНИЗ дало бы капитал
    #     меньше требуемого, и смерть означала бы не то.
    assert next_ten(5643.0) == 5650.0, next_ten(5643.0)
    assert next_ten(6033.0) == 6040.0, next_ten(6033.0)
    assert next_ten(5640.0) == 5640.0
    #     и список ног зонда закрыт: это проверка названных, а не поиск.
    assert PROBE_LEGS == ("EURCAD", "NZDCAD")

    # 7. ПУСТАЯ КАРТОЧКА НЕ ПАДАЕТ И НЕ ВЫДУМЫВАЕТ СТРОК.
    assert pair_by_deposit([], row) == []
    assert pair_by_deposit(None, None) == []

    print("t438_withdraw_rule: 9 самопроверок пройдено")
    return 0


def book_of(card):
    """Книга издержек ОДНОЙ карточки, коротким словом для колонки.

    Заведено 24.09 после того, как свод "умерли 2 из 19" оказался ровно
    списком карточек БЕЗ СПРЕДА. Книга обязана стоять в строке, а не
    только в шапке: иначе смешение видно лишь в сумме.
    """
    import costbook
    b = costbook.books_of([card]) if card else {}
    if not b:
        return "?"
    name = str(list(b)[0])
    return "без спреда" if "СПРЕД" in name.upper() else "платная"


def render(per, t411rows, cards=None, books=None):
    import costbook
    import provenance
    import statistics as st
    L = ["T-438: ЦЕНА ВЫВОДА ПРИБЫЛИ - ЭТО ТРЕБУЕМЫЙ КАПИТАЛ, А НЕ СМЕРТЬ"]
    L.append(provenance.stamp(
        profile="ПЛАТНАЯ книга (карточки паспортных кампаний)",
        units={"ног": len(per), "допуск опознания депозита, %": TOL_PCT},
        window="2022-06-01..2026-07-15",
        source="test_runs карточек чемпионов; требуемые капиталы - "
               "docs/reports/T411_ledger_floor.json"))
    # КНИГА ИЗДЕРЖЕК НАЗЫВАЕТСЯ ЯВНО: числа берутся из карточек, а в
    # корпусе есть и бесплатные прогоны. Без этой строки таблица читается
    # как платная, и за это проект уже платил перепрогоном.
    L.append(costbook.header_line(cards or []))
    L.append("")
    L.append("СТАРОЕ СРАВНЕНИЕ БЫЛО НЕПРАВОМЕРНЫМ: оно брало руку вывода на")
    L.append("депозите под НАКОПЛЕНИЕ и сравнивало с базовой. Это цена")
    L.append("недокапитализации, а не цена вывода. Здесь руки сверяются")
    L.append("только внутри ОДНОГО депозита.")
    L.append("")
    L.append("%-8s %-11s %10s %-13s %11s %11s %10s %10s %7s"
             % ("нога", "книга", "депозит", "это капитал", "доход база",
                "доход вывод", "пол база", "пол вывод", "стоп"))
    tiers = {}
    for sym in sorted(per):
        for rec in per[sym]:
            bk = (books or {}).get(sym, "?")
            if "base" not in rec or "wdr" not in rec:
                L.append("%-8s %-11s %10.0f %-13s  НЕПАРНАЯ РУКА: %s"
                         % (sym, bk, rec["deposit"], rec["kind"] or "?",
                            rec.get("unpaired")))
                continue
            b, w = rec["base"], rec["wdr"]
            L.append("%-8s %-11s %10.0f %-13s %11.2f %11.2f %10.2f %10.2f %7s"
                     % (sym, bk, rec["deposit"], rec["kind"] or "?",
                        b["income"] or 0.0,
                        w["income"] or 0.0, b["floor"] or 0.0,
                        w["floor"] or 0.0, "ДА" if w["stopped"] else "нет"))
            t = tiers.setdefault(rec["kind"] or "не опознан",
                                 {"n": 0, "dead": 0, "same": 0})
            t["n"] += 1
            t["dead"] += 1 if w["stopped"] else 0
            t["same"] += 1 if rec.get("identical") else 0
    L.append("")
    L.append("СВОД ПО ЯРУСАМ КАПИТАЛА")
    L.append("%-14s %6s %8s %14s" % ("капитал", "пар", "смертей", "совпало"))
    for name in ("накопление", "вывод", "конфискация", "не опознан"):
        t = tiers.get(name)
        if not t:
            continue
        L.append("%-14s %6d %8d %14d" % (name, t["n"], t["dead"], t["same"]))
    L.append("")
    rows = {r["symbol"]: r for r in t411rows}
    rat = [r["need_wdr"] / r["need_accum"] for r in t411rows
           if r.get("need_accum") and r.get("need_wdr")]
    if rat:
        L.append("ВО СКОЛЬКО РАЗ ВЫВОД ДОРОЖЕ НАКОПЛЕНИЯ ПО КАПИТАЛУ:")
        L.append("  медиана %.2f, наименьшее %.2f, наибольшее %.2f (ног %d)"
                 % (st.median(rat), min(rat), max(rat), len(rat)))
    dead_w = [s for s in per for rec in per[s]
              if rec.get("kind") in ("вывод", "конфискация")
              and (rec.get("wdr") or {}).get("stopped")]
    L.append("")
    L.append("НОГИ, ГДЕ ДАЖЕ КАПИТАЛ ПОД ВЫВОД НЕ СПАС: %s"
             % (", ".join(sorted(set(dead_w))) or "нет"))
    nosp = sorted(s for s, v in (books or {}).items() if v == "без спреда")
    if nosp:
        L.append("  А КАРТОЧКИ БЕЗ СПРЕДА В КОРПУСЕ - ЭТО: %s"
                 % ", ".join(nosp))
        if set(nosp) == set(dead_w) and dead_w:
            L.append("  СПИСКИ СОВПАДАЮТ ПОЛНОСТЬЮ. Читать «пол не держит у")
            L.append("  двух ног» нельзя: это ровно те ноги, чей мир издержек")
            L.append("  другой, и капитал для них считан в том же мире.")
    for s in sorted(set(dead_w)):
        r = rows.get(s) or {}
        L.append("  %-8s требовалось под вывод %.0f, под конфискацию %.0f"
                 % (s, r.get("need_wdr") or 0, r.get("need_conf") or 0))
    L.append("")
    L.append("ЧИТАТЬ ТАК: без пробоя метрики руки вывода СОВПАДАЮТ с базовой")
    L.append("до цента - доход считается по сделкам, просадка в абсолюте от")
    L.append("своего пика. Карточка показывает цену вывода только через")
    L.append("смерть. Это ГРАНИЦА КОРПУСА: цену иначе считает машина T-276,")
    L.append("которая меряет ВЫНУТЫЙ КЭШ, а не итог счёта.")
    return "\n".join(L) + "\n"


#: Ноги, у которых рука вывода умерла на капитале, посчитанном ПОД ВЫВОД.
#: Список закрыт нарочно: это проверка названных двух, а не поиск новых.
PROBE_LEGS = ("EURCAD", "NZDCAD")
PROBE_OUT = os.path.join(ROOT, "docs", "reports", "T444_conf_probe.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"


def next_ten(x):
    """Депозит прогона округляется ВВЕРХ до десятков - так же, как его
    округляли, когда строили руки карточки."""
    import math
    return float(int(math.ceil(float(x) / 10.0)) * 10)


def probe(rows):
    """T-444: те же две ноги на КОНФИСКАЦИОННОМ капитале, режим withdraw.

    ДВЕ КНИГИ ИЗДЕРЖЕК, И ЭТО НЕ ИЗБЫТОЧНОСТЬ. Обнаружено 24.09: EURCAD и
    NZDCAD - единственные две карточки корпуса, посчитанные БЕЗ СПРЕДА, и
    они же единственные две, чья рука вывода умерла на капитале под вывод.
    Совпадение слишком точное, чтобы принимать его за совпадение.
    Поэтому каждая нога идёт ДВАЖДЫ:
      * БЕЗ ПАДА - повторяет мир карточки, из которой взято требование, и
        изолирует единственный меняемый параметр, депозит;
      * С ПАДОМ КНИГИ - мир, в котором мы реально торгуем.
    Сравнивать их между собой нельзя (разные книги), и каждая отвечает на
    свой вопрос. Без первой опыт мерил бы книгу вместо капитала; без
    второй ответ не относился бы к нашим деньгам.

    Гипотеза, записанная до прогона: конфискационный капитал обе ноги
    спасёт, потому что у двух пар из двух, шедших на нём, смертей нет.
    """
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    from t414_cliff_map import champions
    import time as _t
    by = {r["symbol"]: r for r in rows}
    chs = {c["symbol"]: c for c in champions()}
    out = {}
    for sym in PROBE_LEGS:
        r, ch = by.get(sym), chs.get(sym)
        if not r or not ch:
            print("[конфискация] %s: нет строки T-411 или чемпиона" % sym,
                  flush=True)
            continue
        dep = next_ten(r.get("need_conf") or 0)
        if not dep:
            continue
        from t215_realmoney import book_pad
        try:
            pad = float(book_pad(sym, "robo") or 0.0)
        except Exception:                                    # noqa: BLE001
            pad = 0.0
        arms = [("как карточка (БЕЗ СПРЕДА)", None)]
        if pad > 0:
            arms.append(("платная книга, пад %.2f пипса" % pad, pad))
        else:
            print("[конфискация] %s: пад книги неизвестен - платной руки не "
                  "будет, и это сказано в отчёте" % sym, flush=True)
        out[sym] = {"need_wdr": r.get("need_wdr"),
                    "need_conf": r.get("need_conf"),
                    "deposit": dep, "arms": {}}
        for label, pd in arms:
            t0 = _t.time()
            patch = {"spread_pad_pips": pd} if pd is not None else None
            try:
                m = run_fixed_pass(
                    RunCatalog(os.path.join(ROOT, "run_catalog",
                                            ch["catalog"])),
                    ch["run_id"], sym, dep, "withdraw",
                    date_from=D_FROM, date_to=D_TO, save=False,
                    require_cache=True,
                    cache_dir=os.path.join(ROOT, "tick_cache"),
                    config_patch=patch)
            except Exception as e:                           # noqa: BLE001
                print("[конфискация] %s / %s ОТКАЗ %r" % (sym, label, e),
                      flush=True)
                continue
            so = (m.get("stop_out") or {})
            o = so.get("outcome") or {}
            rec = {"income": m.get("net_profit_liquidation"),
                   "floor": abs(m.get("equity_max_drawdown") or 0.0),
                   "trades": m.get("trades"),
                   "stopped": bool(o.get("stopped_out")),
                   "breach_time": so.get("time"),
                   "withdrawn": o.get("withdrawn_profit_at_breach")}
            out[sym]["arms"][label] = rec
            print("[конфискация] %-8s %-30s депозит %8.0f доход %10.2f "
                  "пол %9.2f сделок %5s стоп %s %s (%.0f с)"
                  % (sym, label, dep, rec["income"] or 0.0, rec["floor"],
                     rec["trades"], "ДА" if rec["stopped"] else "нет",
                     rec["breach_time"] or "", _t.time() - t0), flush=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--probe", action="store_true",
                    help="T-444: две ноги на конфискационном капитале")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if a.probe:
        with open(T411, encoding="utf-8") as f:
            rows = json.load(f)["rows"]
        res = probe(rows)
        with open(PROBE_OUT, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        if not res:
            return 1
        print()
        print("ВЫЖИВАНИЕ НА КОНФИСКАЦИОННОМ КАПИТАЛЕ, ПО КНИГАМ ОТДЕЛЬНО")
        print("(сравнивать книги между собой НЕЛЬЗЯ - это разные миры)")
        for sym in sorted(res):
            for label, rec in (res[sym].get("arms") or {}).items():
                print("  %-8s %-30s %s" % (sym, label,
                                           "УМЕРЛА" if rec["stopped"]
                                           else "выжила"))
        print("ПРЕДСКАЗАНИЕ T-444 БЫЛО: спасёт обе.")
        print("НАХОДКА 24.09, МЕНЯЮЩАЯ ЧТЕНИЕ: эти две ноги - единственные")
        print("две карточки корпуса БЕЗ СПРЕДА, и они же единственные две,")
        print("чья рука вывода умерла на капитале под вывод.")
        return 0

    from t414_cliff_map import champions
    from python_bridge.catalog import cardfile
    with open(T411, encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    by_sym = {r["symbol"]: r for r in rows}
    per, cards, books = {}, [], {}
    for c in champions():
        cat = os.path.join(ROOT, "run_catalog", c["catalog"])
        hits = [x for x in cardfile.card_paths(cat) if c["run_id"][:8] in x]
        if not hits:
            print("[вывод] %s: карточки нет, пропуск" % c["symbol"], flush=True)
            continue
        d = cardfile.read_json(hits[0])
        cards.append(d)
        books[c["symbol"]] = book_of(d)
        per[c["symbol"]] = pair_by_deposit(d.get("test_runs"),
                                           by_sym.get(c["symbol"]))
    text = render(per, rows, cards, books)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(per, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
