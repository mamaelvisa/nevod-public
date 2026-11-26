# -*- coding: utf-8 -*-
"""Реестр отстранённых символов: «личное дело» пары вместо памяти агента.

ЗАЧЕМ (решение оператора 11.09.2026 по CADJPY). Вывод «эта пара нам не подходит»
живёт ровно до конца сессии, если он записан прозой: следующая кампания берёт
список ног из паспорта или из каталога и тихо возвращает отстранённую пару
обратно. Поэтому запрет - файл (docs/symbol_bans.yaml) с датой, задачей и
ЧИСЛАМИ, а исполняется он в узком месте: `champions.effective()` - через него
ногу резолвят все драйверы кампаний.

КЛАПАН ИМЕННОЙ. NEVOD_ALLOW_BANNED=CADJPY снимает запрет для одной пары,
NEVOD_ALLOW_BANNED=1 - для всех; в обоих случаях в журнал уходит предупреждение.
Именной клапан выбран нарочно: «=1 на всякий случай» в чьём-нибудь окружении
незаметно отменил бы весь реестр.

ПОЧЕМУ НЕ ПРОСТО УБРАТЬ ИЗ СПИСКА НОГ. Списков много - паспорт, планка, каталоги
run_catalog, аргументы --symbols у полудюжины драйверов. Вычеркнуть символ из
каждого невозможно проверить; отказ в одной точке резолва - можно.

    python -X utf8 scripts/symbol_bans.py            # показать реестр
    python -X utf8 scripts/symbol_bans.py --check    # проверка реестра (preflight)
    python -X utf8 scripts/symbol_bans.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(ROOT, "docs", "symbol_bans.yaml")
ENV_VALVE = "NEVOD_ALLOW_BANNED"

_CACHE = {}


def load(path: str = None) -> dict:
    """{symbol: {since, task, why, who}} - реестр, прочитанный один раз."""
    path = path or REGISTRY
    key = os.path.abspath(path)
    if key in _CACHE:
        return _CACHE[key]
    out = {}
    if os.path.exists(path):
        import yaml
        with io.open(path, encoding="utf-8") as f:
            doc = yaml.safe_load(f) or {}
        for row in (doc.get("bans") or []):
            sym = str(row.get("symbol") or "").upper().strip()
            if sym:
                # YAML отдаёт 2026-09-11 как datetime.date - приводим к строке здесь,
                # иначе каждый читатель реестра городит своё приведение.
                out[sym] = {k: ("" if row.get(k) is None else str(row.get(k)))
                            for k in ("since", "task", "why", "who")}
    _CACHE[key] = out
    return out


def allowed_by_env(symbol: str, env: dict = None) -> bool:
    """Снят ли запрет клапаном окружения - именно для этой пары."""
    env = os.environ if env is None else env
    raw = str(env.get(ENV_VALVE) or "").strip()
    if not raw:
        return False
    if raw in ("1", "all", "ALL", "*"):
        return True
    return symbol.upper() in [x.strip().upper() for x in raw.replace(";", ",").split(",")]


def is_banned(symbol: str, path: str = None) -> bool:
    return str(symbol or "").upper() in load(path)


def reason(symbol: str, path: str = None) -> str:
    row = load(path).get(str(symbol or "").upper()) or {}
    why = " ".join(str(row.get("why") or "").split())
    tail = " (задача %s, с %s)" % (row.get("task") or "?", row.get("since") or "?")
    return (why[:400] + tail) if why else ("отстранён" + tail)


def check_allowed(symbol: str, path: str = None, log=None) -> None:
    """Пропустить или упасть. Клапан пропускает, но говорит об этом вслух."""
    sym = str(symbol or "").upper()
    if not is_banned(sym, path):
        return
    if allowed_by_env(sym):
        (log or (lambda m: print(m, file=sys.stderr)))(
            "ВНИМАНИЕ: %s отстранён, но пропущен клапаном %s. Причина отстранения: %s"
            % (sym, ENV_VALVE, reason(sym, path)))
        return
    raise SymbolBanned("%s ОТСТРАНЁН от кампаний: %s. Осознанно - %s=%s"
                       % (sym, reason(sym, path), ENV_VALVE, sym))


def filter_symbols(symbols, path: str = None) -> tuple:
    """(оставленные, [(символ, причина), ...]) - для драйверов со списком ног."""
    keep, dropped = [], []
    for s in symbols:
        sym = str(s).upper().strip()
        if is_banned(sym, path) and not allowed_by_env(sym):
            dropped.append((sym, reason(sym, path)))
        elif sym:
            keep.append(sym)
    return keep, dropped


class SymbolBanned(RuntimeError):
    """Кампания попросила отстранённую пару."""


def check_registry(path: str = None) -> list:
    """Претензии к самому реестру: без чисел и задачи запись не считается делом."""
    path = path or REGISTRY
    problems = []
    if not os.path.exists(path):
        return ["реестра нет: %s" % os.path.relpath(path, ROOT)]
    rows = load(path)
    if not rows:
        return problems
    for sym, row in sorted(rows.items()):
        if not re.fullmatch(r"[A-Z]{6}|XAU[A-Z]{3}|[A-Z]{3}[A-Z]{3}", sym):
            problems.append("%s: имя не похоже на символ" % sym)
        why = str(row.get("why") or "")
        if len(why.strip()) < 40:
            problems.append("%s: причина короче сорока букв - это мнение, а не дело" % sym)
        if not re.search(r"[0-9]", why):
            problems.append("%s: в причине нет ни одного числа" % sym)
        if not str(row.get("task") or "").strip():
            problems.append("%s: не назван владелец вопроса (task)" % sym)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.get("since") or "")):
            problems.append("%s: дата решения не в виде ГГГГ-ММ-ДД" % sym)
    return problems


def render(path: str = None) -> str:
    rows = load(path)
    if not rows:
        return "реестр пуст: отстранённых символов нет" + chr(10)
    L = ["ОТСТРАНЁННЫЕ СИМВОЛЫ (%d): вход в кампании закрыт" % len(rows), ""]
    for sym, row in sorted(rows.items()):
        L.append("%-8s с %s, задача %s" % (sym, row.get("since") or "?",
                                           row.get("task") or "?"))
        line = "   "
        for word in " ".join(str(row.get("why") or "").split()).split(" "):
            if len(line) + 1 + len(word) > 92:
                L.append(line)
                line = "   "
            line += " " + word
        if line.strip():
            L.append(line)
        L.append("")
    L.append("клапан: %s=%s (именной) или =1 на все" % (ENV_VALVE, sorted(rows)[0]))
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp()
    p = os.path.join(d, "bans.yaml")
    io.open(p, "w", encoding="utf-8", newline=chr(10)).write(
        "bans:" + chr(10) +
        "  - symbol: CADJPY" + chr(10) +
        "    since: 2026-09-11" + chr(10) +
        "    task: T-269" + chr(10) +
        "    why: индекс хвоста 1.41 против медианы 3.03, пик кошелька 3437 её" + chr(10))
    assert is_banned("cadjpy", p) and not is_banned("EURUSD", p)
    # ОТКАЗ - ЭТО ОТКАЗ, а не предупреждение
    try:
        check_allowed("CADJPY", p, log=lambda m: None)
        raise AssertionError("отстранённая пара обязана останавливать кампанию")
    except SymbolBanned as e:
        assert "1.41" in str(e), e
    check_allowed("EURUSD", p)
    # КЛАПАН ИМЕННОЙ: чужое имя не открывает
    said = []
    os.environ[ENV_VALVE] = "EURUSD"
    try:
        check_allowed("CADJPY", p, log=said.append)
        raise AssertionError("клапан на другую пару не должен открывать эту")
    except SymbolBanned:
        pass
    os.environ[ENV_VALVE] = "cadjpy"
    check_allowed("CADJPY", p, log=said.append)
    assert said and "ВНИМАНИЕ" in said[0], said
    os.environ[ENV_VALVE] = "1"
    check_allowed("CADJPY", p, log=said.append)
    del os.environ[ENV_VALVE]
    keep, dropped = filter_symbols(["EURUSD", "cadjpy", "AUDCAD"], p)
    assert keep == ["EURUSD", "AUDCAD"] and dropped[0][0] == "CADJPY", (keep, dropped)
    assert check_registry(p) == [], check_registry(p)
    # РЕЕСТР БЕЗ ЧИСЕЛ И ЗАДАЧИ - НЕ ДЕЛО, А МНЕНИЕ
    p2 = os.path.join(d, "bad.yaml")
    io.open(p2, "w", encoding="utf-8", newline=chr(10)).write(
        "bans:" + chr(10) + "  - symbol: EURUSD" + chr(10) +
        "    since: вчера" + chr(10) + "    why: не нравится" + chr(10))
    bad = check_registry(p2)
    assert len(bad) >= 3, bad
    # НАСТОЯЩИЙ РЕЕСТР ПРОЕКТА ОБЯЗАН БЫТЬ ЧИСТЫМ
    assert check_registry() == [], check_registry()
    assert "CADJPY" in render()
    print("самопроверка symbol_bans: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="проверить реестр (preflight)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.check:
        problems = check_registry()
        if problems:
            print("РЕЕСТР ОТСТРАНЁННЫХ: СБОЙ")
            for x in problems:
                print("   ", x)
            return 1
        print("реестр отстранённых: OK (%d записей)" % len(load()))
        return 0
    print(render(), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
