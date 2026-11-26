# -*- coding: utf-8 -*-
"""Разовая перепечатка карточек компактным JSON (Т30).

Измерено 07.08.2026: 62% объёма картотеки - отступы. Пять крупнейших
карточек занимали 16.37 МБ на диске при 6.18 МБ содержимого; на 44.6 ГБ это
около 28 ГБ пробелов. Карточки читают программы, а не люди.

БЕЗОПАСНО ПО ПОСТРОЕНИЮ, и это не предположение: card_checksum() считается
по КАНОНИЧЕСКОЙ форме (sort_keys + компактные разделители), и provenance.py
прямо оговаривает, что переформатирование без смены данных сумму не ломает.
Проверено на живой карточке: checksum и hmac совпали до и после.

Тем не менее каждая карточка проверяется ИНДИВИДУАЛЬНО:
  * распарсили -> сравнили содержимое с исходным (равенство словарей);
  * пересчитали checksum -> он обязан совпасть с прежним;
  * записали через tmp+fsync+replace, как все атомарные записи после
    блэкаутов 07.08;
  * при ЛЮБОМ расхождении файл остаётся нетронутым.

  python -X utf8 scripts/catalog_compact.py            # примерка
  python -X utf8 scripts/catalog_compact.py --apply
  python -X utf8 scripts/catalog_compact.py --apply --dirs T3_USDCAD
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")


def _compact(doc: dict) -> bytes:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def rewrite(path: str, apply: bool) -> tuple[int, int, str | None]:
    """(было, стало, причина отказа). Отказ = файл НЕ тронут."""
    from python_bridge.provenance import card_checksum

    try:
        raw = open(path, "rb").read()
    except OSError as e:
        return 0, 0, f"нечитаем: {e}"
    if not raw.strip(b"\x00 \t\r\n"):
        return len(raw), len(raw), "пустышка (обрыв записи) - не трогаю"
    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception as e:                      # noqa: BLE001
        return len(raw), len(raw), f"не парсится: {type(e).__name__}"
    if not isinstance(doc, dict) or "run_id" not in doc:
        return len(raw), len(raw), None         # не карточка - молча мимо

    new = _compact(doc)
    if len(new) >= len(raw):
        return len(raw), len(raw), None         # уже компактна

    # ПРОВЕРКА ПЕРЕД ЗАПИСЬЮ: содержимое и печать обязаны совпасть
    try:
        back = json.loads(new.decode("utf-8"))
    except Exception as e:                      # noqa: BLE001
        return len(raw), len(raw), f"обратный разбор не удался: {type(e).__name__}"
    if back != doc:
        return len(raw), len(raw), "содержимое изменилось бы - ОТКАЗ"
    try:
        if card_checksum(back) != card_checksum(doc):
            return len(raw), len(raw), "checksum разошёлся - ОТКАЗ"
    except Exception as e:                      # noqa: BLE001
        return len(raw), len(raw), f"checksum не посчитать: {type(e).__name__}"

    if apply:
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(new)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except OSError as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return len(raw), len(raw), f"запись не удалась: {e}"
    return len(raw), len(new), None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dirs", nargs="*", default=None)
    a = ap.parse_args()

    names = a.dirs or sorted(
        d for d in os.listdir(CATALOG)
        if os.path.isdir(os.path.join(CATALOG, d)))

    was = now = 0
    n = skipped = 0
    refusals: dict[str, int] = {}
    for name in names:
        for root, dirs, files in os.walk(os.path.join(CATALOG, name)):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in files:
                if not fn.endswith(".json"):
                    continue
                b, aa, why = rewrite(os.path.join(root, fn), a.apply)
                was += b
                now += aa
                if why:
                    refusals[why.split(":")[0]] = refusals.get(why.split(":")[0], 0) + 1
                    skipped += 1
                elif aa < b:
                    n += 1

    verb = "перепечатано" if a.apply else "БУДЕТ перепечатано"
    print(f"{verb} карточек: {n}")
    print(f"объём: {was / 2**30:.2f} ГБ -> {now / 2**30:.2f} ГБ "
          f"(освободится {(was - now) / 2**30:.2f} ГБ, "
          f"{100 * (was - now) / max(was, 1):.0f}%)")
    if refusals:
        print(f"\nне тронуто ({skipped}):")
        for why, c in sorted(refusals.items(), key=lambda kv: -kv[1]):
            print(f"   {c:6d}  {why}")
    if not a.apply and n:
        print("\n(это была примерка - добавь --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
