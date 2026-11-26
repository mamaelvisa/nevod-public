# -*- coding: utf-8 -*-
"""T-367: контрфакт на КОНФИГАХ КЛАССА, а не на чемпионах.

ЗАЧЕМ. Кампания T-362 применила лекарство от висяка к пяти паспортным
чемпионам - у них доля украденного ОТРИЦАТЕЛЬНА 5 из 5, а висяк занимает
1-11% окна. У класса, про который спрашивал оператор, висяк занимает 73-92%
окна и живёт 255-998 суток. То есть 90 заданий и 60 минут фермы ушли на
вопрос "помогает ли капитуляция тому, кому нечего капитулировать" (T-364,
docs/reports/T364_operator_answer.txt, шаг 1 раздела 5).

ЧТО ЗДЕСЬ ДЕЛАЕТСЯ. Берутся конфиги класса УКРАДЕНА из паспортных пулов тех
же пяти ног и прогоняются движком тремя руками: контроль, тупое закрытие в
720 ч и мягкое сжатие цели на том же пороге. Впервые лекарство встречается с
болезнью.

ОТБОР СЛУЧАЙНЫЙ, И ЭТО ПРИНЦИПИАЛЬНО. Класс задан СТРУКТУРНО (у стороны висяк
>= 720 ч, он убыточен, сторона в минусе, вторая в плюсе) - по деньгам здесь
не ранжируется ничто. Какие именно конфиги класса поедут на ферму, решает
жребий с постоянным зерном, поровну с каждой ноги. Взять "самые тяжёлые"
случаи класса значило бы отобрать по исходу, и полоса ответила бы на вопрос,
которого никто не задавал. Правило применяется ко ВСЕМ рукам одинаково - это
УПРАВЛЕНИЕ, и под запрет ранжирования оно не подпадает.

ПРЕДСКАЗАНИЕ ЗАПИСАНО В T-367 ДО ПРОГОНА.
"""
import argparse
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362           # noqa: E402
import t364_stolen_side as SS                 # noqa: E402

DATE_FROM, DATE_TO = T362.DATE_FROM, T362.DATE_TO
DEPOSIT = T362.DEPOSIT
STUDY = "t367_class_cf"

HEAD_T = 720.0            # порог правила: тот же, что у заголовочной руки T-364
FRAC = 0.8                # доля сжатия: рука, давшая единственную строгую победу T-362
SEED = 20260920           # зерно жребия - постоянное и названное
PER_LEG = 2               # по скольку конфигов класса с каждой ноги


def resolve(sym: str, cat: str, run_id: str) -> str:
    """Путь карточки по её run_id. Карточки это *.json.gz, glob по *.json даёт ноль,
    поэтому список берётся у cardfile, а не у os.listdir."""
    from python_bridge.catalog import cardfile
    for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", cat)):
        if run_id and run_id in os.path.basename(p):
            return p
    return ""


def class_cards(limit: int = 0) -> dict:
    """Пути карточек класса УКРАДЕНА по ногам. Ничего не ранжирует."""
    data = SS.collect(limit=limit)
    out = {}
    for sym, cat in SS.LEGS:
        d = data.get(sym) or {}
        got = []
        for f in (d.get("facts") or []):
            c = SS.classify(f)
            if c.get("class") != "УКРАДЕНА":
                continue
            path = resolve(sym, cat, f.get("run_id") or "")
            if not path:
                print("[t367] %s: карточка %s не нашлась по run_id - пропущена"
                      % (sym, f.get("run_id")), flush=True)
                continue
            got.append((path, c))
        out[sym] = got
    return out


def pick(cards: dict, per_leg: int = PER_LEG, seed: int = SEED) -> list:
    """ЖРЕБИЙ, а не выбор. Поровну с каждой ноги, зерно постоянное."""
    rnd = random.Random(seed)
    out = []
    for sym, _cat in SS.LEGS:
        got = sorted(cards.get(sym) or [], key=lambda x: str(x[0]))
        if not got:
            print("[t367] %s: конфигов класса НЕТ - нога в поле не входит" % sym,
                  flush=True)
            continue
        take = got if len(got) <= per_leg else rnd.sample(got, per_leg)
        for path, c in take:
            out.append((sym, path, c))
    return out


def arms_for(cfg: dict) -> dict:
    """Три руки на один конфиг класса. Правило - ко ВСЕМ сторонам одинаково."""
    return {
        "control": dict(cfg),
        "cut_h%d" % int(HEAD_T): T362._cut(cfg, HEAD_T),
        "dec_h%d_f%g" % (int(HEAD_T), FRAC): T362._set(cfg, HEAD_T, FRAC),
    }


def catalog(symbol: str, tag: str) -> str:
    return os.path.join(ROOT, "run_catalog",
                        "T367_CLASS_%s_%s" % (symbol.upper(), tag))


def _cfg_of(path: str, symbol: str, profile: str = "robo") -> dict:
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    cfg = dict((cardfile.read_json(path).get("config") or {}))
    cfg.pop("symbol", None)
    rm.set_profile(profile)
    pad = float(rm.book_pad(symbol, profile))
    if pad <= 0.0:
        raise SystemExit("[t367] пад книги для %s равен нулю - рука ушла бы в "
                         "бесплатный мир" % symbol)
    cfg["spread_pad_pips"] = pad
    return cfg


def plan(limit: int, profile: str) -> int:
    sel = pick(class_cards(limit))
    print("[t367] конфигов класса в поле: %d (жребий, зерно %d, по %d с ноги)"
          % (len(sel), SEED, PER_LEG))
    for sym, path, c in sel:
        print("   %-8s %-44s жертва %s" % (sym, os.path.basename(str(path))[:44],
                                           c.get("victim")))
    print("   заданий всего: %d (по 3 руки на конфиг)" % (3 * len(sel)))
    return 0


def run(limit: int, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import farm_cache_warm as FW

    sel = pick(class_cards(limit))
    if not sel:
        print("[t367] конфигов класса не нашлось - поле пусто")
        return 1
    warmed = set()
    rc = 0
    for i, (sym, path, c) in enumerate(sel, 1):
        tag = os.path.splitext(os.path.splitext(os.path.basename(str(path)))[0])[0]
        tag = tag[-12:]
        cfg = _cfg_of(str(path), sym, profile)
        j = arms_for(cfg)
        cat = catalog(sym, tag)
        print("[t367] %d/%d %s %s: %d руки -> %s"
              % (i, len(sel), sym, tag, len(j), cat), flush=True)
        if sym not in warmed:
            ok_warm, lines = FW.warm(sym.upper(), DATE_FROM, DATE_TO)
            for l in lines:
                print("[прогрев] %s" % l, flush=True)
            warmed.add(sym)
        res, fail = dispatch_configs(
            STUDY, j, sym.upper(), DATE_FROM, DATE_TO, T362.flags(), cat,
            mem_per_worker_mb=mem_per_worker_for(sym.upper(), DATE_FROM, DATE_TO),
            local_per_worker_gb=3.0, local_cap=0,
            job_timeout=14400, allow_local_fallback=False,
            remote_max_workers=remote_max_workers)
        rc |= study_exit(STUDY, res, fail)
    return rc


def report(limit: int, profile: str) -> int:
    from edge_columns import card_cycles
    from verdict_table import render
    sel = pick(class_cards(limit))
    seen = 0
    for sym, path, c in sel:
        tag = os.path.splitext(os.path.splitext(os.path.basename(str(path)))[0])[0]
        tag = tag[-12:]
        cat = catalog(sym, tag)
        rows = T362._rows(cat)
        if not rows or not any(n == "control" for n, _m, _cd in rows):
            continue
        seen += 1
        full = [(n, m, card_cycles(card)) for n, m, card in rows]
        print(render(full, DATE_TO, DEPOSIT,
                     title="T-367 КЛАСС УКРАДЕНА: %s %s (жертва %s), %s..%s, депозит %d"
                           % (sym, tag, c.get("victim"), DATE_FROM, DATE_TO, DEPOSIT)),
              end="")
        print()
    if not seen:
        print("[t367] готовых каталогов нет")
        return 1
    print("ЧИТАТЬ ТАК. Это КОНФИГИ КЛАССА, а не чемпионы: у жертвы висяк >= 720 ч,")
    print("он убыточен, её сторона в минусе, вторая в плюсе. Впервые лекарство")
    print("встречается с болезнью. Предсказание T-367 до прогона: доход упадёт и")
    print("здесь, а ПОЛ вырастет СИЛЬНЕЕ, чем у чемпионов (там +47.7..+420.8%),")
    print("строгих побед 0-2 из 10. Промах в сторону выигрыша и есть искомый эдж.")
    print("ОТБОР КОНФИГОВ - ЖРЕБИЙ с зерном %d, не ранг: класс задан структурно."
          % SEED)
    return 0


def self_test() -> int:
    bad = []
    # 1. ЖРЕБИЙ ВОСПРОИЗВОДИМ и не зависит от порядка чтения каталога
    fake = {s: [("p%d_%s" % (i, s), {"victim": "buy"}) for i in range(10)]
            for s, _c in SS.LEGS}
    a = pick(fake, per_leg=2, seed=1)
    b = pick({k: list(reversed(v)) for k, v in fake.items()}, per_leg=2, seed=1)
    if [x[1] for x in a] != [x[1] for x in b]:
        bad.append("жребий зависит от порядка чтения каталога - воспроизвести нельзя")
    if len(a) != 2 * len(SS.LEGS):
        bad.append("жребий взял не по 2 с ноги: %d" % len(a))
    if pick(fake, per_leg=2, seed=2) == a:
        bad.append("зерно ни на что не влияет - это не жребий")

    # 2. ПУСТАЯ НОГА НЕ РОНЯЕТ И НЕ ПОДМЕНЯЕТСЯ ЧУЖОЙ
    thin = dict(fake)
    thin[SS.LEGS[0][0]] = []
    c = pick(thin, per_leg=2, seed=1)
    if len(c) != 2 * (len(SS.LEGS) - 1):
        bad.append("пустая нога обработана неверно: %d" % len(c))

    # 3. ТРИ РУКИ, И ПРАВИЛО ИДЁТ НА ОБЕ СТОРОНЫ (здесь это НАМЕРЕННО: правило
    #    есть управление, а не адресное лечение; адресное живёт в T-365)
    base = {"lots_base_buy": 0.01}
    j = arms_for(base)
    if sorted(j) != ["control", "cut_h720", "dec_h720_f0.8"]:
        bad.append("руки не те: %r" % sorted(j))
    for side in ("buy", "sell"):
        if j["cut_h720"].get("close_basket_at_age_hours_base_%s" % side) != 720.0:
            bad.append("тупое закрытие не взвелось на %s" % side)
        if j["dec_h720_f0.8"].get("take_profit_decay_frac_base_%s" % side) != 0.8:
            bad.append("сжатие не взвелось на %s" % side)
    if j["control"] != base:
        bad.append("контроль не равен исходному конфигу")

    # 4. КЛАССИФИКАТОР НЕ ПУТАЕТ ОКУПИВШИЙСЯ ВИСЯК С УКРАДЕННОЙ СТОРОНОЙ -
    #    это встречное объяснение, которое убило бы всю идею
    def mk(bp, bmax, blp, sp, smax, slp):
        return {"sides": {"buy": {"n": 5, "profit": bp, "maxh": bmax,
                                  "long_profit": blp},
                          "sell": {"n": 5, "profit": sp, "maxh": smax,
                                   "long_profit": slp}}}
    if SS.classify(mk(-100.0, 1000.0, -90.0, 50.0, 10.0, 0.0))["class"] != "УКРАДЕНА":
        bad.append("настоящая украденная сторона не распознана")
    if SS.classify(mk(100.0, 1000.0, 90.0, 50.0, 10.0, 0.0))["class"] == "УКРАДЕНА":
        bad.append("ОКУПИВШИЙСЯ висяк зачтён украденной стороной")
    if SS.classify(mk(-100.0, 10.0, 0.0, 50.0, 10.0, 0.0))["class"] != "ЧИСТО":
        bad.append("сторона без висяка зачтена классом")

    if bad:
        print("САМОПРОВЕРКА t367_class_counterfactual: ПРОВАЛ")
        for b in bad:
            print("  * %s" % b)
        return 1
    print("САМОПРОВЕРКА t367_class_counterfactual: OK (жребий воспроизводим и не "
          "зависит от порядка, окупившийся висяк не путается с украденной стороной)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--limit", type=int, default=0,
                    help="читать не весь пул (для мини)")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=8)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        return report(a.limit, a.profile)
    if a.run:
        return run(a.limit, a.profile, a.remote_max_workers)
    return plan(a.limit, a.profile)


if __name__ == "__main__":
    sys.exit(main())
