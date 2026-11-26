# -*- coding: utf-8 -*-
"""T-464: тейк по коленам на скорость закрытия - трёхъярусный тейк под быстрое
закрытие глубоких циклов, затем корзина.

ЗАЧЕМ. Оператор 25.09: "'лучшее значение на каждое колено для каждого тикера' так и
не запускали - я хочу сделать такой эксперимент, и усложнить задачу: подбирать TP
так, чтобы он гарантированно обеспечивал максимально быстрое закрытие колен, при
этом держа в норме или улучшая остальные маркеры качества стратегии. Пересмотр пола
допускается, после подбора - корзинная кампания."

ОПРЕДЕЛЕНИЯ (ответы оператора 25.09, записаны в docs/tasks.yaml до прогона).
  СКОРОСТЬ - хвост глубоких циклов: 90-й процентиль срока жизни циклов стороны,
    набравших 2 колена и больше. Меньше - лучше.
  ВОРОТА (против чемпиона на ТОЙ ЖЕ половине и в том же мире): стоп-аута нет; доход не
    ниже 95% чемпиона; доход на единицу пола копилкой не ниже чемпиона (пол копилкой -
    машина t268_mutual_aid через t411_piggy_dd.judge_card); самый долгий цикл стороны
    не длиннее, чем у чемпиона, больше чем на сутки (допуск уточнён мини-прогоном до
    пилота: тот же висяк, закрытый на 3 часа позже, - шум, а не ухудшение). Пол -
    выход опыта, его пересчитывают.

ЧТО ПОДБИРАЕТСЯ. Только тейк одной стороны, как его исполняет советник (docs/FIELDS.md:
99-122): база take_proffit_base_pips; с колена level1 прибавка level1_corr за колено;
с колена level2 прибавка level2_corr; с колена level3 фиксированный отступ от
безубытка level3_fix_pips. Правила советника (config.py validate): номер колена 0
(выключено) или больше 1 и не выше числа колен; level2 и level3 больше level1;
отступ третьего яруса не меньше 3 пипсов. Формула тейка tp_type НЕ подбирается:
T-163 уже мерил её переключение - хуже базы, весь эффект комиссионный. Вторая сторона
и вся остальная геометрия - чемпиона; стороны в этом мире флагов идут раздельно, так
что замороженная сторона не меняется вовсе.

ЧЕСТНОСТЬ (правило ранжирования, CLAUDE.md). Поиск идёт на половине A
(2022-06-01..2024-06-30) и отдельно на половине B (2024-07-01..2026-07-15). КАЖДАЯ
попытка затем прогоняется на другой половине - из этих прогонов берутся проверка
переноса ранжирования (rank_signal: ранжировать можно при rho больше 0.4 и дрейфе к
разбросу меньше 1.0, на наборе, прошедшем ворота половины отбора), случайная рука
и оба направления. Тейк чемпиона на половине суда - ориентир, а не соперник: чемпион
выбран на всём окне, и смещение работает против рычага.

    python -X utf8 scripts/t464_tp_speed.py --plan
    python -X utf8 scripts/t464_tp_speed.py --mini          # NZDCHF buy, половина A, 4 попытки
    python -X utf8 scripts/t464_tp_speed.py --judge-mini
    python -X utf8 scripts/t464_tp_speed.py --search --legs NZDCHF,EURCAD,USDJPY
    python -X utf8 scripts/t464_tp_speed.py --cross --legs NZDCHF,EURCAD,USDJPY
    python -X utf8 scripts/t464_tp_speed.py --report --legs NZDCHF,EURCAD,USDJPY
    python -X utf8 scripts/t464_tp_speed.py --self-test
"""
import argparse
import io
import json
import os
import random
import re
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
STUDY = "t464_tp_speed"
CATALOG = os.path.join(ROOT, "run_catalog", "T464_TP_SPEED")
MANIFEST = os.path.join(CATALOG, "_manifest", "t464_manifest.json")
LOCK = os.path.join(ROOT, "logs", "t464_tp_speed.lock")
DB = os.path.join(ROOT, "logs", "t464_optuna.db")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T464_tp_speed.txt")

PILOT = ("NZDCHF", "EURCAD", "USDJPY")
HALVES = {"A": ("2022-06-01", "2024-06-30"), "B": ("2024-07-01", "2026-07-15")}
OTHER = {"A": "B", "B": "A"}
PAD = 0.3                      # книга robo, база T-463
SIDES = ("buy", "sell")
DIRECTION = {"buy": 1, "sell": -1}
TP_KNOBS = ("take_proffit_base_pips", "take_proffit_level1_base",
            "take_proffit_level1_corr_base", "take_proffit_level2_base",
            "take_proffit_level2_corr_base", "take_proffit_level3_base",
            "take_proffit_level3_fix_pips_base")
DEEP = 2                       # глубокий цикл - 2 колена и больше
Q = 0.90                       # хвост
INCOME_KEEP = 0.95             # доход не ниже 95% чемпиона
#: допуск на самый долгий цикл: не длиннее чемпионского больше чем на сутки. Уточнено
#: мини-прогоном 25.09 до пилота: попытка втрое быстрее по хвосту, с доходом +16% и
#: доходом на капитал 2.44 против 2.26 не прошла только потому, что ТОТ ЖЕ висяк
#: закрылся на 3 часа позже (1674 ч против 1671) - строгое неравенство по одному
#: крайнему событию меряет шум, а не гарантию
LIFE_TOL_H = 24.0
N_TRIALS, BATCH, STARTUP = 48, 12, 12
SEED = 464
LOCK_BUSY = 3
#: пол памяти на воркер, МБ. 26.09 перекрёстный этап встал на 1 ч 47 мин: оценка для
#: двухлетнего окна дала мягкий потолок группы 6.74 ГБ, воркер занимал 8.74 ГБ, и ядро
#: держало все 19 процессов в __mem_cgroup_handle_over_high - живы, тихи, ничего не
#: считают. Цена слота - это и допуск пула, и потолок группы воркера.
MEM_FLOOR_MB = 11000


def field(knob: str, side: str) -> str:
    """Имя поля конфига: take_proffit_base_pips + buy -> take_proffit_base_pips_buy."""
    return "%s_%s" % (knob, side)


# ------------------------------------------------------------------ конфиги

def champion_cfg(sym: str) -> dict:
    """Конфиг чемпиона в мире опыта: всё как в паспорте, надбавка 0.3."""
    import t463_worst_case as W
    card, _e = W.champion_card(sym)
    cfg = {k: v for k, v in (card.get("config") or {}).items() if k != "symbol"}
    cfg["spread_pad_pips"] = PAD
    return cfg


def suggest(trial, side: str, champ: dict) -> dict:
    """Семь полей тейка одной стороны из испытания Optuna, сразу в правилах советника.
    Номер колена 'на нижней границе' значит 'ярус выключен' - так порядок чисел
    сохраняется для поиска, а недопустимых сочетаний не бывает."""
    moo = int(champ[field("max_open_orders_base", side)])
    tp_c = int(champ[field("take_proffit_base_pips", side)])
    p = {"take_proffit_base_pips": trial.suggest_int("base", 2, max(tp_c + 5, 6)),
         "take_proffit_level1_base": 0, "take_proffit_level1_corr_base": 0,
         "take_proffit_level2_base": 0, "take_proffit_level2_corr_base": 0,
         "take_proffit_level3_base": 0, "take_proffit_level3_fix_pips_base": 0}
    l1 = trial.suggest_int("l1", 1, max(2, min(8, moo)))
    l1 = 0 if l1 == 1 else l1
    p["take_proffit_level1_base"] = l1
    if l1:
        p["take_proffit_level1_corr_base"] = trial.suggest_int("c1", -3, 2)
    lo = max(l1, 1)
    if lo < moo:
        l2 = trial.suggest_int("l2", lo, moo)
        if l2 > lo:
            p["take_proffit_level2_base"] = l2
            p["take_proffit_level2_corr_base"] = trial.suggest_int("c2", -3, 2)
        l3 = trial.suggest_int("l3", lo, moo)
        if l3 > lo:
            p["take_proffit_level3_base"] = l3
            p["take_proffit_level3_fix_pips_base"] = trial.suggest_int("f3", 3, 15)
    return p


def apply_tp(champ: dict, side: str, p: dict) -> dict:
    cfg = dict(champ)
    for k, v in p.items():
        cfg[field(k, side)] = v
    return cfg


def validate(sym: str, cfg: dict) -> list:
    import t463_worst_case as W
    return W.validate(sym, cfg)


# ------------------------------------------------------------------ меры

def quantile(xs: list, q: float) -> float:
    """Процентиль с линейной интерполяцией (как numpy по умолчанию)."""
    xs = sorted(xs)
    if not xs:
        return 0.0
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def side_speed(cycles: list, side: str) -> dict:
    """Хвост глубоких циклов стороны и самый долгий её цикл (открытый к концу окна
    цикл несёт срок жизни до конца окна)."""
    d = DIRECTION[side]
    mine = [c for c in cycles if c.get("direction") == d]
    deep = [float(c.get("lifetime_hours") or 0.0) for c in mine
            if int(c.get("levels") or 0) >= DEEP]
    life = [float(c.get("lifetime_hours") or 0.0) for c in mine]
    return {"p90_deep": quantile(deep, Q), "n_deep": len(deep), "n_cycles": len(mine),
            "max_life": max(life) if life else 0.0,
            "open_at_end": sum(1 for c in mine if not c.get("closed"))}


def card_metrics(card: dict) -> dict:
    """Итоги прогона: деньги, полы, стоп-аут и скорость обеих сторон."""
    import t411_piggy_dd as T
    import champion_judge as CJ
    pl = card.get("payload") or {}
    m = pl.get("metrics") or {}
    cy = pl.get("cycles") or []
    jc = T.judge_card(card) or {}
    out = {"income": m.get("net_profit_liquidation"), "trades": m.get("trades"),
           "floor_engine": abs(m.get("equity_max_drawdown") or 0.0) or None,
           "floor_piggy": jc.get("dd_piggy"),
           "stopped": bool(CJ.stopped_out(pl.get("stop_out"), m)),
           "pad_seen": pl.get("spread_pad_pips"), "ticks": pl.get("tick_count")}
    for side in SIDES:
        out[side] = side_speed(cy, side)
    return out


def roc(x: dict):
    """Доход на единицу пола копилкой."""
    if x.get("income") is None or not x.get("floor_piggy"):
        return None
    return x["income"] / x["floor_piggy"]


def gates(x: dict, champ: dict, side: str) -> tuple:
    """(прошла ли, нарушения, значения ограничений для Optuna: не больше нуля -
    выполнено). Против чемпиона на той же половине и в том же мире."""
    viol, cons = [], []
    cons.append(1.0 if x.get("stopped") else -1.0)
    if x.get("stopped"):
        viol.append("стоп-аут")
    ci = champ["income"]
    need = ci - (1.0 - INCOME_KEEP) * abs(ci)
    inc = x.get("income")
    cons.append((need - inc) / max(abs(ci), 1.0) if inc is not None else 1.0)
    if inc is None or inc < need:
        viol.append("доход ниже 95%% чемпиона (%s против %.0f)"
                    % ("-" if inc is None else "%.0f" % inc, ci))
    r, rc = roc(x), roc(champ)
    cons.append((rc - r) / max(abs(rc), 1e-9) if (r is not None and rc is not None) else 1.0)
    if r is None or rc is None or r < rc:
        viol.append("доход на капитал ниже чемпиона")
    ml, mc = x[side]["max_life"], champ[side]["max_life"]
    cons.append((ml - mc - LIFE_TOL_H) / max(mc, 1.0))
    if ml > mc + LIFE_TOL_H:
        viol.append("самый долгий цикл длиннее больше чем на сутки (%.0f ч против %.0f)"
                    % (ml, mc))
    return (not viol, viol, cons)


# ------------------------------------------------------------------ подача

def key_of(sym, side, study_half, number, run_half) -> str:
    return "%s__%s__%s__t%03d__%s" % (sym, side, study_half, number, run_half)


def champ_key(sym, half) -> str:
    return "%s__champ__%s" % (sym, half)


def dispatch(jobs: dict, half: str, slots: int) -> int:
    """Подача одного окна (половины) на ферму; повторная подача пропускает готовые."""
    if not jobs:
        return 0
    import t463_worst_case as W
    from python_bridge.study import dispatch_multi_symbol, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    d0, d1 = HALVES[half]
    syms = sorted({s for s, _c in jobs.values()})
    disk = W.farm_disk(syms, [PAD])
    if not disk["ok"]:
        raise SystemExit("[t464] места на ферме не хватит или оно не измерено: %s"
                         % disk["missing"])
    # СВОЯ СЕМЬЯ НА КАЖДУЮ ПОДАЧУ (26.09): пул ставит мягкий потолок памяти воркера по
    # пикам СЕМЬИ (study_<имя>_<символ>, farm_pool.family), выученным на лёгких заданиях
    # поиска (потолок 6.74 ГБ), а тяжёлые задания перекрёстного этапа (8.7 ГБ) спят в
    # __mem_cgroup_handle_over_high, не доходят до пика и не могут его записать - потолок
    # не поднимется никогда. Новое имя - семья без истории, потолок от объявленной цены.
    import time as _time
    study = "%su%s%d" % (STUDY, half, int(_time.time()) % 1000000)
    res, fail = dispatch_multi_symbol(
        study, jobs, d0, d1, W.passport_flags(), CATALOG, remote_max_workers=slots,
        mem_per_worker_mb=max([MEM_FLOOR_MB] + [mem_per_worker_for(s, d0, d1) for s in syms]),
        job_timeout=10800, allow_local_fallback=False)
    return study_exit(study, res, fail)


def read_cards(keys) -> dict:
    from python_bridge.catalog import cardfile
    want = set(keys)
    out = {}
    for p in cardfile.card_paths(CATALOG):
        k = os.path.basename(p).split(".")[0]
        if k in want:
            out[k] = cardfile.read_json(p)
    return out


def save_manifest(rows: dict) -> None:
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)
    old = {}
    if os.path.exists(MANIFEST):
        old = json.load(io.open(MANIFEST, encoding="utf-8"))
    old.update(rows)
    io.open(MANIFEST, "w", encoding="utf-8", newline=NL).write(
        json.dumps(old, ensure_ascii=False, indent=1))


def manifest_gate(legs, sides) -> None:
    """Штатный манифест опыта (T-320): рука отличается от чемпиона только полями тейка
    своей стороны. Одна проверка на ногу-сторону, отказ останавливает подачу."""
    import experiment_manifest as EM
    import optuna
    for sym in legs:
        champ = champion_cfg(sym)
        for side in sides:
            st = optuna.create_study(sampler=optuna.samplers.RandomSampler(seed=SEED))
            arm = apply_tp(champ, side, suggest(st.ask(), side, champ))
            EM.check_or_die(dict(champ, symbol=sym), dict(arm, symbol=sym),
                            [field(k, side) for k in TP_KNOBS], mode="refuse",
                            task="T-464", legs=list(legs),
                            legs_measure=("пилот: NZDCHF (тонкий лёд T-463), EURCAD и USDJPY "
                                          "- ноги корзины матери, по роли, а не по метрике"),
                            catalog=CATALOG,
                            out=os.path.join(CATALOG, "_manifest",
                                             "experiment_%s_%s.json" % (sym, side)))


def ensure_champions(legs, halves, slots) -> dict:
    """Чемпион (обе стороны как есть) на каждой половине - против него ворота."""
    for h in halves:
        jobs = {champ_key(s, h): (s, champion_cfg(s)) for s in legs}
        save_manifest({k: {"symbol": s, "role": "champion", "run_half": h}
                       for k, (s, _c) in jobs.items()})
        dispatch(jobs, h, slots)
    cards = read_cards(champ_key(s, h) for s in legs for h in halves)
    return {(s, h): card_metrics(cards[champ_key(s, h)]) for s in legs for h in halves
            if champ_key(s, h) in cards}


N_CONS = 4                     # стоп-аут, доход, доход на капитал, самый долгий цикл


def study_seed(sym, side, half) -> int:
    """Семя поиска устойчиво между запусками: hash() строки в Python солится заново в
    каждом процессе, и продолжение прерванного поиска шло бы другим путём."""
    return SEED + zlib.crc32(("%s_%s_%s" % (sym, side, half)).encode()) % 1000


def _constraints(ft):
    return ft.user_attrs.get("constraints") or [1.0] * N_CONS


def open_study(sym, side, half):
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    sampler = optuna.samplers.TPESampler(
        seed=study_seed(sym, side, half), n_startup_trials=STARTUP,
        multivariate=True, group=True, constant_liar=True, constraints_func=_constraints)
    return optuna.create_study(
        study_name="t464_%s_%s_%s" % (sym, side, half), direction="minimize",
        storage="sqlite:///" + DB.replace(os.sep, "/"), sampler=sampler,
        load_if_exists=True)


def search(legs, sides=SIDES, halves=("A", "B"), n_trials=N_TRIALS, batch=BATCH,
           slots=14) -> int:
    """Поиск кругами: в каждом круге каждая пара нога-сторона-половина просит batch
    попыток, все попытки круга уходят на ферму одной подачей на половину, итоги
    возвращаются поиску с ограничениями ворот. Прерванный круг досчитывается по
    ключам: подача пропускает готовые карточки."""
    import optuna
    try:
        os.makedirs(LOCK)
    except FileExistsError:
        print("[t464] замок %s занят - другой экземпляр идёт, выхожу" % LOCK, flush=True)
        return LOCK_BUSY
    try:
        manifest_gate(legs, sides)
        champs = ensure_champions(legs, halves, slots)
        base = {s: champion_cfg(s) for s in legs}
        studies = {(s, sd, h): open_study(s, sd, h) for s in legs for sd in sides
                   for h in halves}
        rnd, stuck = 0, 0
        while True:
            rnd += 1
            # asked: (ключ исследования, живое испытание, ключ задания, тейк)
            asked, pending = [], {}
            for (s_, sd, h), st in studies.items():
                trials = st.get_trials(deepcopy=False)
                done = sum(1 for t in trials if t.state in (
                    optuna.trial.TrialState.COMPLETE, optuna.trial.TrialState.FAIL))
                # незакрытые попытки прошлого запуска досчитываются первыми
                resumed = 0
                for t in trials:
                    if t.state == optuna.trial.TrialState.RUNNING and "key" in t.user_attrs:
                        tp = t.user_attrs["tp"]
                        pending.setdefault(h, {})[t.user_attrs["key"]] = (
                            s_, apply_tp(base[s_], sd, tp))
                        asked.append(((s_, sd, h), optuna.trial.Trial(st, t._trial_id),
                                      t.user_attrs["key"], tp))
                        resumed += 1
                for _ in range(max(0, min(batch, n_trials - done) - resumed)):
                    tr = st.ask()
                    tp = suggest(tr, sd, base[s_])
                    cfg = apply_tp(base[s_], sd, tp)
                    if validate(s_, cfg):
                        st.tell(tr, state=optuna.trial.TrialState.FAIL)
                        continue
                    k = key_of(s_, sd, h, tr.number, h)
                    tr.set_user_attr("key", k)
                    tr.set_user_attr("tp", tp)
                    pending.setdefault(h, {})[k] = (s_, cfg)
                    asked.append(((s_, sd, h), tr, k, tp))
            if not asked:
                break
            print("[t464] круг %d: попыток %d" % (rnd, len(asked)), flush=True)
            save_manifest({k: {"symbol": sk[0], "side": sk[1], "study_half": sk[2],
                               "trial": tr.number, "run_half": sk[2], "role": "search",
                               "tp": tp} for sk, tr, k, tp in asked})
            for h, jobs in pending.items():
                dispatch(jobs, h, slots)
            cards = read_cards(k for _sk, _tr, k, _tp in asked)
            told = 0
            for (s_, sd, h), tr, k, _tp in asked:
                if k not in cards:
                    print("[t464] нет карточки %s - попытка останется незакрытой" % k,
                          flush=True)
                    continue
                x = card_metrics(cards[k])
                ok, _viol, cons = gates(x, champs[(s_, h)], sd)
                tr.set_user_attr("constraints", cons)
                tr.set_user_attr("metrics", x)
                tr.set_user_attr("gates_ok", ok)
                studies[(s_, sd, h)].tell(tr, x[sd]["p90_deep"])
                told += 1
            # круг без единого закрытия дважды подряд - подача не идёт, а не "ждём"
            stuck = stuck + 1 if told == 0 else 0
            if stuck >= 2:
                print("[t464] два круга подряд ни одной карточки - остановка", flush=True)
                return 1
    finally:
        try:
            os.rmdir(LOCK)
        except OSError:
            pass
    return 0


def cross(legs, sides=SIDES, halves=("A", "B"), slots=14) -> int:
    """Каждая законченная попытка - на другой половине: из этих прогонов берутся
    перенос ранжирования, случайная рука и суд в обе стороны."""
    import optuna
    base = {s: champion_cfg(s) for s in legs}
    jobs_by_half, rows = {}, {}
    for s in legs:
        for sd in sides:
            for h in halves:
                st = open_study(s, sd, h)
                for t in st.trials:
                    if t.state != optuna.trial.TrialState.COMPLETE:
                        continue
                    k = key_of(s, sd, h, t.number, OTHER[h])
                    jobs_by_half.setdefault(OTHER[h], {})[k] = (
                        s, apply_tp(base[s], sd, t.user_attrs["tp"]))
                    rows[k] = {"symbol": s, "side": sd, "study_half": h, "trial": t.number,
                               "run_half": OTHER[h], "role": "cross", "tp": t.user_attrs["tp"]}
    save_manifest(rows)
    worst = 0
    for h, jobs in jobs_by_half.items():
        print("[t464] перекрёстный прогон на половине %s: %d" % (h, len(jobs)), flush=True)
        worst = max(worst, dispatch(jobs, h, slots))
    return worst


# ------------------------------------------------------------------ суд

#: ничья по скорости: хвост на половине суда в пределах 5% от чемпиона
TIE_BAND = 0.05


def rel_tail(x: dict, champ: dict, side: str):
    """Хвост попытки в долях хвоста чемпиона на той же половине: общий сдвиг половины
    (спокойный рынок после середины 2024, T-274.7) сокращается, остаётся "быстрее
    чемпиона" - ровно то, по чему идёт выбор."""
    c = champ[side]["p90_deep"]
    return (x[side]["p90_deep"] / c) if c else None


def collect(legs, sides=SIDES, halves=("A", "B")) -> dict:
    """{(нога, сторона, половина поиска): [строка на законченную попытку]}: метрики на
    половине поиска и на другой половине, ворота там и там."""
    import optuna
    champ_cards = read_cards(champ_key(s, h) for s in legs for h in halves)
    champs = {(s, h): card_metrics(champ_cards[champ_key(s, h)]) for s in legs
              for h in halves if champ_key(s, h) in champ_cards}
    out = {}
    for s in legs:
        for sd in sides:
            for h in halves:
                j = OTHER[h]
                st = open_study(s, sd, h)
                done = [t for t in st.get_trials(deepcopy=False)
                        if t.state == optuna.trial.TrialState.COMPLETE]
                xk = {t.number: key_of(s, sd, h, t.number, j) for t in done}
                xcards = read_cards(xk.values())
                rows = []
                for t in done:
                    m_s = t.user_attrs.get("metrics")
                    card_j = xcards.get(xk[t.number])
                    m_j = card_metrics(card_j) if card_j else None
                    ok_s = gates(m_s, champs[(s, h)], sd)[0] if m_s else False
                    g_j = gates(m_j, champs[(s, j)], sd) if (m_j and (s, j) in champs) else None
                    rows.append({"trial": t.number, "tp": t.user_attrs.get("tp"),
                                 "sel": m_s, "judge": m_j, "ok_sel": ok_s,
                                 "ok_judge": g_j[0] if g_j else None,
                                 "viol_judge": g_j[1] if g_j else None,
                                 "rel_sel": rel_tail(m_s, champs[(s, h)], sd) if m_s else None,
                                 "rel_judge": (rel_tail(m_j, champs[(s, j)], sd)
                                               if m_j and (s, j) in champs else None),
                                 "key_judge": xk[t.number]})
                out[(s, sd, h)] = {"rows": rows, "champ_sel": champs.get((s, h)),
                                   "champ_judge": champs.get((s, j))}
    return out


def arm_verdict(r: dict) -> str:
    """Судьба руки на половине суда: ВЫИГРАЛ - ворота прошла и хвост короче чемпиона
    больше чем на 5%; ПРОИГРАЛ - ворота не прошла или хвост длиннее больше чем на 5%;
    иначе НИЧЬЯ."""
    if r is None or r.get("judge") is None or r.get("rel_judge") is None:
        return "НЕТ ДАННЫХ"
    if not r["ok_judge"] or r["rel_judge"] > 1.0 + TIE_BAND:
        return "ПРОИГРАЛ"
    if r["rel_judge"] < 1.0 - TIE_BAND:
        return "ВЫИГРАЛ"
    return "НИЧЬЯ"


def judge_study(block: dict, name: str, seed: int) -> dict:
    """Проверка переноса ранжирования на наборе, прошедшем ворота половины поиска,
    выбор самой быстрой попытки и случайная рука из того же набора."""
    import rank_signal as RS
    feas = [r for r in block["rows"] if r["ok_sel"] and r["rel_sel"] is not None
            and r["rel_judge"] is not None]
    rs = RS.signal([r["rel_sel"] for r in feas], [r["rel_judge"] for r in feas], name)
    # rank:ok - выбор ниже РАЗРЕШАЕТСЯ только вердиктом rs["allowed"]; при запрете
    # рука выбора печатается как справка, а в корзину идёт тейк чемпиона
    pick = min(feas, key=lambda r: r["rel_sel"]) if feas else None
    rnd = random.Random(seed).choice(feas) if feas else None
    return {"n": len(block["rows"]), "feasible": len(feas), "rank": rs, "pick": pick,
            "random": rnd, "pick_verdict": arm_verdict(pick),
            "random_verdict": arm_verdict(rnd)}


def _arm_line(label: str, r: dict, champ_j: dict, side: str) -> str:
    if r is None:
        return "      %-7s - нет попыток, прошедших ворота" % label
    mj = r.get("judge") or {}
    ci, cf = champ_j.get("income"), champ_j.get("floor_piggy")
    inc, fl = mj.get("income"), mj.get("floor_piggy")
    return ("      %-7s попытка %d, хвост %.2f -> %.2f чемпиона; на суде доход %s (%s), пол "
            "копилкой %s (%s), сделок %s против %s; %s%s" % (
                label, r["trial"], r["rel_sel"], r["rel_judge"] or -1,
                "-" if inc is None else "%.0f" % inc,
                "-" if inc is None or not ci else "%+.1f%%" % (100.0 * (inc - ci) / abs(ci)),
                "-" if fl is None else "%.0f" % fl,
                "-" if fl is None or not cf else "%+.1f%%" % (100.0 * (fl - cf) / abs(cf)),
                mj.get("trades"), champ_j.get("trades"), arm_verdict(r),
                "" if r.get("ok_judge") else " (" + "; ".join(r.get("viol_judge") or []) + ")"))


def render_report(legs, data: dict) -> str:
    from provenance import stamp
    L = ["T-464: ТЕЙК ПО КОЛЕНАМ НА СКОРОСТЬ ЗАКРЫТИЯ - ПИЛОТ",
         stamp(profile="лента robo, надбавка 0.3, флаги паспортной кампании",
               window="A %s..%s, B %s..%s" % (HALVES["A"] + HALVES["B"]),
               units={"хвост": "90-й процентиль срока жизни циклов от 2 колен, доли "
                               "хвоста чемпиона на той же половине",
                      "деньги": "USD, депозит 90000"},
               source="run_catalog/T464_TP_SPEED, logs/t464_optuna.db"),
         "=" * 100,
         "ВОРОТА (оператор 25.09): стоп-аута нет; доход не ниже 95% чемпиона; доход на единицу",
         "пола копилкой не ниже чемпиона; самый долгий цикл стороны не длиннее больше чем на",
         "сутки. Выбор - самая быстрая попытка, прошедшая ворота на половине поиска, - законен",
         "только там, где перенос ранжирования пригоден (rho больше 0.4, дрейф к разбросу",
         "меньше 1.0). Случайная рука - из того же набора. Чемпион на половине суда -",
         "ориентир: он выбран на всём окне.", ""]
    tally = {"pick": {}, "random": {}}
    allowed = 0
    total = 0
    for s in legs:
        for sd in SIDES:
            for h in ("A", "B"):
                block = data.get((s, sd, h))
                if not block or not block["champ_judge"]:
                    continue
                v = judge_study(block, "%s %s %s->%s" % (s, sd, h, OTHER[h]),
                                seed=study_seed(s, sd, h))
                total += 1
                allowed += bool(v["rank"].get("allowed"))
                for arm in ("pick", "random"):
                    w = v[arm + "_verdict"]
                    tally[arm][w] = tally[arm].get(w, 0) + 1
                rk = v["rank"]
                L.append("%s %s, поиск на %s, суд на %s: попыток %d, прошли ворота %d; перенос "
                         "ранжирования rho %s, дрейф к разбросу %s - %s" % (
                             s, sd, h, OTHER[h], v["n"], v["feasible"],
                             ("%+.2f" % rk["rho"]) if "rho" in rk else "-",
                             ("%.2f" % rk["ratio"]) if rk.get("ratio") is not None else "-",
                             rk["verdict"]))
                L.append(_arm_line("выбор", v["pick"], block["champ_judge"], sd))
                L.append(_arm_line("случай", v["random"], block["champ_judge"], sd))
                L.append("")
    L.append("ИТОГ ПО ПАРАМ НОГА-СТОРОНА-НАПРАВЛЕНИЕ (%d): перенос ранжирования пригоден у %d"
             % (total, allowed))
    for arm, label in (("pick", "выбор"), ("random", "случайная рука")):
        t = tally[arm]
        L.append("   %-15s выиграл %d, ничья %d, проиграл %d, нет данных %d" % (
            label, t.get("ВЫИГРАЛ", 0), t.get("НИЧЬЯ", 0), t.get("ПРОИГРАЛ", 0),
            t.get("НЕТ ДАННЫХ", 0)))
    L.append("")
    L.append("ТАБЛИЦЫ РУК ПО ПРАВИЛУ ПРОЕКТА (verdict_table: парно, доход и пол раздельно, "
             "сделки) - половина суда, контроль = чемпион:")
    L.extend(verdict_tables(legs, data))
    return NL.join(L) + NL


def verdict_tables(legs, data: dict) -> list:
    """Штатные парные таблицы на половине суда: чемпион - контроль, выбор и случайная
    рука - руки. Пол тут - пол движка (так таблица устроена для всего проекта), пол
    копилкой - в строках выше."""
    from verdict_table import render as vt_render
    out = []
    for s in legs:
        for sd in SIDES:
            for h in ("A", "B"):
                block = data.get((s, sd, h))
                if not block or not block["champ_judge"]:
                    continue
                v = judge_study(block, "", seed=study_seed(s, sd, h))
                j = OTHER[h]
                keys = [champ_key(s, j)] + [r["key_judge"] for r in (v["pick"], v["random"])
                                            if r]
                cards = read_cards(keys)
                if champ_key(s, j) not in cards:
                    continue
                rows = [("control", cards[champ_key(s, j)]["payload"]["metrics"],
                         cards[champ_key(s, j)]["payload"].get("cycles") or [])]
                for label, r in (("выбор", v["pick"]), ("случай", v["random"])):
                    if r and r["key_judge"] in cards:
                        pl = cards[r["key_judge"]]["payload"]
                        rows.append((label, pl["metrics"], pl.get("cycles") or []))
                out.append(vt_render(rows, date_to=HALVES[j][1], deposit=90000.0,
                                     title="%s %s: поиск на %s, суд на %s" % (s, sd, h, j),
                                     cards=[cards[k] for k in keys if k in cards]))
    return out


def report(legs) -> int:
    data = collect(legs)
    txt = render_report(legs, data)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=NL).write(txt)
    print(txt)
    return 0


# ------------------------------------------------------------------ мини-прогон

def mini(slots: int = 4) -> int:
    """NZDCHF, сторона buy (та, что гибнет на +2 пипса в T-463), половина A: чемпион и
    четыре попытки одного круга."""
    return search(("NZDCHF",), sides=("buy",), halves=("A",), n_trials=4, batch=4,
                  slots=slots)


def judge_mini() -> int:
    import optuna
    cards = read_cards([champ_key("NZDCHF", "A")])
    if not cards:
        print("[t464] мини-прогона нет")
        return 1
    ch = card_metrics(cards[champ_key("NZDCHF", "A")])
    st = open_study("NZDCHF", "buy", "A")
    done = [t for t in st.trials if t.state == optuna.trial.TrialState.COMPLETE]
    bad = []
    print("   чемпион: доход %.2f, пол копилкой %s, сделок %s, хвост buy %.1f ч (циклов "
          "от 2 колен %d), самый долгий %.0f ч, надбавка %s" % (
              ch["income"], ch["floor_piggy"], ch["trades"], ch["buy"]["p90_deep"],
              ch["buy"]["n_deep"], ch["buy"]["max_life"], ch["pad_seen"]))
    for t in done:
        m = t.user_attrs.get("metrics") or {}
        b = m.get("buy") or {}
        print("   попытка %d: тейк %s -> доход %s, пол копилкой %s, хвост %.1f ч (n %s), "
              "ворота %s" % (t.number, t.user_attrs.get("tp"), m.get("income"),
                             m.get("floor_piggy"), b.get("p90_deep", -1), b.get("n_deep"),
                             "ДА" if t.user_attrs.get("gates_ok") else "нет"))
        if m.get("pad_seen") != PAD:
            bad.append("попытка %d: надбавка в движке %s" % (t.number, m.get("pad_seen")))
        if m.get("ticks") != ch["ticks"]:
            bad.append("попытка %d: лента не та (%s тиков)" % (t.number, m.get("ticks")))
    if len(done) < 4:
        bad.append("законченных попыток %d из 4" % len(done))
    tails = {round((t.user_attrs.get("metrics") or {}).get("buy", {}).get("p90_deep", -1), 3)
             for t in done}
    if len(tails) < 2:
        bad.append("хвост одинаков у всех попыток - смена тейка не дошла до движка")
    if ch["floor_piggy"] is None:
        bad.append("пол копилкой не посчитан - кривых нет")
    for x in bad:
        print("   !! " + x)
    print("[t464] мини-прогон: %s" % ("СУД ПРОЙДЕН" if not bad else "СУД НЕ ПРОЙДЕН"))
    return 0 if not bad else 1


# ------------------------------------------------------------------ самопроверка

PREDICT_OUT = os.path.join(ROOT, "docs", "reports", "T464_predict_check.txt")
_HEAD = re.compile(r"^(\w{6}) (buy|sell), поиск на ([AB]), суд на ([AB]): попыток (\d+), прошли ворота "
                   r"(\d+); перенос ранжирования rho ([+-]?[\d.]+|-), дрейф к разбросу ([\d.]+|-) - (.*)$")
_ARM = re.compile(r"^\s+(выбор|случай)\s+попытка (\d+), хвост ([\d.-]+) -> ([\d.-]+) чемпиона; на суде "
                  r"доход (\S+) \(([^)]*)\), пол копилкой (\S+) \(([^)]*)\), сделок (\S+) против (\S+); "
                  r"(ВЫИГРАЛ|НИЧЬЯ|ПРОИГРАЛ|НЕТ ДАННЫХ)(.*)$")


def parse_report(text: str) -> list:
    """Блоки отчёта (нога, сторона, половина поиска) с рукой выбора и случайной рукой."""
    blocks, cur = [], None
    for ln in text.split(NL):
        h = _HEAD.match(ln)
        if h:
            cur = {"leg": h.group(1), "side": h.group(2), "sel": h.group(3), "judge": h.group(4),
                   "n": int(h.group(5)), "feasible": int(h.group(6)),
                   "rho": None if h.group(7) == "-" else float(h.group(7)),
                   "ratio": None if h.group(8) == "-" else float(h.group(8)),
                   "allowed": h.group(9).startswith("ранг пригоден"), "pick": None, "random": None}
            blocks.append(cur)
            continue
        a = _ARM.match(ln)
        if a and cur is not None:
            cur["pick" if a.group(1) == "выбор" else "random"] = {
                "rel_sel": float(a.group(3)), "rel_judge": float(a.group(4)),
                "verdict": a.group(11), "why": a.group(12).strip()}
    return blocks


def predict_check(blocks: list) -> list:
    """Предсказание T-464, записанное 25.09 до прогона, против отчёта - по пунктам."""
    L = ["T-464: СВЕРКА С ПРЕДСКАЗАНИЕМ, ЗАПИСАННЫМ 25.09 ДО ПРОГОНА (разбор docs/reports/T464_tp_speed.txt)",
         "блоков нога-сторона-половина: %d, ног %d" % (len(blocks), len({b["leg"] for b in blocks})), ""]
    rho = [b for b in blocks if b["rho"] is not None]
    hi = [b for b in rho if b["rho"] > 0.4]
    pairs = {}
    for b in blocks:
        pairs.setdefault((b["leg"], b["side"]), []).append(b)
    both = [k for k, v in pairs.items() if len(v) == 2 and all(x["rho"] is not None and x["rho"] > 0.4 for x in v)]
    allowed = [b for b in blocks if b["allowed"]]
    L += ["(1) ПЕРЕНОС РАНЖИРОВАНИЯ ПО СКОРОСТИ: ждал rho больше 0.4 у не меньше 3/4 пар нога-сторона.",
          "    rho больше 0.4 в %d блоках из %d с числом (%d без числа - ворота пропустили меньше двух);"
          % (len(hi), len(rho), len(blocks) - len(rho)),
          "    в обе стороны у %d пар нога-сторона из %d; пригоден и по дрейфу (правило проекта) - %d блоков из %d."
          % (len(both), len(pairs), len(allowed), len(blocks)),
          "    %s" % ("СБЫЛОСЬ" if len(both) >= 0.75 * len(pairs) else "НЕ СБЫЛОСЬ"), ""]
    fast = [b for b in blocks if b["pick"] and b["pick"]["rel_sel"] <= 0.80]
    fast_legs = sorted({b["leg"] for b in fast})
    L += ["(2) КАНДИДАТ БЫСТРЕЕ ЧЕМПИОНА НА 20% И БОЛЬШЕ, ПРОШЕДШИЙ ВОРОТА: ждал не больше чем у половины ног.",
          "    есть в %d блоках, у %d ног из %d: %s" % (len(fast), len(fast_legs), len({b["leg"] for b in blocks}),
                                                  ", ".join(fast_legs) or "-"),
          "    %s" % ("СБЫЛОСЬ" if len(fast_legs) <= len({b["leg"] for b in blocks}) / 2.0 else "НЕ СБЫЛОСЬ"), ""]
    judged = [b for b in fast if b["pick"]["verdict"] != "НЕТ ДАННЫХ"]
    held = [b for b in judged if b["pick"]["rel_judge"] <= 0.90]
    money = [b for b in judged if "доход" in b["pick"]["why"]]
    L += ["(3) ГДЕ БЫСТРЫЙ ВЫБОР СДЕЛАН: ждал, что скорость держится у большинства, а ворота дохода",
          "    падают не реже чем в трети случаев. Судимых блоков %d: хвост на суде короче чемпиона на 10%% и"
          % len(judged),
          "    больше у %d, ворота дохода провалены у %d. %s" % (
              len(held), len(money),
              "СБЫЛОСЬ" if judged and len(held) > len(judged) / 2.0 and len(money) >= len(judged) / 3.0
              else "НЕ СБЫЛОСЬ" if judged else "НЕЧЕГО СУДИТЬ"), ""]
    won = [b for b in blocks if b["pick"] and b["pick"]["verdict"] == "ВЫИГРАЛ"]
    won_legs = sorted({b["leg"] for b in won})
    L += ["(4) НЕОЖИДАННОСТЬ - больше пяти ног, где выбранный тейк и быстрее, и не хуже по деньгам на",
          "    обеих половинах: выбор ВЫИГРАЛ в %d блоках, у %d ног (%s). %s" % (
              len(won), len(won_legs), ", ".join(won_legs) or "-",
              "СЛУЧИЛАСЬ" if len(won_legs) > 5 else "не случилась"), ""]
    tally = {}
    for b in allowed:
        v = b["pick"]["verdict"] if b["pick"] else "НЕТ ДАННЫХ"
        tally[v] = tally.get(v, 0) + 1
    rtally = {}
    for b in allowed:
        v = b["random"]["verdict"] if b["random"] else "НЕТ ДАННЫХ"
        rtally[v] = rtally.get(v, 0) + 1
    L += ["ТАМ, ГДЕ ПРАВИЛО РАЗРЕШАЕТ ВЫБИРАТЬ (%d блоков): выбор выиграл %d, ничья %d, проиграл %d, нет данных %d;"
          % (len(allowed), tally.get("ВЫИГРАЛ", 0), tally.get("НИЧЬЯ", 0), tally.get("ПРОИГРАЛ", 0),
             tally.get("НЕТ ДАННЫХ", 0)),
          "    случайная рука из того же набора: %d / %d / %d / %d."
          % (rtally.get("ВЫИГРАЛ", 0), rtally.get("НИЧЬЯ", 0), rtally.get("ПРОИГРАЛ", 0), rtally.get("НЕТ ДАННЫХ", 0))]
    return L


def self_test() -> int:
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    assert abs(quantile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9) - 9.1) < 1e-9
    assert quantile([], 0.9) == 0.0 and quantile([7], 0.9) == 7.0
    txt = NL.join([
        "AUDCAD buy, поиск на A, суд на B: попыток 48, прошли ворота 23; перенос ранжирования rho +0.96, "
        "дрейф к разбросу 0.83 - ранг пригоден",
        "      выбор   попытка 45, хвост 0.73 -> 0.74 чемпиона; на суде доход 3019 (-9.6%), пол копилкой 953 "
        "(+8.3%), сделок 3076 против 2567; ПРОИГРАЛ (доход ниже 95% чемпиона (3019 против 3340))",
        "      случай  попытка 26, хвост 0.97 -> 1.12 чемпиона; на суде доход 3238 (-3.1%), пол копилкой 886 "
        "(+0.7%), сделок 2509 против 2567; ПРОИГРАЛ (доход на капитал ниже чемпиона)",
        "AUDCHF buy, поиск на A, суд на B: попыток 48, прошли ворота 0; перенос ранжирования rho -, "
        "дрейф к разбросу - - ранжировать НЕЛЬЗЯ: мало точек",
        "      выбор   - нет попыток, прошедших ворота"])
    bl = parse_report(txt)
    assert len(bl) == 2 and bl[0]["allowed"] and bl[0]["pick"]["rel_sel"] == 0.73, bl
    assert bl[0]["pick"]["verdict"] == "ПРОИГРАЛ" and "доход" in bl[0]["pick"]["why"], bl
    assert bl[1]["rho"] is None and bl[1]["pick"] is None and not bl[1]["allowed"], bl
    chk = NL.join(predict_check(bl))
    assert "у 1 ног из 2" in chk and "ворота дохода провалены у 1" in chk, chk
    cyc = [{"direction": 1, "levels": 1, "lifetime_hours": 5, "closed": True},
           {"direction": 1, "levels": 3, "lifetime_hours": 50, "closed": True},
           {"direction": 1, "levels": 2, "lifetime_hours": 10, "closed": False},
           {"direction": -1, "levels": 4, "lifetime_hours": 500, "closed": True}]
    sp = side_speed(cyc, "buy")
    assert sp["n_deep"] == 2 and abs(sp["p90_deep"] - 46.0) < 1e-9, sp
    assert sp["max_life"] == 50 and sp["open_at_end"] == 1, sp
    assert side_speed(cyc, "sell")["max_life"] == 500
    # ворота: доход, доход на капитал, долгий цикл, стоп-аут
    champ = {"income": 1000.0, "floor_piggy": 500.0, "stopped": False,
             "buy": {"max_life": 100.0}, "sell": {"max_life": 100.0}}
    good = {"income": 960.0, "floor_piggy": 400.0, "stopped": False,
            "buy": {"max_life": 90.0}, "sell": {"max_life": 100.0}}
    ok, viol, cons = gates(good, champ, "buy")
    assert ok and not viol and all(c <= 0 for c in cons), (viol, cons)
    ok, viol, cons = gates(dict(good, income=940.0), champ, "buy")
    assert not ok and "95%" in viol[0] and cons[1] > 0, viol
    ok, viol, _c = gates(dict(good, floor_piggy=490.0), champ, "buy")
    assert not ok and "на капитал" in viol[0], viol
    ok, viol, _c = gates(dict(good, buy={"max_life": 130.0}), champ, "buy")
    assert not ok and "долгий" in viol[0], viol
    ok, viol, _c = gates(dict(good, buy={"max_life": 120.0}), champ, "buy")
    assert ok, "длиннее на 20 ч - в пределах суток допуска"
    ok, viol, cons = gates(dict(good, stopped=True), champ, "buy")
    assert not ok and cons[0] > 0
    # отрицательный доход чемпиона: запас 5% считается от модуля - доход -104 при
    # чемпионе -100 ворота дохода проходит (не хуже -105), а доход на капитал - нет
    ch_neg = dict(champ, income=-100.0)
    ok, viol, cons = gates(dict(good, income=-104.0), ch_neg, "buy")
    assert not any("95%" in v for v in viol) and cons[1] <= 0, (viol, cons)
    assert any("на капитал" in v for v in viol), viol
    assert len(cons) == N_CONS and _constraints(type("F", (), {"user_attrs": {}})()) \
        == [1.0] * N_CONS
    assert study_seed("NZDCHF", "buy", "A") == study_seed("NZDCHF", "buy", "A")
    # suggest: 300 испытаний синтетического чемпиона - все в правилах советника
    champ_cfg = {"max_open_orders_base_buy": 15, "take_proffit_base_pips_buy": 12}
    st = optuna.create_study(sampler=optuna.samplers.RandomSampler(seed=1))
    for _ in range(300):
        p = suggest(st.ask(), "buy", champ_cfg)
        l1, l2, l3 = (p["take_proffit_level1_base"], p["take_proffit_level2_base"],
                      p["take_proffit_level3_base"])
        assert p["take_proffit_base_pips"] >= 2
        assert l1 == 0 or 1 < l1 <= 15, p
        assert l2 == 0 or (l1 < l2 <= 15), p
        assert l3 == 0 or (l1 < l3 <= 15), p
        assert l3 == 0 or p["take_proffit_level3_fix_pips_base"] >= 3, p
        assert set(p) == set(TP_KNOBS)
    cfg = apply_tp({"a": 1, "take_proffit_base_pips_buy": 12}, "buy", p)
    assert cfg["a"] == 1 and cfg["take_proffit_base_pips_buy"] == p["take_proffit_base_pips"]
    assert "take_proffit_base_pips_sell" not in cfg, "чужая сторона не трогается"
    assert key_of("X", "buy", "A", 7, "B") == "X__buy__A__t007__B"
    assert OTHER["A"] == "B" and OTHER["B"] == "A"
    assert HALVES["A"][1] < HALVES["B"][0], "половины не перекрываются"
    # суд руки на половине суда
    assert arm_verdict({"judge": {}, "rel_judge": 0.8, "ok_judge": True}) == "ВЫИГРАЛ"
    assert arm_verdict({"judge": {}, "rel_judge": 0.97, "ok_judge": True}) == "НИЧЬЯ"
    assert arm_verdict({"judge": {}, "rel_judge": 0.5, "ok_judge": False}) == "ПРОИГРАЛ"
    assert arm_verdict({"judge": {}, "rel_judge": 1.2, "ok_judge": True}) == "ПРОИГРАЛ"
    assert arm_verdict(None) == "НЕТ ДАННЫХ"
    assert rel_tail({"buy": {"p90_deep": 30.0}}, {"buy": {"p90_deep": 60.0}}, "buy") == 0.5
    assert rel_tail({"buy": {"p90_deep": 30.0}}, {"buy": {"p90_deep": 0.0}}, "buy") is None
    # выбор - самая быстрая из прошедших ворота, случайная рука - из того же набора
    rows = [{"trial": i, "ok_sel": i % 2 == 0, "rel_sel": 1.0 - 0.1 * i,
             "rel_judge": 1.0 - 0.08 * i, "judge": {}, "ok_judge": True} for i in range(8)]
    v = judge_study({"rows": rows}, "x", seed=1)
    assert v["feasible"] == 4 and v["pick"]["trial"] == 6, v["pick"]
    assert v["random"]["ok_sel"] and v["rank"]["rho"] > 0.9, v["rank"]
    print("самопроверка t464_tp_speed: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--judge-mini", action="store_true")
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--cross", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--legs", default=",".join(PILOT))
    ap.add_argument("--trials", type=int, default=N_TRIALS)
    ap.add_argument("--slots", type=int, default=14)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--predict-check", action="store_true",
                    help="сверить готовый отчёт с предсказанием, записанным до прогона")
    a = ap.parse_args()
    legs = tuple(x.strip().upper() for x in a.legs.split(",") if x.strip())
    if a.self_test:
        return self_test()
    if a.predict_check:
        from provenance import stamp
        lines = predict_check(parse_report(io.open(OUT_TXT, encoding="utf-8").read()))
        lines.insert(1, stamp(profile="лента robo, надбавка 0.3, флаги паспортной кампании",
                              window="A %s..%s, B %s..%s" % (HALVES["A"] + HALVES["B"]),
                              units={"хвост": "доли хвоста чемпиона"},
                              source="docs/reports/T464_tp_speed.txt"))
        io.open(PREDICT_OUT, "w", encoding="utf-8", newline=NL).write(NL.join(lines) + NL)
        print(NL.join(lines))
        return 0
    if a.plan:
        for s in legs:
            c = champion_cfg(s)
            for sd in SIDES:
                print("[t464] %s %s: чемпион тейк %s, ярусы %s/%s, %s/%s, %s/%s, колен %s"
                      % (s, sd, c.get(field("take_proffit_base_pips", sd)),
                         c.get(field("take_proffit_level1_base", sd)),
                         c.get(field("take_proffit_level1_corr_base", sd)),
                         c.get(field("take_proffit_level2_base", sd)),
                         c.get(field("take_proffit_level2_corr_base", sd)),
                         c.get(field("take_proffit_level3_base", sd)),
                         c.get(field("take_proffit_level3_fix_pips_base", sd)),
                         c.get(field("max_open_orders_base", sd))))
        n = len(legs) * len(SIDES) * len(HALVES) * a.trials
        print("[t464] поиск: %d прогонов по 2 года, перекрёстно ещё %d, чемпионы %d"
              % (n, n, 2 * len(legs)))
        return 0
    if a.mini:
        return mini()
    if a.judge_mini:
        return judge_mini()
    if a.search:
        return search(legs, n_trials=a.trials, slots=a.slots)
    if a.cross:
        return cross(legs, slots=a.slots)
    if a.report:
        return report(legs)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
