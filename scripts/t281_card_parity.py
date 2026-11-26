# -*- coding: utf-8 -*-
"""Слепок ВСЕХ посчитанных карточек: снять до правки, сверить после.

ЗАЧЕМ (требование оператора 12.09: «добавь тест детерминизма старого воркера с новым по
ВСЕМ результатам тестирования»). Порог приёмки T-281 стоял «карточка бит в бит на трёх
окнах разных ног» - это выборка, а у нас на диске лежит корпус в тысячи посчитанных
окон. Оптимизация памяти обязана быть невидимой в числах, и проверять это надо на всём,
что есть, а не на том, что удобно.

СВЕРКА ДВУХСЛОЙНАЯ, и порядок слоёв не косметика (урок T-241, 07.09): сперва
совпадение ВХОДА, потом ВЫХОДА. Если у карточки изменился вход - другое число тиков,
другой sha ленты, другое окно, другие флаги воркера - то совпадение или расхождение
ВЫХОДА не значит ничего, и говорить о детерминизме нельзя. Именно так выглядит ловушка
«совпадающее число прочитано как тот же вход».

ЧТО НЕ ВХОДИТ В СЛЕПОК и почему: *_seconds и peak_memory_mb - это замеры машины, они
обязаны меняться (ради их изменения правка и делается); provenance несёт отметки хоста
и времени. Всё остальное payload - результат, и он обязан быть неподвижен.

    python -X utf8 scripts/t281_card_parity.py --freeze     # снять слепок ДО правки
    python -X utf8 scripts/t281_card_parity.py --check      # сверить ПОСЛЕ
    python -X utf8 scripts/t281_card_parity.py --self-test
"""
import argparse
import glob
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BASELINE = os.path.join(ROOT, "docs", "reports", "T281_card_parity_baseline.json")
#: замеры машины: им ПОЛОЖЕНО меняться, они не результат
VOLATILE = ("fetch_seconds", "engine_seconds", "report_seconds", "total_seconds",
            "peak_memory_mb", "private_mb", "provenance")
#: вход: пока он не совпал, о выходе говорить нельзя (T-241)
#: spread_pad_pips - ВХОД, а не результат (T-285, доделано 13.09). Пока поле
#: лежало в слое выхода, две карточки AUDCAD M24, пересчитанные сразу после
#: появления поля, отчитались как ПРОВАЛ ДЕТЕРМИНИЗМА при доходе 3237.88 ->
#: 3237.88 и 2333 -> 2333 циклов: сдвинулась схема, а не число. Ровно тот
#: класс, ради которого слой входа и заведён.
INPUT_KEYS = ("symbol", "date_from", "date_to", "tick_count", "tick_cache_sha256",
              "spread_pad_pips")


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=repr)


def _sha(obj) -> str:
    return hashlib.sha256(_canon(obj).encode("utf-8")).hexdigest()[:16]


def fingerprint(card: dict) -> dict:
    """Слепок одной карточки: вход отдельно, выход отдельно, плюс числа для глаза."""
    pl = card.get("payload") or {}
    inp = {k: pl.get(k) for k in INPUT_KEYS}
    inp["worker_flags"] = card.get("worker_flags")
    out = {k: v for k, v in pl.items() if k not in VOLATILE and k not in INPUT_KEYS}
    m = pl.get("metrics") or {}
    return {"input_sha": _sha(inp), "output_sha": _sha(out),
            "ticks": pl.get("tick_count"),
            "cycles": len(pl.get("cycles") or []),
            "net": m.get("net_profit_liquidation") or m.get("net_profit")}


def scan(patterns: list) -> dict:
    """{относительный путь: слепок} по всем карточкам, что нашлись."""
    from python_bridge.catalog import cardfile
    out = {}
    for pat in patterns:
        for p in sorted(glob.glob(os.path.join(ROOT, pat))):
            try:
                card = cardfile.read_json(p)
            except Exception:                                  # noqa: BLE001
                continue
            key = os.path.relpath(p, ROOT).replace(os.sep, "/")
            key = key[:-3] if key.endswith(".gz") else key     # .json и .json.gz - одно
            out[key] = fingerprint(card)
    return out


def compare(base: dict, now: dict) -> dict:
    """Расхождения по слоям. Порядок ответа: сперва вход, потом выход."""
    gone = sorted(set(base) - set(now))
    fresh = sorted(set(now) - set(base))
    input_moved, output_moved, same = [], [], 0
    for k in sorted(set(base) & set(now)):
        b, n = base[k], now[k]
        if b["input_sha"] != n["input_sha"]:
            input_moved.append((k, b, n))
        elif b["output_sha"] != n["output_sha"]:
            output_moved.append((k, b, n))
        else:
            same += 1
    return {"same": same, "input_moved": input_moved, "output_moved": output_moved,
            "gone": gone, "fresh": fresh}


def render(res: dict, total_base: int) -> str:
    L = ["СВЕРКА КАРТОЧЕК ДО И ПОСЛЕ ПРАВКИ (T-281)",
         "в слепке было: %d, совпало бит в бит: %d, вход сдвинулся: %d, "
         "ВЫХОД сдвинулся: %d, исчезло: %d, новых: %d"
         % (total_base, res["same"], len(res["input_moved"]), len(res["output_moved"]),
            len(res["gone"]), len(res["fresh"])), ""]
    if res["input_moved"]:
        L += ["ВХОД СДВИНУЛСЯ - о выходе этих карточек говорить нельзя, сперва разобрать вход:"]
        for k, b, n in res["input_moved"][:12]:
            L.append("  %s: тиков %s -> %s, циклов %s -> %s"
                     % (k, b["ticks"], n["ticks"], b["cycles"], n["cycles"]))
        if len(res["input_moved"]) > 12:
            L.append("  ... и ещё %d" % (len(res["input_moved"]) - 12))
        L.append("")
    if res["output_moved"]:
        L += ["ВЫХОД СДВИНУЛСЯ ПРИ ТОМ ЖЕ ВХОДЕ - это и есть провал детерминизма:"]
        for k, b, n in res["output_moved"][:12]:
            L.append("  %s: доход %s -> %s, циклов %s -> %s"
                     % (k, b["net"], n["net"], b["cycles"], n["cycles"]))
        if len(res["output_moved"]) > 12:
            L.append("  ... и ещё %d" % (len(res["output_moved"]) - 12))
        L.append("")
    if not res["output_moved"] and not res["input_moved"]:
        L.append("ВСЕ СОВПАВШИЕ ПО ВХОДУ КАРТОЧКИ ДАЛИ ТОТ ЖЕ ВЫХОД - правка невидима в числах")
    if res["gone"]:
        L.append("ИСЧЕЗЛО %d карточек - слепок снимался на другом корпусе, это не результат"
                 % len(res["gone"]))
    return "\n".join(L) + "\n"


def self_test() -> int:
    card = {"worker_flags": ["--no-slice-cache"],
            "payload": {"symbol": "AUDNZD", "date_from": "2022-06-08", "date_to": "2024-06-08",
                        "tick_count": 76826897, "tick_cache_sha256": "abc",
                        "metrics": {"net_profit": 490.17}, "cycles": [{"profit": 1.0}],
                        "engine_seconds": 12.5, "peak_memory_mb": 10542.1,
                        "provenance": {"host": "farmnode"}}}
    f1 = fingerprint(card)
    # ЗАМЕРЫ МАШИНЫ НЕ ВХОДЯТ В СЛЕПОК: ради их изменения правка и делается
    slower = json.loads(json.dumps(card))
    slower["payload"]["engine_seconds"] = 3.0
    slower["payload"]["peak_memory_mb"] = 2200.0
    slower["payload"]["provenance"] = {"host": "other"}
    assert fingerprint(slower) == f1, "замер машины протёк в слепок результата"
    # ВЫХОД ДВИНУЛСЯ - обязан быть пойман
    worse = json.loads(json.dumps(card))
    worse["payload"]["metrics"]["net_profit"] = 490.18
    assert fingerprint(worse)["output_sha"] != f1["output_sha"]
    assert fingerprint(worse)["input_sha"] == f1["input_sha"], "вход не должен был двинуться"
    # ВХОД ДВИНУЛСЯ - и тогда о выходе говорить нельзя
    other = json.loads(json.dumps(card))
    other["payload"]["tick_count"] = 76826898
    assert fingerprint(other)["input_sha"] != f1["input_sha"]
    # СЛОЙ ВХОДА ГЛАВНЕЕ: карточка с другим входом НЕ попадает в провал детерминизма
    res = compare({"a": f1, "b": f1}, {"a": fingerprint(other), "b": fingerprint(worse)})
    assert len(res["input_moved"]) == 1 and len(res["output_moved"]) == 1, res
    assert res["same"] == 0
    # ПАД - ВХОД, А НЕ РЕЗУЛЬТАТ (T-285). Карточка, отличающаяся ТОЛЬКО падом,
    # обязана шевелить слой ВХОДА и не шевелить слой выхода: иначе появление
    # поля читается как провал детерминизма, что и случилось 13.09 на двух
    # карточках AUDCAD M24 с неизменившимся доходом.
    padded = json.loads(json.dumps(card))
    padded["payload"]["spread_pad_pips"] = 1.5
    assert fingerprint(padded)["input_sha"] != f1["input_sha"], "пад не попал во вход"
    assert fingerprint(padded)["output_sha"] == f1["output_sha"],         "пад протёк в слой выхода - схема будет читаться как провал детерминизма"
    # ФЛАГИ ВОРКЕРА - ЧАСТЬ ВХОДА: считать с падом и без - разные прогоны
    flagged = json.loads(json.dumps(card))
    flagged["worker_flags"] = []
    assert fingerprint(flagged)["input_sha"] != f1["input_sha"]
    # ЧИСТЫЙ СЛУЧАЙ
    clean = compare({"a": f1}, {"a": fingerprint(json.loads(json.dumps(card)))})
    assert clean["same"] == 1 and not clean["output_moved"]
    txt = render(clean, 1)
    assert "правка невидима в числах" in txt, txt
    print("самопроверка t281_card_parity: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--glob", action="append", default=[],
                    help="что брать в корпус; по умолчанию все карточки run_catalog")
    ap.add_argument("--freeze", action="store_true", help="снять слепок (ДО правки)")
    ap.add_argument("--check", action="store_true", help="сверить с слепком (ПОСЛЕ)")
    ap.add_argument("--baseline", default=BASELINE)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    pats = a.glob or ["run_catalog/*/d*.json", "run_catalog/*/d*.json.gz"]
    now = scan(pats)
    if a.freeze:
        io.open(a.baseline, "w", encoding="utf-8", newline="\n").write(
            json.dumps({"cards": now, "patterns": pats}, ensure_ascii=False, indent=1))
        print("слепок снят: %d карточек -> %s"
              % (len(now), os.path.relpath(a.baseline, ROOT)))
        return 0
    if not os.path.exists(a.baseline):
        print("слепка нет: сначала --freeze, и обязательно ДО правки")
        return 1
    base = json.loads(io.open(a.baseline, encoding="utf-8").read())["cards"]
    res = compare(base, now)
    txt = render(res, len(base))
    out = os.path.join(ROOT, "docs", "reports", "T281_card_parity.txt")
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    return 1 if (a.check and res["output_moved"]) else 0


if __name__ == "__main__":
    sys.exit(main())
