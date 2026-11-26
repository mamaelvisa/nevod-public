# -*- coding: utf-8 -*-
"""T-173: does the family recipe survive on a symbol that never fed it?

WHY THIS INSTRUMENT EXISTS. The prize finding (T-033/T-152) is that one
field-wise median config beats per-pair champions. Leak-free closed the
leak in TIME, not in SYMBOL: the median is taken over a pool the target
symbol contributes to. The live basket launched 27.08 (EURCAD, AUDNZD)
stands on the broader claim - that the recipe transfers to a symbol at
all - and that claim was never measured.

STEP 1 (27.08, zero machine time): does the config MOVE at all without the
target's own champions? It does, on 16 symbols of 16 - see `report()`. That
step used the WHOLE roster (254 champions); the LIVE recipe was built from
the XFER-filtered pool, so its numbers were indicative only.

STEP 2 (this file's --build/--jobs/--run/--report): the same question paid
for with legs. Three arms on the SAME window set, per symbol:

    control  - the ordinary family median over the XFER pool. It MUST
               reproduce run_catalog/T033_FAMILY_POOL/family_config.json,
               and the driver asserts exactly that: if the pool moved under
               us, the comparison is against a different recipe than the
               live one and the answer is void;
    holdout  - the same median with the target symbol's own champions
               dropped from the pool;
    champion - the per-pair champion card (scripts/champions.py: the T215
               passported list first, the T187 nominal one behind
               --uncertified).

THE VERDICT IS PAIRED, window by window, in both extremes of the window
edge (verdict_table/edge_columns), with a trades column and the income/
floor decomposition - the three standing rules of CLAUDE.md.

REUSE IS PROVEN, NEVER ASSUMED. run_catalog/T033_FAMILY_POOL already holds
family legs on these very windows, and reusing them would make step 2 free.
It cannot be done honestly today, and the driver says so per leg instead of
quietly recomputing: those rows carry keys WITHOUT a config fingerprint
(the T-177 defect - on 30.08 the family median moved 23 -> 24 and zero of
136 legs recomputed), and they carry no `equity_max_drawdown` and no cycle
list, so neither the floor nor the window-edge columns can be built from
them. `--jobs` prints both numbers: legs to compute and legs reused.

    python -X utf8 scripts/t173_symbol_holdout.py --self-test
    python -X utf8 scripts/t173_symbol_holdout.py            # step 1 table
    python -X utf8 scripts/t173_symbol_holdout.py --build EURCAD,AUDNZD
    python -X utf8 scripts/t173_symbol_holdout.py --jobs EURCAD,AUDNZD
    python -X utf8 scripts/t173_symbol_holdout.py --run EURCAD --mini
    python -X utf8 scripts/t173_symbol_holdout.py --report EURCAD,AUDNZD

A worktree has no run_catalog (it is gitignored), so --pool-root / env
NEVOD_POOL_ROOT redirects the READS at the main tree; writes always land
under this tree.
"""
# pad:ok - ВСЕ ТРИ РУКИ ЖИВУТ В ОДНОМ МИРЕ ИЗДЕРЖЕК ПО ПОСТРОЕНИЮ, и ни одна не
# судится против профильной карточки. control и holdout - медианы конфигов
# чемпионских карточек, champion - конфиг той же карточки; spread_pad_pips у всех
# трёх 0.0 (18.09 сверено по arms.json посчитанных ног EURCAD и по family_config.json),
# лента лабораторная, флаги у всех рук одни и те же (config_ab._worker_flags).
# ДЕНЬГИ КАРТОЧКИ ЧЕМПИОНА ЗДЕСЬ НЕ БЕРУТСЯ ВОВСЕ: рука champion пересчитывается на
# тех же окнах, а отчёт читает только каталог T173_HOLDOUT_*. Того сравнения
# бесплатной ленты с платной, которое 17.09 перевернуло три вердикта из одиннадцати
# и стоило 125 заданий фермы (T-335), тут нет ни в одной точке.
# КЛАПАН НЕ НА СЛОВО: check_one_cost_world() отказывается строить руки, если пады
# разошлись, - премиса проверяется при каждом --build/--jobs/--run, а не помнится.
# ГРАНИЦА ЭТОГО КЛАПАНА, названная вслух: у рук РАЗНАЯ геометрия, значит разный
# оборот, а бесплатная лента добрее к той руке, что торгует чаще. Ровно затем в
# каждом столе стоит колонка сделок, и смотреть её обязательно. Платный ответ
# существует, но правкой кода он не берётся: все три руки надо перепрогнать с падом
# книги (t215_realmoney.book_pad) в отдельный каталог - три руки x окна ростера,
# то есть 30 ног на символ.
import argparse
import collections
import io
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

#: where catalogs are READ from; writes always go under ROOT
POOL_ROOT = os.environ.get("NEVOD_POOL_ROOT") or ROOT

DEPOSIT = 10000.0            # the deposit T033_FAMILY_POOL judged on
ARMS = ("control", "holdout", "champion")
ARM_PREFIX = {"control": "FAMXFER", "holdout": "HOLDOUT", "champion": "CHAMP"}
PREFIX_ARM = {v: k for k, v in ARM_PREFIX.items()}

#: the fields that actually shape the ladder - a move here is a different
#: recipe, a move in some cosmetic field is not
GEOMETRY = (
    "grid_step_base_pips_buy", "grid_step_base_pips_sell",
    "take_proffit_base_pips_buy", "take_proffit_base_pips_sell",
    "max_open_orders_base_buy", "max_open_orders_base_sell",
    "multi_lots_factor_base_buy", "multi_lots_factor_base_sell",
    "multi_lots_level1_base_buy", "multi_lots_level1_base_sell",
    "take_proffit_level1_base_buy", "take_proffit_level1_base_sell",
    "mult_stop_base_buy", "mult_stop_base_sell",
    "lots_base_buy", "lots_base_sell",
)

PREDICTION = """ПРЕДСКАЗАНИЕ, записано ДО единой посчитанной ноги (T-173 п.4).

Общая ставка. Символьная утечка есть, но она мельче временной: holdout-
медиана проигрывает обычной семейной по мелочи и ПРОДОЛЖАЕТ бить пер-парного
чемпиона. Если это так, живой рецепт остаётся в силе; если holdout проигрывает
семейной медиане более чем на 8 окнах из 10 у ОБОИХ символов, вывод "один
конфиг на всех" сужается до "один конфиг на символах пула", и живую корзину
надо пересобирать.

EURCAD. Из пула XFER уходят 30 своих чемпионов (самый крупный вклад в пуле),
сдвигается 13 числовых полей, в том числе mult_stop продаж 7 -> 6 и шаг сетки
продаж 27 -> 24. Жду: holdout ПРОИГРЫВАЕТ семейной медиане на 6 или 7 окнах
из 10 (парно, доход/пол в обеих крайностях среза), парная медиана разницы
отрицательна и по модулю меньше 15 процентов семейного дохода на окне; против
пер-парного чемпиона holdout всё ещё выигрывает не менее 6 окон из 10.

AUDNZD. Уходят 10 чемпионов из пула, сдвигается 7 полей, крупнейшее -
mult_stop покупок 7 -> 8. Жду почти ничью с семейной медианой: holdout берёт
4-6 окон из 10, разница по модулю меньше 10 процентов; против номинального
чемпиона T187 holdout выигрывает 7 окон и более из 10 (на старых ногах пула
семья брала у фолд-чемпиона 7 окон из 10 по доходу).

Промах будет назван числом: сколько окон предсказано, сколько вышло."""

CAVEAT = """ОГОВОРКА, названная, но здесь НЕ измеряемая (T-173 detail).
Одинаковый лот и одинаковые пипсы дают РАЗНЫЕ деньги на парах с разной
стоимостью пункта: EURCAD против AUDNZD. Пол мерился в валюте счёта, то есть
эмпирически уже с учётом этого, но добавление пары с сильно другой стоимостью
пункта потребует пересчёта ожиданий, а не переноса этих чисел."""


# ------------------------------------------------------------------ paths --

def pool_dir() -> str:
    return os.path.join(POOL_ROOT, "run_catalog", "T033_FAMILY_POOL")


def family_json() -> str:
    return os.path.join(pool_dir(), "family_config.json")


def pool_state() -> str:
    return os.path.join(pool_dir(), "runs.json")


def holdout_dir(symbol: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T173_HOLDOUT_%s" % symbol)


def report_path(symbol: str) -> str:
    return os.path.join(ROOT, "docs", "reports", "T173_holdout_%s.txt" % symbol)


def use_pool_root(path: str) -> None:
    """Read every catalog from ANOTHER tree.

    A git worktree has no run_catalog at all (gitignored), so an agent
    working in one cannot see the pool it must not recompute. Only READS
    move: --run writes under this tree's ROOT, always."""
    global POOL_ROOT
    POOL_ROOT = os.path.abspath(path)
    import champion_judge as CJ
    import t033_coord_choice as T33
    import t033_family_pool as FP
    T33.ROOT = POOL_ROOT
    FP.ROOT = POOL_ROOT
    # the PASSPORT travels with the cards: certificates live in their own
    # directory under the borrowed tree, and a champion read from there but
    # judged against this tree's empty one would read as uncertified
    CJ.ROOT = POOL_ROOT
    CJ.CERT_DIR = os.path.join(POOL_ROOT, "run_catalog", "CHAMPION_CERTS")


# ------------------------------------------------------------------- pool --

def champions_by_symbol(xfer_only: bool = False):
    """[(symbol, cfg)] over roster champions.

    xfer_only=True reproduces the pool the LIVE recipe was built from
    (t033_family_pool.roster_and_family), and only that pool may be
    compared against family_config.json."""
    import t033_coord_choice as T33
    import t033_family_pool as FP
    out = []
    for _name, stt in T33.wf_campaigns():
        champs = [c for c in T33.fold_champions(stt) if c[2]]
        if not champs:
            continue
        symbol = T33.card_symbol(champs[0][2])
        if symbol is None or symbol in FP.GOLD:
            continue
        if xfer_only:
            cls, _eff, _money, _n = T33.classify(stt, champs, T33.EFF_FLOOR)
            if cls != "XFER":
                continue
        for _fk, _champ, path, _m in champs:
            try:
                cfg = cardfile.read_json(path)["config"]
            except Exception:                                # noqa: BLE001
                continue
            out.append((symbol, cfg))
    return out


def roster_windows():
    """{symbol: [(w0, w1)]} - the OOS legs the pool was judged on."""
    import t033_coord_choice as T33
    import t033_family_pool as FP
    out: dict = {}
    for _name, stt in T33.wf_campaigns():
        champs = [c for c in T33.fold_champions(stt) if c[2]]
        if not champs:
            continue
        symbol = T33.card_symbol(champs[0][2])
        if symbol is None or symbol in FP.GOLD:
            continue
        for fk, _champ, _path, _m in champs:
            oos = (stt["folds"][fk] or {}).get("oos")
            if oos:
                out.setdefault(symbol, set()).add((oos[0], oos[1]))
    return {s: sorted(w) for s, w in out.items()}


def median_of(cfgs):
    import t033_family_pool as FP
    med, _div = FP.median_family(cfgs)
    return med


def holdout_median(pairs, symbol: str):
    """(median without `symbol`'s champions, dropped, kept)."""
    keep = [c for s, c in pairs if s != symbol]
    dropped = len(pairs) - len(keep)
    if len(keep) < 30:
        raise SystemExit("ОТКАЗ: без %s в пуле остаётся %d чемпионов - "
                         "медиана такого пула не рецепт" % (symbol, len(keep)))
    return median_of(keep), dropped, len(keep)


def numeric_diff(a: dict, b: dict) -> dict:
    """{field: (a, b)} over numeric fields that differ - bools excluded."""
    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k), b.get(k)
        if isinstance(va, bool) or isinstance(vb, bool):
            continue
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)) \
                and va != vb:
            out[k] = (va, vb)
    return out


def biggest_geometry_move(diff: dict) -> str:
    geo = []
    for k in GEOMETRY:
        if k not in diff:
            continue
        a, b = diff[k]
        rel = abs(b - a) / abs(a) if a else float("inf")
        geo.append((rel, k, a, b))
    geo.sort(reverse=True)
    if not geo:
        return "ни одного"
    rel, k, a, b = geo[0]
    return "%s %g -> %g (%.0f%%)" % (k, a, b, rel * 100)


def check_one_cost_world(configs: dict) -> float:
    """ОДИН МИР ИЗДЕРЖЕК НА ВСЕ РУКИ - проверка, а не обещание (T-335).

    Клапан pad:ok в шапке стоит на премисе: и семейная медиана, и holdout, и
    карточка чемпиона несут spread_pad_pips 0.0, поэтому деньги трёх рук
    сравнимы между собой. Премиса держится ровно до того дня, когда чья-то
    карточка приедет с ненулевым падом - и тогда молчаливый клапан стал бы
    ровно тем, что 17.09 стоило 125 заданий фермы. Поэтому пады сверяются
    перед постройкой рук; несовпадение - отказ, а не оговорка.

    Возвращает общий пад (он же идёт в печать: мир издержек называется вслух).
    """
    pads = {a: float((c or {}).get("spread_pad_pips") or 0.0)
            for a, c in configs.items()}
    if len(set(pads.values())) > 1:
        raise SystemExit(
            "ОТКАЗ (T-335): у рук РАЗНЫЙ пад спреда %s - деньги пошли бы из "
            "двух миров издержек. Либо выровнять пад по всем рукам, либо "
            "сравнения нет" % sorted(pads.items()))
    return next(iter(pads.values())) if pads else 0.0


def _require_known(symbol: str, known) -> None:
    """A symbol outside the pool has no champions to drop and no windows to
    be judged on - refuse loudly instead of medianing the whole pool and
    calling it a holdout."""
    if symbol not in known:
        raise SystemExit("ОТКАЗ: символа %s нет в пуле T-033 (есть: %s)"
                         % (symbol, ", ".join(sorted(known))))


# ------------------------------------------------------------------ build --

def build(symbol: str, pairs=None, windows=None, uncertified: bool = False,
          verbose: bool = True) -> dict:
    """Three arms of one symbol on the pool's own window set."""
    pairs = champions_by_symbol(xfer_only=True) if pairs is None else pairs
    windows = roster_windows() if windows is None else windows
    known = {s for s, _c in pairs}
    _require_known(symbol, known)

    family = median_of([c for _s, c in pairs])
    disk, family_ok = None, None
    if os.path.exists(family_json()):
        disk = json.load(io.open(family_json(), encoding="utf-8"))
        fam_diff = numeric_diff(disk, family)
        family_ok = (disk == family)
    else:
        fam_diff = {}
    ho, dropped, kept = holdout_median(pairs, symbol)
    moved = numeric_diff(family, ho)

    from champions import effective
    from champion_judge import require_cert
    eff = effective(symbol, root=POOL_ROOT,
                    t215=os.path.join(POOL_ROOT, "run_catalog",
                                      "T215_CHAMPIONS", "champions.json"),
                    t187=os.path.join(POOL_ROOT, "run_catalog",
                                      "T187_CHAMPIONS", "champions.json"))
    if not eff["source"]:
        raise SystemExit("[champions] у %s нет чемпиона ни в T215_CHAMPIONS, "
                         "ни в T187_CHAMPIONS" % symbol)
    if verbose:
        print("[champions] %s: %s чемпион %s (%s)"
              % (symbol, "паспортный" if eff["passported"] else "НОМИНАЛЬНЫЙ",
                 eff["run_id"], eff["list"]), flush=True)
    require_cert(eff["source"], allow_uncertified=uncertified)
    champ = cardfile.read_json(eff["source"])["config"]
    champ = {k: v for k, v in champ.items() if k != "symbol"}

    wins = windows.get(symbol) or []
    if not wins:
        raise SystemExit("ОТКАЗ: у %s нет окон в ростере T-033" % symbol)

    configs = {"control": family, "holdout": ho, "champion": champ}
    pad = check_one_cost_world(configs)          # T-335: один мир на все руки
    built = {
        "symbol": symbol, "windows": wins, "pad": pad,
        "configs": configs,
        "pool": len(pairs), "dropped": dropped, "kept": kept,
        "moved": moved, "family_ok": family_ok, "family_diff": fam_diff,
        "champion_card": eff["source"], "champion_list": eff["list"],
        "champion_passported": eff["passported"],
    }
    if verbose:
        print_build(built)
    return built


def print_build(b: dict) -> None:
    s = b["symbol"]
    print("=== %s: три руки на %d окнах ростера T-033" % (s, len(b["windows"])))
    print("  пул XFER: %d чемпионов; выброшено своих %d, осталось %d"
          % (b["pool"], b["dropped"], b["kept"]))
    if b["family_ok"] is None:
        print("  СЕМЕЙНЫЙ КОНФИГ НЕ СВЕРЕН: нет %s" % family_json())
    elif b["family_ok"]:
        print("  сверка с family_config.json: СОВПАЛА поле в поле - control "
              "это тот же рецепт, из которого собран живой набор")
    else:
        print("  ТРЕВОГА: медиана НЕ воспроизводит family_config.json, "
              "расхождений числовых полей %d:" % len(b["family_diff"]))
        for k, (a, c) in sorted(b["family_diff"].items())[:20]:
            print("    %-42s диск %s -> пересчёт %s" % (k, a, c))
        print("  сравнение пошло бы против ДРУГОГО рецепта, чем живой - "
              "сначала выяснить, что сдвинуло пул")
    print("  holdout против семейной: числовых полей сдвинулось %d; "
          "крупнейший сдвиг геометрии: %s"
          % (len(b["moved"]), biggest_geometry_move(b["moved"])))
    for k, (a, c) in sorted(b["moved"].items()):
        if k in GEOMETRY:
            print("    %-42s %s -> %s" % (k, a, c))
    print("  чемпион: %s (%s, %s)"
          % (os.path.basename(b["champion_card"]), b["champion_list"],
             "паспорт" if b["champion_passported"] else "номинальный"))
    print("  окна: %s .. %s" % (b["windows"][0][0], b["windows"][-1][1]))
    print("  мир издержек: пад спреда %.2f пипса У ВСЕХ ТРЁХ рук (T-335); "
          "деньги сравнимы только между собой" % b.get("pad", 0.0))


def write_arms(b: dict) -> str:
    """Provenance beside the legs: which three configs the cards came from."""
    d = holdout_dir(b["symbol"])
    os.makedirs(d, exist_ok=True)
    from leg_key import fingerprint
    path = os.path.join(d, "arms.json")
    json.dump({"symbol": b["symbol"], "windows": b["windows"],
               # мир издержек рядом с ногами, а не в памяти автора (T-335)
               "pad": b.get("pad", 0.0),
               "pool": b["pool"], "dropped": b["dropped"], "kept": b["kept"],
               "family_ok": b["family_ok"],
               "champion_card": os.path.relpath(b["champion_card"], POOL_ROOT),
               "champion_list": b["champion_list"],
               "fingerprints": {a: fingerprint(c)
                                for a, c in b["configs"].items()},
               "configs": b["configs"]},
              io.open(path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return path


# ------------------------------------------------------------------- jobs --

def jobs_for(b: dict) -> dict:
    """{key: (arm, cfg, w0, w1)} - the key carries the CONFIG FINGERPRINT
    (T-177), so a moved median cannot pass its old legs off as new."""
    from leg_key import leg_key
    out = {}
    for arm in ARMS:
        cfg = b["configs"][arm]
        for w0, w1 in b["windows"]:
            out[leg_key(ARM_PREFIX[arm], cfg, w0, w1)] = (arm, cfg, w0, w1)
    return out


def own_cards(symbol: str) -> set:
    d = holdout_dir(symbol)
    if not os.path.isdir(d):
        return set()
    return {cardfile.stem(n) for n in cardfile.card_names(d)
            if n != "arms.json"}


def pool_rows(symbol: str) -> list:
    """Rows of T033_FAMILY_POOL for one symbol - the reuse candidates."""
    if not os.path.exists(pool_state()):
        return []
    try:
        rows = json.load(io.open(pool_state(), encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rows
            if r.get("symbol") == symbol and not r.get("error")]


#: which kind of T033_FAMILY_POOL leg sits at the SAME address as our arm.
#: holdout has no counterpart there at all - the pool never built one.
POOL_KIND = {"control": "family", "champion": "champ", "holdout": None}


def classify_reuse(jobs: dict, cards: set, rows: list) -> dict:
    """Per job: reused / stale / fresh, with the REASON printed, never
    guessed. A pool row is reusable only if it proves BOTH:
      * the recipe - its key carries a fingerprint equal to ours (a legacy
        key is an address, and an address does not say what ran);
      * the columns the verdict needs - a floor (equity_max_drawdown) and a
        cycle list, which the pool's flattened rows do not carry.
    Anything less is a recompute with a named cause."""
    from leg_key import fingerprint, parse_key
    by_addr: dict = {}
    for r in rows:
        w = r.get("window") or ["", ""]
        p = parse_key(r.get("key", ""))
        by_addr.setdefault((r.get("kind"), str(w[0]), str(w[1])), []).append(
            (p[1] if p else None, r))
    out = {"reused": [], "stale": [], "fresh": [], "why": {}}
    for key, (arm, cfg, w0, w1) in sorted(jobs.items()):
        if key in cards:
            out["reused"].append(key)
            out["why"][key] = "карточка этого же рецепта уже в каталоге T-173"
            continue
        cand = by_addr.get((POOL_KIND.get(arm), w0, w1)) or []
        if not cand:
            out["fresh"].append(key)
            out["why"][key] = "ноги по этому адресу нет нигде"
            continue
        fp = fingerprint(cfg)
        same = [r for f, r in cand if f == fp]
        if same and _has_verdict_columns(same[0]):
            out["reused"].append(key)
            out["why"][key] = "нога пула с тем же отпечатком и с полом"
            continue
        out["stale"].append(key)
        if same:
            out["why"][key] = ("отпечаток совпал, но в строке пула нет пола "
                               "(equity_max_drawdown) и списка циклов")
        elif any(f is None for f, _r in cand):
            out["why"][key] = ("в пуле есть нога того же адреса, но её ключ "
                               "БЕЗ отпечатка - рецепт недоказуем (T-177), и "
                               "колонок вердикта в строке нет")
        else:
            out["why"][key] = "нога того же адреса посчитана другим рецептом"
    return out


def _has_verdict_columns(row: dict) -> bool:
    return (row.get("equity_max_drawdown") is not None
            and row.get("cycles") is not None)


def print_jobs(built: list) -> dict:
    """The job list and the two numbers the task asks for, named BEFORE the
    run: legs to compute against legs reused."""
    tot = {"reused": 0, "stale": 0, "fresh": 0}
    print()
    print("%-11s %-9s %-12s %-24s %s"
          % ("символ", "рука", "отпечаток", "окно", "ключ"))
    for b in built:
        jobs = jobs_for(b)
        cls = classify_reuse(jobs, own_cards(b["symbol"]),
                             pool_rows(b["symbol"]))
        state = {}
        for kind in ("reused", "stale", "fresh"):
            tot[kind] += len(cls[kind])
            for k in cls[kind]:
                state[k] = kind
        from leg_key import parse_key
        for key, (arm, _cfg, w0, w1) in sorted(
                jobs.items(), key=lambda kv: (kv[1][0], kv[1][2])):
            p = parse_key(key)
            print("%-11s %-9s %-12s %-24s %s"
                  % (b["symbol"], arm, p[1] if p else "?",
                     "%s..%s" % (w0, w1),
                     "%s [%s]" % (key, state.get(key, "?"))))
        print("  %s: ног всего %d, к счёту %d (новых %d, пересчёт из-за "
              "рецепта или недостающих колонок %d), переиспользовано %d"
              % (b["symbol"], len(jobs), len(cls["stale"]) + len(cls["fresh"]),
                 len(cls["fresh"]), len(cls["stale"]), len(cls["reused"])))
        for reason, n in collections.Counter(
                cls["why"][k] for k in cls["stale"]).most_common():
            print("     причина пересчёта x%d: %s" % (n, reason))
    print()
    print("ИТОГО по %d символам: к счёту %d ног, переиспользовано %d"
          % (len(built), tot["stale"] + tot["fresh"], tot["reused"]))
    return tot


# -------------------------------------------------------------------- run --

def _flags(deposit: float = DEPOSIT) -> list:
    """The pool's own worker flags - both sides of every pair must be
    computed by the same recipe as T033_FAMILY_POOL, or the table judges the
    path instead of the config (T-136)."""
    import config_ab as cab
    return cab._worker_flags(deposit, True)


def run(built: list, mini: bool = False) -> int:
    """One dispatch per (symbol, window): the three arms travel together, so
    a half-finished window still holds a complete paired row."""
    from python_bridge.study import dispatch_configs
    rc = 0
    for b in built:
        sym = b["symbol"]
        arms = write_arms(b)
        print("[t173] %s: руки записаны в %s" % (sym, arms), flush=True)
        jobs = jobs_for(b)
        wins = b["windows"][:1] if mini else b["windows"]
        for w0, w1 in wins:
            todo = {k: cfg for k, (_a, cfg, a0, a1) in jobs.items()
                    if (a0, a1) == (w0, w1)}
            print("[t173] %s %s..%s: %d рук" % (sym, w0, w1, len(todo)),
                  flush=True)
            _res, failures = dispatch_configs(
                "t173_holdout", todo, sym, w0, w1, _flags(),
                holdout_dir(sym), job_timeout=10800,
                # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333), и это НЕ то же самое, что
                # allow_local_fallback. Тот ключ про случай, когда фермы НЕТ;
                # местный полк считается ДО ветки фоллбэка, вызовом
                # _size_local_workers по СВОБОДНОЙ памяти, и каждый клиент
                # считает его сам за себя, не видя соседних подач. Цена
                # измерена дважды: 17.09 пять одновременных клиентов дали 16
                # воркеров на 37 ГБ, и шедший рядом годовой прогон получил 11
                # процессорных минут за 40 календарных - был задушен вчетверо;
                # 18.09 то же повторилось на ОДНОЙ подаче - семь воркеров при
                # потолке четыре. Здесь полк не нужен по существу: драйвер не
                # мерит ни машину, ни ферму, он считает тяжёлые ноги трёх рук
                # (3 руки x 10 окон ростера), и это работа фермы.
                local_cap=0,
                # Пара к local_cap=0, а не лишний ключ: при живой ферме полк
                # выключает cap, но если ферма отвалилась, study берёт
                # max(1, local_workers) - то есть нуль молча становится
                # единицей, и многочасовая нога садится на машину оператора
                # рядом с живым терминалом MT5. Отказ громче тихого прогона:
                # ноги здесь резюмируемые, недосчитанное окно доберётся
                # следующим --run.
                allow_local_fallback=False)
            if failures:
                rc = 1
        if mini:
            break
    return rc


# ----------------------------------------------------------------- report --

def load_cards(symbol: str) -> dict:
    """{(arm, w0, w1): (metrics, cycles)} from the T-173 catalog.

    T-504 / rv-tests-4 G4-H1: the key of every leg carries its recipe
    fingerprint (T-177), but nothing compared it on LOAD - after the recipe
    moved, the old and the new card of one arm and window both sat in the
    catalog and whichever sorted last was judged. Now a card counts only if
    its fingerprint equals arms.json["fingerprints"][arm]; the others are
    named and skipped (never deleted). Without arms.json the current recipe
    is unknown, and two recipes at one address are a refusal, not a coin toss."""
    from edge_columns import card_cycles
    from leg_key import parse_key
    d = holdout_dir(symbol)
    out = {}
    if not os.path.isdir(d):
        return out
    want = None
    arms_path = os.path.join(d, "arms.json")
    if os.path.exists(arms_path):
        try:
            want = json.load(io.open(arms_path, encoding="utf-8")).get("fingerprints")
        except (OSError, ValueError):
            want = None
    fp_seen: dict = {}
    skipped = []
    for name in cardfile.card_names(d):
        if name == "arms.json":
            continue
        try:
            card = cardfile.read_json(os.path.join(d, name))
        except (OSError, ValueError):
            continue
        m = (card.get("payload") or {}).get("metrics") or {}
        if not m:
            continue
        p = parse_key(card.get("key") or cardfile.stem(name))
        arm = PREFIX_ARM.get(p[0]) if p else None
        w = card.get("window") or ["", ""]
        if arm:
            addr = (arm, str(w[0]), str(w[1]))
            if want is not None and want.get(arm) != p[1]:
                skipped.append(name)
                continue
            if want is None and fp_seen.setdefault(addr, p[1]) != p[1]:
                raise SystemExit(
                    "ОТКАЗ (T-504): для %s %s..%s в каталоге две карточки разных "
                    "рецептов (%s и %s), а arms.json с текущим рецептом нет - "
                    "какую судить, неизвестно" % (arm, w[0], w[1], fp_seen[addr], p[1]))
            out[addr] = (m, card_cycles(card))
    if skipped:
        print("  [T-504] карточек чужого рецепта пропущено: %d (%s%s)"
              % (len(skipped), ", ".join(skipped[:3]),
                 " ..." if len(skipped) > 3 else ""))
    return out


def _floor(m: dict) -> float:
    return abs(m.get("equity_max_drawdown") or 0.0) or 1.0


def paired_counts(cards: dict, windows, arm: str, base: str) -> dict:
    """Paired, window by window, in BOTH extremes of the edge - the ruling.
    Aggregates are printed elsewhere and are reference only (CLAUDE.md)."""
    from edge_columns import edge_metrics, wins_both
    out = {"won": 0, "split": 0, "lost": 0, "n": 0, "deltas": []}
    for w0, w1 in windows:
        a = cards.get((arm, w0, w1))
        c = cards.get((base, w0, w1))
        if not a or not c:
            continue
        ea = edge_metrics(a[0], a[1], w1)
        ec = edge_metrics(c[0], c[1], w1)
        fa, fc = _floor(a[0]), _floor(c[0])
        wl, wc = wins_both(ea, ec, fa, fc)
        out["n"] += 1
        out["won"] += 1 if (wl and wc) else 0
        out["split"] += 1 if (wl != wc) else 0
        out["lost"] += 1 if not (wl or wc) else 0
        out["deltas"].append(ea["liquidation"] - ec["liquidation"])
    return out


def summary_table(cards: dict, windows) -> list:
    from edge_columns import edge_metrics
    L = ["ПАРНО, ОКНО К ОКНУ (доход - ликвидационный; пол - equity_max_drawdown)",
         "%-24s %10s %10s %8s %7s   %10s %10s %8s %7s   %10s %10s %8s %7s"
         % ("окно", "сем.доход", "сем.пол", "сем.д/п", "сделок",
            "hold.доход", "hold.пол", "hold.д/п", "сделок",
            "чемп.доход", "чемп.пол", "чемп.д/п", "сделок")]
    for w0, w1 in windows:
        cells = []
        ok = True
        for arm in ("control", "holdout", "champion"):
            c = cards.get((arm, w0, w1))
            if not c:
                ok = False
                cells.append("%10s %10s %8s %7s" % ("-", "-", "-", "-"))
                continue
            m, cyc = c
            e = edge_metrics(m, cyc, w1)
            fl = _floor(m)
            cells.append("%10.0f %10.0f %8.3f %7s"
                         % (e["liquidation"], fl, e["liquidation"] / fl,
                            m.get("trades") if m.get("trades") is not None
                            else "-"))
        L.append("%-24s %s   %s   %s"
                 % ("%s..%s" % (w0, w1), cells[0], cells[1], cells[2])
                 + ("" if ok else "   НЕПОЛНОЕ ОКНО"))
    return L


def report(symbol: str, write: bool = True) -> int:
    """The report file carries the PREDICTION first and the numbers after -
    that order is the point (T-173 п.4)."""
    from verdict_table import render
    cards = load_cards(symbol)
    b = None
    arms_path = os.path.join(holdout_dir(symbol), "arms.json")
    if os.path.exists(arms_path):
        try:
            b = json.load(io.open(arms_path, encoding="utf-8"))
        except (OSError, ValueError):
            b = None
    windows = [tuple(w) for w in (b or {}).get("windows", [])]
    if not windows:
        windows = roster_windows().get(symbol, [])

    L = ["T-173 ШАГ 2: символьный holdout, %s" % symbol, "", PREDICTION, "",
         CAVEAT, "",
         "МЕТОД. Пул - XFER-отфильтрованные чемпионы ростера T-033 (тот же, из",
         "которого собран live-рецепт: %s)." % os.path.relpath(
             family_json(), POOL_ROOT),
         "Окна - OOS-ноги ростера того же символа (%d шт)." % len(windows),
         "Руки: control - обычная семейная медиана, holdout - медиана без",
         "чемпионов %s, champion - пер-парная карточка (scripts/champions.py)."
         % symbol,
         "Каталог ног: %s" % os.path.relpath(holdout_dir(symbol), ROOT),
         "Депозит %d, флаги пула (config_ab._worker_flags, interleaved)."
         % int(DEPOSIT), ""]
    if b:
        L += ["ПУЛ: %d чемпионов, выброшено своих %d, осталось %d; сверка с "
              "family_config.json: %s"
              % (b.get("pool", 0), b.get("dropped", 0), b.get("kept", 0),
                 {True: "совпала", False: "НЕ СОВПАЛА",
                  None: "не выполнена"}.get(b.get("family_ok"), "?")),
              "ЧЕМПИОН: %s (%s)" % (b.get("champion_card"),
                                    b.get("champion_list")),
              "МИР ИЗДЕРЖЕК: пад спреда %.2f пипса у ВСЕХ трёх рук, лента "
              "лабораторная (T-335). Числа сравнимы между собой и не сравнимы "
              "с профильной карточкой; у рук разный оборот, поэтому колонка "
              "сделок - часть вердикта, а не украшение."
              % float(b.get("pad") or 0.0), ""]
    if not cards:
        L += ["НОГ ЕЩЁ НЕТ: каталог пуст. Отчёт написан ДО счёта - именно",
              "затем, чтобы предсказание выше нельзя было подправить после.",
              "Запуск делает главная сессия: --run %s (сначала --mini)." % symbol]
        out = "\n".join(L) + "\n"
        print(out, end="")
        if write:
            _write_report(symbol, out)
        return 2

    L += summary_table(cards, windows) + [""]
    holds = paired_counts(cards, windows, "holdout", "control")
    champ = paired_counts(cards, windows, "champion", "control")
    duel = paired_counts(cards, windows, "holdout", "champion")
    L += ["ВЕРДИКТ ПАРНЫЙ (выигрыш засчитан только в ОБЕИХ крайностях среза):",
          "  holdout против семейной медианы: выиграл %d, зависит от среза %d,"
          " проиграл %d из %d окон"
          % (holds["won"], holds["split"], holds["lost"], holds["n"]),
          "  holdout против пер-парного чемпиона: выиграл %d, зависит от среза"
          " %d, проиграл %d из %d окон"
          % (duel["won"], duel["split"], duel["lost"], duel["n"]),
          "  чемпион против семейной медианы: выиграл %d, зависит от среза %d,"
          " проиграл %d из %d окон"
          % (champ["won"], champ["split"], champ["lost"], champ["n"]), ""]
    if holds["deltas"]:
        L += ["СПРАВКА (не вердикт): парная медиана разницы дохода "
              "holdout - семья %+.1f, сумма %+.0f"
              % (st.median(holds["deltas"]), sum(holds["deltas"]))]
    if duel["deltas"]:
        L += ["СПРАВКА (не вердикт): парная медиана разницы дохода "
              "holdout - чемпион %+.1f" % st.median(duel["deltas"])]
    L += ["", "ПООКОННО, ПОЛНЫЕ СТОЛЫ (verdict_table, control - семейная "
          "медиана):", ""]
    for w0, w1 in windows:
        rows = []
        for arm in ARMS:
            c = cards.get((arm, w0, w1))
            if c:
                rows.append((arm, c[0], c[1]))
        if len(rows) < 2:
            L.append("%s..%s: неполное окно, стол не строится" % (w0, w1))
            continue
        L.append(render(rows, w1, DEPOSIT,
                        title="%s %s..%s" % (symbol, w0, w1)))
    out = "\n".join(L) + "\n"
    print(out, end="")
    if write:
        _write_report(symbol, out)
    return 0


def _write_report(symbol: str, text: str) -> None:
    p = report_path(symbol)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with io.open(p, "w", encoding="utf-8") as f:
        f.write(text)
    print("отчёт: %s" % os.path.relpath(p, ROOT))


# ----------------------------------------------------------- step 1 table --

def step1(quiet: bool = False) -> int:
    pairs = champions_by_symbol()
    if len(pairs) < 30:
        print("ОТКАЗ: чемпионов всего %d - пул не собран" % len(pairs))
        return 1
    by_sym = collections.Counter(s for s, _ in pairs)
    full = median_of([c for _s, c in pairs])

    print("чемпионов в пуле: %d, символов: %d" % (len(pairs), len(by_sym)))
    print()
    print("символ    выброшено  осталось  полей сдвинулось  "
          "крупнейший сдвиг геометрии")
    rows = []
    for sym in sorted(by_sym):
        keep = [c for s, c in pairs if s != sym]
        if len(keep) < 30:
            print("%-9s пропущен: без него остаётся %d чемпионов"
                  % (sym, len(keep)))
            continue
        ho = median_of(keep)
        moved = numeric_diff(full, ho)
        geo = [k for k in GEOMETRY if k in moved]
        top = biggest_geometry_move(moved)
        rows.append((sym, by_sym[sym], len(keep), len(moved), len(geo), top))
        print("%-9s %9d %9d %17d  %s"
              % (sym, by_sym[sym], len(keep), len(moved), top))

    print()
    n_geo = sum(1 for r in rows if r[4] > 0)
    print("ИТОГ: символов, у которых сдвинулась ХОТЯ БЫ ОДНА ось "
          "геометрии: %d из %d" % (n_geo, len(rows)))
    if n_geo == 0:
        print("  Значит вопрос символьной утечки СНИМАЕТСЯ без прогонов:")
        print("  медиана не зависит ни от одного отдельного символа, и")
        print("  holdout-конфиг тождествен обычному семейному.")
    else:
        print("  Значит holdout-конфиг ОТЛИЧАЕТСЯ, и разницу надо мерить")
        print("  ногами: --jobs называет их число ДО запуска.")
    return 0


# -------------------------------------------------------------- self-test --

def self_test() -> int:
    import t033_family_pool as FP
    a = {"x": 10, "y": 1.0, "s": "k", "b": True}
    b = {"x": 20, "y": 3.0, "s": "k", "b": True}
    c = {"x": 30, "y": 5.0, "s": "k", "b": True}
    med, _ = FP.median_family([a, b, c])
    assert med["x"] == 20 and med["y"] == 3.0, med
    # dropping the extreme MOVES the median - the check must see that
    med2, _ = FP.median_family([a, b])
    assert med2["x"] == 15, med2
    # and dropping a middle member of a symmetric pool does NOT
    med3, _ = FP.median_family([a, c])
    assert med3["x"] == 20, med3

    # step 2, the pure half: the holdout drops EXACTLY the target's own
    pool = ([("EURAAA", {"x": 1})] * 20 + [("EURBBB", {"x": 9})] * 40)
    ho, dropped, kept = holdout_median(pool, "EURAAA")
    assert (dropped, kept) == (20, 40) and ho["x"] == 9, (dropped, kept, ho)
    try:
        holdout_median(pool, "EURBBB")          # 20 left - the pool starves
        raise AssertionError("голодный остаток обязан быть отказом")
    except SystemExit:
        pass
    try:
        _require_known("ZZZZZZ", {"EURCAD"})
        raise AssertionError("неизвестный символ обязан быть отказом")
    except SystemExit:
        pass

    # T-335: один мир издержек на все руки - равные пады проходят, разные это
    # отказ, а не оговорка (клапан pad:ok в шапке стоит именно на этом)
    assert check_one_cost_world({"a": {"spread_pad_pips": 0.0},
                                 "b": {}, "c": {"g": 1}}) == 0.0
    assert check_one_cost_world({"a": {"spread_pad_pips": 0.3},
                                 "b": {"spread_pad_pips": 0.3}}) == 0.3
    try:
        check_one_cost_world({"a": {"spread_pad_pips": 0.0},
                              "b": {"spread_pad_pips": 0.3}})
        raise AssertionError("разные пады обязаны быть отказом")
    except SystemExit:
        pass

    # jobs: three arms x windows, each key carrying its own fingerprint
    built = {"symbol": "EURAAA",
             "windows": [("2025-01-01", "2025-04-01"),
                         ("2025-04-01", "2025-07-01")],
             "configs": {"control": {"g": 24}, "holdout": {"g": 25},
                         "champion": {"g": 30}}}
    jobs = jobs_for(built)
    assert len(jobs) == 6, jobs
    assert len({k.split("__")[1] for k in jobs}) == 3, "у рук разные отпечатки"
    cls = classify_reuse(jobs, set(), [])
    assert len(cls["fresh"]) == 6 and not cls["reused"], cls

    # reuse is matched by CONFIG HASH + window, and a row without the floor
    # is not a reusable leg even when the hash matches
    from leg_key import leg_key
    good = leg_key("FAMXFER", {"g": 24}, "2025-01-01", "2025-04-01")
    rows = [{"key": good, "kind": "family",
             "window": ["2025-01-01", "2025-04-01"],
             "equity_max_drawdown": -100.0, "cycles": []}]
    cls = classify_reuse(jobs, set(), rows)
    assert good in cls["reused"], cls["why"].get(good)
    # the SAME row one window over is not this leg's evidence
    cls = classify_reuse(jobs, set(), [dict(rows[0], window=["2025-04-01",
                                                            "2025-07-01"])])
    assert good in cls["fresh"], cls["why"][good]
    thin = [{"key": good, "kind": "family",
             "window": ["2025-01-01", "2025-04-01"]}]
    cls = classify_reuse(jobs, set(), thin)
    assert good in cls["stale"] and "пол" in cls["why"][good], cls["why"][good]
    legacy = [{"key": "FAM__EURAAA__2025-01-01__2025-04-01", "kind": "family",
               "window": ["2025-01-01", "2025-04-01"],
               "equity_max_drawdown": -100.0, "cycles": []}]
    cls = classify_reuse(jobs, set(), legacy)
    assert good in cls["stale"] and "отпечатка" in cls["why"][good]
    cls = classify_reuse(jobs, {good}, [])
    assert good in cls["reused"]

    # the paired verdict counts windows, not sums - and a win must hold in
    # BOTH extremes of the window edge, so the cycle list is not optional
    def _cyc(p):
        return [{"closed": True, "close_time": "2025-03-01 00:00",
                 "profit": p}]
    cards = {("control", "2025-01-01", "2025-04-01"):
             ({"net_profit_liquidation": 100.0,
               "equity_max_drawdown": -100.0}, _cyc(100.0)),
             ("holdout", "2025-01-01", "2025-04-01"):
             ({"net_profit_liquidation": 200.0,
               "equity_max_drawdown": -100.0}, _cyc(200.0))}
    pc = paired_counts(cards, [("2025-01-01", "2025-04-01")],
                       "holdout", "control")
    assert pc["n"] == 1 and pc["won"] == 1, pc
    # a leg with NO cycles cannot win the closed extreme - the split verdict
    # is the instrument refusing to rule on half the evidence
    cards[("holdout", "2025-01-01", "2025-04-01")] = (
        cards[("holdout", "2025-01-01", "2025-04-01")][0], [])
    pc = paired_counts(cards, [("2025-01-01", "2025-04-01")],
                       "holdout", "control")
    assert pc["won"] == 0 and pc["split"] == 1, pc
    # the window nobody ran is simply not judged
    pc = paired_counts(cards, [("2030-01-01", "2030-04-01")],
                       "holdout", "control")
    assert pc["n"] == 0, pc
    print("самопроверка t173_symbol_holdout: OK (сдвиг медианы виден, "
          "holdout выбрасывает ровно своих, ключ несёт отпечаток, "
          "нога без пола не переиспользуется, вердикт парный, "
          "разный пад у рук - отказ)")
    return 0


# -------------------------------------------------------------------- cli --

def _syms(arg: str) -> list:
    return [s.strip().upper() for s in str(arg).split(",") if s.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--build", metavar="SYM[,SYM]")
    ap.add_argument("--jobs", metavar="SYM[,SYM]")
    ap.add_argument("--run", metavar="SYM[,SYM]")
    ap.add_argument("--report", metavar="SYM[,SYM]")
    ap.add_argument("--mini", action="store_true",
                    help="первое окно первого символа, все три руки")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить чемпиона без паспорта; результат "
                         "помечается как замер на номинальном")
    ap.add_argument("--pool-root", metavar="PATH",
                    help="читать каталоги из другого дерева (в worktree "
                         "run_catalog нет - он гитигнорный)")
    a = ap.parse_args(argv)
    if a.pool_root:
        use_pool_root(a.pool_root)
    if a.self_test:
        return self_test()
    if a.report:
        rc = 0
        for s in _syms(a.report):
            rc = max(rc, report(s))
        return rc
    if a.build or a.jobs or a.run:
        syms = _syms(a.build or a.jobs or a.run)
        pairs = champions_by_symbol(xfer_only=True)
        wins = roster_windows()
        built = [build(s, pairs, wins, a.uncertified) for s in syms]
        if a.build:
            for b in built:
                print("руки записаны: %s"
                      % os.path.relpath(write_arms(b), ROOT))
            return 0
        if a.jobs:
            print_jobs(built)
            return 0
        return run(built, a.mini)
    return step1()


if __name__ == "__main__":
    raise SystemExit(main())
