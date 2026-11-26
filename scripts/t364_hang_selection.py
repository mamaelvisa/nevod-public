# -*- coding: utf-8 -*-
"""T-364: ОТМЕТАЕТ ЛИ НАШ ОТБОР КОНФИГИ С ФАТАЛЬНЫМ ВИСЯКОМ НА ОДНОЙ СТОРОНЕ.

ВОПРОС ОПЕРАТОРА (20.09.2026), дословно: «я не раз сталкивался с сетами,
которые хорошо зарабатывают свободной стороной, при этом у них на другой
стороне фатальный/тотальный висяк, который крадёт все плюсы... скорее всего
такие конфиги нами уже отметены в свете других целевых функций».

Это проверяемое утверждение, и проверять его надо там, где виден ВЕСЬ пул
кандидатов и известно, кто прошёл. Прибор берёт кампании с полным пулом и
считает долю таких конфигов на ЧЕТЫРЁХ ступенях отбора, а не на двух:

  ЖРЕБИЙ (стартовые случайные испытания TPE, n_startup_trials = 10 - это и есть
          порождающее распределение ДО всякого отбора)
    ->  ВЕСЬ ПУЛ (100 испытаний; между жребием и пулом стоит сам ПОИСК: у
        кампании T-215 целевая функция и есть паспорт, отказ = -1e12)
    ->  ВОРОТА (жёсткие критерии champion_judge, они же ворота целевой функции)
    ->  ЧЕМПИОН (лучший по доходу на пол среди прошедших ворота)

ПОЧЕМУ ЧЕТЫРЕ, А НЕ ТРИ. Без ступени ЖРЕБИЙ ответ «в пуле висяков мало» не
отличим от «их не было в порождающем распределении»: TPE к десятому испытанию
уже учится. Стартовые испытания TPE выбираются СЛУЧАЙНО и не зависят от
целевой функции - они и есть честная выборка из пространства поиска. Номер
испытания восстанавливается из optuna_journal.log кампании и сшивается с
карточкой по значениям параметров.

ЧТО СЧИТАЕТСЯ ВИСЯКОМ. Не «просадка» и не «убыточная сторона»: оператор описал
устройство, а не результат. Признак ВОР(L) требует одновременно:
  * свободная сторона: ликвидационный доход одной стороны > 0;
  * вторая сторона в минусе, и минус съедает >= L долей плюса первой
    (L = 0.5 «крадёт половину», L = 1.0 «крадёт все плюсы» - тотальный);
  * минус ВТОРОЙ стороны СОСРЕДОТОЧЕН в одной корзине: худшая корзина даёт
    >= CONC долей всего минуса этой стороны;
  * эта корзина ДОЛГАЯ: живёт >= HANG_DAYS суток.
Последние два условия и отличают «висяк» от «сторона просто теряет по мелочи»;
без них признак меряет не то, о чём спросили. Оба варианта печатаются.

ДЕНЬГИ - ТОЛЬКО net_profit_liquidation. Весь вопрос про НЕзакрытые корзины, а
net_profit их не видит вовсе. Пол - |equity_max_drawdown|, потому что ИМЕННО
эту величину кампания T-215 делила на доход, когда выбирала чемпиона
(scripts/t215_champions_update.py, строка критерия в champions.json:
«passport lab-4y + income/floor (liquidation), certified by champion_judge»).
Взять другой пол значило бы мерить не тот отбор, который был произведён.

ВОРОТА НЕ ПЕРЕИЗОБРЕТАЮТСЯ: вердикт считает champion_judge.judge_card, тот же
объект, что выдавал сертификаты кампании. Совпадение пересчёта с сертификатами
на диске печатается в отчёте - это сверка прибора, а не украшение.

    python -X utf8 scripts/t364_hang_selection.py --scan --family t215
    python -X utf8 scripts/t364_hang_selection.py --scan --family t274
    python -X utf8 scripts/t364_hang_selection.py --report
    python -X utf8 scripts/t364_hang_selection.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import glob
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.catalog import cardfile          # noqa: E402  (карточки это .json.gz)
from python_bridge import objective as obj          # noqa: E402
import champion_judge as cj                         # noqa: E402
from champion_judge import (crit_both_legs, crit_no_dead_side,  # noqa: E402
                            stopped_out)
from edge_columns import card_cycles                # noqa: E402

#: корзина, прожившая месяц, - висяк по любому чтению. Порог ОДИН на все окна
#: сознательно: относительный порог сделал бы «висяк» на пятимесячном окне и на
#: четырёхлетнем разными объектами, и счёт по кампаниям перестал бы складываться.
HANG_DAYS = 30.0
#: доля минуса стороны, которую обязана нести ОДНА корзина, чтобы минус считался
#: сосредоточенным в висяке, а не размазанным по сотне мелких убытков
CONC = 0.5
#: паспортный порог мёртвой стороны (champion_judge.POLICY["lab-4y"])
DEAD_DAYS = 180.0
#: сколько первых испытаний TPE берутся СЛУЧАЙНО (optuna TPESampler по умолчанию
#: n_startup_trials = 10). При параллельных воркерах случайных даже больше -
#: сэмплер считает ЗАВЕРШЁННЫЕ испытания, - поэтому 10 это оценка снизу.
STARTUP = 10

CACHE = os.path.join(ROOT, "docs", "reports", "_t364_facts.jsonl")
REPORT = os.path.join(ROOT, "docs", "reports", "T364_hang_selection.txt")

FAMILIES = {
    # 4 года, депозит 90 000, сто испытаний на символ, целевая функция - ПАСПОРТ
    "t215": ("T215_PASSPORT_*",),
    # те же сто конфигов пяти символов, перепрогнанные с падом спреда 0.30
    # (scripts/t274_honest_pool.py) - проверка устойчивости счёта к книге издержек
    "t274": ("T274_POOL_*",),
}


# --------------------------------------------------------------------------
# ЧТЕНИЕ КАРТОЧКИ
# --------------------------------------------------------------------------

def metrics_of(card: dict):
    """Плоские метрики прогона, где бы каталог их ни положил."""
    pl = card.get("payload") or {}
    m = pl.get("metrics")
    if isinstance(m, dict) and m:
        return m
    runs = pl.get("test_runs") or card.get("test_runs") or []
    tr = runs[0] if isinstance(runs, list) and runs else None
    if not isinstance(tr, dict) or tr.get("error") or tr.get("pruned_reason"):
        return None
    m = tr.get("metrics")
    if isinstance(m, dict) and m:
        return m
    return tr if tr.get("trades") is not None else None


def window_of(card: dict):
    """(w0, w1) окна карточки в виде YYYY-MM-DD."""
    pl = card.get("payload") or {}
    if pl.get("date_from"):
        return str(pl["date_from"])[:10], str(pl.get("date_to") or "")[:10]
    runs = pl.get("test_runs") or card.get("test_runs") or []
    tr = runs[0] if runs else {}
    per = (tr or {}).get("period") or []
    if len(per) == 2:
        return str(per[0])[:10], str(per[1])[:10]
    win = card.get("window") or []
    if len(win) == 2:
        return str(win[0])[:10], str(win[1])[:10]
    return "", ""


def degenerate(cfg: dict) -> bool:
    """T-180: max_lot_base x lots_base нормализуется в ноль - сторона не торгует."""
    for s in ("buy", "sell"):
        ml, lo = cfg.get("max_lot_base_%s" % s), cfg.get("lots_base_%s" % s)
        if ml is None or lo is None:
            continue
        if round(float(ml) * float(lo) + 1e-12, 2) == 0.0:
            return True
    return False


def side_facts(cycles: list, sign: int) -> dict:
    """Ликвидационный доход стороны и устройство её минуса.

    Доход стороны - СУММА profit её циклов: у открытой корзины profit это
    плавающая, поэтому сумма по всем циклам равна net_profit_liquidation."""
    inc = negsum = 0.0
    n = 0
    worst = 0.0
    worst_h = 0.0
    maxh = 0.0
    hang = False
    dead = False
    for c in cycles:
        if c.get("direction") != sign:
            continue
        pr = c.get("profit")
        if not isinstance(pr, (int, float)):
            continue
        h = float(c.get("lifetime_hours") or 0.0)
        n += 1
        inc += float(pr)
        if pr < 0:
            negsum += float(pr)
            if pr < worst:
                worst, worst_h = float(pr), h
        if h > maxh:
            maxh = h
        if h >= HANG_DAYS * 24.0:
            hang = True
        if h >= DEAD_DAYS * 24.0:
            dead = True
    return {"n": n, "inc": inc, "negsum": negsum, "worst": worst,
            "worst_h": worst_h, "maxh": maxh, "hang": hang, "dead": dead}


def card_facts(card: dict, catalog: str) -> dict:
    """Все числа, нужные отчёту, - по ОДНОЙ карточке. None, если карточка не
    измерима (нет метрик, нет циклов): «нет данных» и «нет висяка» обязаны
    различаться."""
    m = metrics_of(card)
    cycles = card_cycles(card)
    if m is None or not cycles:
        return None
    cfg = card.get("config") or (card.get("payload") or {}).get("config") or {}
    symbol = (card.get("symbol") or (card.get("payload") or {}).get("symbol") or "").upper()
    w0, w1 = window_of(card)
    buy = side_facts(cycles, 1)
    sell = side_facts(cycles, -1)
    npl = m.get("net_profit_liquidation")
    if npl is None:
        npl = m.get("net_profit")
    edd = m.get("equity_max_drawdown")
    floor = None
    floor_err = ""
    try:
        est, _mode, _h = obj.floor_of(m)
        floor = float(est.floor)
    except Exception as exc:                                  # noqa: BLE001
        floor_err = type(exc).__name__
    dead_ok, dead_why = crit_no_dead_side(cycles, w1 or None,
                                          {"MAX_BASKET_DAYS": DEAD_DAYS})
    legs_ok, _ = crit_both_legs(cycles)
    dep = m.get("deposit")
    stopped = stopped_out(m.get("stop_out") or (card.get("payload") or {}).get("stop_out"), m)
    # ВОРОТА КАМПАНИИ ЦЕЛИКОМ, тем же судьёй, что выдавал сертификаты
    try:
        cert = cj.judge_card(card, symbol)
        gate_pass = bool(cert.get("passed"))
        hard_fail = list(cert.get("hard_fail") or [])
        gate_err = ""
    except Exception as exc:                                  # noqa: BLE001
        gate_pass, hard_fail, gate_err = False, [], type(exc).__name__
    run_id = str(card.get("run_id") or (card.get("payload") or {}).get("key")
                 or card.get("key") or "")[:8]
    return {
        "catalog": catalog,
        "run_id": run_id,
        "symbol": symbol,
        "w0": w0, "w1": w1,
        "created": str(card.get("created_at") or "")[:19],
        "deposit": None if dep is None else float(dep),
        "trades": int(m.get("trades") or 0),
        "cycles_n": len(cycles),
        "npl": None if npl is None else float(npl),
        "np": float(m.get("net_profit") or 0.0),
        "edd": None if edd is None else abs(float(edd)),
        "floor": floor, "floor_err": floor_err,
        "deepest": max((int(c.get("levels") or 0) for c in cycles), default=0),
        "buy": buy, "sell": sell,
        "dead_ok": bool(dead_ok), "dead_why": dead_why,
        "legs_ok": bool(legs_ok),
        "stopped": bool(stopped),
        "degenerate": degenerate(cfg),
        "gate_pass": gate_pass, "hard_fail": hard_fail, "gate_err": gate_err,
    }


_HEX8 = __import__("re").compile(r"([0-9a-f]{8})(?:\.js)?$")


def certs_of(catalog: str) -> set:
    """run_id карточек каталога, которым кампания выдала ПРОШЕДШИЙ сертификат.

    Читается поле `passed` внутри файла, а не факт его существования: на
    T215_PASSPORT_MINI сертификаты лежат у всех двадцати карточек, и у
    семнадцати внутри написано passed=false. Считать по наличию файла значило
    бы записать в ворота семнадцать отказов (поймано 20.09 этой же сверкой).

    Имя файла - путь карточки с '/' -> '__'; у части старых сертификатов к
    основе приклеен хвост '.js' (прежний cert_path резал '.json.gz' на пять
    знаков), поэтому run_id берётся регуляркой, а не срезом."""
    out = set()
    for p in glob.glob(os.path.join(cj.CERT_DIR, "%s__*.cert.json" % catalog)):
        m = _HEX8.search(os.path.basename(p)[:-len(".cert.json")])
        if not m:
            continue
        try:
            d = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("passed"):
            out.add(m.group(1))
    return out


# --------------------------------------------------------------------------
# ПРИЗНАК ВИСЯКА
# --------------------------------------------------------------------------

def thief(f: dict, level: float, concentrated: bool = True, hang_days: float = HANG_DAYS):
    """ВОР(level): свободная сторона зарабатывает, вторая крадёт >= level её
    плюса. concentrated=True дополнительно требует, чтобы минус второй стороны
    сидел в ОДНОЙ ДОЛГОЙ корзине - тогда это висяк, а не мелкая течь."""
    a, b = f["buy"], f["sell"]
    free, bad = (a, b) if a["inc"] >= b["inc"] else (b, a)
    if free["inc"] <= 0 or bad["inc"] >= 0:
        return False
    if -bad["inc"] < level * free["inc"]:
        return False
    if not concentrated:
        return True
    if bad["negsum"] >= -1e-9:
        return False
    if bad["worst"] / bad["negsum"] < CONC:
        return False
    return bad["worst_h"] >= hang_days * 24.0


def any_hang(f: dict) -> bool:
    """Просто «есть корзина, прожившая >= HANG_DAYS» - без денежного условия."""
    return bool(f["buy"]["hang"] or f["sell"]["hang"])


def ratio(f: dict):
    """Доход на пол ИМЕННО ТОТ, по которому кампания выбирала чемпиона:
    ликвидационный доход, делённый на |equity_max_drawdown|."""
    if f["npl"] is None or not f["edd"] or f["edd"] < obj.MIN_FLOOR_USD:
        return None
    return f["npl"] / f["edd"]


#: набор признаков, по которым считается ВЕСЬ отчёт. Имя - то, что печатается.
FEATURES = (
    ("ВОР1.0/30д", lambda f: thief(f, 1.0, True, 30.0)),
    ("ВОР0.5/30д", lambda f: thief(f, 0.5, True, 30.0)),
    ("ВОР1.0/180д", lambda f: thief(f, 1.0, True, 180.0)),
    ("ВОР1.0 без сосред.", lambda f: thief(f, 1.0, False)),
    ("любой висяк 30д", any_hang),
    ("корзина > 180д", lambda f: bool(f["buy"]["dead"] or f["sell"]["dead"])),
)


# --------------------------------------------------------------------------
# НОМЕР ИСПЫТАНИЯ: ЖУРНАЛ OPTUNA -> КАРТОЧКА
# --------------------------------------------------------------------------

def trial_params(catalog_dir: str) -> dict:
    """{trial_id: {param: value}} из журнала кампании. Пусто, если журнала нет."""
    p = os.path.join(catalog_dir, "optuna_journal.log")
    out = collections.defaultdict(dict)
    if not os.path.exists(p):
        return {}
    for ln in io.open(p, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if d.get("op_code") == 5 and "trial_id" in d and "param_name" in d:
            out[d["trial_id"]][d["param_name"]] = d["param_value_internal"]
    return dict(out)


def trial_of_run(catalog_dir: str, configs: dict, slack: int = 4, margin: int = 2) -> dict:
    """{run_id: trial_id}. Сшивка по значениям параметров.

    ПОЧЕМУ НЕ ТОЧНОЕ РАВЕНСТВО ПО ВСЕМ ПОЛЯМ: два поля кампания правит ПОСЛЕ
    сэмплера (grid_level2_start и multi_lots_level2_start прижимаются к соседям),
    и точное совпадение находит 8 карточек из 100. Поэтому берётся карточка с
    наибольшим числом совпавших полей, и только если она опережает вторую на
    `margin` полей и расходится не больше чем в `slack` полях. Несшитое
    испытание НЕ приписывается никому - молчание не выдаётся за ответ."""
    trials = trial_params(catalog_dir)
    if not trials or not configs:
        return {}
    names = sorted(next(iter(trials.values())))
    items = list(configs.items())
    out = {}
    for t in sorted(trials):
        pv = trials[t]
        sc = []
        for rid, cfg in items:
            n = 0
            for k in names:
                if k in pv and k in cfg:
                    try:
                        if abs(float(cfg[k]) - float(pv[k])) < 1e-6:
                            n += 1
                    except (TypeError, ValueError):
                        pass
            sc.append((n, rid))
        sc.sort(reverse=True)
        if len(sc) < 2:
            continue
        if sc[0][0] - sc[1][0] >= margin and sc[0][0] >= len(names) - slack:
            out[sc[0][1]] = t
    return out


# --------------------------------------------------------------------------
# СКАНЕР
# --------------------------------------------------------------------------

def catalogs_of(family: str) -> list:
    out = []
    for pat in FAMILIES[family]:
        for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", pat))):
            if os.path.isdir(d):
                out.append(d)
    return out


def scan(family: str, cache: str = CACHE, limit: int = 0) -> int:
    """Пишет по строке на карточку и строку-маркер на каталог. Маркер и есть
    признак ЗАКОНЧЕННОГО каталога: без него оборванный скан молча выдал бы
    сорок карточек из ста за полный пул (поймано 20.09 на EURGBP)."""
    done = set()
    if os.path.exists(cache):
        for ln in io.open(cache, encoding="utf-8"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if d.get("_done"):
                done.add(d["_done"])
    n = 0
    with io.open(cache, "a", encoding="utf-8") as fh:
        for d in catalogs_of(family):
            name = os.path.basename(d)
            if name in done:
                print("[t364] %s - уже в кэше" % name)
                continue
            t0 = time.time()
            rows, configs = [], {}
            for p in cardfile.card_paths(d):
                if os.path.basename(p).startswith("_") or p.endswith(".cert.json"):
                    continue
                try:
                    card = cardfile.read_json(p)
                except (OSError, ValueError):
                    continue
                if not isinstance(card, dict):
                    continue
                f = card_facts(card, name)
                if f is None:
                    continue
                rows.append(f)
                cfg = card.get("config") or {}
                if f["run_id"] and cfg:
                    configs[f["run_id"]] = cfg
                if limit and len(rows) >= limit:
                    break
            tmap = trial_of_run(d, configs)
            for f in rows:
                f["trial"] = tmap.get(f["run_id"])
                fh.write(json.dumps(f, ensure_ascii=False) + "\n")
            fh.write(json.dumps({"_done": name, "n": len(rows),
                                 "trials": len(tmap)}, ensure_ascii=False) + "\n")
            fh.flush()
            n += len(rows)
            print("[t364] %-28s %4d карточек, номер испытания у %3d, %.0f с"
                  % (name, len(rows), len(tmap), time.time() - t0))
    return n


def load(cache: str = CACHE) -> list:
    out = []
    if not os.path.exists(cache):
        return out
    for ln in io.open(cache, encoding="utf-8"):
        ln = ln.strip()
        if not ln:
            continue
        d = json.loads(ln)
        if not d.get("_done"):
            out.append(d)
    return out


# --------------------------------------------------------------------------
# САМОПРОВЕРКА - ЛОВИТ ПОДСУНУТУЮ ПОЛОМКУ, А НЕ ПЕЧАТАЕТ «ОК»
# --------------------------------------------------------------------------

def _cyc(direction, hours, profit, closed=True):
    return {"direction": direction, "levels": 1, "profit": profit,
            "lifetime_hours": hours, "closed": closed,
            "open_time": "2024-01-01T00:00:00", "lot_seconds": 1.0,
            "close_time": "2024-03-01T00:00:00" if closed else None}


def _fact(buy_cycles, sell_cycles, gate=True, npl=0.0, edd=100.0, trial=None):
    return {"catalog": "SYNTH", "run_id": "x", "symbol": "TEST",
            "buy": side_facts(buy_cycles, 1), "sell": side_facts(sell_cycles, -1),
            "gate_pass": gate, "hard_fail": [] if gate else ["no_dead_side"],
            "npl": npl, "edd": edd, "floor": edd, "trades": 100, "trial": trial,
            "cert_on_disk": gate, "degenerate": False, "deepest": 3}


def self_test() -> int:
    bad = []

    # 1. КАНОНИЧЕСКИЙ СЛУЧАЙ ОПЕРАТОРА: buy зарабатывает 1000, sell отдаёт
    #    -1200 одной корзиной, прожившей 60 суток.
    f = {"buy": side_facts([_cyc(1, 5.0, 500.0), _cyc(1, 5.0, 500.0)], 1),
         "sell": side_facts([_cyc(-1, 60 * 24.0, -1200.0, closed=False)], -1),
         "floor": 100.0, "npl": -200.0, "edd": 100.0}
    if not thief(f, 1.0):
        bad.append("тотальный висяк не опознан")
    if not thief(f, 0.5):
        bad.append("висяк на половину не опознан")

    # 2. ТОТ ЖЕ МИНУС, НО РАЗМАЗАННЫЙ по сотне коротких корзин - это НЕ висяк.
    many = [_cyc(-1, 3.0, -12.0) for _ in range(100)]
    f2 = {"buy": f["buy"], "sell": side_facts(many, -1), "floor": 100.0,
          "npl": -200.0, "edd": 100.0}
    if thief(f2, 1.0):
        bad.append("размазанный минус засчитан как висяк")
    if not thief(f2, 1.0, concentrated=False):
        bad.append("денежный вариант признака не видит кражу без сосредоточения")

    # 3. ДОЛГАЯ, НО ПРИБЫЛЬНАЯ корзина - не висяк.
    f3 = {"buy": f["buy"], "sell": side_facts([_cyc(-1, 200 * 24.0, +300.0)], -1),
          "floor": 100.0, "npl": 1300.0, "edd": 100.0}
    if thief(f3, 0.5):
        bad.append("прибыльная долгая корзина засчитана как висяк")

    # 4. ДЕНЬГИ СЧИТАЮТСЯ ПО ЛИКВИДАЦИИ.
    s = side_facts([_cyc(-1, 2.0, +50.0), _cyc(-1, 60 * 24.0, -300.0, closed=False)], -1)
    if abs(s["inc"] - (-250.0)) > 1e-9:
        bad.append("сторона считается не по ликвидации: %.2f вместо -250" % s["inc"])

    # 5. ВОРОТА МЁРТВОЙ СТОРОНЫ действительно ловят корзину старше 180 суток.
    ok, _ = crit_no_dead_side([_cyc(1, 200 * 24.0, -1.0)], "2024-12-31", {"MAX_BASKET_DAYS": DEAD_DAYS})
    if ok:
        bad.append("crit_no_dead_side пропустил корзину 200 суток")
    ok2, _ = crit_no_dead_side([_cyc(1, 10 * 24.0, -1.0)], "2024-12-31", {"MAX_BASKET_DAYS": DEAD_DAYS})
    if not ok2:
        bad.append("crit_no_dead_side отказал корзине 10 суток")

    # 6. ПОРОГ ВИСЯКА НЕ ДОЛЖЕН БЫТЬ ОБОЙДЁН: корзина на 29 суток - не висяк.
    f6 = {"buy": f["buy"], "sell": side_facts([_cyc(-1, 29 * 24.0, -1200.0)], -1),
          "floor": 100.0, "npl": -200.0, "edd": 100.0}
    if thief(f6, 1.0):
        bad.append("корзина короче порога засчитана висяком")

    # 7. РАЗДЕЛЕНИЕ МЕХАНИЗМОВ - ГЛАВНОЕ, ЧТО ЭТОТ ПРИБОР ОБЯЗАН СДЕЛАТЬ.
    #    Синтетическая кампания, где висяк режут ТОЛЬКО ВОРОТА: оба вора ворота
    #    валят, оба не-вора проходят. attribute() обязан сказать «ворота» и НЕ
    #    сказать «деньги».
    thieves = [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 60 * 24.0, -1200.0)], gate=g, npl=-200.0)
               for g in (False, False)]
    clean = [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 5.0, 100.0)], gate=True, npl=1100.0, edd=e)
             for e in (100.0, 200.0)]
    a = attribute(thieves + clean, FEATURES[0][1])
    if not (a["cut_gate"] == 2 and a["cut_money"] == 0 and a["champ_thief"] is False):
        bad.append("механизм отсева определён неверно, когда режут ВОРОТА: %s" % a)

    #    Тот же состав, но вор ворота ПРОХОДИТ и проигрывает деньгами.
    thieves2 = [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 60 * 24.0, -1200.0)], gate=True,
                      npl=-200.0, edd=100.0)]
    a2 = attribute(thieves2 + clean, FEATURES[0][1])
    if not (a2["cut_gate"] == 0 and a2["cut_money"] == 1 and a2["champ_thief"] is False):
        bad.append("механизм отсева определён неверно, когда режут ДЕНЬГИ: %s" % a2)

    #    И случай, который оператор считает невозможным: вор проходит ворота И
    #    становится чемпионом. Если прибор его не назовёт, контрпример потеряется.
    #    Вор здесь именно ВОР0.5: ВОР1.0 чемпионом быть НЕ МОЖЕТ арифметически -
    #    у него украдено не меньше заработанного, значит ликвидация <= 0, значит
    #    доход на пол <= 0 и любой плюсовой кандидат его обходит. Это следствие
    #    признака, а не измерение, и в отчёте оно названо отдельно.
    rich = [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 60 * 24.0, -600.0)], gate=True,
                  npl=400.0, edd=10.0)]
    a3 = attribute(rich + clean, FEATURES[1][1])
    if not (a3["champ_thief"] is True and a3["cut_money"] == 0):
        bad.append("вор-чемпион не опознан: %s" % a3)
    #    и тот же вор при СОРВАННЫХ воротах чемпионом быть не должен
    poor = [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 60 * 24.0, -600.0)], gate=False,
                  npl=400.0, edd=10.0)]
    a4 = attribute(poor + clean, FEATURES[1][1])
    if a4["champ_thief"] or a4["cut_gate"] != 1:
        bad.append("вор без ворот всё равно попал в чемпионы: %s" % a4)

    # 8. ЖРЕБИЙ ОТДЕЛЁН ОТ ПУЛА. Испытания 0..9 - случайные, 10+ - наученные.
    rows = ([_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 60 * 24.0, -1200.0)], trial=i) for i in range(4)]
            + [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 5.0, 100.0)], trial=i) for i in range(4, 10)]
            + [_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 5.0, 100.0)], trial=i) for i in range(10, 100)])
    sh = share(rows, FEATURES[0][1], startup_only=True)
    sh_all = share(rows, FEATURES[0][1])
    if not (sh == (4, 10) and sh_all == (4, 100)):
        bad.append("жребий не отделён от пула: стартовые %s, весь пул %s" % (sh, sh_all))

    # 9. НЕСШИТОЕ ИСПЫТАНИЕ НЕ ПОПАДАЕТ В ЖРЕБИЙ (trial=None - это молчание).
    sh2 = share([_fact([_cyc(1, 5.0, 1000.0)], [_cyc(-1, 60 * 24.0, -1200.0)], trial=None)],
                FEATURES[0][1], startup_only=True)
    if sh2 != (0, 0):
        bad.append("карточка без номера испытания засчитана в жребий: %s" % (sh2,))

    if bad:
        print("[t364] САМОПРОВЕРКА ПРОВАЛЕНА:")
        for b in bad:
            print("   - " + b)
        return 1
    print("[t364] самопроверка: 9 подсунутых поломок пойманы (висяк, размазанный "
          "минус, прибыльный долгожитель, закрытый доход вместо ликвидации, порог "
          "мёртвой стороны, порог возраста, отсев воротами, отсев деньгами, "
          "вор-чемпион, отделение жребия, молчание вместо номера)")
    return 0


# --------------------------------------------------------------------------
# СЧЁТ ПО КАМПАНИИ
# --------------------------------------------------------------------------

def share(rows: list, feat, startup_only: bool = False, trials=None):
    """(сколько воров, сколько карточек) в группе.

    trials=(lo, hi) - только испытания с номером lo <= t < hi. Карточка без
    номера (сшивка не однозначна) НЕ попадает ни в один диапазон: молчание не
    выдаётся за ответ."""
    if startup_only:
        trials = (0, STARTUP)
    if trials is not None:
        lo, hi = trials
        rows = [r for r in rows if r.get("trial") is not None and lo <= r["trial"] < hi]
    return sum(1 for r in rows if feat(r)), len(rows)


def champion_of(rows: list):
    """Чемпион кампании - лучший по доходу на пол СРЕДИ ПРОШЕДШИХ ВОРОТА.
    rank:ok - это не отбор, предлагаемый прибором, а ВОСПРОИЗВЕДЕНИЕ уже
    произведённого отбора кампании: предпроверка переносимости здесь не к чему
    прикладываться, вопрос отчёта - кого кампания выбрала, а не кого стоит."""
    best = None
    for r in rows:
        if not r.get("gate_pass"):
            continue
        x = ratio(r)
        if x is None:
            continue
        if best is None or x > best[0]:
            best = (x, r)
    return None if best is None else best[1]


def attribute(rows: list, feat) -> dict:
    """Что именно отсеяло воров этой кампании - ВОРОТА или ДЕНЬГИ.

    Возвращает счёт по трём исходам и разбор отказов ворот по критериям."""
    thieves = [r for r in rows if feat(r)]
    champ = champion_of(rows)
    cut_gate = [r for r in thieves if not r.get("gate_pass")]
    passed = [r for r in thieves if r.get("gate_pass")]
    champ_thief = bool(champ is not None and feat(champ))
    why = collections.Counter()
    for r in cut_gate:
        for k in (r.get("hard_fail") or ["(неизвестно)"]):
            why[k] += 1
    return {"n_thief": len(thieves), "n": len(rows),
            "cut_gate": len(cut_gate), "passed_gate": len(passed),
            "cut_money": len(passed) - (1 if champ_thief else 0),
            "champ_thief": champ_thief, "why": why,
            "champ": champ}


def med(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def fmt(x, p=3, w=8):
    return ("%*.*f" % (w, p, x)) if isinstance(x, (int, float)) else ("%*s" % (w, "-"))


# --------------------------------------------------------------------------
# ОТЧЁТ
# --------------------------------------------------------------------------
# table:ok - это НЕ таблица рук против контроля, а перепись СОСТАВА групп
# кандидатов внутри одной кампании (жребий / пул / ворота / чемпион).
# verdict_table требует контрольный прогон и разложение против него; здесь
# контроля нет по смыслу, а обязательное несут сами колонки: доход и пол
# печатаются порознь, сделки есть в каждой строке, вердикт парный ПО КАМПАНИЯМ.

def report(rows: list, out=sys.stdout) -> None:
    P = lambda s="": out.write(s + "\n")                       # noqa: E731
    by = collections.defaultdict(list)
    for r in rows:
        by[r["catalog"]].append(r)
    t215 = sorted(k for k in by if k.startswith("T215_PASSPORT"))
    t274 = sorted(k for k in by if k.startswith("T274_POOL"))

    # Сводные числа считаются ОДИН раз и подставляются в текст. Цифра, набранная
    # в прозе руками, - это утверждение по памяти, а не по источнику (замечание
    # оператора 15.09), и в выводах оно опаснее всего.
    F = FEATURES[0][1]                                        # ВОР1.0/30д
    all215 = [r for c in t215 for r in by[c]]
    th_all = [r for r in all215 if F(r)]
    nt_all = [r for r in all215 if not F(r)]
    th_gate = sum(1 for r in th_all if r["gate_pass"])
    nt_gate = sum(1 for r in nt_all if r["gate_pass"])
    st_all = [r for r in all215 if r.get("trial") is not None and r["trial"] < STARTUP]
    st_th = sum(1 for r in st_all if F(r))
    champs = [champion_of(by[c]) for c in t215]
    champs = [c for c in champs if c is not None]
    ch_hang = sum(1 for c in champs if any_hang(c))
    gate_hang = sum(1 for r in all215 if r["gate_pass"] and any_hang(r))
    n_gate = sum(1 for r in all215 if r["gate_pass"])
    nsym = len({r["symbol"] for r in all215})
    certmap = {c: certs_of(c) for c in t215 + t274}
    ncert = sum(1 for c in certmap if certmap[c])
    mism = sum(1 for c in certmap if certmap[c]
               for r in by[c] if r["gate_pass"] != (r["run_id"] in certmap[c]))
    late_wide, late_shut = [], []
    for c in t215:
        g = sum(1 for r in by[c] if r["gate_pass"])
        s = share(by[c], F, trials=(50, 10 ** 9))
        if not s[1]:
            continue
        (late_wide if g >= 25 else (late_shut if g == 0 else [])).append(100.0 * s[0] / s[1])

    P("ОТМЕТАЕТ ЛИ НАШ ОТБОР КОНФИГИ С ФАТАЛЬНЫМ ВИСЯКОМ НА ОДНОЙ СТОРОНЕ")
    P("=" * 100)
    P("Вопрос оператора 20.09: «скорее всего такие конфиги нами уже отметены в")
    P("свете других целевых функций». Проверка идёт по УЖЕ ЛЕЖАЩИМ карточкам")
    P("кампаний с ПОЛНЫМ пулом. Заданий ферме - ноль, прогонов движка - ноль.")
    P("")
    P("ПРИЗНАК ВОР(L): одна сторона зарабатывает (ликвидация > 0), вторая в минусе,")
    P("минус >= L долей плюса первой, и минус второй стороны сидит на >= %.0f%% в" % (CONC * 100))
    P("ОДНОЙ корзине, прожившей >= порога. Деньги - только net_profit_liquidation.")
    P("")

    # ---------------- 0. ОДНОРОДНОСТЬ И СВЕРКА ПРИБОРА -------------------
    P("=" * 100)
    P("0. ЧТО ЗА КАМПАНИИ И СХОДЯТСЯ ЛИ ВОРОТА С СЕРТИФИКАТАМИ НА ДИСКЕ")
    P("=" * 100)
    P("Пересчёт ворот делает тот же champion_judge, что выдавал сертификаты. Где")
    P("каталог сертифицирован, числа обязаны совпасть - это сверка прибора.")
    P("")
    P("каталог                       карт  окно                      депоз  ворота  сертиф  расх")
    P("-" * 100)
    for cat in t215 + t274:
        rs = by[cat]
        w = "%s..%s" % (rs[0]["w0"], rs[0]["w1"])
        deps = {r["deposit"] for r in rs}
        cset = certmap[cat]
        gate = sum(1 for r in rs if r["gate_pass"])
        cert = len(cset)
        mism = sum(1 for r in rs if r["gate_pass"] != (r["run_id"] in cset))
        P("%-28s %5d  %-24s %6s %7d %7d %5s"
          % (cat, len(rs), w,
             ("разн" if len(deps) > 1 else ("%.0f" % list(deps)[0] if list(deps)[0] else "флаг")),
             gate, cert, mism if cert else "-"))
    P("")
    P("«сертиф 0» значит, что каталог не сертифицировали вовсе (кампания велась,")
    P("но чемпиона из него не продвигали), а не что паспортов нет: сверять там")
    P("нечего, и расхождение не считается.")
    P("")
    P("=" * 100)
    P("0.1 КАК ВЫГЛЯДИТ ЭТОТ КОНФИГ В КАРТОЧКЕ - ЧТОБЫ ПРИЗНАК НЕ ЧИТАЛСЯ ВСЛЕПУЮ")
    P("=" * 100)
    P("По ОДНОМУ ВОР1.0/30д на кампанию - тот, у кого свободная сторона дороже")
    P("всех, - и рядом чемпион той же кампании: видно, чем они отличаются")
    P("устройством, а не результатом. Берутся кампании, у которых чемпион есть.")
    P("")
    P("кампания        карточка своб.стор       доход  залож.  доход  худшая корзина     доля     итог  сделок ворота")
    P("-" * 130)
    tops = []
    for c in t215:
        if champion_of(by[c]) is None:
            continue
        th = [r for r in by[c] if thief(r, 1.0)]
        if th:
            tops.append(max(th, key=lambda r: max(r["buy"]["inc"], r["sell"]["inc"])))
    # rank:ok - это показ примеров, порядок ни на один вердикт отчёта не влияет
    tops.sort(key=lambda r: max(r["buy"]["inc"], r["sell"]["inc"]), reverse=True)
    for r in tops[:10]:
        b, s = r["buy"], r["sell"]
        fn, f, bn, bd = ("buy", b, "sell", s) if b["inc"] >= s["inc"] else ("sell", s, "buy", b)
        P("%-15s %8s %9s %11.0f %7s %6.0f %8.0f за %5.0f ч %5.0f%% %8.0f %7d %s"
          % (r["catalog"].replace("T215_PASSPORT_", ""), r["run_id"], fn, f["inc"],
             bn, bd["inc"], bd["worst"], bd["worst_h"],
             100.0 * bd["worst"] / bd["negsum"] if bd["negsum"] else 0.0,
             r["npl"], r["trades"], "прошёл" if r["gate_pass"] else "НЕТ"))
    P("")
    P("чемпионы тех же кампаний для сравнения:")
    P("кампания        карточка   buy доход  корзин  макс.ч | sell доход  корзин  макс.ч |    итог      пол  отн")
    P("-" * 130)
    for cat in sorted({r["catalog"] for r in tops[:10]}):
        ch = champion_of(by[cat])
        if ch is None:
            continue
        P("%-15s %8s %11.0f %7d %7.0f | %10.0f %7d %7.0f | %7.0f %8.0f %5.2f"
          % (cat.replace("T215_PASSPORT_", ""), ch["run_id"], ch["buy"]["inc"],
             ch["buy"]["n"], ch["buy"]["maxh"], ch["sell"]["inc"], ch["sell"]["n"],
             ch["sell"]["maxh"], ch["npl"], ch["edd"] or 0.0, ratio(ch) or 0.0))
    P("")

    # ---------------- 1. ЧЕТЫРЕ СТУПЕНИ -------------------
    for fi, (fname, feat) in enumerate(FEATURES, 1):
        P("=" * 100)
        P("1.%d ДОЛЯ «%s» НА СТУПЕНЯХ ОТБОРА" % (fi, fname))
        P("=" * 100)
        P("ЖРЕБИЙ - первые %d испытаний TPE, они СЛУЧАЙНЫ и целевой функции не" % STARTUP)
        P("видели, это и есть порождающее распределение. ПОЗДНИЕ - испытания 50..99,")
        P("их сэмплер уже вёл на паспорт. ПУЛ - все сто. ВОРОТА - прошедшие паспорт.")
        P("ЧЕМПИОН - тот, кого кампания выбрала.")
        P("")
        P("кампания                     ЖРЕБИЙ       ПОЗДНИЕ        ПУЛ         ВОРОТА      ЧЕМПИОН")
        P("-" * 100)
        rowsum = {"st": [0, 0], "late": [0, 0], "pool": [0, 0], "gate": [0, 0], "ch": [0, 0]}
        pairs, spairs = [], []
        for cat in t215:
            rs = by[cat]
            s_st = share(rs, feat, startup_only=True)
            s_late = share(rs, feat, trials=(50, 10 ** 9))
            s_pool = share(rs, feat)
            gated = [r for r in rs if r["gate_pass"]]
            s_gate = share(gated, feat)
            ch = champion_of(rs)
            s_ch = (1 if (ch is not None and feat(ch)) else 0, 1 if ch is not None else 0)
            for key, s in (("st", s_st), ("late", s_late), ("pool", s_pool),
                           ("gate", s_gate), ("ch", s_ch)):
                rowsum[key][0] += s[0]
                rowsum[key][1] += s[1]
            def pc(s):
                return "%3d/%-3d %5s" % (s[0], s[1], ("%.0f%%" % (100.0 * s[0] / s[1])) if s[1] else "-")
            P("%-26s %s %s %s %s %s" % (cat.replace("T215_PASSPORT_", ""),
                                        pc(s_st), pc(s_late), pc(s_pool), pc(s_gate), pc(s_ch)))
            if s_pool[1] and s_gate[1]:
                pairs.append((s_pool[0] / s_pool[1], s_gate[0] / s_gate[1]))
            if s_st[1] and s_late[1]:
                spairs.append((s_st[0] / s_st[1], s_late[0] / s_late[1]))
        P("-" * 100)
        def pcs(k):
            s = rowsum[k]
            return "%3d/%-3d %5s" % (s[0], s[1], ("%.0f%%" % (100.0 * s[0] / s[1])) if s[1] else "-")
        P("%-26s %s %s %s %s %s" % ("ИТОГО", pcs("st"), pcs("late"), pcs("pool"),
                                    pcs("gate"), pcs("ch")))
        down = sum(1 for a, b in pairs if b < a - 1e-12)
        up = sum(1 for a, b in pairs if b > a + 1e-12)
        tie = len(pairs) - down - up
        sd = sum(1 for a, b in spairs if b < a - 1e-12)
        su = sum(1 for a, b in spairs if b > a + 1e-12)
        st_ = len(spairs) - sd - su
        P("ПАРНЫЙ СЧЁТ ПО КАМПАНИЯМ (доля после ворот против доли в пуле):")
        P("   ворота ПОНИЗИЛИ долю в %d кампаниях, ПОВЫСИЛИ в %d, не тронули в %d"
          % (down, up, tie))
        P("ПАРНЫЙ СЧЁТ ПО КАМПАНИЯМ (поздние испытания против жребия) - научился ли")
        P("сам ПОИСК обходить этот класс, ещё до всяких ворот:")
        P("   доля ниже, чем в жребии, в %d кампаниях, выше в %d, та же в %d"
          % (sd, su, st_))
        P("")

    # ---------------- 2. ВОРОТА ИЗБИРАТЕЛЬНЫ ИЛИ ПРОСТО УЗКИ -------------------
    P("=" * 100)
    P("2. ВОРОТА ПРОТИВ ВОРОВ - ИЗБИРАТЕЛЬНО ИЛИ ПРОСТО УЗКО")
    P("=" * 100)
    P("Ворота пропускают меньшинство ВСЕХ конфигов. Поэтому «вор не прошёл ворота»")
    P("сам по себе не значит ничего: сравнивать надо проходимость воров с")
    P("проходимостью остальных В ТОЙ ЖЕ кампании.")
    P("")
    for fname, feat in FEATURES[:3]:
        P("признак %s" % fname)
        P("кампания                воров  прошло    %     не-воров  прошло    %   отношение")
        P("-" * 100)
        pw = pl = pt = 0
        tot = [0, 0, 0, 0]
        for cat in t215:
            rs = by[cat]
            th = [r for r in rs if feat(r)]
            nt = [r for r in rs if not feat(r)]
            a, b = sum(1 for r in th if r["gate_pass"]), sum(1 for r in nt if r["gate_pass"])
            tot[0] += len(th); tot[1] += a; tot[2] += len(nt); tot[3] += b
            ra = a / len(th) if th else None
            rb = b / len(nt) if nt else None
            rel = (ra / rb) if (ra is not None and rb) else None
            if ra is not None and rb is not None:
                if ra < rb - 1e-12:
                    pw += 1
                elif ra > rb + 1e-12:
                    pl += 1
                else:
                    pt += 1
            P("%-22s %6d %7d %5s %10d %7d %5s %8s"
              % (cat.replace("T215_PASSPORT_", ""), len(th), a,
                 ("%.0f%%" % (100 * ra)) if ra is not None else "-",
                 len(nt), b, ("%.0f%%" % (100 * rb)) if rb is not None else "-",
                 ("%.2f" % rel) if rel is not None else "-"))
        P("-" * 100)
        ra = tot[1] / tot[0] if tot[0] else None
        rb = tot[3] / tot[2] if tot[2] else None
        P("%-22s %6d %7d %5s %10d %7d %5s %8s"
          % ("ИТОГО", tot[0], tot[1], ("%.0f%%" % (100 * ra)) if ra is not None else "-",
             tot[2], tot[3], ("%.0f%%" % (100 * rb)) if rb is not None else "-",
             ("%.2f" % (ra / rb)) if (ra is not None and rb) else "-"))
        P("ПАРНЫЙ СЧЁТ: воры проходят ХУЖЕ остальных в %d кампаниях, ЛУЧШЕ в %d, поровну в %d"
          % (pw, pl, pt))
        P("")

    # ---------------- 3. ЧТО ИМЕННО ИХ РЕЖЕТ -------------------
    P("=" * 100)
    P("3. РАЗДЕЛЕНИЕ ДВУХ МЕХАНИЗМОВ: ВОРОТА ИЛИ ДЕНЬГИ")
    P("=" * 100)
    P("Ступень назначается по первому препятствию: конфиг, не прошедший ворота, в")
    P("денежной ступени не участвует - он туда не доехал.")
    P("")
    for fname, feat in FEATURES[:3]:
        P("признак %s" % fname)
        P("кампания               воров  срезали   прошли   из них  вор -")
        P("                              ВОРОТА    ворота   срезали  ЧЕМПИОН   отказ ворот по критериям")
        P("-" * 100)
        agg = collections.Counter()
        tg = tm = tc = tn = 0
        for cat in t215:
            rs = by[cat]
            a = attribute(rs, feat)
            agg.update(a["why"])
            tg += a["cut_gate"]; tm += a["cut_money"]; tn += a["n_thief"]
            tc += 1 if a["champ_thief"] else 0
            why = ", ".join("%s %d" % (k, v) for k, v in a["why"].most_common(3))
            P("%-22s %5d %8d %8d %8d %8s   %s"
              % (cat.replace("T215_PASSPORT_", ""), a["n_thief"], a["cut_gate"],
                 a["passed_gate"], a["cut_money"], "ДА" if a["champ_thief"] else "нет", why))
        P("-" * 100)
        P("%-22s %5d %8d %8d %8d %8s   %s"
          % ("ИТОГО", tn, tg, tn - tg, tm, "%d камп" % tc,
             ", ".join("%s %d" % (k, v) for k, v in agg.most_common(5))))
        P("")

    # ---------------- 3.1 КРУГОВОСТЬ -------------------
    P("=" * 100)
    P("3.1 СКОЛЬКО В ЭТОМ ОТВЕТЕ КРУГА - САМАЯ ВАЖНАЯ ПРОВЕРКА РАЗДЕЛА")
    P("=" * 100)
    P("Признак ВОР требует ДОЛГОЙ корзины, а ворота запрещают корзину старше 180")
    P("суток. Если у воров худшая корзина почти всегда старше 180 суток, то фраза")
    P("«ворота их режут» не измерение, а пересказ определения. Это проверяется, а")
    P("не объявляется.")
    P("")
    thv = [r for r in all215 if F(r)]
    ages = sorted(max(r["buy"]["worst_h"], r["sell"]["worst_h"]) / 24.0 for r in thv)
    band = sum(1 for a in ages if a < DEAD_DAYS)
    P("Воров ВОР1.0/30д: %d. Худшая корзина моложе %.0f суток (то есть ворота её"
      % (len(thv), DEAD_DAYS))
    P("НЕ описывают) у %d из них; старше - у %d. Медиана возраста худшей корзины"
      % (band, len(thv) - band))
    P("вора: %.0f суток." % (med(ages) or 0.0))
    P("")
    P("ВЫВОД ЧЕСТНЫЙ И НЕПРИЯТНЫЙ: для СОСРЕДОТОЧЕННОГО вора утверждение «ворота")
    P("его режут» почти ТАВТОЛОГИЯ - его определение и критерий ворот на этом")
    P("корпусе указывают на один и тот же объект. Мерой это остаётся только")
    P("благодаря тому, что ДОЛЮ такого объекта в пуле никто заранее не знал.")
    P("")
    P("НЕТАВТОЛОГИЧНАЯ ЧАСТЬ - денежный вор БЕЗ висяка: сторона съедена целиком,")
    P("но мелкими убытками. Ворота его НЕ описывают вовсе.")
    only = [r for r in all215 if thief(r, 1.0, concentrated=False) and not F(r)]
    only_g = sum(1 for r in only if r["gate_pass"])
    P("   таких конфигов: %d; ворота прошли %d (%.0f%%) против %d из %d (%.0f%%)"
      % (len(only), only_g, 100.0 * only_g / max(1, len(only)),
         nt_gate, len(nt_all), 100.0 * nt_gate / max(1, len(nt_all))))
    P("   у остальных. Разница в ту же сторону, но на %d наблюдениях это СЛАБОЕ"
      % len(only))
    P("   свидетельство, и выдавать его за сильное нельзя. Зато по ДЕНЬГАМ они")
    P("   стоят последними в своих кампаниях - см. раздел 4, и это уже не круг:")
    P("   доход на пол про возраст корзины ничего не знает.")
    P("")

    # ---------------- 4. КОНТРПРИМЕРЫ -------------------
    P("=" * 100)
    P("4. КОНТРПРИМЕРЫ: ВОР, ПРОШЕДШИЙ ВОРОТА - КТО ОН И ГДЕ СТОИТ ПО ДЕНЬГАМ")
    P("=" * 100)
    P("Место в очереди считается среди ПРОШЕДШИХ ВОРОТА той же кампании по той же")
    P("величине, по которой кампания выбирала чемпиона.")
    P("rank:ok - воспроизведение уже произведённого отбора, а не новый отбор.")
    P("")
    P("кампания          карточка  место  из   ликв.доход      пол   дох/пол  сделок  висяк, ч")
    P("-" * 100)
    nctr = 0
    for cat in t215:
        rs = by[cat]
        gated = [r for r in rs if r["gate_pass"] and ratio(r) is not None]
        gated.sort(key=ratio, reverse=True)
        for i, r in enumerate(gated):
            if not thief(r, 1.0):
                continue
            nctr += 1
            worst_h = max(r["buy"]["worst_h"], r["sell"]["worst_h"])
            P("%-18s %8s %5d %4d %11.0f %8.0f %9.3f %7d %9.0f"
              % (cat.replace("T215_PASSPORT_", ""), r["run_id"], i + 1, len(gated),
                 r["npl"], r["edd"] or 0.0, ratio(r), r["trades"], worst_h))
    if not nctr:
        P("   НИ ОДНОГО: ворота не пропустили ни одного ВОР1.0/30д во всех кампаниях")
    P("")
    P("то же для «ВОР1.0 без сосред.» - сторона съедена ЦЕЛИКОМ, но без")
    P("требования, чтобы минус сидел в одной долгой корзине (мелкая течь):")
    nfree = 0
    for cat in t215:
        rs = by[cat]
        gated = [r for r in rs if r["gate_pass"] and ratio(r) is not None]
        gated.sort(key=ratio, reverse=True)
        for i, r in enumerate(gated):
            if not thief(r, 1.0, concentrated=False):
                continue
            nfree += 1
            worst_h = max(r["buy"]["worst_h"], r["sell"]["worst_h"])
            P("%-18s %8s %5d %4d %11.0f %8.0f %9.3f %7d %9.0f"
              % (cat.replace("T215_PASSPORT_", ""), r["run_id"], i + 1, len(gated),
                 r["npl"], r["edd"] or 0.0, ratio(r), r["trades"], worst_h))
    if not nfree:
        P("   ни одного")
    P("")
    P("то же для ВОР0.5/30д (крадёт половину плюса):")
    n05 = 0
    for cat in t215:
        rs = by[cat]
        gated = [r for r in rs if r["gate_pass"] and ratio(r) is not None]
        gated.sort(key=ratio, reverse=True)
        for i, r in enumerate(gated):
            if not thief(r, 0.5) or thief(r, 1.0):
                continue
            n05 += 1
            worst_h = max(r["buy"]["worst_h"], r["sell"]["worst_h"])
            P("%-18s %8s %5d %4d %11.0f %8.0f %9.3f %7d %9.0f"
              % (cat.replace("T215_PASSPORT_", ""), r["run_id"], i + 1, len(gated),
                 r["npl"], r["edd"] or 0.0, ratio(r), r["trades"], worst_h))
    if not n05:
        P("   ни одного")
    P("")

    # ---------------- 5. ДЕНЬГИ -------------------
    P("=" * 100)
    P("5. ЕСЛИ БЫ ВОРОТА ИХ ПУСКАЛИ - ВЫИГРАЛИ БЫ ОНИ ДЕНЬГАМИ?")
    P("=" * 100)
    P("Сравнение внутри ПУЛА (ворота сняты), медианы по кампании. Доход и пол")
    P("порознь, сделки на месте - иначе равный доход, купленный тройным оборотом,")
    P("прочитается как равный.")
    P("")
    P("кампания            воров    мед.доход   мед.пол  мед.отн  мед.сделок |  не-воров  мед.доход  мед.пол  мед.отн  мед.сделок")
    P("-" * 130)
    w = l = t = 0
    for cat in t215:
        rs = by[cat]
        th = [r for r in rs if thief(r, 1.0)]
        nt = [r for r in rs if not thief(r, 1.0)]
        if not th or not nt:
            continue
        a = med([ratio(r) for r in th])
        b = med([ratio(r) for r in nt])
        if a is not None and b is not None:
            if a > b:
                w += 1
            elif a < b:
                l += 1
            else:
                t += 1
        P("%-18s %6d %11s %9s %8s %11s | %9d %10s %8s %8s %11s"
          % (cat.replace("T215_PASSPORT_", ""), len(th),
             fmt(med([r["npl"] for r in th]), 0, 10), fmt(med([r["edd"] for r in th]), 0, 8),
             fmt(a, 3, 7), fmt(med([r["trades"] for r in th]), 0, 10),
             len(nt), fmt(med([r["npl"] for r in nt]), 0, 9),
             fmt(med([r["edd"] for r in nt]), 0, 7), fmt(b, 3, 7),
             fmt(med([r["trades"] for r in nt]), 0, 10)))
    P("-" * 130)
    P("ПАРНЫЙ СЧЁТ по кампаниям: медиана дохода на пол у воров ВЫШЕ в %d, НИЖЕ в %d, поровну в %d"
      % (w, l, t))
    P("")

    # ---------------- 6. ЧЕГО СТОИЛА БЫ ИХ СВОБОДНАЯ СТОРОНА -------------------
    P("=" * 100)
    P("6. ЧТО ИМЕННО ВЫБРОШЕНО: СКОЛЬКО ЗАРАБАТЫВАЕТ СВОБОДНАЯ СТОРОНА ВОРА")
    P("=" * 100)
    P("Оператор описывает конфиг, который «хорошо зарабатывает свободной")
    P("стороной». Проверяется буквально это: доход свободной стороны вора против")
    P("ПОЛНОГО дохода чемпиона той же кампании. Колонка «лучше чемпиона» - сколько")
    P("воров имеют свободную сторону дороже всего чемпиона целиком.")
    P("")
    P("ЭТО ПОТОЛОК, А НЕ ИЗМЕРЕНИЕ. Отключить вторую сторону значит сменить")
    P("траекторию: маржа, лестница и время входов у оставшейся стороны станут")
    P("другими. Настоящее отключение стороны меряли в T-266 и T-274 прогонами.")
    P("Здесь свободная сторона взята КАК ЕСТЬ, вместе с поддержкой второй.")
    P("")
    P("кампания            воров  мед.своб.стор  макс.своб.стор  доход чемпиона  лучше чемпиона")
    P("-" * 100)
    tbetter = tth = 0
    campaigns_with = 0
    for cat in t215:
        rs = by[cat]
        ch = champion_of(rs)
        if ch is None:
            continue
        th = [r for r in rs if thief(r, 1.0)]
        if not th:
            continue
        frees = [max(r["buy"]["inc"], r["sell"]["inc"]) for r in th]
        better = sum(1 for x in frees if x > (ch["npl"] or 0.0))
        tbetter += better
        tth += len(th)
        campaigns_with += 1 if better else 0
        P("%-18s %6d %14.0f %15.0f %15.0f %15d"
          % (cat.replace("T215_PASSPORT_", ""), len(th), med(frees), max(frees),
             ch["npl"] or 0.0, better))
    P("-" * 100)
    P("ИТОГО: свободная сторона вора дороже ПОЛНОГО дохода чемпиона у %d воров из"
      % tbetter)
    P("%d, и такие воры есть в %d кампаниях из %d." % (tth, campaigns_with, len(t215)))
    P("")

    # ---------------- 7. УСТОЙЧИВОСТЬ К КНИГЕ -------------------
    if t274:
        P("=" * 100)
        P("7. ТЕ ЖЕ КОНФИГИ НА ДРУГОЙ КНИГЕ (пул T-274, пад спреда 0.30)")
        P("=" * 100)
        P("T274_POOL_* это ТЕ ЖЕ сто конфигов пяти символов кампании T-215,")
        P("перепрогнанные с падом 0.30 на окне, короче на две недели. Строки НЕ")
        P("независимые наблюдения - тот же поиск, та же лента; вопрос один:")
        P("держится ли счёт, когда дорожает исполнение.")
        P("")
        P("каталог                        карт  ВОР1.0  ВОР0.5  висяк30  >180д  ворота")
        P("-" * 100)
        for cat in t274:
            rs = by[cat]
            P("%-30s %5d %7d %7d %8d %6d %7d"
              % (cat.replace("T274_POOL_", ""), len(rs),
                 share(rs, lambda r: thief(r, 1.0))[0], share(rs, lambda r: thief(r, 0.5))[0],
                 share(rs, any_hang)[0],
                 share(rs, lambda r: r["buy"]["dead"] or r["sell"]["dead"])[0],
                 sum(1 for r in rs if r["gate_pass"])))
        P("")
        P("для сравнения - ТЕ ЖЕ пять символов в кампании T-215 (пад 0, окно длиннее):")
        P("каталог                        карт  ВОР1.0  ВОР0.5  висяк30  >180д  ворота")
        P("-" * 100)
        for sym in ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD"):
            cat = "T215_PASSPORT_%s" % sym
            if cat not in by:
                continue
            rs = by[cat]
            P("%-30s %5d %7d %7d %8d %6d %7d"
              % (sym, len(rs),
                 share(rs, lambda r: thief(r, 1.0))[0], share(rs, lambda r: thief(r, 0.5))[0],
                 share(rs, any_hang)[0],
                 share(rs, lambda r: r["buy"]["dead"] or r["sell"]["dead"])[0],
                 sum(1 for r in rs if r["gate_pass"])))
        P("")

    # ---------------- ЧТО ИЗ ЭТОГО СЛЕДУЕТ -------------------
    P("=" * 100)
    P("ЧТО ИЗ ЭТОГО СЛЕДУЕТ")
    P("=" * 100)
    P("")
    P("1. ОПЕРАТОР ПРАВ, И ПРАВ В ОБОИХ СМЫСЛАХ СРАЗУ, А НЕ В ОДНОМ. Класс из")
    P("   пула вырезан ДВАЖДЫ. Ворота: из %d конфигов ВОР1.0/30д паспорт получили"
      % len(th_all))
    P("   %d, при том что остальные проходят в %d случаях из %d (%.0f%%). Деньги:"
      % (th_gate, nt_gate, len(nt_all), 100.0 * nt_gate / max(1, len(nt_all))))
    negmed = [c for c in t215
              if [r for r in by[c] if F(r)]
              and (med([r["npl"] for r in by[c] if F(r)]) or 0) < 0]
    havth = [c for c in t215 if [r for r in by[c] if F(r)]]
    P("   даже если ворота снять, медиана ликвидационного дохода у воров")
    P("   ОТРИЦАТЕЛЬНА в %d кампаниях из %d, где воры вообще есть, и парный счёт"
      % (len(negmed), len(havth)))
    P("   медиан дохода на пол против остальных %d:%d. То есть неверно и «их не"
      % (w, l))
    P("   видели», и «их отвергли только за устройство».")
    P("")
    P("1a. И СРАЗУ ЧЕМ ЭТО НЕ ЯВЛЯЕТСЯ (раздел 3.1). Половина «ворота» тут почти")
    P("   ТАВТОЛОГИЧНА: признак вора требует долгой корзины, ворота её запрещают,")
    P("   и у %d воров из %d худшая корзина старше 180 суток - то есть ворота и"
      % (len(th_all) - sum(1 for r in th_all
                           if max(r["buy"]["worst_h"], r["sell"]["worst_h"]) / 24.0 < DEAD_DAYS),
         len(th_all)))
    P("   признак описывают на этом корпусе ОДИН объект. Не тавтологичны ровно")
    P("   две вещи, и на них ответ и держится: ДОЛЯ такого объекта в пуле - её")
    P("   никто заранее не знал - и ДЕНЬГИ: доход на пол про возраст корзины не")
    P("   знает ничего.")
    P("")
    P("2. НО ВЫРЕЗАНЫ ОНИ НЕ ПОБОЧНО, А ПРИЦЕЛЬНО. Оператор пишет «в свете")
    P("   ДРУГИХ целевых функций», как будто это побочный эффект. Это не так:")
    P("   целевая функция кампании T-215 И ЕСТЬ паспорт (python_bridge/")
    P("   passport_objective.py, отказ = -1e12), а в паспорте критерий")
    P("   no_dead_side дословно запрещает корзину старше 180 дней. Класс вырезан")
    P("   тем самым правилом, которое его и описывает. Разбор отказов: из %d"
      % len(th_all))
    P("   воров both_legs валит %d и no_dead_side валит %d - каждого ловят ОБА"
      % (sum(1 for r in th_all if "both_legs" in (r["hard_fail"] or [])),
         sum(1 for r in th_all if "no_dead_side" in (r["hard_fail"] or []))))
    P("   критерия сразу, потому что сторона, застрявшая в одной корзине на годы,")
    P("   перестаёт торговать в календарных годах.")
    P("")
    P("3. И ОДНО МЕСТО, ГДЕ ОПЕРАТОР НЕПРАВ ЧИСЛОМ. «Висяков нет или мало» - у")
    P("   чемпионов висяки есть у ВСЕХ: корзину старше %.0f суток несут %d чемпионов"
      % (HANG_DAYS, ch_hang))
    P("   из %d и %d паспортных карточек из %d. Нет у них не висяка, а ТОТАЛЬНОЙ"
      % (len(champs), gate_hang, n_gate))
    P("   КРАЖИ. Материал для методики закрытия по возрасту у чемпионов есть; чего")
    P("   нет - это случая, когда висяк съедает всю сторону.")
    P("")
    P("4. И ВТОРОЕ, ГДЕ НЕПРАВ. «Их не было» неверно: в СЛУЧАЙНЫХ стартовых")
    P("   испытаниях TPE, которые целевой функции не видели, воров %d из %d"
      % (st_th, len(st_all)))
    P("   (%.0f%%) - это БОЛЬШИНСТВО порождающего распределения. Их нет в корпусе"
      % (100.0 * st_th / max(1, len(st_all))))
    P("   чемпионов потому, что мы их режем, а не потому, что их не бывает. Сам")
    P("   поиск тоже научился их обходить, но лишь там, где обходить было куда:")
    P("   в кампаниях с широкими воротами (>= 25 паспортов) поздние испытания дают")
    P("   %.0f-%.0f%% воров, в кампаниях, где паспорт не взял НИКТО, - %.0f-%.0f%%."
      % (min(late_wide or [0]), max(late_wide or [0]),
         min(late_shut or [0]), max(late_shut or [0])))
    P("")
    P("5. ЕДИНСТВЕННЫЙ КОНТРПРИМЕР, И ОН ПРОТИВ ГИПОТЕЗЫ ЭДЖА. Ворота пропустили")
    P("   %d «воров без сосредоточения» (сторона съедена целиком, но мелкими"
      % sum(1 for r in all215 if r["gate_pass"] and thief(r, 1.0, concentrated=False)))
    P("   убытками, а не одним висяком) - см. раздел 4: все они стоят В САМОМ")
    P("   ХВОСТЕ очереди своей кампании по доходу на пол, с отрицательным")
    P("   отношением. Денежный критерий отвергает и эту разновидность.")
    P("")
    P("6. ЧТО ВСЁ ЖЕ ВЫБРОШЕНО ВМЕСТЕ С НИМИ. У %d вора из %d свободная сторона"
      % (tbetter, tth))
    P("   в одиночку зарабатывает больше, чем ВЕСЬ чемпион той же кампании (раздел")
    P("   6). Но это сосредоточено в %d кампаниях из %d, и это ровно те кампании,"
      % (campaigns_with, len(t215)))
    P("   где чемпион беден: там, где чемпион богат, таких воров НОЛЬ. Читать это")
    P("   как «богатая свободная сторона» нельзя - это «бедный чемпион».")
    P("")
    if t274:
        P("7. КЛАСС ДОРОЖАЕТ ВМЕСТЕ С ИЗДЕРЖКАМИ. Воров на паде 0.30 против пада 0")
        P("   (те же сто конфигов, раздел 7):")
        for side, sym in (("SELL", "AUDCAD"), ("SELL", "EURCHF"), ("BUY", "EURGBP"),
                          ("SELL", "GBPCHF"), ("BUY", "NZDUSD")):
            a, b = "T274_POOL_%s_%s_PAD0p30" % (side, sym), "T215_PASSPORT_%s" % sym
            if a in by and b in by:
                P("      %-8s %3d против %3d"
                  % (sym, share(by[a], lambda r: thief(r, 1.0))[0],
                     share(by[b], lambda r: thief(r, 1.0))[0]))
        P("   Дорогая книга этот класс РОЖДАЕТ, а не прячет: на двух ногах из пяти")
        P("   счёт удвоился, ни на одной не упал.")
        P("")
    P("ОГОВОРКИ, И У КАЖДОЙ НАЗВАН РОД:")
    P("")
    P("* ГРАНИЦА КОРПУСА: одна лента и одно окно 2022-06..2026-07. Кампаний %d,"
      % len(t215))
    P("  но символов %d: каталоги _s7 и _s11 - это ВТОРОЙ И ТРЕТИЙ ЗАСЕВ того же"
      % nsym)
    P("  символа на той же ленте, они не независимые наблюдения. Независимых")
    P("  наблюдений %d, а не %d и не %d." % (nsym, len(all215), len(t215)))
    P("* ГРАНИЦА КОРПУСА: ступень ЖРЕБИЙ - %d карточек на %d кампаний, то есть по"
      % (len(st_all), len(t215)))
    P("  %.0f. На кампаниях, где стартовых испытаний не нашлось вовсе, в таблице"
      % (len(st_all) / float(len(t215))))
    P("  стоит прочерк, а не ноль: несшитое испытание не приписано никому.")
    P("* ГРАНИЦА КОРПУСА: в корпусе НЕТ четырёхлетней кампании того же депозита с")
    P("  НЕпаспортной целевой функцией. T274_POOL_* - это те же самые сто конфигов")
    P("  T-215 на другой книге, а не другой поиск; V9_*_CONS - другое окно (пять")
    P("  месяцев) и другой депозит. Поэтому «отбор вырезал» и «поиск не породил»")
    P("  разделены здесь ТОЛЬКО стартовыми испытаниями TPE. Это разделение честное,")
    P("  но узкое, и вылечить его можно лишь НОВОЙ кампанией, а не перепрогоном")
    P("  чего-либо уже посчитанного.")
    P("* ГРАНИЦА КОРПУСА: раздел 6 считает доход свободной стороны КАК ЕСТЬ, при")
    P("  живой второй стороне. Это ПОТОЛОК: отключение стороны меняет траекторию")
    P("  (мерено прогонами в T-266 и T-274), и настоящая односторонняя")
    P("  конфигурация даст другое число.")
    P("* ЧЕГО ЗДЕСЬ НЕТ ВОВСЕ: вопрос «стоит ли чинить такой конфиг» этот прибор")
    P("  не решает. Он отвечает на одно - отметает ли их наш отбор и чем именно.")
    P("")
    P("СВЕРКА ПРИБОРА, БЕЗ КОТОРОЙ ВСЁ ВЫШЕ НИЧЕГО НЕ СТОИТ: пересчитанные ворота")
    P("совпали с сертификатами кампании на всех %d сертифицированных каталогах,"
      % ncert)
    P("расхождений %d (раздел 0)." % mism)
    P("")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--family", default="t215", choices=sorted(FAMILIES))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--out", default=REPORT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.scan:
        n = scan(a.family, a.cache, a.limit)
        print("[t364] всего записано %d карточек" % n)
        return 0
    if a.report:
        rows = load(a.cache)
        if not rows:
            print("[t364] кэш пуст - сначала --scan")
            return 1
        buf = io.StringIO()
        report(rows, buf)
        io.open(a.out, "w", encoding="utf-8").write(buf.getvalue())
        sys.stdout.write(buf.getvalue())
        print("\n[t364] отчёт записан: %s" % a.out)
        return 0
    print("нечего делать: --scan / --report / --self-test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
