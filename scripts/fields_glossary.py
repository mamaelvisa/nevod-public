# -*- coding: utf-8 -*-
"""СЛОВАРЬ ПОЛЕЙ И МЕТРИК: какое поле как зовётся в каждом из трёх словарей.

ЗАЧЕМ (T-321, цена измерена 16.09 дежурной сессией - три ложных ответа за смену).
Ошибка живёт НЕ ВНУТРИ одного словаря, а на стыке трёх: настройки советника ->
поле конфига -> метрика карточки.

  * ЛОЖНЫЙ НОЛЬ НА 6 615 КАРТОЧКАХ. Совпадение геометрии живого бота искали по полю
    `grid_step_base_buy` - такого поля НЕТ ВОВСЕ, оно зовётся `grid_step_base_pips_buy`.
    Ответ "ноль совпадений" чуть не был записан как "карточки не существует". Молчаливый
    ноль - худший из возможных ответов, потому что выглядит как измерение.
  * АДРЕСА ПЕРЕХОДА ВЫВОДИЛИСЬ ПЕРЕБОРОМ: grid_value живёт в конфиге как grid_add_pips,
    multi_lots_level1 - как mult_start. По именам их не найти.
  * net_profit против net_profit_liquidation - величина, которую даже objective зовёт не
    той: на первой же карточке +393.39 против -175.56, разный ЗНАК.

ЧТО ДЕЛАЕТ ЭТОТ ПРИБОР:

    --check    краснеет на поле, которое драйверы ЧИТАЮТ, а описания у него нет нигде;
               и на строку словаря, под которой нет поля (ловит опечатку в самом словаре);
    --about X  печатает канонический адрес имени во всех трёх словарях и строку смысла;
               НЕСУЩЕСТВУЮЩЕЕ имя получает "такого поля нет, похожие: ..." - никогда
               молчаливый ноль;
    --render   пишет docs/FIELDS.md;
    --self-test

ОТКУДА БЕРЁТСЯ ОПИСАНИЕ, и почему источников два. Комментарий в python_bridge/config.py
берётся АВТОМАТИЧЕСКИ: он уже написан, и дублировать его руками значит завести вторую
правду. Рукописный слой лежит в docs/fields.yaml - ВНЕ python_bridge, чтобы словарь
можно было править при живых воркерах, - и он перебивает комментарий, когда тот врёт
или молчит. Ловушки и синонимы живут только там: кода, который бы их знал, нет.

    python -X utf8 scripts/fields_glossary.py --about grid_step_base_buy
    python -X utf8 scripts/fields_glossary.py --check --strict
"""
# book:ok - the glossary DESCRIBES the money fields (meaning, unit, traps); it prints no table of money, so no cost book applies
import argparse
import difflib
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "docs", "fields.yaml")
RENDER = os.path.join(ROOT, "docs", "FIELDS.md")


def config_fields() -> dict:
    """{имя поля: {"тип", "умолчание", "комментарий"}} из python_bridge/config.py.

    Комментарий берётся со строки поля или со строки НАД ним - обе формы в файле есть.
    """
    sys.path.insert(0, ROOT)
    from python_bridge.config import SupervisorConfig
    src = io.open(os.path.join(ROOT, "python_bridge", "config.py"),
                  encoding="utf-8").read().split(chr(10))
    out = {}
    for name, f in SupervisorConfig.__dataclass_fields__.items():
        note, section = "", ""
        for i, ln in enumerate(src):
            if re.match(r"\s{4}%s\s*:" % re.escape(name), ln):
                tail = ln.split("#", 1)[1].strip() if "#" in ln.split(":", 1)[-1] else ""
                # КОММЕНТАРИЙ НАД ПОЛЕМ БЕРЁТСЯ БЛОКОМ, А НЕ ПОСЛЕДНЕЙ СТРОКОЙ. Иначе
                # у многострочного пояснения в словарь попадает его ХВОСТ: первая же
                # проба дала смысл "сторону отдельно." - обрывок придаточного.
                block = []
                j = i - 1
                while j >= 0 and src[j].strip().startswith("#"):
                    block.append(src[j].strip().lstrip("#").strip())
                    j -= 1
                above = " ".join(reversed(block)).strip()
                # РАЗДЕЛ - НЕ ОПИСАНИЕ ПОЛЯ. Блок комментариев над полем в config.py почти
                # всегда накрывает ЦЕЛУЮ группу полей ("Ladder geometry ... ФИН-БЕЗОПАСНОСТЬ
                # ..."), и приписывать его одному полю значит выдать контекст за смысл.
                # Смыслом считается только комментарий НА СТРОКЕ поля; раздел показывается
                # рядом и в покрытие НЕ идёт.
                note, section = tail, above
                break
        out[name] = {"тип": str(getattr(f, "type", "")), "комментарий": note,
                     "раздел": section}
    return out


#: the metrics part of the check turns HARD (a read metric without a description reddens preflight) once the
#: dictionary covers every metric the scripts read - the same soft-then-hard path the fields took (T-321)
METRICS_HARD = True                  # 28.09: 40 of 40 read metrics described


def card_metrics() -> list:
    """Имена метрик из ЖИВОЙ карточки, а не из памяти: карточка и есть третий словарь.

    ПОЧИНЕНО 28.09 (T-321 п.1, вторая половина): функция спрашивала test_runs[0]["metrics"], а в
    карточках этого проекта метрики лежат ПРЯМО в прогоне (плоско) - и возвращала пустой список на
    всех карточках. Молчаливый ноль, тот самый, против которого прибор заведён. Старый вложенный вид
    и payload.metrics читаются по-прежнему. Нет run_catalog (свежий worktree) - пустой список, и
    метрическая часть проверки тогда молчит, а не краснеет."""
    import json as _json
    cache = os.path.join(ROOT, "logs", "fields_card_metrics.json")
    try:
        c = _json.load(io.open(cache, encoding="utf-8"))
        if os.path.getmtime(c["path"]) == c["mtime"]:
            return list(c["names"])
    except Exception:                                          # noqa: BLE001
        pass
    from python_bridge.catalog import cardfile
    # a KNOWN card first: the champions' registry names real cards, and one card answers. The globbing
    # fallback walks names in order, never sizes: the smallest files of a catalog are side lists (28.09)
    cands = []
    try:
        for ch in _json.load(io.open(os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json"),
                                     encoding="utf-8")):
            cands += sorted(glob.glob(os.path.join(ROOT, "run_catalog", ch["catalog"], "*%s*" % ch["run_id"][:8])))
    except Exception:                                          # noqa: BLE001
        pass
    for pat in (None, "run_catalog/T215_PASSPORT_*/*.json*"):
        pool = cands if pat is None else sorted(glob.glob(os.path.join(ROOT, pat)))
        for p in [q for q in pool if "manifest" not in q][:40]:
            try:
                d = cardfile.read_json(p) or {}
            except Exception:                                  # noqa: BLE001
                continue
            if not isinstance(d, dict):                        # side files of a catalog are lists
                continue
            tr = (d.get("test_runs") or [{}])[0] or {}
            if not isinstance(tr, dict):
                continue
            m = (tr.get("metrics") or (d.get("payload") or {}).get("metrics") or
                 (tr if "net_profit_liquidation" in tr else {}))
            if m:
                try:
                    io.open(cache, "w", encoding="utf-8").write(_json.dumps(
                        {"path": p, "mtime": os.path.getmtime(p), "names": sorted(m)}))
                except OSError:
                    pass
                return sorted(m)
    return []


def metric_readers(names: list, root: str = ROOT) -> dict:
    """{метрика: [скрипты]} - по имени В КАВЫЧКАХ: у метрик короткие общие имена (engine, period,
    deposit), и голая подстрока засчитала бы любое слово в тексте."""
    quoted = re.compile(r"[\"']([A-Za-z_][A-Za-z0-9_]*)[\"']")
    want = set(names)
    out = {}
    # ONE pass per file collecting every quoted identifier - not one pass per name: 72 names over ~750
    # scripts cost 8 s per commit gate as separate searches (28.09)
    for p in sorted(glob.glob(os.path.join(root, "scripts", "*.py"))):
        try:
            toks = set(quoted.findall(io.open(p, encoding="utf-8").read())) & want
        except Exception:                                      # noqa: BLE001
            continue
        for name in toks:
            out.setdefault(name, []).append(os.path.basename(p))
    return out


def hand_source(path: str = SOURCE) -> dict:
    """Рукописный слой. Пустой файл - не ошибка: словарь наполняется постепенно."""
    if not os.path.exists(path):
        return {"поля": {}, "несуществующие": {}, "метрики": {}}
    import yaml
    d = yaml.safe_load(io.open(path, encoding="utf-8")) or {}
    for k in ("поля", "несуществующие", "метрики"):
        d.setdefault(k, {})
    return d


def readers(root: str = ROOT) -> dict:
    """{поле: [драйверы, которые его упоминают]} - чтобы краснеть только за живое."""
    texts = {}
    for p in glob.glob(os.path.join(root, "scripts", "*.py")):
        try:
            texts[os.path.basename(p)] = io.open(p, encoding="utf-8").read()
        except Exception:                                      # noqa: BLE001
            continue
    out = {}
    for name in config_fields():
        hits = sorted(n for n, t in texts.items() if name in t)
        if hits:
            out[name] = hits
    return out


def bridge() -> dict:
    """{поле конфига: {"движок": ..., "советник": ...}} - МОСТ ТРЁХ СЛОВАРЕЙ ИЗ КОДА.

    Обе половины моста уже написаны и живут в python_bridge/config.py явными словарями:
    PER_SIDE_STATIC_FIELDS (базовое имя конфига -> поле EngineSettings) и
    PER_SIDE_EA_INPUTS (то же базовое имя -> input советника). Переписывать их сюда
    руками значило бы завести вторую правду - ровно ту болезнь, из-за которой в проекте
    уже был инцидент с двумя копиями карты имён (config.py, 11.07). Поэтому читаются
    они, а не память.

    Имя поля собирается как f"{база}_buy" / f"{база}_sell" - так их и строит сам конфиг.
    """
    sys.path.insert(0, ROOT)
    from python_bridge import config as C
    static = getattr(C, "PER_SIDE_STATIC_FIELDS", {}) or {}
    ea = getattr(C, "PER_SIDE_EA_INPUTS", {}) or {}
    out = {}
    for base, eng in static.items():
        for side in ("buy", "sell"):
            out["%s_%s" % (base, side)] = {
                "движок": eng,
                "советник": (("S_" if side == "sell" else "B_") + ea[base]) if base in ea else "",
            }
    for base, name in ea.items():
        for side in ("buy", "sell"):
            k = "%s_%s" % (base, side)
            out.setdefault(k, {"движок": "", "советник": ("S_" if side == "sell" else "B_") + name})
    return out


EA_TABLE = os.path.join(ROOT, "knowledge", "setka_v154_param_table.txt")
_EA_CACHE = {}


def ea_help(ea_name: str) -> str:
    """Описание входа СОВЕТНИКА его собственными словами - из таблицы параметров v1.54.

    ЗАЧЕМ ЭТОТ ИСТОЧНИК (T-321). Смысл поля писать по имени - это сочинять; смысл поля
    уже написан, только в другом словаре. Таблица параметров советника лежит в
    knowledge/ с 16.07 и не входила ни в один список чтения - словарь однажды был и был
    потерян. Здесь он подключается как ИСТОЧНИК, а не переписывается.

    ЛОВУШКА САМОЙ ТАБЛИЦЫ: в ней есть и дамп настроек (X=значение подряд), и проза. Имя
    встречается в обоих, и первое совпадение часто попадает в дамп. Поэтому берётся то
    совпадение, за которым идёт ПРОЗА - хотя бы сорок кириллических букв до следующего
    имени со знаком равенства.
    """
    if not ea_name:
        return ""
    if not _EA_CACHE:
        try:
            src = io.open(EA_TABLE, encoding="utf-8-sig", errors="replace").read()
        except Exception:                                      # noqa: BLE001
            _EA_CACHE["flat"] = ""
        else:
            _EA_CACHE["flat"] = re.sub(r"\s+", " ", src)
    flat = _EA_CACHE.get("flat") or ""
    if not flat:
        return ""
    best = ""
    for m in re.finditer(re.escape(ea_name) + r"\s*=\s*\S{0,12}\s*(.{0,400})", flat):
        tail = m.group(1)
        cut = re.split(r"[A-ZА-Я][A-Za-zА-Яа-я_0-9]{2,}\s*=", tail)[0].strip()
        cyr = len(re.findall(r"[А-Яа-я]", cut))
        if cyr >= 40 and len(cut) > len(best):
            best = cut
    return best[:300]


def twin(name: str) -> str:
    """Имя поля-БЛИЗНЕЦА по стороне: ..._buy <-> ..._sell. Пустая строка, если пары нет."""
    if name.endswith("_buy"):
        return name[:-4] + "_sell"
    if name.endswith("_sell"):
        return name[:-5] + "_buy"
    return ""


def merged(root: str = ROOT, path: str = SOURCE) -> dict:
    """Склейка трёх источников: код, рукописный слой, читатели.

    НАСЛЕДОВАНИЕ БЛИЗНЕЦА - не догадка, а устройство конфига: пара ..._buy/..._sell это
    ОДИН параметр на две стороны, и комментарий в коде почти всегда стоит только у одного
    из двоих (у 45 имён из 239 есть такая пара). Наследованное описание помечено
    источником "близнец", чтобы читатель видел, что строку писали не про эту сторону.
    """
    fields = config_fields()
    hand = hand_source(path)
    who = readers(root)
    out = {}
    for name, meta in fields.items():
        h = (hand["поля"].get(name) or {})
        tw = twin(name)
        tw_note = (fields.get(tw) or {}).get("комментарий", "") if tw else ""
        section = meta.get("раздел", "")
        tw_hand = ((hand["поля"].get(tw) or {}).get("смысл", "") if tw else "")
        inherited = tw_hand or tw_note
        br = bridge().get(name) or {}
        ea = ea_help(br.get("советник", "")) if br.get("советник") else ""
        # ТАБЛИЦА СОВЕТНИКА ОПИСЫВАЕТ ПРОЗОЙ ОДНУ СТОРОНУ, А ВТОРУЮ ПЕРЕЧИСЛЯЕТ ДАМПОМ.
        # Поэтому у B_-имени прозы часто нет вовсе, хотя параметр тот же самый. Падаем
        # на имя другой стороны и помечаем это прямо в тексте: читатель должен видеть,
        # что строку писали про соседнюю сторону.
        if not ea and br.get("советник"):
            other = br["советник"]
            other = ("S_" + other[2:]) if other.startswith("B_") else (
                ("B_" + other[2:]) if other.startswith("S_") else "")
            alt = ea_help(other) if other else ""
            if alt:
                ea = "(описание советника дано для %s, параметр тот же) %s" % (other, alt)
        out[name] = {
            "смысл": h.get("смысл") or meta["комментарий"] or inherited or ea or "",
            "откуда": ("словарь" if h.get("смысл") else
                       ("код" if meta["комментарий"] else
                        ("близнец" if inherited else
                         ("советник" if ea else "нет")))),
            "единица": h.get("единица", ""),
            "сторона": h.get("сторона", "") or ("buy" if name.endswith("_buy") else
                                                "sell" if name.endswith("_sell") else ""),
            "близнец": tw if tw in fields else "",
            "раздел": section,
            "синонимы": list(h.get("синонимы") or []),
            "переход": dict(bridge().get(name) or {}, **(h.get("переход") or {})),
            "ловушка": h.get("ловушка", ""),
            "читают": who.get(name, []),
        }
    return out


def check(root: str = ROOT, path: str = SOURCE, metrics: list = None) -> dict:
    """ДВА УТВЕРЖДЕНИЯ, и второе важнее: у читаемого поля есть описание, И в словаре нет
    строки, под которой нет поля. Второе ловит опечатку в самом словаре - ровно то, на
    чём сгорел `grid_step_base_buy`. Те же два утверждения про МЕТРИКИ карточки (с 28.09):
    мягко, пока METRICS_HARD выключен; metrics - имена для самопроверки вместо живой карточки."""
    m = merged(root, path)
    hand = hand_source(path)
    fields = set(m)
    read_no_desc = sorted(n for n, v in m.items() if v["читают"] and not v["смысл"])
    ghost = sorted(n for n in hand["поля"] if n not in fields)
    named_ghost = sorted(hand["несуществующие"])
    names = card_metrics() if metrics is None else list(metrics)
    mread = metric_readers(names, root) if names else {}
    described = {n for n, v in (hand["метрики"] or {}).items() if (v or {}).get("смысл")}
    m_no_desc = sorted(n for n in mread if n not in described)
    m_ghost = sorted(n for n in (hand["метрики"] or {}) if names and n not in names)
    ok = not read_no_desc and not ghost
    if METRICS_HARD and names:
        # a dictionary line whose metric this card lacks is only REPORTED: writers differ (the fixed pass has
        # ledger_mode, a campaign has worker_flags), so a ghost here is not a typo by construction
        ok = ok and not m_no_desc
    return {"полей": len(fields), "читаемых": sum(1 for v in m.values() if v["читают"]),
            "с описанием": sum(1 for v in m.values() if v["смысл"]),
            "читаемых без описания": read_no_desc,
            "строк словаря без поля": ghost,
            "объявленных несуществующих": named_ghost,
            "метрик": len(names), "метрик читают": len(mread),
            "метрик описано": len(described & set(names)) if names else len(described),
            "метрик читаемых без описания": m_no_desc,
            "строк словаря без метрики": m_ghost,
            "ok": ok}


def about(name: str, root: str = ROOT, path: str = SOURCE) -> str:
    """АДРЕС ИМЕНИ ВО ВСЕХ ТРЁХ СЛОВАРЯХ. Незнакомое имя получает похожие, а не ноль."""
    m = merged(root, path)
    hand = hand_source(path)
    key = name.strip()
    # 1) прямое поле
    if key in m:
        v = m[key]
        L = ["ПОЛЕ КОНФИГА: %s" % key,
             "  смысл:    %s" % (v["смысл"] or "НЕ ОПИСАНО"),
             "  источник: %s" % v["откуда"]]
        if v["единица"]:
            L.append("  единица:  %s" % v["единица"])
        if v["сторона"]:
            L.append("  сторона:  %s" % v["сторона"])
        if v.get("близнец"):
            L.append("  близнец:  %s" % v["близнец"])
        if v["синонимы"]:
            L.append("  синонимы: %s" % ", ".join(v["синонимы"]))
        for k, val in (v["переход"] or {}).items():
            L.append("  %-9s %s" % (k + ":", val))
        if v.get("раздел"):
            L.append("  раздел:   %s" % v["раздел"][:140])
        if v["ловушка"]:
            L.append("  ЛОВУШКА:  %s" % v["ловушка"])
        L.append("  читают:   %s" % (", ".join(v["читают"][:6]) or "никто"))
        return chr(10).join(L) + chr(10)
    # 2) объявленное НЕСУЩЕСТВУЮЩЕЕ имя - главный случай, ради которого прибор написан
    if key in hand["несуществующие"]:
        g = hand["несуществующие"][key] or {}
        return (chr(10).join([
            "ТАКОГО ПОЛЯ НЕТ: %s" % key,
            "  вместо него: %s" % g.get("вместо", "?"),
            "  почему:      %s" % g.get("почему", ""),
            "  ЭТО НЕ ОПЕЧАТКА ЧИТАТЕЛЯ, А ИЗВЕСТНАЯ ЛОВУШКА: поиск по такому имени даёт",
            "  молчаливый ноль, который выглядит как измерение."]) + chr(10))
    # 3) синоним
    for n, v in m.items():
        if key in (v["синонимы"] or []):
            return "СИНОНИМ: %s -> %s%s%s" % (key, n, chr(10), about(n, root, path))
    if key in (hand["метрики"] or {}):
        v = hand["метрики"][key] or {}
        L = ["МЕТРИКА КАРТОЧКИ: %s" % key, "  смысл:   %s" % v.get("смысл", "")]
        if v.get("ловушка"):
            L.append("  ЛОВУШКА: %s" % v["ловушка"])
        return chr(10).join(L) + chr(10)
    # 4) НИКОГДА НЕ МОЛЧАЛИВЫЙ НОЛЬ
    pool = list(m) + list(hand["несуществующие"]) + list(hand["метрики"] or {})
    near = difflib.get_close_matches(key, pool, n=6, cutoff=0.5)
    if not near:
        near = sorted(n for n in pool if key.lower() in n.lower())[:6]
    return (chr(10).join([
        "ТАКОГО ПОЛЯ НЕТ: %s" % key,
        "  похожие: %s" % (", ".join(near) or "ничего похожего не нашлось"),
        "  ЧИТАТЬ ТАК: поиск по несуществующему имени вернул бы ноль совпадений, и этот",
        "  ноль неотличим от настоящего измерения. Именно так 16.09 шесть тысяч карточек",
        "  чуть не были объявлены несуществующими."]) + chr(10))


def render(root: str = ROOT, path: str = SOURCE) -> str:
    """table:ok - справочник имён, а не сравнение двух рук прогона."""
    m = merged(root, path)
    hand = hand_source(path)
    c = check(root, path)
    L = ["# FIELDS - словарь полей и метрик (РЕНДЕР, не править руками)",
         "",
         "Источник: `docs/fields.yaml` плюс комментарии `python_bridge/config.py`.",
         "Проверяет `scripts/fields_glossary.py --check`, зовёт preflight.",
         "",
         "полей %d, из них читают драйверы %d, с описанием %d"
         % (c["полей"], c["читаемых"], c["с описанием"]),
         "",
         "## Ловушки имён (искать здесь ПЕРЕД тем, как поверить нулю)",
         ""]
    for n, g in sorted((hand["несуществующие"] or {}).items()):
        L.append("* **%s** - такого поля нет, оно зовётся `%s`. %s"
                 % (n, (g or {}).get("вместо", "?"), (g or {}).get("почему", "")))
    L += ["", "## Поля, которые читают драйверы", "",
          "| поле | смысл | единица | ловушка |", "|---|---|---|---|"]
    for n, v in sorted(m.items()):
        if not v["читают"]:
            continue
        L.append("| `%s` | %s | %s | %s |" % (
            n, (v["смысл"] or "НЕ ОПИСАНО").replace("|", "/")[:110],
            v["единица"], (v["ловушка"] or "").replace("|", "/")[:80]))
    L += ["", "## Метрики карточки", "", "| метрика | смысл | ловушка |", "|---|---|---|"]
    for n, v in sorted((hand["метрики"] or {}).items()):
        L.append("| `%s` | %s | %s |" % (n, (v or {}).get("смысл", ""),
                                         (v or {}).get("ловушка", "")))
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    import yaml
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "fields.yaml")
        io.open(p, "w", encoding="utf-8").write(yaml.safe_dump({
            "поля": {"spread_pad_pips": {"смысл": "пад книги", "единица": "пипс",
                                         "синонимы": ["пад"]},
                     "нет_такого_поля_вовсе": {"смысл": "опечатка в самом словаре"}},
            "несуществующие": {"grid_step_base_buy": {
                "вместо": "grid_step_base_pips_buy", "почему": "имя без pips"}},
            "метрики": {"net_profit": {"смысл": "только закрытые корзины",
                                       "ловушка": "не та величина"}},
        }, allow_unicode=True))
        c = check(path=p, metrics=[])                 # metrics=[]: no live card is read, no cache is written (audit row 20)
        assert "нет_такого_поля_вовсе" in c["строк словаря без поля"], c
        assert not c["ok"], c
        # ГЛАВНЫЙ СЛУЧАЙ: несуществующее имя НЕ молчит
        t = about("grid_step_base_buy", path=p)
        assert "ТАКОГО ПОЛЯ НЕТ" in t and "grid_step_base_pips_buy" in t, t
        # СИНОНИМ ВЕДЁТ К КАНОНИЧЕСКОМУ ИМЕНИ
        assert "СИНОНИМ" in about("пад", path=p), about("пад", path=p)
        # НЕЗНАКОМОЕ ИМЯ ПОЛУЧАЕТ ПОХОЖИЕ, А НЕ НОЛЬ
        t2 = about("spred_pad_pips", path=p)
        assert "похожие" in t2 and "spread_pad_pips" in t2, t2
        # РУКОПИСНЫЙ СЛОЙ ПЕРЕБИВАЕТ КОММЕНТАРИЙ КОДА
        m = merged(path=p)
        assert m["spread_pad_pips"]["откуда"] == "словарь", m["spread_pad_pips"]
        assert "РЕНДЕР" in render(path=p)
        # МЕТРИКИ (28.09): читаемая скриптами и не описанная - в долг; описанная - нет; метрика словаря,
        # которой нет в карточке, - строка без метрики; пустой список имён (нет карточек) - молчание
        ghost_metric = "no_such_" + "metric_anywhere"          # built, so this file does not "read" it
        cm = check(path=p, metrics=["net_profit", "trades", ghost_metric])
        assert "trades" in cm["метрик читаемых без описания"], cm
        assert "net_profit" not in cm["метрик читаемых без описания"], cm
        assert ghost_metric not in cm["метрик читаемых без описания"], cm
        cm2 = check(path=p, metrics=["trades"])
        assert cm2["строк словаря без метрики"] == ["net_profit"], cm2
        cm3 = check(path=p, metrics=[])
        assert cm3["строк словаря без метрики"] == [] and cm3["метрик читаемых без описания"] == [], cm3
        # голая подстрока не засчитывается: слово в тексте - не чтение метрики
        part = "dep" + "os"                                     # a piece of a read name, never quoted whole
        assert "deposit" in metric_readers(["deposit"]) and not metric_readers([part])
    print("самопроверка fields_glossary: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--strict", action="store_true", help="долг это код возврата 1")
    ap.add_argument("--about", default="")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.about:
        print(about(a.about), end="")
        return 0
    if a.render:
        txt = render()
        io.open(RENDER, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("записан", os.path.relpath(RENDER, ROOT), "-", len(txt), "байт")
        return 0
    c = check()
    if not a.quiet or not c["ok"]:
        print("СЛОВАРЬ ПОЛЕЙ: всего %d, читают драйверы %d, с описанием %d"
              % (c["полей"], c["читаемых"], c["с описанием"]))
        if c["читаемых без описания"]:
            print("  ЧИТАЮТ, НО НЕ ОПИСАНО (%d): %s"
                  % (len(c["читаемых без описания"]),
                     ", ".join(c["читаемых без описания"][:12])
                     + (" ..." if len(c["читаемых без описания"]) > 12 else "")))
        if c["строк словаря без поля"]:
            print("  СТРОКА СЛОВАРЯ БЕЗ ПОЛЯ (%d): %s"
                  % (len(c["строк словаря без поля"]),
                     ", ".join(c["строк словаря без поля"])))
        print("  объявленных ловушек имени: %d" % len(c["объявленных несуществующих"]))
        if c["метрик"]:
            print("МЕТРИКИ КАРТОЧКИ: всего %d, читают скрипты %d, описано %d%s" % (
                c["метрик"], c["метрик читают"], c["метрик описано"],
                "" if METRICS_HARD else " (проверка мягкая, METRICS_HARD выключен)"))
            if c["метрик читаемых без описания"]:
                print("  ЧИТАЮТ, НО НЕ ОПИСАНО (%d): %s" % (
                    len(c["метрик читаемых без описания"]), ", ".join(c["метрик читаемых без описания"][:15])
                    + (" ..." if len(c["метрик читаемых без описания"]) > 15 else "")))
            if c["строк словаря без метрики"]:
                print("  СТРОКА СЛОВАРЯ БЕЗ МЕТРИКИ (%d): %s" % (
                    len(c["строк словаря без метрики"]), ", ".join(c["строк словаря без метрики"])))
    return 1 if (a.strict and not c["ok"]) else 0


if __name__ == "__main__":
    sys.exit(main())
