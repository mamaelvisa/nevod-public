# -*- coding: utf-8 -*-
"""В КАКОМ МИРЕ ИЗДЕРЖЕК СЧИТАЕТ ДРАЙВЕР - и сказал ли он это вслух.

ЗАЧЕМ. 17.09.2026 в 05:20 свип выключения стороны строил конфиг из карточки паспортной
кампании, у которой spread_pad_pips = 0, а сравнивался с профильной карточкой, которая
спред платит. Вопрос "помогает ли выключение" незаметно подменялся вопросом "помогает ли
бесплатная лента". Перепрогон перевернул три вердикта из одиннадцати, один - с победы в
74% в проигрыш. Вывод к тому моменту уже был написан и отправлен оператору.

ВТОРОЙ СЛУЧАЙ В ТОТ ЖЕ ДЕНЬ ОКАЗАЛСЯ НЕ ТЕМ, ЧЕМ Я ЕГО НАЗВАЛ, и это стоит здесь, потому
что прибор не должен цитировать ошибку своего автора как улику. В 22:00 я увидел, что
драйвер новых ног подаёт семейный конфиг с падом 0.0, и объявил, что семь кандидатов в
книгу судились без слиппеджа. Проверка премисы это отменила: паспорт выдаётся судьёй на
ЛАБОРАТОРНОЙ ленте, карточки ВСЕХ действующих чемпионов тоже несут пад 0.0, а критерии
паспорта структурные, не денежные. Новичков судили ровно теми же воротами. Успел я при
этом сделать ОБРАТНУЮ несправедливость - положил пад новичкам и никому больше - и откатил.

Форма ошибки, ради которой прибор написан: КОНФИГ ПРИШЁЛ ИЗ ИСТОЧНИКА С
ДРУГИМ МИРОМ ИЗДЕРЖЕК, и нигде в драйвере не было строки, которая бы об этом спросила.
Поэтому правило такое же, как у ранжирования: драйвер, который ПОДАЁТ конфиги на прогон,
обязан либо класть пад книги явно (pad_of / spread_pad_pips), либо объявить КЛАПАНОМ,
почему мир издержек здесь другой.

ЧЕГО ЭТО ПРАВИЛО НЕ ЗНАЧИТ, И ЭТО ПОПРАВКА К ЕГО ЖЕ ПЕРВОЙ РЕДАКЦИИ (17.09, через час
после написания). "Всякая подача обязана нести пад книги" - слишком сильно и само по
себе создаёт несправедливость. ПАСПОРТ выдаётся судьёй на ЛАБОРАТОРНОЙ ленте, и
карточки ВСЕХ действующих чемпионов несут пад 0.0: критерии паспорта структурные -
окно, встреча с монстром, обе ноги, отсутствие мёртвой стороны, - а не денежные. Новичок,
которому в конфиг положили пад, судился бы СТРОЖЕ всех, кто уже в книге. Я успел сделать
ровно это и откатил.
Значит вопрос не "есть ли пад", а "СРАВНИВАЮТСЯ ЛИ ДЕНЬГИ ИЗ РАЗНЫХ МИРОВ". Клапан с
причиной "карточка идёт на паспортный суд, а он для всех лабораторный" - настоящая
причина, а не отговорка.

КЛАПАН - комментарий `pad:ok` С ПРИЧИНОЙ где угодно в файле. Причины бывают настоящие:
"конфиг берётся из профильной карточки, пад в ней уже есть", "золото снято с корпуса",
"опыт про детерминизм, а не про деньги". Клапан без причины - молчание, а не объяснение.

ЖИВЫЕ И СТАРЫЕ РАЗДЕЛЕНЫ, как в покрытии манифеста: долгом считается драйвер, правленный
за последние 30 дней. Старый драйвер, который никто не трогает, чинить незачем - но он
виден в списке, чтобы его не приняли за проверенный.

    python -X utf8 scripts/cost_world_audit.py
    python -X utf8 scripts/cost_world_audit.py --strict     # живой долг это код 1
    python -X utf8 scripts/cost_world_audit.py --self-test
"""
import argparse
import glob
import io
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: по чему узнаётся подача конфигов на прогон
DISPATCH = "dispatch_configs("

#: по чему узнаётся, что драйвер думал про мир издержек. book_pad и champion_config -
#: КАНОНИЧЕСКИЕ источники с 17.09 (t215_realmoney), pad_of - прежний путь врача стороны
PAD_MARKS = ("pad_of(", "book_pad(", "champion_config(", "spread_pad_pips", "pad_pips")

#: клапан
VALVE = "pad:ok"

#: сколько дней считать драйвер живым
LIVE_DAYS = 30


def _code_lines(text: str) -> list:
    """Строки БЕЗ комментариев: упоминание подачи в комментарии подачей не является -
    иначе прибор считал бы долгом собственное описание (поймано на себе же)."""
    out = []
    for ln in text.split(chr(10)):
        s = ln.split("#", 1)[0]
        out.append(s)
    return out


def dispatches(text: str) -> bool:
    """ЗОВЁТ ЛИ ФАЙЛ ПОДАЧУ - РАЗБОРОМ СИНТАКСИСА, А НЕ ПОИСКОМ ПО ТЕКСТУ.

    17.09, три обхода подряд у текстового поиска в соседнем приборе: имя ловилось в
    КОММЕНТАРИИ, потом в СТРОКОВОЙ КОНСТАНТЕ, потом внутри синтетического драйвера в
    самопроверке. Текст не отличает код от разговора о коде; дерево разбора отличает.
    Падение разбора - не повод соврать "не зовёт": тогда ответ берётся текстом.
    """
    import ast
    try:
        tree = ast.parse(text)
    except Exception:                                          # noqa: BLE001
        return any(DISPATCH in ln for ln in _code_lines(text))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id == "dispatch_configs":
                return True
            if isinstance(f, ast.Attribute) and f.attr == "dispatch_configs":
                return True
    return False


def pads(text: str) -> bool:
    """Думал ли драйвер про мир издержек. ИМЯ СЧИТАЕТСЯ ТОЛЬКО ЧУЖОЕ.

    ВТОРОЙ РАЗ ЗА ВЕЧЕР ОДИН И ТОТ ЖЕ КЛАСС (17.09): подстрока в роли грамматики. Сначала
    "duration" содержала "ratio" и аудит отбора объявлял долгом сортировку дыр в тиках.
    Теперь t266_symmetry и t252_warm_cold объявляют СВОИ функции с именем champion_config,
    которые пада не кладут вовсе, - и по голому имени оба оказались "чистыми". Ложное
    "чисто" хуже ложной тревоги: тревогу разбирают, а чистоту принимают на веру.
    ПОЭТОМУ: если файл ОПРЕДЕЛЯЕТ функцию с таким именем, голое имя не считается -
    нужен вызов через модуль (rm.champion_config), то есть заведомо чужая реализация.
    """
    lines = _code_lines(text)
    for m in PAD_MARKS:
        name = m[:-1] if m.endswith("(") else m
        own = any(("def %s(" % name) in ln for ln in lines)
        needle = ("." + m) if (own and m.endswith("(")) else m
        if any(needle in ln for ln in lines):
            return True
    return False


def valve(text: str) -> str:
    for ln in text.split(chr(10)):
        if VALVE in ln:
            why = ln.split(VALVE, 1)[1].strip(" :-#")
            return why or "БЕЗ ПРИЧИНЫ"
    return ""


#: ONE git walk for every file's last commit time (T-326, 28.09): the audit used to spawn `git log -1`
#: per dispatching driver - 46 processes, most of its 13.3 s on a commit that touched scripts/
_GIT_TS: dict = {}


def _git_ages(root: str = ROOT) -> dict:
    """{repo-relative path: unix time of its last commit}, from a single `git log --name-only`."""
    if _GIT_TS:
        return _GIT_TS
    try:
        from gitenv import clean_env               # cloud audit of the self-tests (29.09, row 23)
        out = subprocess.run(["git", "log", "--format=@%ct", "--name-only", "--", "scripts"],
                             cwd=root, capture_output=True, text=True, timeout=120, env=clean_env()).stdout or ""
    except Exception:                                          # noqa: BLE001
        return _GIT_TS
    ts = 0
    for ln in out.splitlines():
        ln = ln.strip()
        if ln.startswith("@"):
            try:
                ts = int(ln[1:])
            except ValueError:
                ts = 0
        elif ln and ts and ln not in _GIT_TS:
            _GIT_TS[ln] = ts                                   # newest first: the first sighting wins
    return _GIT_TS


def age_days(path: str) -> float:
    """Возраст правки в днях. Спрашивается у git, а не у файловой системы: свежая
    выкачка репозитория делает все файлы сегодняшними, и тогда старьё поехало бы в
    живые (ровно эта ловушка уже была в покрытии манифеста)."""
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    ts = _git_ages().get(rel)
    if ts:
        return (time.time() - ts) / 86400.0
    try:
        from gitenv import clean_env
        out = subprocess.run(["git", "log", "-1", "--format=%ct", "--", path],
                             cwd=ROOT, capture_output=True, text=True, timeout=30, env=clean_env())
        ts = int((out.stdout or "0").strip() or 0)
        if ts:
            return (time.time() - ts) / 86400.0
    except Exception:                                          # noqa: BLE001
        pass
    try:
        return (time.time() - os.path.getmtime(path)) / 86400.0
    except Exception:                                          # noqa: BLE001
        return 999.0


#: per-file parse cache keyed by (mtime_ns, size): the AST walk of ~700 scripts is the other half of the
#: audit's cost, and a commit changes a handful of them (T-326, 28.09)
CACHE = os.path.join(ROOT, "logs", "cost_world_audit.cache.json")


def _load_cache() -> dict:
    try:
        import json
        with io.open(CACHE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                          # noqa: BLE001
        return {}


def _save_cache(c: dict) -> None:
    try:
        import json
        tmp = CACHE + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(c, f)
        os.replace(tmp, CACHE)
    except Exception:                                          # noqa: BLE001
        pass


def audit(root: str = ROOT, pattern: str = "scripts/*.py", live_days: float = LIVE_DAYS,
          use_cache: bool = True) -> list:
    rows = []
    me = os.path.basename(__file__)
    cache = _load_cache() if use_cache and root == ROOT else {}
    fresh = {}
    for p in sorted(glob.glob(os.path.join(root, pattern))):
        name = os.path.basename(p)
        if name == me:
            continue
        try:
            st_ = os.stat(p)
        except OSError:
            continue
        key = "%d:%d" % (st_.st_mtime_ns, st_.st_size)
        hit = cache.get(name)
        if hit and hit.get("key") == key:
            d, why, has = hit["d"], hit["why"], hit["pad"]
        else:
            try:
                text = io.open(p, encoding="utf-8").read()
            except Exception:                                  # noqa: BLE001
                continue
            d = dispatches(text)
            why, has = (valve(text), pads(text)) if d else ("", False)
        fresh[name] = {"key": key, "d": d, "why": why, "pad": has}
        if not d:
            continue
        age = age_days(p)
        rows.append({"file": "scripts/" + name, "pad": has, "valve": why,
                     "age": round(age, 1), "live": age <= live_days,
                     "ok": bool(has or (why and why != "БЕЗ ПРИЧИНЫ"))})
    if use_cache and root == ROOT:
        _save_cache(fresh)
    return rows


def render(rows: list) -> str:
    """table:ok - перечень драйверов и их состояние, а не сравнение двух рук прогона."""
    live_bad = [r for r in rows if r["live"] and not r["ok"]]
    old_bad = [r for r in rows if not r["live"] and not r["ok"]]
    L = ["МИР ИЗДЕРЖЕК У ДРАЙВЕРОВ ПОДАЧИ: кто кладёт пад книги и кто объяснил, почему нет",
         "драйверов подачи %d; с падом или клапаном %d; ЖИВЫХ долгов %d; старых %d"
         % (len(rows), len(rows) - len(live_bad) - len(old_bad), len(live_bad), len(old_bad)),
         ""]
    for r in live_bad:
        L.append("  ДОЛГ   %-34s правлен %5.1f дн назад" % (r["file"], r["age"]))
    if not live_bad:
        L.append("  живых долгов нет")
    if old_bad:
        L += ["", "  СТАРЫЕ (не трогали больше %d дней, чинить незачем, но и "
              "проверенными не считать):" % LIVE_DAYS]
        L.append("  " + ", ".join(os.path.basename(r["file"]) for r in old_bad))
    L += ["",
          "ЛЕКАРСТВО ОДНО ИЗ ДВУХ. Либо класть пад книги в конфиг явно - book_pad(символ,",
          "профиль) или champion_config(символ), - либо поставить клапан `pad:ok` С ПРИЧИНОЙ,",
          "если мир издержек здесь другой намеренно. Настоящие причины: карточка идёт на",
          "ПАСПОРТНЫЙ суд, а он для всех лабораторный; конфиг уже несёт пад профильной",
          "карточки; опыт про детерминизм, а не про деньги; символ снят с корпуса.",
          "Клапан без причины не считается: это молчание, а не объяснение.",
          "",
          "ВОПРОС НЕ В ТОМ, ЕСТЬ ЛИ ПАД, А В ТОМ, СРАВНИВАЮТСЯ ЛИ ДЕНЬГИ ИЗ РАЗНЫХ МИРОВ.",
          "",
          "ЦЕНА ВОПРОСА НАЗВАНА ЗАМЕРОМ: 17.09 пад не доехал до свипа выключения стороны,",
          "и перепрогон в платном мире перевернул три вердикта из одиннадцати - один с",
          "победы в 74% в проигрыш. Это 125 заданий фермы, потраченных на то, чтобы",
          "узнать, в каком мире считались уже отправленные оператору числа."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "scripts")
        os.makedirs(d)
        w = lambda n, s: io.open(os.path.join(d, n), "w", encoding="utf-8").write(s)
        # ДОЛГ: подаёт и про пад не думает
        w("a_driver.py", "res = dispatch_configs('x', jobs, sym, a, b, fl, cat)" + chr(10))
        # НЕ ДОЛГ: кладёт пад
        w("b_driver.py", "cfg['spread_pad_pips'] = pad_of(sym, prof)" + chr(10)
          + "dispatch_configs('x', {n: cfg}, sym, a, b, fl, cat)" + chr(10))
        # НЕ ДОЛГ: берёт конфиг канонической дорогой, где пад уже внутри
        w("f_driver.py", "cfg = rm.champion_config(sym, prof)" + chr(10)
          + "dispatch_configs('x', {n: cfg}, sym, a, b, fl, cat)" + chr(10))
        # НЕ ДОЛГ: клапан с причиной
        w("c_driver.py", "# pad:ok - опыт про детерминизм фермы, деньги не судятся" + chr(10)
          + "dispatch_configs('x', jobs, sym, a, b, fl, cat)" + chr(10))
        # КЛАПАН БЕЗ ПРИЧИНЫ - ЭТО ДОЛГ
        w("d_driver.py", "# pad:ok" + chr(10)
          + "dispatch_configs('x', jobs, sym, a, b, fl, cat)" + chr(10))
        # НЕ ЛОВИТСЯ: подача упомянута только в комментарии ИЛИ лежит строкой
        w("e_driver.py", "# этот прибор ищет dispatch_configs( в чужих файлах" + chr(10)
          + "DISPATCH = 'dispatch_configs('" + chr(10)
          + "SAMPLE = 'res = dispatch_configs(x, jobs)'" + chr(10))
        # ДОЛГ: СВОЯ функция с каноническим именем пада не кладёт - голое имя не в счёт
        w("g_driver.py", "def champion_config(sym):" + chr(10)
          + "    return read_card(sym)" + chr(10)
          + "cfg = champion_config(sym)" + chr(10)
          + "dispatch_configs('x', {n: cfg}, sym, a, b, fl, cat)" + chr(10))
        rows = audit(root=tmp, live_days=99999)
        by = {r["file"]: r for r in rows}
        assert "scripts/e_driver.py" not in by, "упоминание в комментарии - не подача"
        assert not by["scripts/a_driver.py"]["ok"], by["scripts/a_driver.py"]
        assert by["scripts/b_driver.py"]["ok"], by["scripts/b_driver.py"]
        assert by["scripts/c_driver.py"]["ok"], by["scripts/c_driver.py"]
        assert not by["scripts/d_driver.py"]["ok"], "клапан без причины не считается"
        txt = render(rows)
        assert by["scripts/f_driver.py"]["ok"], by["scripts/f_driver.py"]
        assert not by["scripts/g_driver.py"]["ok"], "своя champion_config не считается"
        assert "ЖИВЫХ долгов 3" in txt, txt
        # СТАРОЕ НЕ СЧИТАЕТСЯ ЖИВЫМ ДОЛГОМ
        rows_old = audit(root=tmp, live_days=-1)
        assert all(not r["live"] for r in rows_old), rows_old
        assert "живых долгов нет" in render(rows_old), render(rows_old)
    print("самопроверка cost_world_audit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true", help="печатать только при долгах")
    ap.add_argument("--strict", action="store_true", help="живой долг это код возврата 1")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = audit()
    bad = [r for r in rows if r["live"] and not r["ok"]]
    if not a.quiet or bad:
        print(render(rows), end="")
    return 1 if (bad and a.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
