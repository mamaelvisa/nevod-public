# -*- coding: utf-8 -*-
"""T-483: the session briefing counts assistant's still-new verdicts in logs/stan_inbox.md by kind."""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

import session_start as S  # noqa: E402

SAMPLE = """# assistant -> Nevod inbox

---
## ИНСТРУКЦИЯ - 2026-09-28 10:45:48
текст
- статус: сделано (T-483)

---
## ПОПРАВИТЬ СТОРОЖА - 2026-09-28 10:46:27
- источник: health_sweep.py (nevod)
- статус: новое

---
## НЕ РАЗОБРАНО (лимит) - 2026-09-28 10:56:22
- статус: новое

---
## НЕ РАЗОБРАНО (лимит) - 2026-09-28 10:57:22
- статус: в работе

---
## РЕАГИРОВАТЬ - 2026-09-28 11:58:12
- статус: Новое, жду оператора
"""


def test_counts_only_new_entries_by_kind(tmp_path):
    p = tmp_path / "stan_inbox.md"
    p.write_text(SAMPLE, encoding="utf-8")
    c = S.stan_inbox_counts(str(p))
    assert c["total"] == 3
    assert c["by_kind"] == {"ПОПРАВИТЬ СТОРОЖА": 1, "НЕ РАЗОБРАНО (лимит)": 1, "РЕАГИРОВАТЬ": 1}


def test_missing_inbox_is_zero(tmp_path):
    assert S.stan_inbox_counts(str(tmp_path / "absent.md")) == {"total": 0, "by_kind": {}}
