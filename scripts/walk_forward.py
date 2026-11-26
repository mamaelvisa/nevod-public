# -*- coding: utf-8 -*-
"""Walk-forward driver for long-lived grids (user directive 2026-07-28:
«попробовать на прочность то, что мы получаем в оптимизаторе»).

Design (docs/reports discussion, stage-1 variant):
- rolling folds: IS window (default 18 months) -> OOS window (default 6
  months), step = OOS length; each OOS starts FLAT (deployment-honest),
  final baskets get the normal grace, an unresolved basket is judged by
  net_profit_liquidation (already per-card) - the hanging tail is priced,
  not ignored.
- per fold: a SMALL campaign on IS (own catalog, inherits the caller's
  field bounds / ladder / kopilka flags) -> top-K by equity RecF -> each
  finalist re-run on the OOS window in-process (fast engine, same recipe).
- aggregates: WF-efficiency (median OOS/IS RecF ratio), share of
  profitable OOS folds, per-fold chosen-parameter table (parameter
  STABILITY across folds is the real robustness signal), pit_score on OOS.

The driver is RESUMABLE: state in <out_dir>/wf_state.json; campaigns run
через the manager queue (one ticket per fold, sequential). Run it detached;
it polls the queue and sleeps between checks.

    python -X utf8 scripts/walk_forward.py EURUSD 2022-06-01 2026-07-27
        --out-dir run_catalog/WF_EURUSD_KOPILKA
        [--is-months 18] [--oos-months 6] [--top 5] [--n-trials 250]
        [--bounds-json path.json]   # same {field:{lo,hi}} shape as tickets
        [--no-ladder] [--no-kopilka]

T-233 п.2: the same walk-forward under ANOTHER OBJECTIVE, on the folds of a run
that already exists - windows and campaign parameters read from its wf_state.json
and its tickets, results written to <name>_PASSFOLD, base catalogs untouched:

    python -X utf8 scripts/walk_forward.py --from-campaign all \\
        --objective passport --passport-profile fold --dry-run

T-221 п.2-3: CARRY-OVER. `--carry-over` makes an OOS leg start from the OPEN
baskets the SAME config was holding at the end of the previous fold's OOS
window instead of from a flat account - the difference between a walk-forward
and a live account, which never starts a quarter flat.

    ПРАВИЛО НАСЛЕДОВАНИЯ (одно, и оно живёт в _carry_leg): наследует ТОЛЬКО
    тот конфиг, который отобран и в фолде N, и в фолде N+1 - тождество конфига
    это param_hash карточки (сам конфиг, без периода), не run_id и не место в
    топе. Конфиг, впервые попавший в топ фолда N+1, стартует ПЛОСКИМ. Цепь
    рвётся и там, где окна OOS соседних фолдов не смыкаются (шаг != длине OOS):
    наследовать через дыру в ленте нечего.

Внутри одного фолда ноги считаются пулом ПАРАЛЛЕЛЬНО (разные конфиги - разные
цепи, они не пересекаются), а по фолдам цепь одного конфига идёт СТРОГО
ПОСЛЕДОВАТЕЛЬНО: фолд N+1 читает файл, который записал фолд N. Состояния лежат
под каталогом прогона: <out_dir>/carry/<param_hash>/fold<N>.json. Грация на
цепи 0 дней - иначе выгруженное состояние снято после хвоста грации, а не на
судимой границе (воркер об этом же предупреждает).

Пересчёт ГОТОВОГО walk-forward только по ногам OOS, в каталог-побратим
<ИМЯ>_CARRY (база не трогается, кампании не ставятся, ферма не нужна):

    python -X utf8 scripts/walk_forward.py --from-campaign T40A_EURCAD_PASSFOLD \\
        --recompute-oos --carry-over --dry-run
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from dateutil.relativedelta import relativedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# T-119: список корзин достаётся ОДНИМ извлекателем, а не копией правила.
# Копия жила здесь до 21.08 и была верной - но именно копией: пять её
# сестёр в других файлах спрашивали метрики ПЕРВЫМИ и получали int вместо
# списка, из-за чего каждая OOS-нога золотого walk-forward падала молча.
import run_payload  # noqa: E402

PY = sys.executable or "python"

# Сколько раз повторять фолд, чья кампания упала. Кампания падает по двум
# очень разным причинам: сбой ФЕРМЫ (своп, насыщение ввода-вывода, снятая
# кампания - повторять нужно) и порок самого фолда (повторять бессмысленно).
# Различить их на месте нельзя, поэтому пробуем дважды и останавливаемся.
MAX_FOLD_RETRIES = 2


def _log(msg):
    # ПОЛНАЯ ДАТА (T-006/T-028). Драйвер живёт СУТКАМИ, и «03:14:07» без даты
    # старит вчерашнюю строку ровно на сутки при чтении лога - это уже
    # записано в docs/FINDINGS.md как отдельный класс ошибки чтения.
    print(f"[wf {time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def _folds(date_from, date_to, is_months, oos_months):
    out = []
    cur = date_from
    while True:
        is_start = cur
        is_end = is_start + relativedelta(months=is_months)
        oos_end = is_end + relativedelta(months=oos_months)
        if oos_end > date_to:
            break
        out.append((is_start, is_end, oos_end))
        cur = cur + relativedelta(months=oos_months)
    return out


def _save_state(path: str, state: dict) -> None:
    """Crash-safe write of the resume file: tmp -> fsync -> replace, keeping
    the previous good copy as .bak.

    The old one-liner truncated the LIVE file and then wrote into it, so a
    power cut mid-write destroyed the whole fold history. That is not
    hypothetical: the 2026-08-07 16:07 outage left this exact file 269 bytes
    of NUL - the directory entry and size survived, the data never reached
    the platter. A ten-fold walk-forward is ~26 hours of compute; it must not
    hinge on the machine staying up during a 300-byte write.
    """
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())          # replace() only orders the rename, not the data
    if os.path.exists(path):
        try:
            shutil.copy2(path, path + ".bak")
        except OSError:
            pass                       # a missing backup must never block the save
    os.replace(tmp, path)


def _load_state(path: str) -> dict:
    """Read the resume file, falling back to .bak, then to a fresh start.

    Refuses to treat a CORRUPT state as an ABSENT one silently: a blank file
    read as "no folds done" would quietly re-run a finished walk-forward from
    fold 0 and overwrite good results with worse ones.
    """
    for cand, label in ((path, "основной"), (path + ".bak", "резервный")):
        if not os.path.exists(cand):
            continue
        try:
            raw = open(cand, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                raise ValueError("файл пуст/забит нулями - обрыв питания при записи")
            state = json.loads(raw.decode("utf-8"))
            if label != "основной":
                _log(f"ВНИМАНИЕ: {path} повреждён - беру {label} снимок "
                     f"({len(state.get('folds') or {})} фолдов)")
            return state
        except Exception as e:                      # noqa: BLE001
            _log(f"ВНИМАНИЕ: {label} снимок состояния нечитаем ({type(e).__name__}: {e})")
    if os.path.exists(path):
        _log("ВНИМАНИЕ: годного состояния нет - walk-forward начнётся С НУЛЯ")
    return {"folds": {}}


# _local_slots() / _remote_slots() ЖИЛИ ЗДЕСЬ И УДАЛЕНЫ 12.08.2026.
#
# Обе делали одно и то же: замеряли СВОБОДНУЮ ПАМЯТЬ машины в момент
# создания тикета и вбивали результат в тикет числом. Каждая была честной
# правкой предыдущей ошибки (12 локальных слотов -> политика; 40 удалённых
# -> сайзинг по окну; .target -> .available; слепой фолбэк 8 -> 2), и обе
# были неправы одинаково: снимок минуты становился пределом на всю жизнь
# кампании. Тикет золота fold8 родился 11.08 в 16:50, когда ферма отходила
# от аварии с памятью, получил ОДИН удалённый воркер и держал его 25 часов
# на 120-ядерной машине с 38 ГБ свободных - при девяти драйверах в очереди
# за ним. Ни одна из правок этого не ловила, потому что чинили ЧИСЛО, а
# ошибка была во ВРЕМЕНИ: сайзинг делался слишком рано и не тем, кто видит
# машину.
#
# Теперь: драйвер объявляет потолок железа (_ceiling), леджер режет свежими
# числами в момент допуска, живые контроллеры пулов (AdaptiveScheduler и
# batch_runner) решают фактическую параллельность по своим замерам.
# Оценка памяти на воркер по окну осталась - см. _window_gb, она кормит и
# зажим леджера, и живую модель раннера.


#: Явное переопределение локальной ширины тикета для машины, которой ЕСТЬ чем
#: считать локально (или для отладки без фермы). Пусто/мусор - правило ниже.
WF_LOCAL_WIDTH_ENV = "NEVOD_WF_LOCAL_WIDTH"

#: Этот драйвер ставит тикеты НА ФЕРМУ - одно место, где это сказано, чтобы
#: ширина тикета и его флаг remote не могли разойтись.
_REMOTE_TICKET = True


def _local_width(remote: bool = True) -> int:
    """A ticket's LOCAL width - and for a farm ticket it is ZERO (T-244).

    Прежнее правило (половина локального бюджета) осталось только для тикета
    БЕЗ фермы. С фермой оно стоило дороже, чем экономило: 07.09 восемь
    драйверов walk_forward T-233 просили по 2 локальных воркера при потолке 4,
    менеджер держал две кампании, шесть ждали слота - а ферма шла на 7-12
    воркерах из 104. Локальная сторона была УЗКИМ МЕСТОМ ОЧЕРЕДИ, не считая
    при этом почти ничего: удалённых слотов у того же тикета 24.

    Ноль здесь - не отказ от местного счёта вообще, а отказ ПЛАТИТЬ ЗА НЕГО
    СЛОТОМ ОЧЕРЕДИ: тикет без локальной заявки проходит допуск при полностью
    занятом локальном бюджете, и его пропускную способность решает только
    леджер фермы.

    07.09.2026, T-233 (прежняя половина бюджета): фолд на полном потолке
    выводил эту машину на 85% CPU, а при потолке 2 второй тикет ждал вечно
    («workers 2 + 2 > ceiling 2»).
    """
    raw = os.environ.get(WF_LOCAL_WIDTH_ENV)
    if raw not in (None, ""):
        try:
            return max(0, int(raw))
        except ValueError:
            # мусор в переменной не должен решать ширину молча
            _log(f"{WF_LOCAL_WIDTH_ENV}={raw!r} не число - игнорирую, "
                 f"ширина по правилу")
    if remote:
        return 0
    return max(1, _ceiling("local") // 2)


def _width_line(remote: bool = True) -> str:
    """Одна строка про ширину тикета - и в план, и в живой журнал драйвера."""
    src = ("переменная " + WF_LOCAL_WIDTH_ENV
           if os.environ.get(WF_LOCAL_WIDTH_ENV) not in (None, "")
           else ("правило T-244: с фермой локальных ноль" if remote
                 else "правило без фермы: половина локального бюджета"))
    return ("ширина тикета: локальных воркеров %s, фермских %s (%s)"
            % (_local_width(remote), _ceiling("farm") if remote else 0, src))


def _ceiling(machine: str) -> int:
    """Верхняя граница воркеров для машины - СВОЙСТВО ЖЕЛЕЗА.

    Ровно то, чего тут не хватало: число, которое не устаревает. Всё, что
    меняется во времени (свободная память, соседи, ввод-вывод), считают те,
    кто ближе к делу и позже по времени - леджер в момент допуска и живые
    контроллеры пулов. Драйверу остаётся сказать «больше этого машина не
    потянет никогда».
    """
    try:
        from python_bridge.fleet_policy import host_ceiling
        return host_ceiling(machine)
    except Exception:      # noqa: BLE001 - политика могла переехать
        return 4 if machine == "local" else 8


def _window_gb(symbol, is_start, is_end) -> float:
    """Память на воркер ПО ОКНУ фолда — то же число, что берёт шлюз.

    Тот же класс, что вбитые 40 удалённых воркеров, только с другой
    стороны: прежний локальный сайзинг честно спрашивал политику, но
    подавал ей константу 3.0 ГБ. Замер 08.08: семь воркеров на 18-месячном
    окне CADJPY держали по 4.4 ГБ, и свободная память дважды падала в ноль.

    Это число ПЕРЕЖИЛО удаление обоих сайзеров (см. блок выше) и стало
    единственным, что драйвер сообщает о стоимости работы: по нему считает
    зажим леджера и живая модель памяти раннера. Оценка окна не устаревает
    так, как устаревает снимок свободной памяти - окно то же самое, когда
    бы кампания ни стартовала.
    """
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "fleet_cli_w", os.path.join(ROOT, "scripts", "fleet.py"))
        fleet = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fleet)
        from python_bridge.fleet_policy import worker_gb_for_window
        win = f"{symbol}:{is_start.strftime('%Y-%m-%d')}:{is_end.strftime('%Y-%m-%d')}"
        return worker_gb_for_window(fleet.ticks_in_window(win))
    except Exception:      # noqa: BLE001
        return 4.5         # измеренное, а не оптимистичные 3.0


def _scaled_pip_bounds(symbol, is_start, is_end, args, bounds):
    """T40: (bounds with PIP axes scaled by ATR(window)/ATR(base), scale, why).

    Returns (None, None, reason) when the scale cannot be computed - a
    missing H1 vintage must NOT silently fall back to unscaled bands,
    because the arm would then quietly become the baseline arm and the
    A/B would compare a run against itself. The fold is enqueued with the
    operator's bounds and the reason is logged loudly.

    Operator bounds for NON-pip axes survive untouched: scaling replaces
    only the four pip-denominated axes (see geometry_scale.PIP_AXES).
    """
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    try:
        from geometry_scale import scale_for, scaled_bounds
        sc, detail = scale_for(symbol, is_start.strftime("%Y-%m-%d"),
                               is_end.strftime("%Y-%m-%d"),
                               args.geometry_base_from, args.geometry_base_to)
        merged = dict(bounds or {})
        merged.update(scaled_bounds(symbol, sc))
        return merged, sc, detail
    except Exception as e:                       # noqa: BLE001
        _log(f"ВНИМАНИЕ: geometry_scale НЕ ПРИМЕНЁН к {symbol} "
             f"{is_start:%Y-%m-%d}..{is_end:%Y-%m-%d} "
             f"({type(e).__name__}: {str(e)[:90]}) - фолд считается на "
             f"НЕмасштабированных полосах, плечо A/B в этом фолде испорчено")
        return None, None, str(e)


def _parse_overrides(spec: str) -> dict:
    """'field=value,field=value' -> {field: typed}. Та же форма, что у
    оптимизатора (--field-overrides), чтобы не заводить второй диалект."""
    out = {}
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise SystemExit(f"--field-overrides: кусок {part!r} без знака равенства")
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if v.lower() in ("true", "false"):
            out[k] = (v.lower() == "true")
            continue
        try:
            out[k] = int(v)
        except ValueError:
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
    return out


# --- T-233 п.2: THE SAME WALK-FORWARD UNDER ANOTHER OBJECTIVE ----------------
#
# The passport (T-215) can only be judged as a SELECTION OBJECTIVE by a walk-
# forward: select by passport on each fold's IS, verify on its OOS, paired
# against the base campaigns fold by fold. That comparison is worth nothing
# unless the two arms differ in ONE thing - the objective. So the geometry and
# the campaign parameters are READ from the base run instead of being retyped:
# the windows from its wf_state.json, the trial budget / deposit / seed / bands
# from the very tickets it created (run_catalog/_queue/<id>.json, still on disk).
# A month typed by hand would make every paired row incomparable while looking
# exactly right - the "derived number treated as measured" failure, in the one
# place where it cannot be noticed afterwards.
#
# Results go to <base><CAMPAIGN_SUFFIX>, never into the base catalog: the base
# arm is the comparison and must survive untouched.

CAMPAIGN_SUFFIX = "_PASSFOLD"
# T-221 п.2: каталог-побратим пересчёта с наследованием и грация на цепи.
CARRY_SUFFIX = "_CARRY"
# 0, а не 21: воркер выгружает состояние на КОНЦЕ поданной ленты, поэтому при
# грации > 0 фолд N+1 унаследовал бы корзины, снятые за хвостом грации - то
# есть на три недели ПОЗЖЕ судимой границы, и те же три недели посчитались бы
# дважды (supervisor_worker печатает ровно это предупреждение).
CARRY_GRACE_DAYS = 0


def _carry_state_path(out_dir: str, cfg_hash: str, fold_i: int) -> str:
    return os.path.join(out_dir, "carry", str(cfg_hash), f"fold{fold_i}.json")


def _config_hash(card: dict) -> str:
    """Тождество КОНФИГА (не карточки): param_hash каталога - хеш полей,
    отличающихся от умолчаний EA, БЕЗ периода (catalog/hashing.py). Тот же
    конфиг в двух фолдах даёт один хеш, разные run_id - нет."""
    h = card.get("param_hash")
    if h:
        return str(h)
    from python_bridge.catalog.hashing import param_hash
    return param_hash(card.get("config") or {})


def _carry_leg(cfg_hash: str, fold_i: int, out_dir: str, prev_exports: dict,
               contiguous: bool, prev_i: int | None = None) -> dict:
    """ПРАВИЛО НАСЛЕДОВАНИЯ ЖИВЁТ ЗДЕСЬ, в одной функции, и ни в одной другой.

    Топ-K каждого фолда отбирается ЗАНОВО, поэтому «нога» - это не сущность,
    переживающая фолды; переживает КОНФИГ. Наследует тот и только тот конфиг,
    чей param_hash отобран и в предыдущем фолде (prev_exports - карта хеш ->
    файл состояния, записанный ИМЕННО предыдущим фолдом, не любым прошлым), и
    только если окна OOS смыкаются. Всё остальное стартует с плоского счёта -
    и говорит об этом вслух, потому что «плоский старт» здесь не умолчание, а
    решение.

    Возвращает пути ноги; существование файла проверяет вызывающий (планировщик
    обязан быть чистым, чтобы его можно было проверить тестом).
    """
    if prev_i is None and fold_i > 0:
        prev_i = fold_i - 1
    exp = _carry_state_path(out_dir, cfg_hash, fold_i)
    init = prev_exports.get(cfg_hash) if (contiguous and prev_i is not None) else None
    reason = None
    if init is None:
        if prev_i is None:
            reason = "первый фолд цепи - наследовать не от кого"
        elif not contiguous:
            reason = "окна OOS соседних фолдов не смыкаются"
        else:
            reason = "конфиг в предыдущем фолде не отбирался"
    return {"cfg_hash": cfg_hash, "initial_state": init,
            "export_final_state": exp,
            "inherits_from": prev_i if init else None,
            "flat_reason": reason}


def _carry_plan(folds: list, out_dir: str) -> list:
    """Цепи наследования для ВСЕХ фолдов сразу - то, что печатает --dry-run и
    что проверяет тест.

    folds: [{"key": "fold0", "oos": [from, to], "legs": [{"run_id", "cfg_hash"}]}]
    в порядке фолдов. Возвращает те же фолды с достроенными путями состояний.

    Порядок здесь ЗНАЧИМ (в отличие от обычного walk-forward, где фолды
    независимы): фолд N+1 читает файл, который пишет фолд N.
    """
    out, prev_exports, prev_to, prev_i = [], {}, None, None
    for pos, f in enumerate(folds):
        # Номер фолда берётся из его КЛЮЧА, а не из позиции в списке: пересчёт
        # пропускает недоведённые фолды базы, и «fold0.json» под именем фолда 3
        # был бы ложью прямо в имени файла.
        key = str(f.get("key") or "")
        i = int(key[4:]) if key.startswith("fold") and key[4:].isdigit() else pos
        oos_from, oos_to = str(f["oos"][0])[:10], str(f["oos"][1])[:10]
        contiguous = prev_to is None or prev_to == oos_from
        legs, exports = [], {}
        for leg in f["legs"]:
            h = str(leg["cfg_hash"])
            c = _carry_leg(h, i, out_dir, prev_exports, contiguous, prev_i)
            if h in exports:
                # Один конфиг двумя карточками в одном топе: _top_runs
                # дедуплицирует по param_hash, но запасной путь (сдвинувшаяся
                # схема) - нет. Второй ноге выгрузка запрещена, иначе две ноги
                # писали бы в ОДИН файл и фолд N+1 унаследовал бы ту, что
                # финишировала последней.
                c["export_final_state"] = None
                c["flat_reason"] = (c["flat_reason"] or "") + \
                    " (дубль конфига в топе - выгрузка отдана первой ноге)"
            else:
                exports[h] = c["export_final_state"]
            legs.append(dict(leg, **c))
        out.append(dict(f, legs=legs, contiguous=contiguous, fold_i=i))
        prev_exports, prev_to, prev_i = exports, oos_to, i
    return out


def _lots_phrase(lots: dict | None) -> str:
    """Унаследованное бремя словами: сколько лотов и ордеров по каждой стороне."""
    if not lots:
        return "ничего (плоский старт)"
    parts = []
    for side, v in sorted((lots or {}).items()):
        parts.append("%s %.2f лота / %d орд." % (side, float(v.get("lots") or 0.0),
                                                 int(v.get("orders") or 0)))
    return ", ".join(parts) or "ничего (плоский старт)"


def _months_between(a, b) -> int:
    return (b.year - a.year) * 12 + (b.month - a.month)


def _known_campaigns() -> dict:
    """{campaign: symbol} for the eight FX walk-forwards - from t136's list,
    which is where that list already lives. A second copy here would be the
    kind of divergence this project keeps paying for."""
    try:
        from t136_wf_exit_family import CAMPAIGNS
    except Exception as e:                                  # noqa: BLE001
        raise SystemExit(f"список кампаний не прочитан из t136_wf_exit_family "
                         f"({type(e).__name__}: {e}) - копию списка здесь "
                         f"заводить нельзя")
    return dict(CAMPAIGNS)


def _base_ticket(state: dict) -> tuple:
    """(args, note) of the base run's first readable fold ticket, or ({}, "")."""
    for fk in sorted(state.get("folds") or {}, key=lambda x: int(x[4:])):
        tid = (state["folds"][fk] or {}).get("ticket")
        if not tid:
            continue
        p = os.path.join(ROOT, "run_catalog", "_queue", f"{tid}.json")
        try:
            with open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
            return (doc.get("args") or {}), str(doc.get("note") or "")
        except (OSError, ValueError):
            continue
    return {}, ""


def _plan_from_campaign(name: str, args) -> dict:
    """Everything needed to re-run campaign `name` under a new objective."""
    base_dir = os.path.join(ROOT, "run_catalog", name)
    sp = os.path.join(base_dir, "wf_state.json")
    if not os.path.exists(sp):
        raise SystemExit(f"{name}: нет {os.path.relpath(sp, ROOT)} - геометрию "
                         f"фолдов взять неоткуда")
    with open(sp, encoding="utf-8") as fh:
        state = json.load(fh)
    keys = sorted(state.get("folds") or {}, key=lambda x: int(x[4:]))
    if not keys:
        raise SystemExit(f"{name}: в wf_state.json нет фолдов")
    got = [(state["folds"][k]["is"][0], state["folds"][k]["is"][1],
            state["folds"][k]["oos"][1]) for k in keys]
    d = lambda s: datetime.strptime(str(s)[:10], "%Y-%m-%d")     # noqa: E731
    is_months = _months_between(d(got[0][0]), d(got[0][1]))
    oos_months = _months_between(d(got[0][1]), d(got[0][2]))
    d_from, d_to = d(got[0][0]), d(got[-1][2])
    # СВЕРКА, А НЕ ДОВЕРИЕ: пересобранный список фолдов обязан совпасть с тем,
    # что база реально считала. Не совпал - значит база шла по другому правилу
    # (ручные окна, другой шаг), и парное сравнение по фолдам невозможно.
    regen = [(a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d"), c.strftime("%Y-%m-%d"))
             for a, b, c in _folds(d_from, d_to, is_months, oos_months)]
    geo_warn = ""
    if regen != got:
        msg = (f"{name}: фолды не воспроизводятся из ({got[0][0]}..{got[-1][2]}, "
               f"IS {is_months}м, OOS {oos_months}м): база {len(got)} фолдов, "
               f"пересборка {len(regen)}; первый база {got[0]} / пересборка "
               f"{regen[0] if regen else '-'}.")
        # Пересчёт ТОЛЬКО ног OOS (T-221) берёт окна из базы ДОСЛОВНО и ничего
        # не пересобирает, поэтому невоспроизводимая геометрия ему не мешает -
        # но сказать о ней вслух обязан: она означает, что цепь наследования
        # может идти по окнам, которые не смыкаются (это проверяется отдельно,
        # по самим датам, в _carry_leg).
        if not getattr(args, "recompute_oos", False):
            raise SystemExit(msg + " Парный суд по фолдам невозможен.")
        geo_warn = msg + " Окна берутся из базы дословно."
    symbol = _known_campaigns().get(name) or name.rsplit("_", 1)[-1]
    targs, note = _base_ticket(state)
    out_dir = args.out_dir or os.path.join("run_catalog", name + args.catalog_suffix)
    if os.path.abspath(os.path.join(ROOT, out_dir)) == os.path.abspath(base_dir):
        raise SystemExit(f"{name}: каталог назначения совпал с базовым "
                         f"({out_dir}) - базовое плечо переписывать нельзя")
    done = sum(1 for k in keys if (state["folds"][k].get("phase") == "done"
                                   and state["folds"][k].get("oos_rows")))
    return {"name": name, "symbol": symbol, "base_dir": base_dir,
            "date_from": got[0][0], "date_to": got[-1][2],
            "is_months": is_months, "oos_months": oos_months,
            "out_dir": out_dir, "n_folds": len(got), "folds_done_in_base": done,
            "is_days": (d(got[0][1]) - d(got[0][0])).days,
            "ticket_args": targs, "ticket_note": note,
            "base_state": state, "geometry_warning": geo_warn,
            "geometry_scale": "geometry_scale=" in note}


def _explicit_flags() -> set:
    return {a.split("=", 1)[0] for a in sys.argv[1:] if a.startswith("--")}


def _inherit(args, plan: dict) -> list:
    """Campaign parameters of the BASE run, applied where the operator did not
    say otherwise. Returns the lines the plan prints - what was taken and from
    where, because an inherited number nobody named is a number nobody checked."""
    said = _explicit_flags()
    taken = []
    t = plan.get("ticket_args") or {}
    if not t:
        return ["наследование: тикетов базовой кампании нет в очереди - "
                "параметры берутся из флагов/умолчаний этого запуска"]
    for flag, key, cast in (("--n-trials", "n_trials", int),
                            ("--deposit", "deposit", float),
                            ("--seed", "seed", int),
                            ("--direction", "direction", str)):
        val = t.get(key)
        if val is None or flag in said:
            continue
        attr = flag[2:].replace("-", "_")
        setattr(args, attr, cast(val))
        taken.append(f"{flag} {getattr(args, attr)} (из тикета базы)")
    if "--no-ladder" not in said:
        args.no_ladder = not bool(t.get("tune_ladder", True))
        taken.append(f"лестница {'ВКЛ' if not args.no_ladder else 'выкл'} (из тикета базы)")
    if "--no-kopilka" not in said:
        args.no_kopilka = "--use-ledger-sweep" not in (t.get("extra") or [])
        taken.append(f"копилка {'ВКЛ' if not args.no_kopilka else 'выкл'} (из тикета базы)")
    # КАЖДОЕ поле ставится ЗАНОВО, а не «если у базы было». Восемь кампаний
    # считаются одним процессом по очереди, и флаг, включённый наследованием
    # T40B, дожил бы до T58 и нормировал бы полосы там, где база их не
    # нормировала - тихая порча четырёх кампаний из восьми.
    args.inherited_bounds = None
    if plan.get("geometry_scale"):
        # T40B: полосы нормировались НА КАЖДОМ фолде (заметка тикета несёт свой
        # geometry_scale=...). Унести field_bounds fold0 во все фолды значило бы
        # посчитать девять фолдов чужими полосами - берём сам флаг, он их
        # пересчитает по окну каждого фолда, как в базе.
        if "--geometry-scale" not in said:
            args.geometry_scale = True
        taken.append("--geometry-scale (в заметке тикета базы есть geometry_scale=)")
    else:
        if "--geometry-scale" not in said:
            args.geometry_scale = False
        if t.get("field_bounds") and "--bounds-json" not in said:
            args.inherited_bounds = dict(t["field_bounds"])
            taken.append(f"полосы поиска из тикета базы ({len(args.inherited_bounds)} осей)")
    return taken


def _plans(args) -> list:
    """The campaign list this invocation would compute."""
    raw = (args.from_campaign or "").strip()
    if not raw:
        if not (args.symbol and args.date_from and args.date_to):
            raise SystemExit("нужны symbol date_from date_to - или --from-campaign "
                             "<кампания|all>, чтобы взять их из базового прогона")
        if not args.out_dir:
            raise SystemExit("--out-dir обязателен без --from-campaign")
        return [{"name": "", "symbol": args.symbol.upper(),
                 "date_from": args.date_from, "date_to": args.date_to,
                 "is_months": args.is_months, "oos_months": args.oos_months,
                 "out_dir": args.out_dir, "base_dir": "", "n_folds": None,
                 "folds_done_in_base": None, "is_days": None,
                 "ticket_args": {}, "ticket_note": "", "base_state": None,
                 "geometry_warning": "", "geometry_scale": args.geometry_scale}]
    names = (sorted(_known_campaigns()) if raw.lower() == "all"
             else [x.strip() for x in raw.split(",") if x.strip()])
    if args.out_dir and len(names) > 1:
        raise SystemExit("--out-dir с несколькими кампаниями сложил бы их в один "
                         "каталог - уберите его, суффикс даст каждой свой")
    return [_plan_from_campaign(n, args) for n in names]


def _print_plan(plans: list, args) -> None:
    """--dry-run: что и куда считалось бы. НИ ОДНОГО тикета не ставится."""
    obj = args.objective or "умолчание супервизора"
    print("[wf --dry-run] цель кампаний: %s; профиль паспорта: %s; суффикс "
          "каталога: %s" % (obj, args.passport_profile or "не задан",
                            args.catalog_suffix), flush=True)
    print("[wf --dry-run] %s" % _width_line(_REMOTE_TICKET), flush=True)
    for p in plans:
        print("", flush=True)
        print("  кампания %s (%s): %s..%s, IS %sм = %s дн, OOS %sм, фолдов %s "
              "(в базе доведено %s)"
              % (p["name"] or "разовая", p["symbol"], p["date_from"], p["date_to"],
                 p["is_months"], p["is_days"], p["oos_months"], p["n_folds"],
                 p["folds_done_in_base"]), flush=True)
        print("    база     %s" % (os.path.relpath(p["base_dir"], ROOT)
                                   if p["base_dir"] else "-"), flush=True)
        print("    каталоги %s%sfold{0..%s}_IS"
              % (p["out_dir"], os.sep, (p["n_folds"] - 1) if p["n_folds"] else "N"),
              flush=True)
        for line in _inherit(args, p) if p["ticket_args"] else []:
            print("    %s" % line, flush=True)
    print("", flush=True)
    print("[wf --dry-run] НИЧЕГО НЕ ЗАПУЩЕНО: ни одного тикета, ни одного "
          "каталога, ни одной ноги OOS.", flush=True)


def _enqueue_campaign(symbol, is_start, is_end, catalog_dir, args, bounds):
    a = {"symbol": symbol, "date_from": is_start.strftime("%Y-%m-%d"),
         "date_to": is_end.strftime("%Y-%m-%d"), "n_trials": args.n_trials,
         # remote ceiling 10 -> 24 (user, 2026-07-28: "RAM/CPU max 20%,
         # почему не догружает"): after the worker audit the admission is
         # trustworthy again (honest VmHWM peaks, mmap sidecars shipped,
         # hybrid live headroom + 6GB avail floor + kill escalation), so the
         # ticket ceiling stops being the binding constraint - batch_runner
         # itself decides how many slots actually fit (~16-20 on 46GB at
         # ~2.4GB/worker committed).
         "catalog_dir": catalog_dir,
         # ПОТОЛОК, А НЕ СНИМОК СВОБОДНОЙ ПАМЯТИ (12.08.2026). Здесь стоял
         # замер ёмкости машин В МОМЕНТ СОЗДАНИЯ ТИКЕТА - и он становился
         # жёстким пределом на всю жизнь кампании. Цена измерена: тикет
         # золота fold8 родился 11.08 в 16:50, когда ферма отходила от
         # аварии с памятью, получил ОДИН удалённый воркер и держал его
         # 25 часов на 120-ядерной машине с 38 ГБ свободных, пока девять
         # драйверов стояли за ним в очереди.
         # Кто и что теперь решает:
         #   * драйвер объявляет ПОТОЛОК машины (host_ceiling) - свойство
         #     железа, а не минуты;
         #   * леджер допуска режет его СВЕЖИМИ числами (_plan -> clamp_
         #     workers) в момент старта, а не за часы до него;
         #   * а сколько воркеров реально жить - решают те, кто их рождает
         #     и меряет по факту: AdaptiveScheduler здесь и batch_runner на
         #     ферме (обоим уже отдана оценка памяти на воркер ниже).
         # Оценка по окну никуда не делась - она уехала туда, где ей место:
         # в remote_mem_per_worker_mb, по которому и считаются оба зажима.
         # T-244: с фермой локальная ширина НОЛЬ - тикет не занимает
         # локальных ядер и потому не сериализуется локальным бюджетом.
         "max_workers": _local_width(_REMOTE_TICKET),
         "remote": _REMOTE_TICKET, "remote_max_workers": _ceiling("farm"),
         # НАЧАЛЬНАЯ ОЦЕНКА ПАМЯТИ ДО ПРИЁМКИ РАННЕРА (10.08.2026). Слоты
         # доезжали, а оценка нет: раннер стартовал с зашитых 1700 МБ и
         # УЧИЛСЯ УБИЙСТВАМИ - OOM снял четырёх воркеров fold6 подряд
         # (1700 -> 2550 -> 3825 -> 5738 -> 8606 МБ), сжигая по конфигу на
         # урок, а вчера эта же учёба при восьми слотах заклинила ферму.
         # Число уже посчитано сайзингом по окну - осталось его отдать:
         # менеджер и оптимизатор возят remote_mem_per_worker_mb до
         # --mem-per-worker-mb раннера без изменений.
         "remote_mem_per_worker_mb": round(_window_gb(symbol, is_start, is_end) * 1024),
         "tune_ladder": not args.no_ladder,
         # РЕПЛИКА ТРЕБУЕТ ЯВНОГО ЗЕРНА (07.08.2026). Кампания
         # детерминирована по символу и зерну, поэтому повторный запуск того
         # же окна воспроизводит прогон побитово - контроль Т26 полтора часа
         # пересчитывал конфиги, совпадавшие до шестого знака в martingale
         # factor. Без этого поля "контрольная реплика" измеряет ноль.
         "seed": args.seed,
         "deposit": args.deposit,
         "direction": getattr(args, "direction", "both")}
    if getattr(args, "objective", None):
        # ОДНА цель, а не список: ключ "objective" уезжает в --objective
        # кампании через task_types.py:61. Ставится ДО веток objectives_by,
        # потому что они задают МНОГОкритериальный фронт и с одноцелевым
        # режимом не смешиваются.
        a["objective"] = args.objective
    if args.objectives_by == "net_liq":
        # match the PARETO3 basket campaigns: multi-objective IS so the fold's
        # net_liq champion is actually on the front (a single-objective recF
        # run would never surface the net_liq-favouring config).
        a["objectives"] = ["equity_recovery_factor", "net_profit_liquidation"]
    elif args.objectives_by == "risk":
        # T12: the front must CONTAIN low-drawdown configs for the risk score
        # to have anything to pick - optimizing profit alone never surfaces
        # them, so drawdown joins the objectives, not just the ranking.
        a["objectives"] = ["net_profit_liquidation", "equity_max_drawdown"]
    note_extra = ""
    if getattr(args, "geometry_scale", False):
        # T40. Scaling happens HERE and nowhere else on purpose: this is the
        # single funnel both enqueue sites go through (the fold itself and
        # the T29 look-ahead of fold i+1), so each ticket is priced by ITS
        # OWN window - which is the whole point of a per-window scale.
        scaled, sc, detail = _scaled_pip_bounds(symbol, is_start, is_end,
                                                args, bounds)
        if scaled is not None:
            bounds = scaled
            note_extra = f" geometry_scale={sc:.3f}"
            _log(f"geometry_scale {symbol} {a['date_from']}..{a['date_to']}: "
                 f"{sc:.3f} ({detail})")
    if bounds:
        a["field_bounds"] = bounds
    # Т80-эпоха (2026-08-14): прижать НЕсэмплируемое поле к значению
    # оператора. Заведено ради vol_candle_max_size=0 - свечной фильтр не
    # входит в активные оси, приезжает умолчанием 15 и потому НИКОГДА не
    # пересматривался, хотя на боевом боте он упразднён. Без этого золотой
    # walk-forward воспроизвёл бы ровно ту стратегию, которой в бою нет.
    # Очередь и оптимизатор это уже умеют (task_types.py, --field-overrides),
    # не хватало только передачи отсюда.
    if getattr(args, "field_overrides", None):
        a["field_overrides"] = _parse_overrides(args.field_overrides)
    extra = []
    if not args.no_kopilka:
        extra.append("--use-ledger-sweep")
    if getattr(args, "passport_profile", None):
        # T-233 п.2: профиль паспорта уезжает в оптимизатор через ЛЮК "extra"
        # (task_types.py: «ключ extra - люк для флагов, не покрытых
        # декларацией»), тем же путём, что --use-ledger-sweep. Отдельный ключ
        # тикета ради одной строки заводить не надо, а профиль обязан доехать:
        # без него кампания судила бы паспортом ЧЕТЫРЁХ ЛЕТ и отказала бы
        # каждому испытанию по window_days на 548-дневном окне фолда.
        extra += ["--passport-profile", str(args.passport_profile)]
    if extra:
        a["extra"] = extra
    argv = [PY, "-X", "utf8", "-m", "python_bridge.manager", "add",
            "campaign", "--args", json.dumps(a, ensure_ascii=False),
            "--note", f"WF fold IS {a['date_from']}..{a['date_to']}{note_extra}"]
    for flag, val in (("--skip-screen", getattr(args, "skip_screen", None)),
                      ("--below-floor-ack",
                       getattr(args, "below_floor_ack", None))):
        if val:
            argv += [flag, val]
    r = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT,
                       timeout=120)
    tid = (r.stdout or "").strip().split()[1] if "queued" in (r.stdout or "") else None
    if tid is None:
        # ОТКАЗ В ПОСТАНОВКЕ - ЭТО СОБЫТИЕ, А НЕ ПУСТОТА (2026-08-11). Раньше
        # None молча уезжал в _ticket_state(None), тот вечно читал файл
        # "None.json", и фолд «считался» до конца времён - тот же класс
        # тихого зависания, что уже стоил суток на fold0. Теперь любой отказ
        # (ворота Т38/Т41, сломанный тикет, недоступный менеджер) виден
        # немедленно и вместе с причиной, которую менеджер пишет в stderr.
        _log(f"ВНИМАНИЕ: тикет НЕ поставлен (rc={r.returncode}). "
             f"stdout: {(r.stdout or '').strip()[:200]} | "
             f"stderr: {(r.stderr or '').strip()[:400]}")
        raise RuntimeError(f"постановка кампании отклонена (rc={r.returncode})")
    _log(f"campaign queued: {tid} ({r.stdout.strip()[:80]})")
    return tid


def _ticket_state(tid):
    # Read the ticket JSON directly: `manager list` only prints ACTIVE
    # tickets, so a done/failed/cancelled ticket vanishes from the listing
    # and the old stdout-parsing loop polled None forever (live-hit
    # 2026-07-28: fold0 finished at 19:46 and the driver slept on it).
    path = os.path.join(ROOT, "run_catalog", "_queue", f"{tid}.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("state")
    except (OSError, json.JSONDecodeError):
        # transient write collision or missing file - treat as "not yet
        # observable", the 120s poll loop retries
        return None


def _top_runs(catalog_dir, k, select_by="recf"):
    """Топ-K РАЗНЫХ конфигов, а не топ-K карточек.

    Дедуп по param_hash обязателен: M4-переиспользование (find_reusable_
    result) отдаёт уже посчитанный результат НОВОЙ карточкой, поэтому один
    и тот же конфиг может занять в тройке два места. Замер 07.08: так вышло
    в 5 фолдах из 144 (3%) - например T26_S43 fold0, где две строки топ-3
    дали ровно 349.74 при 89 сделках под разными run_id.

    Ущерб не столько в отчёте, сколько в смысле: тройка нужна как ТРИ
    независимых кандидата - на ней меряется разброс отбора и на неё
    опирается ансамбль. Тройка, где двое - это один конфиг, тихо
    занижает разброс и оставляет ансамбль из двух ног вместо трёх.
    """
    from python_bridge.catalog.store import RunCatalog
    cat = RunCatalog(catalog_dir)
    # ВНИМАНИЕ, НЕСООТВЕТСТВИЕ (обнаружено 07.08.2026, НЕ исправлено намеренно).
    # Единственный вызов - _top_runs(st["catalog"], args.top) - НЕ передаёт
    # select_by, поэтому обе ветки ниже недостижимы, и чемпион всегда берётся
    # по recovery_factor. Шапка модуля так и говорит ("top-K by equity RecF"),
    # то есть поведение задокументировано; но флаг называется --select-by и
    # обещает больше, чем делает: он меняет ТОЛЬКО цели кампании (см. строку
    # с a["objectives"]), обогащая фронт, а ранжирует всё равно RecF.
    #
    # Обе ветки к тому же СЛОМАНЫ: в test_runs нет столбцов
    # net_profit_liquidation и equity_max_drawdown (схема: recovery_factor,
    # profit, equity_dd, trades, sharpe_ratio, ulcer_index, martin_ratio,
    # profit_factor, expected_payoff, z_score, seismo_score). Вызов с
    # select_by="net_liq" упал бы на "no such column".
    #
    # Чинить молча НЕЛЬЗЯ: смена правила отбора поменяет чемпионов во всех
    # будущих прогонах и разорвёт сравнимость с Т3/Т13/Т26, которые все
    # ранжировались по RecF. Решение за оператором - см. задачу Т31.
    if select_by == "risk":
        # T12 (2026-08-05): RISK-AWARE selection. T1 showed a single bad
        # fold (-3096) erases eight good ones, and T10 explained why - the
        # loser is whatever config was holding the deepest ladder when the
        # market drifted. A champion picked on profit alone never sees that
        # coming; here the score PAYS for depth: net_liq minus the run's own
        # worst equity drawdown (equal weight, deliberately blunt - the
        # question is whether penalising depth at ALL changes the outcome,
        # not what the optimal weight is).
        inner = ("SELECT run_id, MAX(profit - ABS(COALESCE(equity_dd, 0))) m "
                 "FROM test_runs WHERE profit IS NOT NULL GROUP BY run_id")
    else:
        col = "profit" if select_by == "net_liq" else "recovery_factor"
        inner = (f"SELECT run_id, MAX({col}) m FROM test_runs "
                 f"WHERE {col} IS NOT NULL GROUP BY run_id")
    # GROUP BY param_hash - один КОНФИГ, а не одна карточка. В SQLite при
    # агрегате MAX голые столбцы берутся из той самой строки максимума,
    # поэтому run_id остаётся согласован со своей метрикой.
    df = cat.query(
        f"SELECT x.run_id AS run_id, MAX(x.m) AS m FROM ({inner}) x "
        f"JOIN runs r ON r.run_id = x.run_id "
        f"GROUP BY r.param_hash ORDER BY m DESC LIMIT {k}")
    if df is None or not len(df):
        # запасной путь: если схема сдвинулась, лучше вернуть НЕдедуплицированный
        # топ, чем пустой - фолд без чемпионов останавливает весь прогон
        df = cat.query(f"SELECT run_id, m FROM ({inner}) ORDER BY m DESC LIMIT {k}")
    return [(str(r["run_id"]), float(r["m"])) for _, r in df.iterrows()] if df is not None and len(df) else []


def _save_oos_curves(path: str, res: dict, m: dict) -> None:
    """Сохранить почасовую кривую ПЛАВАЮЩЕГО результата OOS-плеча.

    ЗАЧЕМ (Т33, 08.08.2026). До этого OOS-плечо возвращало только скаляры, а
    почасовые кривые считались и выбрасывались. В карточках лежат кривые
    IS-кампании, не OOS. Из-за этого совместной ПРОСАДКИ корзины не
    существовало ни для одной ноги: «худшее совместное окно -2482» - это
    РЕЗУЛЬТАТ квартала, а не просадка, и квартал мог побывать на -6000 и
    вернуться. Для сеточно-мартингейльного счёта именно плавающий путь
    задаёт требуемый капитал и близость к стоп-ауту.

    Стороны СКЛАДЫВАЮТСЯ: счёт один, и просадка у него общая. Кладём рядом
    маржу - без неё нельзя судить о близости к стоп-ауту.

    Это только ДАННЫЕ: ни одно решение здесь не меняется, добавляется то,
    чего не хватало, чтобы вопрос вообще можно было задать.
    """
    hc = (m.get("hourly_curves")
          or (res.get("hourly_curves") if isinstance(res, dict) else None) or {})
    sides = [s for s in ("long", "short") if hc.get(s)]
    if not sides:
        return
    base = hc[sides[0]]
    hours = base.get("hour_epoch") or []
    n = len(hours)
    if not n:
        return

    def _sum(field):
        out = [0.0] * n
        for s in sides:
            arr = (hc[s] or {}).get(field) or []
            for i in range(min(n, len(arr))):
                v = arr[i]
                if v is not None:
                    out[i] += float(v)
        return [round(x, 2) for x in out]

    doc = {"hour_epoch": hours,
           "floating_close": _sum("floating_close"),
           "floating_min": _sum("floating_min"),
           "margin_close": _sum("margin_close"),
           "deposit": m.get("deposit")}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _oos_leg(job):
    # ХВОСТ КОРТЕЖА ТЕРПИМ К ВЕРСИИ РОДИТЕЛЯ (авария 2026-08-11 20:40).
    # Кортеж вырос на девятое поле, пока девять драйверов уже работали. Их
    # РОДИТЕЛЬСКИЙ процесс держал в памяти старый код и слал 8 полей, а
    # дочерние процессы пула на Windows импортируют модуль ЗАНОВО - и
    # получили новый. Восемь драйверов (вся волна Т58 и все четыре плеча
    # Т40) погибли в фазе OOS с "expected 9, got 8", каждый на своём
    # фолде. Это ровно тот класс, о котором LAB_MANUAL предупреждает для
    # фермы («смешанная версия падает посреди партии»), только внутри
    # одной машины.
    #
    # Поэтому недостающий хвост достраивается умолчаниями: старый родитель
    # означает прогон, заведённый ДО появления направления, то есть
    # двусторонний. Ширить кортеж и дальше можно, но каждое новое поле
    # обязано иметь безопасное умолчание - или менять его надо на
    # остановленных драйверах.
    job = tuple(job)
    if len(job) < 9:
        job = job + ("both",)
    # T-221 п.2: хвост вырос ещё на три поля (наследуемое состояние, куда
    # выгрузить своё, грация). Умолчания - ровно прежнее поведение: без
    # наследования и с грацией 21, как было зашито в вызов.
    if len(job) < 12:
        job = job + (None, None, 21)[len(job) - 9:]
    (run_id, cfg, symbol, oos_from, oos_to, kopilka, curves_path, deposit,
     direction, initial_state, export_final_state, grace_days) = job
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge.pit_profile import profile_cycles
    try:
        if export_final_state:
            os.makedirs(os.path.dirname(os.path.abspath(export_final_state)) or ".",
                        exist_ok=True)
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(oos_from),
                            datetime.fromisoformat(oos_to),
                            direction=direction,
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=kopilka, enable_swap=True,
                            enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                            account_leverage=500, reference_deposit=deposit,
                            grace_period_days=grace_days,
                            initial_state_path=initial_state,
                            export_final_state_path=export_final_state)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # СПИСОК КОРЗИН БЕРЁТСЯ ИЗ PAYLOAD, А НЕ ИЗ МЕТРИК (20.08.2026).
        # Здесь стояло `m.get("cycles") or res.get("cycles")`, и 19.08 это
        # молча убило КАЖДУЮ OOS-ногу: починка T-092 положила рядом с `trades`
        # ключ `cycles` с тем же значением - ЧИСЛОМ закрытых циклов
        # (report.py:64). Число ненулевое, значит истинное, значит `or`
        # останавливался на нём, и profile_cycles получал int вместо списка -
        # "TypeError: 'int' object is not iterable" на всех пяти ногах фолда 0
        # и на обеих ногах мини-прогона.
        # Проверяется ТИПОМ, а не порядком: порядок уже однажды подвёл, а
        # список и счётчик под одним именем останутся жить рядом - так решено
        # в T-092, и решение верное для карточек.
        cycles = run_payload.cycle_list(res) or run_payload.cycle_list(
            {"cycles": m.get("cycles")}) or None
        pit = profile_cycles(cycles, float(m.get("deposit") or deposit)).pit_score if cycles else None
        if curves_path:
            try:
                _save_oos_curves(curves_path, res, m)
            except Exception as e:      # noqa: BLE001
                # кривые - не результат плеча: их потеря не должна отменять
                # посчитанный фолд. Но и молчать нельзя (правило 08.08).
                print(f"[wf] ВНИМАНИЕ: кривые OOS не сохранены для {run_id}: "
                      f"{type(e).__name__}: {str(e)[:60]}", flush=True)
        # ОБЕ КРАЙНОСТИ СРЕЗА (T-213), а не одна: ликвидация (висяк оценён по
        # рынку) и закрытый доход (висяк прощён) - вместе с самим терминальным
        # плавающим и возрастом открытой корзины. На цепи наследования это не
        # украшение: у фолда N висяк уезжает в фолд N+1 и там либо
        # развязывается, либо дорожает, и увидеть это можно только по обоим
        # краям сразу.
        from edge_columns import edge_metrics
        e = edge_metrics(m, cycles or [], str(oos_to)[:10])
        row = {"run_id": run_id, "oos_recf": m.get("equity_recovery_factor"),
               "oos_net": m.get("net_profit"),
               "oos_net_liq": m.get("net_profit_liquidation"),
               "oos_closed": round(float(e["closed"]), 2),
               "oos_terminal": round(float(e["terminal"]), 2),
               "oos_open_age_days": e["age_days"],
               "oos_trades": m.get("trades"), "oos_pit": pit, "error": None}
        if initial_state or export_final_state:
            carry = (res.get("carry_over") or {}) if isinstance(res, dict) else {}
            inh = carry.get("inherited")
            row["carry_in"] = inh
            row["carry_out"] = carry.get("exported")
            row["carry_in_lots"] = round(
                sum(float(v.get("lots") or 0.0) for v in (inh or {}).values()), 4)
            row["carry_in_orders"] = sum(int(v.get("orders") or 0)
                                         for v in (inh or {}).values())
            row["carry_from"] = initial_state
        return row
    except Exception as e:  # noqa: BLE001
        return {"run_id": run_id, "error": f"{type(e).__name__}: {e}"}


def _leg_line(key: str, r: dict) -> str:
    """Строка ноги в журнале и в отчёте: ОБЕ КРАЙНОСТИ СРЕЗА и унаследованное
    бремя на СТАРТЕ фолда. Одна крайность без другой на цепи с наследованием
    читается неверно ровно в ту сторону, куда уехал висяк."""
    if r.get("error"):
        return "%s %s: ОШИБКА %s" % (key, r.get("run_id"), r["error"])
    def _n(v):
        return "-" if v is None else "%.2f" % float(v)
    age = r.get("oos_open_age_days")
    line = ("%s %s: ликвид. %s / закрытый %s (обе крайности среза), терминал %s"
            ", возраст открытой %s дн, сделок %s"
            % (key, r.get("run_id"), _n(r.get("oos_net_liq")),
               _n(r.get("oos_closed")), _n(r.get("oos_terminal")),
               "-" if age is None else age, r.get("oos_trades")))
    if "carry_in" in r:
        line += "; унаследовано на старте: %s" % _lots_phrase(r.get("carry_in"))
    return line


def _pool_map(jobs, workers, key):
    """Ноги одного фолда локальным пулом. ПОСЛЕДОВАТЕЛЬНЫЙ ЗАПАСНОЙ ПУТЬ
    (2026-07-31): когда несколько драйверов порождают свои пулы разом,
    одновременные spawn'ы выбивали предел фиксации Windows и драйвер умирал на
    "OSError [WinError 8]". На любой OSError пула считаем последовательно -
    медленнее, но фолд доходит до конца.

    Наследование этому параллелизму не мешает: внутри ОДНОГО фолда ноги - это
    РАЗНЫЕ конфиги, то есть разные цепи; последовательность цепи обеспечивает
    цикл по фолдам, который идёт строго по порядку.
    """
    from concurrent.futures import ProcessPoolExecutor
    rows = []
    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for r in pool.map(_oos_leg, jobs):
                rows.append(r)
                _log(_leg_line(key, r))
    except OSError as e:
        _log(f"{key} OOS pool spawn failed ({type(e).__name__}: {e}) - "
             f"running the {len(jobs)} legs SERIALLY")
        rows = []
        for job in jobs:
            r = _oos_leg(job)
            rows.append(r)
            _log("(serial) " + _leg_line(key, r))
    return rows


def _carry_report(state: dict, title: str) -> str:
    """Отчёт цепи: по фолду - ОБЕ КРАЙНОСТИ СРЕЗА (T-213) и унаследованное
    бремя на старте. Правило наследования печатается тут же: читать таблицу,
    не зная, кто наследовал, а кто стартовал плоским, нельзя."""
    L = [title, ""]
    L.append("%-7s %-23s %-9s %10s %10s %10s %6s %7s %8s %7s %s"
             % ("фолд", "окно OOS", "конфиг", "ликвид.", "закрытый", "терминал",
                "возр.д", "сделок", "нас.лоты", "нас.орд", "источник"))
    tot_closed = tot_term = 0.0
    n = 0
    # WHICH TERMINALS ARE LIQUIDATED (T-505, rv-tests-5 A1). On a carry chain the
    # basket left open at the end of fold N is the one fold N+1 inherits: it is
    # realised inside fold N+1's closed figure (or is still open in its terminal).
    # Summing oos_net_liq over chained folds counted it twice - as fold N's
    # floating AND as fold N+1's outcome. So the total is the sum of the closed
    # figures plus the terminal of every leg whose basket nobody inherited: the
    # LAST fold of a chain, or a leg whose successor started flat.
    inherited = set()
    for st in (state.get("folds") or {}).values():
        for c in st.get("carry") or []:
            if c.get("inherits_from") is not None:
                inherited.add((int(c["inherits_from"]), c.get("cfg_hash") or c.get("run_id")))
    for key in sorted(state.get("folds") or {}, key=lambda x: int(x[4:])):
        st = state["folds"][key]
        carry = {c["run_id"]: c for c in (st.get("carry") or [])}
        for r in st.get("oos_rows") or []:
            c = carry.get(r.get("run_id")) or {}
            if r.get("error"):
                L.append("%-7s %-23s %-9s  ОШИБКА %s" % (key, "%s..%s" % tuple(st["oos"]),
                                                         r.get("run_id"), r["error"][:80]))
                continue
            liq = r.get("oos_net_liq")
            closed = r.get("oos_closed")
            if liq is not None:
                n += 1
            if closed is not None:
                tot_closed += float(closed)
            if (int(key[4:]), c.get("cfg_hash") or r.get("run_id")) not in inherited:
                tot_term += float(r.get("oos_terminal") or 0.0)
            src = ("фолд%s" % c["inherits_from"] if c.get("inherits_from") is not None
                   else "плоский")
            L.append("%-7s %-23s %-9s %10.2f %10.2f %10.2f %6s %7s %8.2f %7d %s"
                     % (key, "%s..%s" % tuple(st["oos"]), r.get("run_id"),
                        float(liq or 0.0), float(closed or 0.0),
                        float(r.get("oos_terminal") or 0.0),
                        "-" if r.get("oos_open_age_days") is None else r["oos_open_age_days"],
                        r.get("oos_trades"), float(r.get("carry_in_lots") or 0.0),
                        int(r.get("carry_in_orders") or 0), src))
    L.append("")
    L.append("ИТОГО по %d ногам: ликвидация %.2f, закрытый %.2f" % (n, tot_closed + tot_term,
                                                                     tot_closed))
    L.append("ЛИКВИДАЦИЯ ЦЕПИ = закрытый %.2f + терминалы НЕунаследованных ног %.2f; "
             "висяк, уехавший в следующий фолд, не складывается дважды"
             % (tot_closed, tot_term))
    L.append("ЧИТАТЬ ТАК: обе крайности среза - ликвидация (висяк оценён по рынку "
             "на конце окна) и закрытый доход (висяк прощён); терминал - сам "
             "плавающий висяк, возраст - его старшая корзина.")
    L.append("НАСЛЕДОВАНИЕ: нога наследует корзины ТОЛЬКО если тот же конфиг "
             "(param_hash) отобран и в предыдущем фолде и окна OOS смыкаются; "
             "иначе старт плоский - столбцы нас.лоты/нас.орд показывают, "
             "с каким бременем фолд начался.")
    return "\n".join(L) + "\n"


def _print_recompute_plan(plan, folds, args) -> None:
    """--dry-run режима пересчёта: КАЖДАЯ нога и её цепь. Ничего не считается."""
    print("[wf --dry-run] пересчёт ТОЛЬКО ног OOS кампании %s%s"
          % (plan["name"], " с наследованием корзин" if args.carry_over else
             " БЕЗ наследования (контрольная рука)"), flush=True)
    print("    база     %s (не трогается)" % os.path.relpath(plan["base_dir"], ROOT), flush=True)
    print("    каталог  %s" % plan["out_dir"], flush=True)
    print("    грация   %d дн, депозит %s, направление %s, копилка %s"
          % (CARRY_GRACE_DAYS if args.carry_over else 21, args.deposit,
             args.direction, "выкл" if args.no_kopilka else "ВКЛ"), flush=True)
    if plan.get("geometry_warning"):
        print("    ВНИМАНИЕ %s" % plan["geometry_warning"], flush=True)
    n_inh = n_flat = 0
    for f in folds:
        print("", flush=True)
        print("  %s OOS %s..%s%s" % (f["key"], f["oos"][0], f["oos"][1],
                                     "" if f.get("contiguous", True) else
                                     "  <- РАЗРЫВ окон, цепь здесь рвётся"), flush=True)
        for leg in f["legs"]:
            src = leg.get("initial_state")
            if src:
                n_inh += 1
            else:
                n_flat += 1
            print("    %-9s конфиг %s  %s" % (
                leg["run_id"], leg["cfg_hash"],
                ("наследует %s" % os.path.relpath(src, ROOT)) if src
                else ("плоский старт: %s" % leg.get("flat_reason"))), flush=True)
    print("", flush=True)
    print("[wf --dry-run] ног всего %d: наследуют %d, стартуют плоскими %d"
          % (n_inh + n_flat, n_inh, n_flat), flush=True)
    print("[wf --dry-run] НИЧЕГО НЕ ЗАПУЩЕНО: ни одной ноги, ни одного тикета, "
          "ни одного файла состояния.", flush=True)


def _recompute_oos(args, plan) -> int:
    """T-221 п.2: пересчёт ГОТОВОЙ кампании ТОЛЬКО по ногам OOS.

    Кампании IS не ставятся вовсе - окна, топ-K и сами конфиги читаются из
    базового wf_state.json и его карточек, поэтому ферма не нужна и ворота
    приёмки тикета неприменимы (ставить нечего). База открывается только на
    ЧТЕНИЕ карточек: ни каталога, ни базы данных базового прогона мы не
    касаемся, результат уходит в каталог-побратим.
    """
    base_dir = plan["base_dir"]
    base_state = plan.get("base_state")
    if base_state is None:
        with open(os.path.join(base_dir, "wf_state.json"), encoding="utf-8") as fh:
            base_state = json.load(fh)
    out_dir = plan["out_dir"]
    if not os.path.isabs(out_dir):
        out_dir = os.path.join(ROOT, out_dir)
    if os.path.abspath(out_dir) == os.path.abspath(base_dir):
        raise SystemExit("каталог пересчёта совпал с базовым - базу переписывать нельзя")

    keys = sorted(base_state.get("folds") or {}, key=lambda x: int(x[4:]))
    folds, symbol = [], None
    for k in keys:
        fb = base_state["folds"][k] or {}
        if fb.get("phase") != "done" or not fb.get("is_top"):
            _log(f"{plan['name']} {k}: в базе фаза {fb.get('phase')!r} без топа - "
                 f"нога не пересчитывается, цепь на этом фолде прерывается")
            continue
        cat = fb.get("catalog") or os.path.join(base_dir, f"{k}_IS")
        if not os.path.isabs(cat):
            cat = os.path.join(ROOT, cat)
        legs = []
        for t in fb["is_top"]:
            rid = str(t.get("run_id"))
            card = cardfile.find_card(cat, f"*_{rid}")
            if not card:
                _log(f"{plan['name']} {k}: карточки {rid} нет в "
                     f"{os.path.relpath(cat, ROOT)} - нога пропущена")
                continue
            doc = cardfile.read_json(card)
            symbol = symbol or doc.get("symbol")
            legs.append({"run_id": rid, "cfg_hash": _config_hash(doc),
                         # IS не пересчитывается - метрика отбора едет из базы,
                         # иначе сводка потеряла бы отношение OOS/IS
                         "is_recf": t.get("is_recf"),
                         "config": doc.get("config") or {}})
        if not legs:
            _log(f"{plan['name']} {k}: ни одной карточки топа - фолд пропущен")
            continue
        folds.append({"key": k, "is": fb["is"], "oos": fb["oos"],
                      "base_catalog": cat, "legs": legs})
    if not folds:
        _log(f"{plan['name']}: ни одного доведённого фолда с карточками - "
             f"пересчитывать нечего")
        return 1

    symbol = (symbol or plan["symbol"]).upper()
    if symbol != str(plan["symbol"]).upper():
        _log(f"{plan['name']}: символ по карточкам {symbol} (из имени кампании "
             f"вышло бы {plan['symbol']}) - считаем по карточкам")
    args.symbol = symbol
    direction = base_state.get("direction") or args.direction
    grace = CARRY_GRACE_DAYS if args.carry_over else 21
    planned = _carry_plan(folds, out_dir)
    if not args.carry_over:
        # Контрольная рука: те же окна и те же конфиги, но каждая нога с
        # ПЛОСКОГО старта - ровно то, что делает база. Пути состояний в плане
        # остаются, но не используются.
        for f in planned:
            for leg in f["legs"]:
                leg["initial_state"] = leg["export_final_state"] = None
                leg["inherits_from"] = None
                leg["flat_reason"] = "--carry-over не задан"
    if args.dry_run:
        _print_recompute_plan(plan, planned, args)
        return 0

    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "wf_state.json")
    state = _load_state(state_path)
    state["direction"] = direction
    state["carry_over"] = bool(args.carry_over)
    state["recomputed_from"] = os.path.relpath(base_dir, ROOT)

    def save():
        _save_state(state_path, state)

    from python_bridge.progress import Progress
    _prog = Progress(len(planned), label="wf нога OOS", every_sec=600)
    _prog.start(out_dir)
    for f in planned:
        key = f["key"]
        st = state["folds"].setdefault(key, {"is": f["is"], "oos": f["oos"],
                                             "catalog": f["base_catalog"],
                                             "phase": "new"})
        if st.get("phase") == "done" and st.get("oos_rows"):
            _prog.step(note=f"{key} уже был готов")
            continue
        st["is_top"] = [{"run_id": leg["run_id"], "is_recf": leg.get("is_recf")}
                        for leg in f["legs"]]
        carry_rows, jobs = [], []
        for leg in f["legs"]:
            init = leg["initial_state"]
            if init and not os.path.exists(init):
                # Единственная причина - предыдущий фолд не дошёл до выгрузки
                # (ошибка ноги). Молчать нельзя: «плоский старт» тогда был бы
                # не решением правила, а последствием аварии.
                _log(f"{key} {leg['run_id']}: состояние предыдущего фолда "
                     f"{os.path.relpath(init, ROOT)} не найдено - старт ПЛОСКИЙ")
                init = None
            carry_rows.append({"run_id": leg["run_id"], "cfg_hash": leg["cfg_hash"],
                               "initial_state": init,
                               "export_final_state": leg["export_final_state"],
                               "inherits_from": leg["inherits_from"] if init else None,
                               "flat_reason": leg.get("flat_reason")})
            curves = os.path.join(out_dir, f"{key}_OOS_curves", f"{leg['run_id']}.json")
            jobs.append((leg["run_id"], leg["config"], symbol, f["oos"][0], f["oos"][1],
                         not args.no_kopilka, curves, args.deposit, direction,
                         init, leg["export_final_state"], grace))
        st["carry"] = carry_rows
        save()
        rows = _pool_map(jobs, args.oos_workers, key)
        bad = [r for r in rows if r.get("error") is not None]
        if bad:
            _log(f"{key} {len(bad)} ног(и) с ошибкой - повтор один раз: "
                 f"{[r.get('run_id') for r in bad]}")
            fixed = {}
            for job in jobs:
                if any(job[0] == r["run_id"] for r in bad):
                    r = _oos_leg(job)
                    fixed[r["run_id"]] = r
                    _log("(повтор) " + _leg_line(key, r))
            rows = [fixed.get(r["run_id"], r) for r in rows]
        st["oos_rows"] = rows
        st["oos_incomplete"] = any(r.get("error") is not None for r in rows)
        st["phase"] = "done"
        save()
        _prog.step(note=f"{key} закрыт")
    _prog.finish()

    agg, unfinished = _aggregate(state)
    state["aggregate"] = agg
    save()
    _log(f"AGGREGATE: {json.dumps(agg, ensure_ascii=False)}")
    title = ("T-221 пересчёт ног OOS %s%s -> %s"
             % (plan["name"], " С НАСЛЕДОВАНИЕМ" if args.carry_over else
                " без наследования", os.path.relpath(out_dir, ROOT)))
    report = _carry_report(state, title)
    print(report, flush=True)
    with open(os.path.join(out_dir, "carry_report.txt"), "w", encoding="utf-8") as fh:
        fh.write(report)
    if unfinished:
        _log(f"!! ПРОГОН НЕПОЛНЫЙ: {len(unfinished)} фолдов не доведены - "
             + ", ".join(f"{k}({p})" for k, p in unfinished))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    # ПОЗИЦИОННЫЕ СТАЛИ НЕОБЯЗАТЕЛЬНЫМИ (T-233 п.2): с --from-campaign символ и
    # окно читаются из базового прогона, а не набираются руками.
    ap.add_argument("symbol", nargs="?", default=None)
    ap.add_argument("date_from", nargs="?", default=None)
    ap.add_argument("date_to", nargs="?", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--from-campaign", default=None, metavar="ИМЯ|all",
                    help="T-233 п.2: пересчитать ГОТОВЫЙ walk-forward под другой "
                         "целью. Окно, шаг, число фолдов и параметры кампании "
                         "берутся из run_catalog/<ИМЯ>/wf_state.json и тикетов "
                         "базы; all - все восемь кампаний T136 (T40A/T40B/T58). "
                         "Результат уходит в <ИМЯ>+суффикс, база не трогается")
    ap.add_argument("--catalog-suffix", default=CAMPAIGN_SUFFIX,
                    help="суффикс каталога пересчёта (умолчание %s)" % CAMPAIGN_SUFFIX)
    ap.add_argument("--passport-profile", default=None,
                    help="T-233 п.1-2: профиль паспортного судьи для цели "
                         "--objective passport. fold - паспорт на IS-окне фолда "
                         "(окно по длине IS при поле 360 дн, монстр ВНУТРИ окна); "
                         "lab-4y на 548-дневном окне отказал бы каждому "
                         "испытанию по window_days")
    ap.add_argument("--dry-run", action="store_true",
                    help="напечатать список кампаний, каталоги и профиль - и "
                         "выйти, не ставя ни одного тикета")
    # T-221 п.2-3.
    ap.add_argument("--freeze-champion", action="store_true",
                    help="отобрать чемпиона ОДИН раз (фолд 0) и не переотбирать: "
                         "остальные фолды считают OOS тем же конфигом, кампании "
                         "отбора не ставятся (решение оператора 08.09, T-254/T-256)")
    ap.add_argument("--carry-over", action="store_true",
                    help="нога OOS фолда N+1 стартует с ОТКРЫТЫХ корзин того же "
                         "конфига на конце фолда N (тождество конфига - "
                         "param_hash карточки; новый в топе конфиг стартует "
                         "плоским). Грация на цепи 0, состояния - в "
                         "<out_dir>/carry/<хеш>/fold<N>.json")
    ap.add_argument("--recompute-oos", action="store_true",
                    help="T-221 п.2: пересчитать у ГОТОВОЙ кампании ТОЛЬКО ноги "
                         "OOS (кампании не ставятся, ферма не нужна) в "
                         "каталог-побратим <ИМЯ>_CARRY; окна, топ-K и конфиги "
                         "берутся из базы, база не трогается")
    ap.add_argument("--is-months", type=int, default=18)
    ap.add_argument("--oos-months", type=int, default=6)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--n-trials", type=int, default=250)
    ap.add_argument("--bounds-json", default=None)
    ap.add_argument("--field-overrides", default=None,
                    help="ПОЛЕ=ЗНАЧЕНИЕ через запятую: прижать НЕсэмплируемое "
                         "поле к значению оператора во всех фолдах. Заведено "
                         "ради vol_candle_max_size=0 - фильтр не входит в "
                         "активные оси и приезжает умолчанием 15, которого на "
                         "боевом боте нет")
    # T40: НОРМИРОВКА ГЕОМЕТРИИ НА ВОЛАТИЛЬНОСТЬ (2026-08-11). Пиповые оси
    # (шаг, тейк, add-пипсы лестницы) заданы в пипсах и не двигаются, пока
    # сама величина, под которую они подбирались, меняется втрое в обе
    # стороны. С флагом полосы поиска ЭТИХ осей умножаются на
    # ATR(окно фолда)/ATR(базового окна) - ширина в нормированных единицах
    # та же, бюджет проб тот же, зерно то же. Это ПРЕОБРАЗОВАНИЕ полос, а
    # не расширение пространства (урок Т26: интенсивность поиска сама по
    # себе вредит). Без флага поведение побитово прежнее.
    ap.add_argument("--geometry-scale", action="store_true",
                    help="T40: масштабировать пиповые полосы поиска по "
                         "ATR(окно)/ATR(база)")
    # ОСОЗНАННОЕ ИСКЛЮЧЕНИЕ ИЗ ВОРОТ (Т38/Т41, 2026-08-11). Ворота стоят на
    # приёмке тикета и правы по умолчанию: золото ПРОВАЛИЛО скрининг
    # трендовости (12.75 при пороге 6.63) и всё же гоняется намеренно -
    # исследование знает, что делает. Без этих флагов такой прогон под
    # принуждением просто не поставился бы, а причина осталась бы в
    # голове оператора. Причина обязательна и уезжает в тикет.
    ap.add_argument("--skip-screen", default=None, metavar="ПРИЧИНА",
                    help="пропустить ворота скрининга Т41 с записью причины")
    ap.add_argument("--below-floor-ack", default=None, metavar="ПРИЧИНА",
                    help="разрешить депозит ниже капитального пола Т38 "
                         "с записью причины")
    ap.add_argument("--geometry-base-from", default=None,
                    help="начало базового окна (по умолчанию окно IS fold0)")
    ap.add_argument("--geometry-base-to", default=None,
                    help="конец базового окна (по умолчанию окно IS fold0)")
    # НАПРАВЛЕНИЕ (задача #36; проводка достроена 2026-08-11). Движок и
    # оптимизатор умели buy/sell поодиночке с самого начала, но ни тикет, ни
    # драйвер направление не передавали - поэтому два направленных каталога
    # золота (XAUUSD_KOPILKA_B/S) существуют и ПУСТЫ: все их пробы отсеяны
    # правилом mult_stop > max_open_orders, исправленным лишь 07.08.
    # Односторонний прогон - не оттенок двустороннего: на инструменте,
    # выросшем вдвое за окно, двусторонняя сетка кормит одну сторону за счёт
    # другой, и это ровно то, что меряется отдельным прогоном.
    ap.add_argument("--direction", choices=["both", "buy", "sell"],
                    default="both",
                    help="считать ОБЕ стороны (по умолчанию) или только "
                         "покупки/только продажи - и в кампании, и в плечах OOS")
    ap.add_argument("--no-ladder", action="store_true")
    # ДЕПОЗИТ ПРОГОНА (09.08.2026, ветка золота). До этого 10000 было зашито
    # на всех этажах, и нога золота сутки гонялась на $10k при поле $312k -
    # то есть заведомо в камикадзе-режиме (см. Т38/Т42). Значение уходит и в
    # кампанию (менеджер передаёт его оптимизатору вплоть до проверки
    # маржи), и в OOS-плечи.
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--seed", type=int, default=42,
                    help="зерно сэмплера для ВСЕХ фолдов. Тот же символ и то же "
                         "зерно -> побитово тот же прогон, поэтому независимая "
                         "реплика получается ТОЛЬКО сменой зерна (--seed 43)")
    ap.add_argument("--no-kopilka", action="store_true")
    ap.add_argument("--oos-workers", type=int, default=3)
    # SELECT-BY (2026-07-31, basket validation): the default WF optimizes IS
    # on the supervisor's default objective and picks the top-K by recF. For
    # the multi-currency basket the judge is net_liq (honest close-now, the
    # hanging tail priced), matching the PARETO3 campaigns' [recF, net_liq]
    # multi-objective. --select-by net_liq runs IS multi-objective and picks
    # the net_liq champions per fold; the default (recf) keeps the old
    # single-objective behavior byte-for-byte.
    # ПЕРЕИМЕНОВАН 07.08.2026 (Т31, решение оператора - вариант «а»). Старое
    # имя --select-by обещало то, чего флаг не делал: он задаёт ЦЕЛИ кампании
    # и никогда не влиял на ранжирование. Справка тоже врала («IS objective +
    # top-K ranking metric»). Имя приведено в соответствие с поведением;
    # --select-by оставлен синонимом, чтобы старые скрипты и записи в логах
    # продолжали работать.
    # ЦЕЛЕВАЯ ФУНКЦИЯ КАМПАНИИ (T-118, 21.08.2026). Труба до неё была
    # достроена с обоих концов и не соединена посередине: у кампании есть
    # --objective, у тикета есть ключ "objective" (task_types.py:61), а
    # walk_forward между ними ставил только "objectives" (множественное,
    # это ДРУГОЕ - список целей для многокритериального фронта). Из-за
    # этого прогон под СТАРОЙ метрикой выглядел неисполнимым, хотя не
    # хватало одной строки.
    ap.add_argument("--objective", default=None,
                    help="одноцелевая функция кампании на IS "
                         "(по умолчанию - умолчание супервизора, сегодня "
                         "income_per_floor). Для T-118: "
                         "equity_recovery_factor - метрика ДО 15.08")
    ap.add_argument("--objectives-by", "--select-by", dest="objectives_by",
                    choices=["recf", "net_liq", "risk"], default="recf",
                    help="ЦЕЛИ кампании на IS (что попадает на фронт Парето). "
                         "На выбор чемпиона НЕ влияет - за это отвечает "
                         "--rank-by")
    # ОТДЕЛЬНЫЙ флаг ранжирования (Т12). Умолчание recf сохраняет поведение
    # всех прошлых прогонов побитово, поэтому Т3/Т13/Т26 остаются сравнимы;
    # риск-правило включается ЯВНО и только там, где его и хотят проверить.
    ap.add_argument("--rank-by", choices=["recf", "net_liq", "risk"],
                    default="recf",
                    help="чем ранжировать топ-K ВНУТРИ фолда. recf - как было "
                         "всегда; risk = profit минус собственная худшая "
                         "просадка (гипотеза Т12, до 07.08 не проверялась "
                         "ни разу)")
    args = ap.parse_args()

    # ПРОФИЛЬ ПАСПОРТА ПРОВЕРЯЕТСЯ ЗДЕСЬ, А НЕ В КАМПАНИИ (T-233 п.2): опечатка
    # в имени профиля стоила бы суток фермы и вернулась бы отказом каждого
    # испытания, а не сообщением об опечатке.
    if args.passport_profile:
        from champion_judge import POLICY as _POLICY
        if args.passport_profile not in _POLICY:
            raise SystemExit("--passport-profile %s: судья знает только %s"
                             % (args.passport_profile, ", ".join(sorted(_POLICY))))
        if args.objective != "passport":
            raise SystemExit("--passport-profile задан при цели %s - профиль "
                             "паспорта судит только цель passport, иначе он "
                             "молча ничего не значит"
                             % (args.objective or "умолчание супервизора"))

    # T-221 п.2: у пересчёта свой каталог-побратим. Суффикс паспортного
    # пересчёта здесь означал бы запись в чужой каталог, поэтому умолчание
    # меняется - но только если оператор не назвал суффикс сам.
    if args.recompute_oos:
        if not args.from_campaign:
            raise SystemExit("--recompute-oos без --from-campaign: пересчитывать "
                             "нечего, режим работает по ГОТОВОЙ кампании")
        if "--catalog-suffix" not in _explicit_flags():
            args.catalog_suffix = CARRY_SUFFIX

    plans = _plans(args)

    if args.recompute_oos:
        rc = 0
        for plan in plans:
            for line in _inherit(args, plan):
                _log(f"{plan['name']}: {line}")
            rc = _recompute_oos(args, plan) or rc
        return rc

    if args.dry_run:
        _print_plan(plans, args)
        return 0

    # Ширина тикета - в живой журнал тоже, не только в --dry-run: по нему
    # потом отвечают на вопрос «почему прогон занимал (или не занимал) эту
    # машину», и ответ обязан быть в логе прогона, а не только в плане.
    _log(_width_line(_REMOTE_TICKET))

    # база нормировки, как её задал оператор: _run_one достраивает её окном
    # fold0 СВОЕЙ кампании, и без восстановления вторая кампания нормировалась
    # бы по окну первой (тот же класс, что и утечка флага выше)
    geo_base = (args.geometry_base_from, args.geometry_base_to)
    for plan in plans:
        args.geometry_base_from, args.geometry_base_to = geo_base
        args.symbol = plan["symbol"]
        args.date_from, args.date_to = plan["date_from"], plan["date_to"]
        args.is_months, args.oos_months = plan["is_months"], plan["oos_months"]
        args.out_dir = plan["out_dir"]
        if plan["name"]:
            for line in _inherit(args, plan):
                _log(f"{plan['name']}: {line}")
            _log(f"{plan['name']}: пересчёт {plan['n_folds']} фолдов "
                 f"{plan['symbol']} {plan['date_from']}..{plan['date_to']} "
                 f"целью {args.objective or 'по умолчанию'}"
                 f"{' профиль ' + args.passport_profile if args.passport_profile else ''}"
                 f" -> {plan['out_dir']} (база {os.path.relpath(plan['base_dir'], ROOT)} "
                 f"не трогается)")
        _run_one(args)
    return 0


def _run_one(args):
    # ВОРОТА Т41 (T-027, 2026-08-15). Раньше этот драйвер полагался на
    # ворота приёмки тикета, а те по умолчанию ТОЛЬКО ПРЕДУПРЕЖДАЮТ - то
    # есть непроскринённый символ спокойно уезжал на ферму на сутки.
    # Проверка стоит ДО создания out-dir и до первого фолда: отказ должен
    # ничего не оставить после себя. Флаг --skip-screen (с причиной)
    # едет и сюда, и дальше в тикет.
    from scripts.launch_guard import guard_or_exit
    guard_or_exit(args.symbol.upper(), skip_screen=args.skip_screen,
                  max_age_days=getattr(args, "screen_max_age_days", None),
                  context=f"walk_forward {args.out_dir}")

    os.makedirs(args.out_dir, exist_ok=True)
    state_path = os.path.join(args.out_dir, "wf_state.json")
    state = _load_state(state_path)
    # унаследованные от базы полосы (T-233 п.2) - только если оператор не задал
    # свои файлом: явный флаг всегда сильнее наследования
    bounds = getattr(args, "inherited_bounds", None)
    if args.bounds_json:
        bounds = json.load(open(args.bounds_json, encoding="utf-8"))

    d_from = datetime.strptime(args.date_from, "%Y-%m-%d")
    d_to = datetime.strptime(args.date_to, "%Y-%m-%d")
    folds = _folds(d_from, d_to, args.is_months, args.oos_months)
    _log(f"{len(folds)} folds: IS {args.is_months}m -> OOS {args.oos_months}m, top-{args.top}, "
         f"{args.n_trials} trials/fold")
    # направление прогона - в состоянии, а не только в командной строке:
    # инструменты ремонта (wf_repair, backfill_oos_curves, rerank_fill)
    # пересчитывают плечи ПОЗЖЕ и обязаны знать, каким было исходное
    state["direction"] = args.direction
    state["carry_over"] = bool(args.carry_over)
    if args.carry_over:
        _log("T-221 carry-over ВКЛ: нога фолда N+1 стартует с ОТКРЫТЫХ корзин "
             "того же конфига (param_hash) на конце фолда N, грация на цепи "
             f"{CARRY_GRACE_DAYS}; новый в топе конфиг стартует плоским. "
             f"Состояния: {os.path.join(args.out_dir, 'carry')}")
    if args.geometry_scale:
        # Base = fold0's IS window unless told otherwise, so scale=1.000 on
        # the first fold by construction and every later fold is read as
        # "how much more/less volatile than where the bands were authored".
        args.geometry_base_from = args.geometry_base_from or \
            folds[0][0].strftime("%Y-%m-%d")
        args.geometry_base_to = args.geometry_base_to or \
            folds[0][1].strftime("%Y-%m-%d")
        _log(f"T40 geometry_scale ВКЛ, база {args.geometry_base_from}.."
             f"{args.geometry_base_to}")

    def save():
        _save_state(state_path, state)

    # T-006: «окно N из M, прошло X, осталось ~Y» не реже раза в 10 минут.
    # Молчал этот драйвер не на самих фолдах (о них он рассказывает), а в
    # цикле ожидания кампании ниже: опрос раз в 120 с и НИ ОДНОЙ строки,
    # пока ферма считает - то есть часами на фолд.
    from python_bridge.progress import Progress
    _prog = Progress(len(folds), label="wf фолд", every_sec=600)
    _prog.start(f"{args.out_dir}")

    for i, (is_s, is_e, oos_e) in enumerate(folds):
        key = f"fold{i}"
        st = state["folds"].setdefault(key, {
            "is": [is_s.strftime("%Y-%m-%d"), is_e.strftime("%Y-%m-%d")],
            "oos": [is_e.strftime("%Y-%m-%d"), oos_e.strftime("%Y-%m-%d")],
            "catalog": os.path.join(args.out_dir, f"fold{i}_IS"), "phase": "new"})
        save()
        if st["phase"] == "done":
            # РЕЗЮМ. Без этого шага счётчик показывал бы «0 из 10» на прогоне,
            # где восемь фолдов уже закрыты - то есть врал бы в ту сторону,
            # где остаток выглядит вдвое больше настоящего.
            _prog.step(note=f"{key} уже был готов")
            continue
        # ПОВТОР ПОСЛЕ СБОЯ ИНФРАСТРУКТУРЫ (08.08.2026). campaign_failed был
        # тупиком: фаза не совпадала ни с одной веткой ниже, фолд молча
        # пропускался, и повторный запуск его НЕ подхватывал - навсегда.
        # Так нога GBPJPY вышла «успешно» на 8 фолдах из 10: кампании фолдов
        # 3 и 4 упали в 01:09 и 01:17, когда ферма ушла в своп, и это было
        # свойство ФЕРМЫ, а не данных - повторить их совершенно законно.
        # Счётчик попыток нужен, чтобы фолд, падающий по своей причине, не
        # крутился вечно.
        if st["phase"] in ("campaign_failed", "campaign_cancelled"):
            tries = int(st.get("retries") or 0)
            if tries < MAX_FOLD_RETRIES:
                st["retries"] = tries + 1
                _log(f"{key} был {st['phase']}, повтор {st['retries']}"
                     f"/{MAX_FOLD_RETRIES}")
                st["phase"] = "new"
                save()
            else:
                _log(f"{key} ОСТАЁТСЯ {st['phase']}: исчерпаны {tries} попытки")
                continue
        if st["phase"] == "new" and getattr(args, "freeze_champion", False) and i:
            frozen = state.get("frozen_champion") or {}
            if frozen.get("run_id"):
                # ПЕРЕОТБОРА НЕТ: фолд берёт чемпиона фолда 0 и идёт сразу в OOS.
                # Кампания отбора не ставится - её результат всё равно не был бы
                # использован, а ферма считала бы её впустую.
                st["is_top"] = [{"run_id": frozen["run_id"], "is_recf": frozen.get("is_recf")}]
                st["frozen_from"] = frozen.get("catalog")
                st["phase"] = "oos"
                save()
                _log(f"{key} ЧЕМПИОН ЗАМОРОЖЕН: {frozen['run_id']} из "
                     f"{os.path.basename(str(frozen.get('catalog')))}, кампания отбора не ставится")
        if st["phase"] == "new":
            try:
                st["ticket"] = _enqueue_campaign(args.symbol, is_s, is_e,
                                                 st["catalog"], args, bounds)
            except Exception as e:                      # noqa: BLE001
                # Отказ приёмки (ворота Т38/Т41, порченый тикет) - это
                # РЕШЕНИЕ, а не сбой счёта: фолд помечается и драйвер идёт
                # дальше, вместо того чтобы ждать несуществующий тикет.
                _log(f"{key} НЕ ПОСТАВЛЕН: {type(e).__name__}: {str(e)[:120]}")
                st["phase"] = "campaign_failed"
                save()
                continue
            st["phase"] = "campaign"
            save()
        if st["phase"] == "campaign":
            # СКОЛЬКО ЖДАТЬ ТИКЕТ, КОТОРОГО НЕ ВИДНО (08.09.2026). Пропавший
            # тикет - не то же самое, что медленный: 08.09 два драйвера GBPUSD
            # ждали 5 ч 42 мин тикет, который утром вынесли из очереди как
            # разобранный провал. Состояние не появлялось никогда, цикл опрашивал
            # его каждые 120 с, а сторож фермы всё это время докладывал недогруз.
            # Пятнадцать минут - вдесятеро больше задержки приёмки и заведомо
            # меньше любой настоящей кампании.
            missing_since = None
            while True:
                s = _ticket_state(st["ticket"])
                if s in ("done", "failed", "cancelled"):
                    _log(f"{key} campaign {s}")
                    break
                if s is None:
                    missing_since = missing_since or time.time()
                    if time.time() - missing_since > 900:
                        _log(f"{key} ТИКЕТ {st['ticket']} ПРОПАЛ ИЗ ОЧЕРЕДИ "
                             f"(не виден 15 мин) - считаю кампанию провалившейся "
                             f"и ставлю заново")
                        s = "failed"
                        break
                else:
                    missing_since = None
                # ЭТО И БЫЛА ТИШИНА (T-006): опрос раз в 120 с, ни строки в
                # лог, пока ферма считает кампанию - часы на фолд, в течение
                # которых драйвер неотличим от повесившегося.
                _prog.tick(f"{key}: жду кампанию {st['ticket']} "
                           f"(состояние {s or 'ещё не видно'})")
                time.sleep(120)
            if s != "done":
                st["phase"] = f"campaign_{s}"
                save()
                continue
            st["phase"] = "oos"
            save()
            # ОПЕРЕЖАЮЩИЙ ЗАПУСК СЛЕДУЮЩЕГО ФОЛДА (Т29, 08.08.2026).
            #
            # Фаза OOS считается ЛОКАЛЬНЫМ пулом, и всё это время ферма
            # простаивает. Измерено по журналу доделанной ноги GBPJPY:
            #     fold3  кампания 6 мин, OOS 78 с  -> 18% времени фолда
            #     fold4  кампания 8 мин, OOS 53 с  -> 10%
            # Задержки очереди между фолдами нет (секунда), так что весь
            # простой - это ровно фаза OOS.
            #
            # Ставим кампанию СЛЕДУЮЩЕГО фолда в очередь до того, как
            # займём локальную машину своим OOS. Опережение РОВНО НА ОДИН
            # фолд: запустить все сразу значило бы вернуть тот самый шаблон,
            # которым ферма дважды за сутки ушла в своп - несколько кампаний
            # просят воркеров одновременно. Один вперёд заполняет простой и
            # не создаёт нового класса отказа.
            #
            # Фолды независимы: у каждого своё окно IS и свой отбор
            # чемпиона, порядок вычисления на результат не влияет.
            # ПРИ ЗАМОРОЖЕННОМ ЧЕМПИОНЕ ОПЕРЕЖАЮЩЕГО ЗАПУСКА НЕТ (08.09):
            # он ставит кампанию следующего фолда, пока текущий считает OOS,
            # то есть ДО того, как чемпион заморожен - и следующий фолд уходит
            # переотбираться. Мини-прогон это и показал: два тикета вместо
            # одного, ноль замороженных фолдов. Кампании следующим фолдам при
            # заморозке вообще не нужны, так что терять здесь нечего.
            if i + 1 < len(folds) and not getattr(args, 'freeze_champion', False):
                nk = f"fold{i + 1}"
                n_is_s, n_is_e, n_oos_e = folds[i + 1]
                nst = state["folds"].setdefault(nk, {
                    "is": [n_is_s.strftime("%Y-%m-%d"), n_is_e.strftime("%Y-%m-%d")],
                    "oos": [n_is_e.strftime("%Y-%m-%d"), n_oos_e.strftime("%Y-%m-%d")],
                    "catalog": os.path.join(args.out_dir, f"fold{i + 1}_IS"),
                    "phase": "new"})
                if nst.get("phase") == "new":
                    try:
                        nst["ticket"] = _enqueue_campaign(
                            args.symbol, n_is_s, n_is_e, nst["catalog"], args,
                            bounds)
                    except Exception as e:              # noqa: BLE001
                        # Опережающая постановка - оптимизация, а не
                        # обязанность: её отказ не должен ронять текущий
                        # фолд, следующий круг поставит фолд обычным путём.
                        _log(f"{nk} опережающая постановка отклонена "
                             f"({type(e).__name__}: {str(e)[:100]}) - фолд "
                             f"будет поставлен в свой черёд")
                    else:
                        nst["phase"] = "campaign"
                        save()
                        _log(f"{nk} кампания запущена ЗАРАНЕЕ - ферма считает "
                             f"её, пока {key} занимает локальную машину "
                             f"своим OOS")
        if st["phase"] == "oos":
            import glob as _glob
            if st.get("frozen_from"):
                tops = [(t["run_id"], t.get("is_recf")) for t in (st.get("is_top") or [])]
            else:
                tops = _top_runs(st["catalog"], args.top, args.rank_by)
            if not tops:
                # (2026-07-28, the fold0 burn): a campaign that went "done"
                # with an all-FAIL catalog used to sail through here as an
                # empty top -> empty OOS -> fold marked done on garbage and
                # the NEXT fold enqueued on top. Stop the fold loudly instead.
                _log(f"{key} campaign done but catalog has NO completed runs - "
                     f"marking campaign_empty, NOT proceeding to OOS/next fold")
                st["phase"] = "campaign_empty"
                save()
                continue
            st["is_top"] = [{"run_id": r, "is_recf": v} for r, v in tops]
            if getattr(args, "freeze_champion", False) and not state.get("frozen_champion"):
                state["frozen_champion"] = {"run_id": tops[0][0], "is_recf": tops[0][1],
                                            "catalog": st["catalog"], "fold": key}
                save()
                _log(f"{key} чемпион {tops[0][0]} ЗАМОРОЖЕН на весь прогон "
                     f"(переотбора не будет, решение 08.09)")
            # T-221 п.2: карта «хеш конфига -> файл состояния, выгруженный
            # ПРЕДЫДУЩИМ фолдом», и смыкаются ли окна. Строится только из
            # фолда i-1: правило наследования - «отобран и там, и тут».
            prev_exports, contiguous = {}, True
            if args.carry_over and i:
                prev = state["folds"].get(f"fold{i - 1}") or {}
                prev_exports = {c["cfg_hash"]: c["export_final_state"]
                                for c in (prev.get("carry") or [])
                                if c.get("export_final_state")}
                contiguous = (str((prev.get("oos") or ["", ""])[1])[:10]
                              == str(st["oos"][0])[:10])
            jobs, carry_rows = [], []
            for rid, _ in tops:
                # у замороженного фолда своей карточки нет: конфиг лежит в
                # каталоге того фолда, где чемпион был отобран
                src_catalog = st.get("frozen_from") or st["catalog"]
                card = cardfile.find_card(src_catalog, f"*_{rid}")
                if card:
                    doc = cardfile.read_json(card)
                    # кривые OOS кладём рядом с фолдом, а НЕ в wf_state:
                    # состояние переписывается на каждом шаге, и пухнуть ему
                    # от почасовых рядов незачем (Т33)
                    curves = os.path.join(args.out_dir, f"{key}_OOS_curves",
                                          f"{rid}.json")
                    job = (rid, doc["config"], args.symbol,
                           st["oos"][0], st["oos"][1],
                           not args.no_kopilka, curves, args.deposit,
                           args.direction)
                    if args.carry_over:
                        c = _carry_leg(_config_hash(doc), i, args.out_dir,
                                       prev_exports, contiguous)
                        if c["initial_state"] and not os.path.exists(c["initial_state"]):
                            _log(f"{key} {rid}: состояния предыдущего фолда "
                                 f"{c['initial_state']} нет - старт ПЛОСКИЙ")
                            c["initial_state"], c["inherits_from"] = None, None
                            c["flat_reason"] = "файл состояния предыдущего фолда отсутствует"
                        c["run_id"] = rid
                        carry_rows.append(c)
                        job = job + (c["initial_state"], c["export_final_state"],
                                     CARRY_GRACE_DAYS)
                    jobs.append(job)
            if args.carry_over:
                st["carry"] = carry_rows
                _log(f"{key} цепь: наследуют "
                     f"{sum(1 for c in carry_rows if c['initial_state'])} ног из "
                     f"{len(carry_rows)} (остальные - плоский старт)")
                save()
            rows = _pool_map(jobs, args.oos_workers, key)
            # RETRY errored legs (2026-08-04: three O3 folds lost their
            # champion's OOS leg to a transient WinError-5 on a tick_cache
            # replace - a concurrent refetch - and the fold still went
            # "done", silently poisoning the aggregate). Retry the failed
            # legs up to twice, then keep the fold but MARK it incomplete.
            bad = [r for r in rows if r.get("error") is not None]
            tries = st.get("oos_retries", 0)
            if bad and tries < 2:
                st["oos_retries"] = tries + 1
                _log(f"{key} {len(bad)} OOS leg(s) errored - retry "
                     f"{tries + 1}/2: {[r.get('run_id') for r in bad]}")
                retry_jobs = [j for j in jobs if any(j[0] == r["run_id"] for r in bad)]
                fixed = {}
                for job in retry_jobs:
                    r = _oos_leg(job)
                    fixed[r["run_id"]] = r
                    _log("(retry) " + _leg_line(key, r))
                rows = [fixed.get(r["run_id"], r) for r in rows]
            st["oos_rows"] = rows
            st["oos_incomplete"] = any(r.get("error") is not None for r in rows)
            st["phase"] = "done"
            save()
            _prog.step(note=f"{key} закрыт")

    _prog.finish()

    agg, unfinished = _aggregate(state)
    state["aggregate"] = agg
    save()
    _log(f"AGGREGATE: {json.dumps(state['aggregate'], ensure_ascii=False)}")
    if unfinished:
        _log(f"!! ПРОГОН НЕПОЛНЫЙ: {len(unfinished)} фолдов из "
             f"{len(state['folds'])} не доведены до конца - "
             + ", ".join(f"{k}({p})" for k, p in unfinished))
        _log("!! Суммы выше посчитаны ТОЛЬКО по доделанным фолдам и "
             "сравнимы лишь с такой же неполной суммой. Повторный запуск "
             "с тем же --out-dir переподнимет упавшие кампании.")
    if getattr(args, "carry_over", False):
        title = ("T-221 walk-forward С НАСЛЕДОВАНИЕМ корзин: %s" % args.out_dir)
        report = _carry_report(state, title)
        print(report, flush=True)
        try:
            with open(os.path.join(args.out_dir, "carry_report.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write(report)
        except OSError as e:                                # noqa: BLE001
            _log(f"отчёт цепи не записан: {type(e).__name__}: {e}")


def _aggregate(state: dict) -> tuple:
    """Сводка прогона: (aggregate, unfinished). Вынесена из _run_one без
    изменений, чтобы ей же считался пересчёт ног (--recompute-oos)."""
    import numpy as np
    ratios, prof = [], 0
    champ_nets: list = []       # Т28: чемпион и ансамбль считаются РЯДОМ
    ens_nets: list = []
    n_folds_done = 0
    n_err_folds = 0
    n_champ_missing = 0
    # НЕДОДЕЛАННЫЕ ФОЛДЫ НАЗЫВАЮТСЯ ВСЛУХ (08.08.2026). Раньше сводка просто
    # пропускала всё, что не "done", и печатала сумму как ни в чём не бывало.
    # Нога GBPJPY так отчиталась суммой по 8 фолдам из 10 - две кампании
    # упали во время свопа фермы, и это нигде не всплыло. Сумма по неполному
    # набору фолдов сравнима только с такой же неполной суммой, а молчание
    # об этом превращает её в обычное число.
    unfinished = [(k, v.get("phase")) for k, v in state["folds"].items()
                  if v.get("phase") != "done" or not v.get("oos_rows")]
    for key, st in state["folds"].items():
        if st.get("phase") != "done" or not st.get("oos_rows"):
            continue
        n_folds_done += 1
        pairs = {r["run_id"]: r for r in st["oos_rows"] if r.get("error") is None}
        # honesty counters: a fold whose CHAMPION (is_top[0]) has no valid
        # OOS leg is not a deployment-honest data point, even if the
        # runners-up computed fine
        if any(r.get("error") is not None for r in st["oos_rows"]):
            n_err_folds += 1
        champ = (st.get("is_top") or [{}])[0].get("run_id")
        if champ and champ not in pairs:
            n_champ_missing += 1
        # .get, а не [] (T-221): пересчёт ног переносит is_recf из базы, но
        # фолд без него - это отсутствующее ОТНОШЕНИЕ, а не повод уронить
        # сводку уже посчитанного прогона.
        fold_ratios = [pairs[t["run_id"]]["oos_recf"] / t["is_recf"]
                       for t in st.get("is_top", [])
                       if t.get("run_id") in pairs and t.get("is_recf")
                       and pairs[t["run_id"]].get("oos_recf") is not None]
        if fold_ratios:
            ratios.append(float(np.median(fold_ratios)))
        nets = [r.get("oos_net_liq") if r.get("oos_net_liq") is not None else r.get("oos_net")
                for r in pairs.values()]
        nets = [n for n in nets if n is not None]
        if nets and float(np.median(nets)) > 0:
            prof += 1
        # ПАРАЛЛЕЛЬНЫЙ УЧЁТ АНСАМБЛЯ (Т28, решение оператора 07.08). Ничего не
        # меняет в поведении - только считает РЯДОМ, что дал бы разворот всех
        # top-K по 1/K объёма вместо всей позиции в чемпиона. Копится само,
        # чтобы решение «чемпион или ансамбль» принималось на накопленной
        # статистике, а не восстанавливалось задним числом.
        #
        # Повод: ранг по IS измеренно НЕ несёт информации об OOS (чемпион
        # обыгрывает третье место в 51% случаев, t=-1.61 по 127 фолдам).
        # При отсутствии информации концентрация в одном конфиге ничем не
        # оправдана - но на корзине Т3 ансамбль оказался ХУЖЕ (4240 против
        # 5635), потому что её ноги отобраны за удачных чемпионов. Спор
        # решается только накопленными честными прогонами.
        champ_row = pairs.get(champ) if champ else None
        if champ_row is not None and champ_row.get("oos_net_liq") is not None:
            champ_nets.append(float(champ_row["oos_net_liq"]))
            liq = [r["oos_net_liq"] for r in pairs.values()
                   if r.get("oos_net_liq") is not None]
            if liq:
                ens_nets.append(float(np.mean(liq)))
    return {
        "folds_done": n_folds_done,
        "wf_efficiency_median": (float(np.median(ratios)) if ratios else None),
        "profitable_oos_folds": prof,
        "folds_with_errors": n_err_folds,
        "folds_champion_missing": n_champ_missing,
        # Т28: обе величины рядом, чтобы спор решался числами, а не памятью
        "champion_sum": (round(sum(champ_nets), 2) if champ_nets else None),
        "champion_worst": (round(min(champ_nets), 2) if champ_nets else None),
        "ensemble_sum": (round(sum(ens_nets), 2) if ens_nets else None),
        "ensemble_worst": (round(min(ens_nets), 2) if ens_nets else None),
        "ensemble_folds": len(ens_nets),
        "folds_total": len(state["folds"]),
        "folds_unfinished": [{"fold": k, "phase": p} for k, p in unfinished],
    }, unfinished


if __name__ == "__main__":
    sys.exit(main() or 0)
