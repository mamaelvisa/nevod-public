# -*- coding: utf-8 -*-
"""Перепечатать карточки, у которых печать отстала ИЗ-ЗА ВАКУУМА (Т32).

ПРИЧИНА (найдена 08.08.2026). catalog_vacuum.py срезал с карточек тяжёлую
нагрузку (cycles, hourly_curves), дописывал вместо неё pit_score,
worst_hourly_floating и метку payload_vacuumed - и сохранял файл обычным
json.dump, БЕЗ seal(). Содержимое менялось, а checksum оставался от
досрезанного состояния. Любая последующая проверка честно объявляла такую
карточку подделанной.

Совпадение оказалось полным: «вакуумирована <=> печать не сходится» - 5526
из 5526 карточек семейства KOPILKA, то есть ровно 100%. Ни одной
вакуумированной с целой печатью и ни одной расходящейся без вакуума.

ЧТО ДЕЛАЕТ. Перепечатывает seal(), из-за чего checksum начинает описывать
то содержимое, которое в файле и лежит. Данные НЕ меняются ни на байт -
меняется только печать, а прежний блок worker/checksum/hmac уходит в
seal_history, так что след досрезанного состояния сохраняется.

ЧЕГО НЕ ДЕЛАЕТ, и это главное. Не трогает карточку, у которой печать
разошлась БЕЗ метки вакуума: причина такого расхождения неизвестна, а
перепечатать неизвестное - значит объявить достоверным то, чего никто не
проверял. Такие карточки только перечисляются.

  python -X utf8 scripts/reseal_vacuumed_cards.py            # показ
  python -X utf8 scripts/reseal_vacuumed_cards.py --apply
  python -X utf8 scripts/reseal_vacuumed_cards.py --glob "run_catalog/*KOPILKA*"
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.provenance import card_checksum, seal, verify_card  # noqa: E402


def _vacuumed(doc: dict) -> bool:
    return any("payload_vacuumed" in (t or {})
               for t in (doc.get("test_runs") or []))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--glob", default="run_catalog/*")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    resealed = intact = skipped = failed = 0
    unexplained = []
    for d0 in sorted(glob.glob(os.path.join(ROOT, a.glob))):
        if not os.path.isdir(d0):
            continue
        for p in glob.glob(os.path.join(d0, "**", "*.json"), recursive=True):
            b = os.path.basename(p)
            if b.startswith("_") or b.startswith("wf_state"):
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    doc = json.load(f)
            except Exception:                                # noqa: BLE001
                continue
            if not isinstance(doc, dict) or "checksum" not in doc:
                continue
            if verify_card(doc):
                intact += 1
                continue
            if not _vacuumed(doc):
                # ПРИЧИНА НЕИЗВЕСТНА - не благословляем
                unexplained.append(p)
                skipped += 1
                continue
            if not a.apply:
                resealed += 1
                continue
            tmp = f"{p}.{os.getpid()}.tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(seal(doc), f, ensure_ascii=False,
                              separators=(",", ":"))
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, p)
                # ПРОВЕРКА ПОСЛЕ ЗАПИСИ: перечитать с диска и убедиться.
                # Счётчик успешных перепечаток - не доказательство, пока
                # файл не прочитан обратно (правило проекта, 06.08).
                with open(p, encoding="utf-8") as f:
                    back = json.load(f)
                if verify_card(back):
                    resealed += 1
                else:
                    failed += 1
                    print(f"   НЕ СОШЛОСЬ после перепечати: {p}")
            except Exception as e:                           # noqa: BLE001
                failed += 1
                print(f"   ОШИБКА {p}: {str(e)[:80]}")
                if os.path.exists(tmp):
                    os.remove(tmp)

    print(f"\nцелых печатей:            {intact}")
    print(f"перепечатано (вакуум):    {resealed}"
          + ("" if a.apply else "  <-- ПОКАЗ, файлы не тронуты"))
    print(f"пропущено без объяснения: {skipped}")
    if failed:
        print(f"ОШИБОК:                   {failed}")
    if unexplained:
        print("\nРАСХОЖДЕНИЯ БЕЗ МЕТКИ ВАКУУМА - причина неизвестна, не трогаю:")
        for p in unexplained[:10]:
            print("   ", os.path.relpath(p, ROOT))
        if len(unexplained) > 10:
            print(f"    ... и ещё {len(unexplained) - 10}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
