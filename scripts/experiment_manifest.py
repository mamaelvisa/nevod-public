# -*- coding: utf-8 -*-
"""T-320: МАНИФЕСТ ОПЫТА - полный дифф двух рук и рецепта ДО запуска.

ЗАЧЕМ. Сравнимость двух прогонов сегодня проверяют пять приборов по одному измерению
каждый - хеш ядра, пад, профиль и окно, ключи драйвера, величина дохода, - и никто не
печатает, чем ЕЩЁ отличаются две руки. У конфига 239 полей; слепок T-281 держал шесть.

ЦЕНА, ИЗМЕРЕННАЯ 16.09 (два случая за сутки, оба про дифф ДО запуска):
  T-286 собирался снимать НЕ ТЕ НОГИ - рука B была задана списком по доход/пол(p90),
  а замер вклада того же дня эту пару опроверг. Поймано ЧТЕНИЕМ задачи перед пуском,
  то есть случайностью, а не процедурой.
  T-316 едва не получил ВТОРОЕ отличие помимо изучаемого рычага: пять рук, 3.5 часа
  фермы.
Отсюда же требование, которого нет у прочих сторожей: манифест сравнивает не только
настройки рук, но и СПИСОК НОГ вместе с мерой, по которой он составлен, - список,
выбранный устаревшей мерой, это тоже необъявленный рычаг.

ТРИ ЛОВУШКИ, НАЙДЕННЫЕ ПРИ ПОСТРОЕНИИ, И КАЖДАЯ МЕНЯЕТ ОТВЕТ:
  1. ОТСУТСТВИЕ ПОЛЯ - ЭТО ДЕФОЛТ, А НЕ ОТЛИЧИЕ. В кампанийной карточке 190 ключей, в
     классе 239 полей: сорок девять живут дефолтами. Наивное сравнение словарей объявило
     бы их расхождением у той руки, где поле выписано явно.
  2. ПОЛЕ ВНЕ КЛАССА НЕ ВЫБРАСЫВАЕТСЯ. Если карточка несёт ключ, которого в классе нет,
     это либо новое поле, либо мусор; молча потерять его - тот же слепой дифф.
  3. КОНФИГ ЖИВЁТ НЕ В СТУДИЙНОЙ КАРТОЧКЕ. Карточки dispatch_configs несут study/key/
     window/worker_flags/payload и НЕ несут config; конфиг есть у кампанийных карточек
     (kind/config/param_hash/scores). Поэтому манифест - прибор ДО запуска, и его JSON
     ложится рядом с каталогом: он и есть недостающая запись о том, чем руки отличались.

РЕЖИМ. Пункт 4 приёмки требует сначала неделю ПРЕДУПРЕЖДЕНИЙ, потом отказ. По умолчанию
режим warn: расхождение печатается и пишется в журнал срабатываний, код возврата 0.
В режиме refuse то же расхождение даёт код 2. Сколько раз сработал и сколько признано
ложными - печатает --stats, пометить ложное можно --mark-false.

    python -X utf8 scripts/experiment_manifest.py --base BASE --arm ARM --lever ПОЛЯ
    python -X utf8 scripts/experiment_manifest.py --stats
    python -X utf8 scripts/experiment_manifest.py --self-test
"""
import argparse
import dataclasses
import datetime as dt
import fnmatch
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FIRINGS = os.path.join(ROOT, "logs", "manifest_firings.jsonl")

# ПОЛЯ, КОТОРЫЕ ОТЛИЧАЮТСЯ ЗАКОННО И РЫЧАГОМ НЕ ЯВЛЯЮТСЯ. Список короткий НАМЕРЕННО:
# каждый пункт здесь - дыра в проверке, и добавлять сюда можно только то, что не может
# влиять на сравнение. `symbol` - это личность ноги, а не настройка опыта.
ALWAYS_FREE = ("symbol",)


def _fields():
    from python_bridge.config import SupervisorConfig
    return [f.name for f in dataclasses.fields(SupervisorConfig)]


def _defaults():
    """Дефолт каждого поля класса; фабрика вызывается, отсутствие даёт None."""
    from python_bridge.config import SupervisorConfig
    out = {}
    for f in dataclasses.fields(SupervisorConfig):
        if f.default is not dataclasses.MISSING:
            out[f.name] = f.default
        elif f.default_factory is not dataclasses.MISSING:   # noqa: B008
            try:
                out[f.name] = f.default_factory()
            except Exception:                                # noqa: BLE001
                out[f.name] = None
        else:
            out[f.name] = None
    return out


def load_config(src):
    """Конфиг руки: из кампанийной карточки, из json-файла или из готового словаря."""
    if isinstance(src, dict):
        return dict(src)
    p = str(src)
    if not os.path.exists(p):
        raise SystemExit("нет такого источника конфига: %s" % p)
    if p.endswith(".json") and not p.endswith(".card.json"):
        d = json.load(io.open(p, encoding="utf-8"))
        return dict(d.get("config") or d)
    from python_bridge.catalog import cardfile
    d = cardfile.read_json(p)
    cfg = d.get("config")
    if cfg is None:
        raise SystemExit(
            "карточка %s не несёт config (это СТУДИЙНАЯ карточка dispatch_configs; "
            "конфиг есть у кампанийных - kind/config/param_hash)" % os.path.basename(p))
    out = dict(cfg)
    # SYMBOL ЛЕЖИТ НЕ В КОНФИГЕ, А НА ВЕРХНЕМ УРОВНЕ КАРТОЧКИ (store.py:437-452, и
    # он исключён из TUNABLE_FIELDS). Без этой строки манифест сравнивал бы две руки,
    # НЕ ЗАМЕЧАЯ, что они про разные символы: оба конфига дали бы symbol=None.
    if "symbol" not in out and d.get("symbol"):
        out["symbol"] = d["symbol"]
    return out


def normalize(cfg, fields=None, defaults=None):
    """(полный конфиг по всем полям класса, поля ВНЕ класса).

    Отсутствие поля заменяется ДЕФОЛТОМ КЛАССА - см. ловушку 1 в докстроке.
    """
    fields = fields if fields is not None else _fields()
    defaults = defaults if defaults is not None else _defaults()
    full = {name: (cfg[name] if name in cfg else defaults.get(name)) for name in fields}
    extra = {k: v for k, v in cfg.items() if k not in set(fields)}
    return full, extra


def _same(a, b):
    """Равенство значений, терпимое к float-представлению и к None против пустого."""
    if a is None and b is None:
        return True
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) <= 1e-12 * max(1.0, abs(float(a)))
        except (TypeError, ValueError):
            return a == b
    return a == b


def full_diff(cfg_a, cfg_b):
    """ПОЛНЫЙ дифф по всем полям класса плюс поля вне класса у любой из рук."""
    fields, defaults = _fields(), _defaults()
    fa, xa = normalize(cfg_a, fields, defaults)
    fb, xb = normalize(cfg_b, fields, defaults)
    diff = {}
    for name in fields:
        if not _same(fa[name], fb[name]):
            diff[name] = (fa[name], fb[name])
    outside = {}
    for k in sorted(set(xa) | set(xb)):
        va, vb = xa.get(k), xb.get(k)
        if not _same(va, vb):
            outside[k] = (va, vb)
    return diff, outside, (sorted(xa), sorted(xb))


def allowed(name, levers):
    """Поле объявлено рычагом? Шаблоны допускаются: max_spread_pips_*"""
    if name in ALWAYS_FREE:
        return True
    return any(fnmatch.fnmatch(name, pat) for pat in levers)


def task_has_prediction(task, root=ROOT):
    """Есть ли у задачи ЗАПИСАННОЕ предсказание.

    Считается ЛЮБОЕ поле, чьё имя начинается на predict: за одну смену 16.09 их
    завелось пять (predict_ab, predict_holdout, predict_contrib, predict_smaps,
    predict_lotx2), и требовать ровно `predict` значило бы требовать формы, а не сути.
    """
    p = os.path.join(root, "docs", "tasks.yaml")
    try:
        t = io.open(p, encoding="utf-8", newline="").read()
    except OSError:
        return None                      # реестра нет - сказать нечего, а не "нет"
    i = t.find("- id: %s" % task)
    if i < 0:
        return False
    j = t.find("\n  - id: ", i + 10)
    blk = t[i:j if j > 0 else len(t)]
    return bool(re.search(r"^    predict\w*:", blk, re.M))


def core_hash():
    try:
        from python_bridge import provenance
        return str(provenance.core_sha256())[:8]
    except Exception:                                        # noqa: BLE001
        return None


def log_firing(rec, path=FIRINGS):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def read_firings(path=FIRINGS):
    out = []
    if not os.path.exists(path):
        return out
    for ln in io.open(path, encoding="utf-8", errors="replace"):
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def render(man):
    L = ["МАНИФЕСТ ОПЫТА (T-320)",
         "задача: %s | рычаг: %s" % (man.get("task") or "не названа",
                                     ", ".join(man["levers"]) or "НЕ ОБЪЯВЛЕН"),
         ""]
    r = man["recipe"]
    L += ["РЕЦЕПТ:"]
    for k in ("profile", "date_from", "date_to", "deposit", "leverage",
              "spread_pad_pips", "objective", "core_sha256"):
        if r.get(k) is not None:
            L.append("  %-16s %s" % (k, r[k]))
    if man.get("legs"):
        L += ["", "НОГИ (%d): %s" % (len(man["legs"]), ", ".join(man["legs"])),
              "  мера списка: %s" % (man.get("legs_measure") or "НЕ НАЗВАНА")]
    d, outside = man["diff"], man["outside"]
    if not man.get("diff_computed", True):
        L += ["", "ПОЛНЫЙ ДИФФ ПОЛЕЙ: НЕ ПОСЧИТАН (рука задана ключами воркера)."]
    else:
        L += ["", "ПОЛНЫЙ ДИФФ ПОЛЕЙ (из %d полей класса расходятся %d):"
              % (man["n_fields"], len(d))]
        if not d and not outside:
            L.append("  руки совпадают до последнего поля")
    for name in sorted(d):
        a, b = d[name]
        mark = "рычаг" if allowed(name, man["levers"]) else "ВНЕ РЫЧАГА"
        L.append("  %-34s %-18s -> %-18s  %s" % (name, a, b, mark))
    if outside:
        L += ["", "ПОЛЯ ВНЕ КЛАССА (карточка несёт, класс не знает):"]
        for name in sorted(outside):
            a, b = outside[name]
            L.append("  %-34s %-18s -> %-18s  ВНЕ РЫЧАГА" % (name, a, b))
    L += ["", "ВЕРДИКТ: %s" % man["verdict"]]
    for line in man.get("reasons", []):
        L.append("  " + line)
    return "\n".join(L) + "\n"


def build(base, arm, levers, task=None, legs=None, legs_measure=None, recipe=None,
          allow_diff=None, no_prediction=None, root=ROOT):
    """Манифест и вердикт. Возвращает словарь; кода возврата здесь НЕТ намеренно -
    решение о коде принимает вызывающий по режиму (warn или refuse)."""
    cfg_a = load_config(base)
    if arm is None:
        # РУКА ЗАДАНА НЕ КОНФИГОМ, А КЛЮЧАМИ ВОРКЕРА (так устроен kmk_launch: оси
        # сетки едут в командную строку, конфиг руки не существует до запуска).
        # Дифф посчитать НЕЧЕМ, и манифест обязан это СКАЗАТЬ, а не промолчать:
        # молчаливый "ПРИНЯТ" здесь был бы хуже отсутствия манифеста.
        cfg_b, diff, outside, present = None, {}, {}, (sorted(cfg_a), [])
    else:
        cfg_b = load_config(arm)
        diff, outside, present = full_diff(cfg_a, cfg_b)
    rec = dict(recipe or {})
    rec.setdefault("core_sha256", core_hash())
    man = {"task": task, "levers": list(levers), "legs": list(legs or []),
           "diff_computed": cfg_b is not None,
           "legs_measure": legs_measure, "recipe": rec,
           "diff": diff, "outside": outside, "n_fields": len(_fields()),
           "fields_present": {"base": len(present[0]), "arm": len(present[1])},
           "stamped_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    bad = [n for n in diff if not allowed(n, levers)] + sorted(outside)
    reasons = []
    if cfg_b is None:
        reasons.append("ПОЛНЫЙ ДИФФ НЕ ПОСЧИТАН: рука задана ключами воркера, а не "
                       "конфигом. Проверены только рычаг, ноги и предсказание.")
    if not levers:
        reasons.append("РЫЧАГ НЕ ОБЪЯВЛЕН: опыт без названного рычага - не опыт.")
    if bad:
        reasons.append("ОТЛИЧИЯ ВНЕ РЫЧАГА (%d): %s" % (len(bad), ", ".join(bad[:12])))
    if legs and not legs_measure:
        reasons.append("СПИСОК НОГ БЕЗ МЕРЫ: список, выбранный устаревшей мерой, - "
                       "тоже необъявленный рычаг (цена случая T-286, 16.09).")
    if task:
        has = task_has_prediction(task, root=root)
        if has is False:
            reasons.append("У ЗАДАЧИ %s НЕТ ЗАПИСАННОГО ПРЕДСКАЗАНИЯ: прогон без "
                           "предсказания измеряет не рычаг, а впечатление." % task)
        elif has is None:
            reasons.append("РЕЕСТР НЕ ПРОЧИТАН: про предсказание сказать нечего.")
    if allow_diff:
        man["allow_diff_reason"] = allow_diff
        reasons = [x for x in reasons if not x.startswith("ОТЛИЧИЯ ВНЕ РЫЧАГА")]
        reasons.append("КЛАПАН --allow-diff: %s" % allow_diff)
    if no_prediction:
        man["no_prediction_reason"] = no_prediction
        reasons = [x for x in reasons if "ПРЕДСКАЗАНИЯ" not in x]
        reasons.append("КЛАПАН --no-prediction: %s" % no_prediction)
    hard = [x for x in reasons if x.startswith(("ОТЛИЧИЯ ВНЕ РЫЧАГА", "РЫЧАГ НЕ ОБЪЯВЛЕН",
                                                "СПИСОК НОГ БЕЗ МЕРЫ", "У ЗАДАЧИ"))]
    man["reasons"] = reasons
    man["blocking"] = hard
    man["verdict"] = "ПРИНЯТ" if not hard else "ОТКАЗ"
    return man


def apply_overrides(cfg, overrides):
    """База плюс правки руки: 'k=v,k2=v2' или словарь.

    ЗАЧЕМ. Половина драйверов не строит два полных конфига: они берут БАЗОВУЮ карточку
    и накладывают на неё ключи руки (так устроен kmk_launch с --base-card). Без этого
    манифест им не позвать, а именно там он и нужен - рука там задаётся осями сетки.
    Значения приводятся к типу поля класса, иначе строка "0.02" разошлась бы с числом
    0.02 и дала ЛОЖНОЕ отличие.
    """
    if isinstance(overrides, str):
        pairs = [x.split("=", 1) for x in overrides.split(",") if x.strip()]
        overrides = {k.strip(): v.strip() for k, v in pairs}
    defaults = _defaults()
    out = dict(cfg)
    for k, v in (overrides or {}).items():
        ref = cfg.get(k, defaults.get(k))
        if isinstance(v, str) and ref is not None and not isinstance(ref, str):
            try:
                v = type(ref)(v) if not isinstance(ref, bool) else v.lower() in (
                    "1", "true", "да", "yes")
            except (TypeError, ValueError):
                pass
        out[k] = v
    return out


def check_or_die(base, arm, levers, mode="warn", **kw):
    """ОДНА ФУНКЦИЯ ДЛЯ ДРАЙВЕРОВ: манифест, печать, журнал, и отказ по режиму.

    Драйвер зовёт её ПЕРЕД подачей. В режиме refuse несогласованные руки поднимают
    SystemExit(2) - то есть прогон не начинается вовсе, а не выясняется задним числом.
    """
    # КЛЮЧИ ПОМОЩНИКА ОТДЕЛЯЮТСЯ ОТ КЛЮЧЕЙ МАНИФЕСТА: catalog и out адресованы этой
    # функции, а не build, и без разделения вызов падал бы TypeError у КАЖДОГО драйвера.
    catalog = kw.pop("catalog", None)
    out = kw.pop("out", None)
    # ЖУРНАЛ СРАБАТЫВАНИЙ ПОДМЕНЯЕМ: самопроверка не смеет писать в настоящую улику,
    # по которой считается пункт 4 приёмки (сколько раз сработал и сколько ложных).
    firings = kw.pop("firings", None) or FIRINGS
    man = build(base, arm, levers, **kw)
    man["mode"] = mode
    man["catalog"] = catalog
    print(render(man), end="")
    # МАНИФЕСТ ЛОЖИТСЯ В ПОДКАТАЛОГ, А НЕ РЯДОМ С КАРТОЧКАМИ. 17.09 он дважды был
    # прочитан как КАРТОЧКА: читатели берут первый *.json по алфавиту, а
    # "experiment_manifest" сортируется раньше имени карточки. У врача стороны это
    # дало строку нулей в таблице, у тесного тейка - сравнение шести ног с двумя.
    # Чинить каждый читатель отдельно значит ждать третьего случая; манифест уезжает
    # на уровень ниже, и ни один glob по "*.json" в корне каталога его не видит.
    # Улика остаётся рядом с картами, просто в своей папке.
    out = out or (os.path.join(catalog, "_manifest", "experiment_manifest.json")
                  if catalog else None)
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(
            json.dumps(man, ensure_ascii=False, indent=1, default=str))
    if man["blocking"]:
        log_firing({"at": man["stamped_at"], "task": kw.get("task"),
                    "catalog": catalog, "mode": mode,
                    "fields": [n for n in man["diff"] if not allowed(n, man["levers"])]
                              + sorted(man["outside"]),
                    "reasons": man["blocking"], "false": None}, path=firings)
        if mode == "refuse":
            raise SystemExit(2)
    return man


def self_test():
    base = {"symbol": "EURUSD", "grid_step_base_pips_buy": 14,
            "lots_base_buy": 0.01, "lots_base_sell": 0.01}
    same = dict(base)
    man = build(base, same, ["max_spread_pips_*"])
    assert man["verdict"] == "ПРИНЯТ", man["reasons"]
    assert man["diff"] == {}, man["diff"]
    # ОТЛИЧИЕ ВНЕ РЫЧАГА - ОТКАЗ
    other = dict(base, lots_base_buy=0.02)
    man = build(base, other, ["max_spread_pips_*"])
    assert man["verdict"] == "ОТКАЗ" and "lots_base_buy" in man["diff"], man
    # ТО ЖЕ ОТЛИЧИЕ, ОБЪЯВЛЕННОЕ РЫЧАГОМ - ПРИНЯТ
    man = build(base, other, ["lots_base_*"])
    assert man["verdict"] == "ПРИНЯТ", man["reasons"]
    # ЛОВУШКА 1: ОТСУТСТВИЕ ПОЛЯ = ДЕФОЛТ, А НЕ ОТЛИЧИЕ
    d = _defaults()
    name = next(k for k in _fields() if k not in base and d.get(k) is not None)
    explicit = dict(base)
    explicit[name] = d[name]
    man = build(base, explicit, ["*"])
    assert name not in man["diff"], ("дефолт принят за отличие", name, man["diff"])
    # ...но ЯВНО ДРУГОЕ значение того же поля отличием быть обязано
    changed = dict(base)
    changed[name] = (d[name] + 1) if isinstance(d[name], (int, float)) else "иное"
    man = build(base, changed, ["*"])
    assert name in man["diff"], ("отличие от дефолта потеряно", name)
    # ЛОВУШКА 2: ПОЛЕ ВНЕ КЛАССА НЕ ТЕРЯЕТСЯ
    man = build(base, dict(base, поле_которого_нет_в_классе=1), ["*"])
    assert man["outside"] and man["verdict"] == "ОТКАЗ", man
    # symbol отличается ЗАКОННО - это личность ноги, а не настройка
    man = build(base, dict(base, symbol="GBPUSD"), ["*"])
    assert man["verdict"] == "ПРИНЯТ", man["reasons"]
    assert "symbol" in man["diff"], "symbol обязан быть ПОКАЗАН, даже будучи законным"
    # РЫЧАГ НЕ ОБЪЯВЛЕН - отказ даже при совпадающих руках
    man = build(base, dict(base), [])
    assert man["verdict"] == "ОТКАЗ", man["reasons"]
    # СПИСОК НОГ БЕЗ МЕРЫ - отказ; с мерой - принят
    man = build(base, same, ["*"], legs=["EURUSD", "GBPUSD"])
    assert man["verdict"] == "ОТКАЗ" and any("МЕРЫ" in x for x in man["reasons"]), man
    man = build(base, same, ["*"], legs=["EURUSD"], legs_measure="вклад в корзину T-272")
    assert man["verdict"] == "ПРИНЯТ", man["reasons"]
    # КЛАПАН --allow-diff снимает отказ И ТРЕБУЕТ ПРИЧИНУ (она печатается)
    man = build(base, other, ["nothing_*"],
                allow_diff="руки заведомо разные, мерим цену")
    assert man["verdict"] == "ПРИНЯТ" and "allow_diff_reason" in man, man
    assert any("--allow-diff" in x for x in man["reasons"])
    # ПРЕДСКАЗАНИЕ: несуществующая задача - отказ, клапан снимает
    man = build(base, same, ["*"], task="T-999999")
    assert man["verdict"] == "ОТКАЗ" and any("ПРЕДСКАЗАНИ" in x for x in man["reasons"])
    man = build(base, same, ["*"], task="T-999999", no_prediction="разведочный пуск")
    assert man["verdict"] == "ПРИНЯТ", man["reasons"]
    # ПРЕДСКАЗАНИЕ У ЗАДАЧИ: считается любое поле predict*; реестр - во временном корне, а не живой docs/tasks.yaml (audit row 24,
    # 29.09: живая T-320 уедет в журнал при уплотнении, и самопроверка покраснела бы без единой правки кода)
    import tempfile
    _root = tempfile.mkdtemp(prefix="manifest_tasks_")
    os.makedirs(os.path.join(_root, "docs"))
    with io.open(os.path.join(_root, "docs", "tasks.yaml"), "w", encoding="utf-8", newline=chr(10)) as _f:
        _f.write(chr(10).join(["tasks:", "  - id: T-1", "    title: a", "    predict_ab: >", "      ждём минус",
                               "  - id: T-2", "    title: b", ""]))
    assert task_has_prediction("T-1", root=_root) is True
    assert task_has_prediction("T-2", root=_root) is False
    assert task_has_prediction("T-9", root=_root) is False
    assert task_has_prediction("T-1", root=os.path.join(_root, "нет")) is None
    # отчёт печатается и называет число полей класса. Число берётся ИЗ
    # КЛАССА, а не вписывается сюда: 18.09 (T-351) самопроверка покраснела
    # просто оттого, что у SupervisorConfig стало больше полей, и починить
    # её подстановкой нового числа значило бы завести вторую копию правды,
    # которая снова протухнет на следующем поле. Утверждение осталось тем
    # же по смыслу - в отчёте стоит ФАКТИЧЕСКИЙ размер класса.
    txt = render(build(base, other, ["lots_base_*"]))
    n_fields = len(_fields())
    assert "ПОЛНЫЙ ДИФФ ПОЛЕЙ" in txt and str(n_fields) in txt, txt[:400]
    # НАЛОЖЕНИЕ ПРАВОК: строка приводится к типу поля, иначе "0.02" разошлось бы с 0.02
    over = apply_overrides(base, "lots_base_buy=0.02")
    assert over["lots_base_buy"] == 0.02, over["lots_base_buy"]
    man = build(base, over, ["lots_base_buy"])
    assert man["verdict"] == "ПРИНЯТ" and "lots_base_buy" in man["diff"], man
    # и ЛОЖНОГО отличия от типа не возникает
    same_str = apply_overrides(base, "lots_base_buy=0.01")
    assert build(base, same_str, ["*"])["diff"] == {}, build(base, same_str, ["*"])["diff"]
    # РУКА БЕЗ КОНФИГА: дифф не считается, и об этом СКАЗАНО, а не промолчано
    man = build(base, None, ["lots_base_*"], legs=["EURUSD"], legs_measure="вклад")
    assert man["diff_computed"] is False, man
    assert any("НЕ ПОСЧИТАН" in x for x in man["reasons"]), man["reasons"]
    assert man["verdict"] == "ПРИНЯТ", man["reasons"]
    assert "НЕ ПОСЧИТАН" in render(man)
    # ...но правила, которые ТАМ проверяемы, продолжают работать
    man = build(base, None, ["lots_base_*"], legs=["EURUSD"])
    assert man["verdict"] == "ОТКАЗ", man["reasons"]
    # ПОМОЩНИК ДЛЯ ДРАЙВЕРОВ: ключи catalog/out адресованы ему, а не build.
    # Без разделения вызов падал TypeError у каждого драйвера - поймано на t328.
    import tempfile
    d = tempfile.mkdtemp()
    jr = os.path.join(d, "firings.jsonl")
    real_before = len(read_firings())
    m = check_or_die(base, dict(base, lots_base_buy=0.02), ["lots_base_*"],
                     mode="warn", task=None, catalog=d, legs=["EURUSD"],
                     legs_measure="проверка", firings=jr)
    assert m["verdict"] == "ПРИНЯТ", m["reasons"]
    # МАНИФЕСТ В ПОДКАТАЛОГЕ, И ЭТО ПРОВЕРЯЕТСЯ ИМЕННО ТАК: в корне каталога его
    # быть НЕ должно - иначе читатели карточек снова примут его за карточку.
    assert os.path.exists(os.path.join(d, "_manifest", "experiment_manifest.json")),         "манифест не лёг в подкаталог"
    assert not os.path.exists(os.path.join(d, "experiment_manifest.json")),         "манифест лежит в корне каталога - там его прочитают как карточку"
    # в режиме refuse несогласованные руки ОСТАНАВЛИВАЮТ прогон
    try:
        check_or_die(base, dict(base, lots_base_buy=0.02), ["nothing_*"],
                     mode="refuse", catalog=d, firings=jr)
        raise AssertionError("refuse не остановил прогон")
    except SystemExit as e:
        assert e.code == 2, e.code
    assert len(read_firings(jr)) == 1, ("своё срабатывание не записано", read_firings(jr))
    assert len(read_firings()) == real_before, (
        "самопроверка написала в НАСТОЯЩИЙ журнал - по нему считается пункт 4 приёмки")
    print("самопроверка experiment_manifest: OK")
    return 0


def _calls_dispatch(txt: str, name: str = "dispatch_configs") -> bool:
    """ЗОВЁТ ЛИ ФАЙЛ ПОДАЧУ - РАЗБОРОМ СИНТАКСИСА, А НЕ ПОИСКОМ ПО ТЕКСТУ.

    17.09, три обхода подряд у текстового поиска: сначала имя ловилось в КОММЕНТАРИИ
    (приборы-аудиторы описывают подачу в своём docstring), потом в СТРОКОВОЙ КОНСТАНТЕ
    ("dispatch_configs(" как образец для поиска), потом внутри синтетического драйвера
    в САМОПРОВЕРКЕ. Каждый раз измеритель завышал долг, то есть врал НЕ в свою пользу -
    но врал. Текст не отличает код от разговора о коде; дерево разбора отличает.

    Падение разбора (файл с чужим синтаксисом) - не повод соврать "не зовёт": тогда
    ответ берётся текстом, и это честнее молчаливого ноля.
    """
    import ast
    try:
        tree = ast.parse(txt)
    except Exception:                                          # noqa: BLE001
        return name + "(" in chr(10).join(
            ln.split("#", 1)[0] for ln in txt.split(chr(10)))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id == name:
                return True
            if isinstance(f, ast.Attribute) and f.attr == name:
                return True
    return False


def coverage(root=ROOT, days=30):
    """Кто подаёт опыты на счёт и кто из них зовёт манифест - ЗАМЕРОМ, а не на память.

    Пункт 4 приёмки T-320 упирается в слово "покрытие", а покрытие до 17.09 называлось
    на глаз ("три вызова из восемнадцати с чем-то"). Здесь оно считается: драйвером
    считается файл scripts/*.py, который зовёт dispatch_configs, а живым - тот, что
    правился за последние `days` дней. Мёртвые драйверы (xau_*, разовые свипы старых
    эпох) покрытия не требуют, и мешать их с живыми - значит красить задачу в красный
    навсегда.
    """
    import subprocess
    out = {"wired": [], "live": [], "stale": []}
    for p in sorted(glob.glob(os.path.join(root, "scripts", "*.py"))):
        try:
            txt = io.open(p, encoding="utf-8").read()
        except Exception:                                      # noqa: BLE001
            continue
        name = os.path.basename(p)
        if name == os.path.basename(__file__):
            continue
        wired = "check_or_die" in txt
        # ДРАЙВЕРОМ СЧИТАЕТСЯ И ТОТ, КТО ПОДАЁТ ДРУГИМ ПУТЁМ. 17.09: config_ab зовёт
        # манифест, но не зовёт dispatch_configs, и измеритель его не видел - то есть
        # ЗАНИЖАЛ покрытие в свою пользу. Прибор, который врёт в свою пользу, хуже
        # отсутствующего: по нему считается пункт приёмки.
        # УПОМИНАНИЕ В КОММЕНТАРИИ - НЕ ПОДАЧА (17.09). Приборы-аудиторы про мир
        # издержек и про местный полк называют dispatch_configs в своём описании, и
        # измеритель записал их в драйверы, то есть ЗАВЫСИЛ долг. Тот же класс ловушки,
        # что подстрока "ratio" внутри слова "duration": поиск по тексту без разбора
        # кода и комментария. Код без комментариев - строки, из которых вырезано всё
        # после решётки.
        if not _calls_dispatch(txt) and not wired:
            continue
        if wired:
            out["wired"].append(name)
            continue
        age = None
        try:
            r = subprocess.run(["git", "log", "-1", "--format=%ct", "--", p],
                               cwd=root, capture_output=True, text=True, timeout=30)
            if (r.stdout or "").strip():
                age = (dt.datetime.now(dt.timezone.utc).timestamp()
                       - float(r.stdout.strip())) / 86400.0
        except Exception:                                      # noqa: BLE001
            age = None
        (out["live"] if (age is not None and age <= days) else out["stale"]).append(
            (name, round(age, 1) if age is not None else -1.0))
    return out


def render_coverage(c):
    n = len(c["wired"]) + len(c["live"]) + len(c["stale"])
    L = ["ПОКРЫТИЕ МАНИФЕСТА (T-320 п.4): кто подаёт опыты и кто зовёт манифест",
         "драйверов с dispatch_configs: %d; с манифестом: %d; живых без манифеста: %d"
         % (n, len(c["wired"]), len(c["live"])),
         "",
         "С МАНИФЕСТОМ: " + (", ".join(c["wired"]) or "никто"),
         "",
         "ЖИВЫЕ БЕЗ МАНИФЕСТА (правились за 30 дней) - это и есть остаток работы:"]
    for nm, age in sorted(c["live"], key=lambda x: x[1]):
        L.append("  %-34s правился %.0f дней назад" % (nm, age))
    if not c["live"]:
        L.append("  никого")
    L += ["", "СТАРЫЕ БЕЗ МАНИФЕСТА (%d) покрытия не требуют: %s"
          % (len(c["stale"]), ", ".join(nm for nm, _ in c["stale"][:8])
             + (" ..." if len(c["stale"]) > 8 else ""))]
    return chr(10).join(L) + chr(10)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", help="базовая рука: кампанийная карточка или json-конфиг")
    ap.add_argument("--arm", help="сравниваемая рука")
    ap.add_argument("--override", default="", help="правки руки поверх базы: k=v,k2=v2 "
                    "(для драйверов, которые задают руку ключами, а не вторым конфигом)")
    ap.add_argument("--lever", default="", help="поля, которым ПОЗВОЛЕНО отличаться; "
                    "через запятую, допускаются шаблоны: max_spread_pips_*")
    ap.add_argument("--task", default="", help="задача реестра; без предсказания отказ")
    ap.add_argument("--legs", default="", help="список ног опыта через запятую")
    ap.add_argument("--legs-measure", default="", help="мера, по которой составлен список")
    ap.add_argument("--profile", default="")
    ap.add_argument("--from", dest="date_from", default="")
    ap.add_argument("--to", dest="date_to", default="")
    ap.add_argument("--deposit", default="")
    ap.add_argument("--leverage", default="")
    ap.add_argument("--spread-pad", default="")
    ap.add_argument("--objective", default="")
    ap.add_argument("--catalog", default="", help="каталог опыта: манифест ляжет туда")
    ap.add_argument("--out", default="")
    ap.add_argument("--mode", default="warn", choices=("warn", "refuse"))
    ap.add_argument("--allow-diff", default="", help="клапан: причина ОБЯЗАТЕЛЬНА")
    ap.add_argument("--no-prediction", default="", help="клапан: причина ОБЯЗАТЕЛЬНА")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--coverage", action="store_true",
                    help="кто подаёт опыты и кто зовёт манифест (пункт 4 приёмки T-320)")
    ap.add_argument("--mark-false", nargs=2, metavar=("N", "ПРИЧИНА"),
                    help="пометить N-е срабатывание ложным")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.coverage:
        print(render_coverage(coverage()), end="")
        return 0
    if a.stats:
        rows = read_firings()
        false = [r for r in rows if r.get("false")]
        print("СРАБАТЫВАНИЙ МАНИФЕСТА: %d, из них признано ложными: %d" %
              (len(rows), len(false)))
        for i, r in enumerate(rows):
            print("  %3d  %s  %-10s %-8s %s%s" % (
                i, r.get("at", "?")[:16], r.get("task") or "-", r.get("mode"),
                ", ".join(r.get("fields", []))[:60],
                ("   ЛОЖНОЕ: " + r["false"]) if r.get("false") else ""))
        return 0
    if a.mark_false:
        rows = read_firings()
        n = int(a.mark_false[0])
        if not (0 <= n < len(rows)):
            print("нет срабатывания номер %d (всего %d)" % (n, len(rows)))
            return 1
        rows[n]["false"] = a.mark_false[1]
        with io.open(FIRINGS, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print("срабатывание %d помечено ложным: %s" % (n, a.mark_false[1]))
        return 0
    if not a.base:
        ap.error("нужен --base (плюс --arm или --override, если рука задана конфигом); "
                 "ещё есть --self-test и --stats")
    recipe = {"profile": a.profile or None, "date_from": a.date_from or None,
              "date_to": a.date_to or None, "deposit": a.deposit or None,
              "leverage": a.leverage or None,
              "spread_pad_pips": a.spread_pad or None, "objective": a.objective or None}
    arm_cfg = (apply_overrides(load_config(a.base), a.override) if a.override
               else (a.arm if a.arm else None))
    man = build(a.base, arm_cfg,
                [x.strip() for x in a.lever.split(",") if x.strip()],
                task=a.task or None,
                legs=[x.strip().upper() for x in a.legs.split(",") if x.strip()],
                legs_measure=a.legs_measure or None, recipe=recipe,
                allow_diff=a.allow_diff or None, no_prediction=a.no_prediction or None)
    man["mode"] = a.mode
    txt = render(man)
    print(txt, end="")
    out = a.out or (os.path.join(a.catalog, "experiment_manifest.json")
                    if a.catalog else "")
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        io.open(out, "w", encoding="utf-8", newline="\n").write(
            json.dumps(man, ensure_ascii=False, indent=1, default=str))
        print("[T-320] манифест:", out)
    if man["blocking"]:
        log_firing({"at": man["stamped_at"], "task": a.task or None,
                    "catalog": a.catalog or None, "mode": a.mode,
                    "fields": [n for n in man["diff"] if not allowed(n, man["levers"])]
                              + sorted(man["outside"]),
                    "reasons": man["blocking"], "false": None})
        if a.mode == "refuse":
            print("ОТКАЗ (код 2): руки отличаются не только объявленным рычагом.")
            return 2
        print("РЕЖИМ ПРЕДУПРЕЖДЕНИЯ: в режиме refuse это был бы ОТКАЗ. "
              "Срабатывание записано, счёт печатает --stats.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
