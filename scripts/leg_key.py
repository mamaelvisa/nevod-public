# -*- coding: utf-8 -*-
"""T-177: ключ ноги обязан нести ОТПЕЧАТОК КОНФИГА, а не только адрес.

ЗАЧЕМ. Приборы лаборатории резюмятся с диска: посчитанное не пересчитывают.
Ключ у всех был адресом - символ и окно, иногда фолд и плечо. Конфига в нём
не было, поэтому «уже посчитано» на деле значило «посчитано ЧЕМ-ТО», и после
смены рецепта старые ноги молча выдавались за новые.

Замерено 30.08 дважды за одну ночь:

  * сборщик семейного пула. Медиана семьи изменилась (шаг покупок 23 -> 24),
    а из 136 семейных ног пересчиталось НОЛЬ. Пересуд сравнил тринадцать
    символов со старой семьёй, три новых - с новой, и таблица выглядела
    нормально; выдало подлог только то, что числа прежних символов совпали с
    дореформенными до последней цифры;
  * судья раскатки. Два РАЗНЫХ чемпиона одного каталога (доход/пол 8.74 и
    2.33) дали побайтно одинаковый вердикт - 0 окон из 10, медиана -525.
    Совпадение и насторожило; отличайся числа хоть немного, чужой результат
    был бы принят за ответ.

ПОЧЕМУ ЭТО ОПАСНЕЕ ОБЫЧНОЙ ОШИБКИ. Отказ громкий портит прогон, а этот
дефект портит ВЫВОД: прибор отрабатывает без ошибок, печатает правдоподобную
таблицу, и решение принимается по чужим числам.

ЧЕСТНАЯ ЦЕНА. Отпечаток берётся от ВСЕГО конфига, поэтому косметическая
правка (порядок ключей роли не играет - json сортируется; а вот добавление
поля с умолчанием - играет) обесценит кэш. Это сознательный размен: лишний
пересчёт стоит машинного времени, принятый чужой результат стоит вывода.
"""
import argparse
import hashlib
import json
import re


#: Ключи, которые на прогон не влияют (приёмка T-177: «смена комментария
#: или порядка ключей - нет»). Всё, что начинается с подчёркивания, - служебные
#: метки (__date_from__, _meta), их прибавляет сам вызывающий.
COSMETIC_KEYS = frozenset({"comment", "note", "notes", "description", "title",
                           "source", "origin", "created_at", "author"})


def _run_affecting(cfg):
    if isinstance(cfg, dict):
        return {k: _run_affecting(v) for k, v in cfg.items()
                if not (isinstance(k, str) and (k in COSMETIC_KEYS
                                                or k.startswith("_")))}
    if isinstance(cfg, list):
        return [_run_affecting(x) for x in cfg]
    return cfg


def fingerprint(cfg, length: int = 10) -> str:
    """Короткий устойчивый отпечаток конфига (или любой JSON-структуры).

    Ключи сортируются, поэтому порядок полей на отпечаток не влияет; числа
    сериализуются как есть, поэтому 23 и 23.0 РАЗЛИЧАЮТСЯ - и это правильно:
    в движке это разные поля по типу."""
    if cfg is None:
        return "nocfg"
    # косметика (COSMETIC_KEYS и ключи с подчёркивания) в отпечаток не
    # входит - иначе правка комментария обесценивала бы кэш ног (T-177 п.1)
    blob = json.dumps(_run_affecting(cfg), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:length]


def leg_key(prefix: str, cfg, *parts) -> str:
    """`PREFIX__отпечаток__часть__часть...` - адрес И рецепт в одном ключе."""
    tail = "__".join(str(p) for p in parts)
    stem = f"{prefix}__{fingerprint(cfg)}"
    return f"{stem}__{tail}" if tail else stem


def split_reused(rows, keys_wanted) -> tuple:
    """(переиспользовано, к счёту) - и то, и другое ПЕЧАТАЕТСЯ вызывающим.

    Молчаливое переиспользование и есть исходный дефект: прибор, который не
    говорит «взял с диска 136, считаю 0», не даёт заметить, что он взял не
    то. Строка обязательна, даже когда пересчитывать нечего."""
    done = {r.get("key") for r in rows if not r.get("error")}
    todo = [k for k in keys_wanted if k not in done]
    return len(keys_wanted) - len(todo), todo


def parse_key(key: str):
    """(prefix, fingerprint, адрес) из ключа `PREFIX__fp__часть__...`;
    None, если ключ не нашей формы (старые адресные ключи без отпечатка)."""
    parts = str(key).split("__")
    if len(parts) < 3:
        return None
    # вторая часть обязана ВЫГЛЯДЕТЬ отпечатком (nocfg или hex): у старых
    # адресных ключей вида SYMBOL__from__to там стоит дата, и без этой
    # проверки они читались бы как новый формат с адресом из одной даты
    fp = parts[1]
    if fp != "nocfg" and not re.fullmatch(r"[0-9a-f]{6,16}", fp):
        return None
    return parts[0], fp, "__".join(parts[2:])


def stale_by_config(rows, keys_wanted) -> dict:
    """Разбор резюма ПО ПРИЧИНАМ - то, чего требует приёмка T-177 п.2.

    reused - ключ есть на диске с ТЕМ ЖЕ отпечатком: берём;
    stale  - тот же адрес (prefix + символ/окно) лежит с ДРУГИМ отпечатком:
             нога прежнего рецепта, пересчитываем ИЗ-ЗА СМЕНЫ КОНФИГА;
    fresh  - адреса на диске нет вовсе: новая нога.
    Возвращает {"reused": n, "stale": n, "fresh": n, "todo": [keys]}."""
    on_disk = {}
    legacy = set()          # ключи ДО отпечатка (голый адрес) - рецепт неизвестен
    for r in rows:
        if r.get("error"):
            continue
        p = parse_key(r.get("key", ""))
        if p:
            on_disk.setdefault((p[0], p[2]), set()).add(p[1])
        else:
            legacy.add(str(r.get("key", "")))
    out = {"reused": 0, "stale": 0, "fresh": 0, "todo": []}
    for k in keys_wanted:
        p = parse_key(k)
        fps = on_disk.get((p[0], p[2])) if p else None
        if p and fps and p[1] in fps:
            out["reused"] += 1
        else:
            # нога старого формата по тому же адресу - тоже «другой рецепт»:
            # какой конфиг её считал, неизвестно, значит пересчёт
            is_legacy = bool(p) and p[2] in legacy
            out["stale" if (fps or is_legacy) else "fresh"] += 1
            out["todo"].append(k)
    return out


def report_resume(prefix_txt: str, st: dict) -> str:
    """Строка, которую вызывающий ОБЯЗАН напечатать при старте."""
    return (f"{prefix_txt}: переиспользовано {st['reused']}, пересчёт ИЗ-ЗА "
            f"СМЕНЫ КОНФИГА {st['stale']}, новых {st['fresh']}")


def self_test() -> int:
    a = {"grid_step": 23, "take": 16}
    b = {"take": 16, "grid_step": 23}
    c = {"grid_step": 24, "take": 16}
    assert fingerprint(a) == fingerprint(b), "порядок ключей не должен влиять"
    assert fingerprint(a) != fingerprint(c), "смена поля обязана менять ключ"
    assert fingerprint(None) == "nocfg"
    assert len(fingerprint(a)) == 10

    k1 = leg_key("FAM", a, "EURCAD", "2025-01-01", "2025-04-01")
    k2 = leg_key("FAM", c, "EURCAD", "2025-01-01", "2025-04-01")
    assert k1 != k2, "нога другого рецепта обязана иметь другой ключ"
    assert k1.startswith("FAM__") and k1.endswith("EURCAD__2025-01-01__2025-04-01")
    assert k1 != leg_key("FAM", a, "EURCAD", "2025-04-01", "2025-07-01")
    # T-177 п.1 буквой: комментарий и служебные ключи кэш НЕ обесценивают
    d = dict(a, comment="переписано руками", _meta={"who": "x"})
    assert fingerprint(d) == fingerprint(a), "косметика не должна менять ключ"
    assert fingerprint({"x": {"comment": 1, "v": 2}}) == fingerprint({"x": {"v": 2}})
    # T-177 п.2: разбор резюма по причинам
    rows = [{"key": k1}, {"key": leg_key("FAM", a, "GBPUSD", "2025-01-01", "2025-04-01")},
            {"key": "bad", "error": "x"}]
    st = stale_by_config(rows, [k1, k2,
                               leg_key("FAM", c, "GBPUSD", "2025-01-01", "2025-04-01"),
                               leg_key("FAM", c, "NZDCAD", "2025-01-01", "2025-04-01")])
    assert st["reused"] == 1, st          # k1 тем же отпечатком
    assert st["stale"] == 2, st           # тот же адрес, другой отпечаток
    assert st["fresh"] == 1, st           # NZDCAD на диске нет
    assert len(st["todo"]) == 3
    assert "СМЕНЫ КОНФИГА 2" in report_resume("t", st)
    assert parse_key("L__nocfg__EURUSD__a__b") == ("L", "nocfg", "EURUSD__a__b")
    assert parse_key("старый_ключ") is None
    # нога СТАРОГО формата (голый адрес, без отпечатка) по тому же адресу -
    # это тоже «пересчёт из-за смены конфига», а не «новая нога»
    st2 = stale_by_config([{"key": "EURCAD__2025-01-01__2025-04-01"}],
                          [leg_key("FAM", a, "EURCAD", "2025-01-01", "2025-04-01"),
                           leg_key("FAM", a, "GBPUSD", "2025-01-01", "2025-04-01")])
    assert st2["stale"] == 1 and st2["fresh"] == 1 and st2["reused"] == 0, st2

    old_rows = [{"key": "FAM__EURCAD__2025-01-01__2025-04-01"}]
    reused, todo = split_reused(old_rows, [k1])
    assert reused == 0 and todo == [k1], (reused, todo)
    reused, todo = split_reused([{"key": k1}], [k1])
    assert reused == 1 and todo == [], (reused, todo)
    reused, todo = split_reused([{"key": k1, "error": "boom"}], [k1])
    assert reused == 0 and todo == [k1]
    print("самопроверка leg_key: OK (порядок не влияет, пипс влияет, "
          "строки без отпечатка не переиспользуются, ошибка не считается)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fingerprint", metavar="JSON")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.fingerprint:
        try:
            cfg = json.load(open(a.fingerprint, encoding="utf-8"))
        except OSError:
            cfg = json.loads(a.fingerprint)
        print(fingerprint(cfg))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
