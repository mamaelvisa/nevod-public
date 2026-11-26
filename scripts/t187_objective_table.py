#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-187 шаг 3: сводная таблица ТРЁХ целевых функций на одних окнах.

ВОПРОС, на который отвечает таблица - тот самый, ради которого неделя
гонялась: какая функция отбирает чемпионов, ПЕРЕНОСИМЫХ на окна вне выборки.
  * income_per_floor (V6)   - действующая, доход на доллар пола;
  * capped_income   (V8)    - деньги под потолком пола (риск линией);
  * consistent_income (V9)  - лексикографика: доля прибыльных под-периодов,
                              затем деньги.

КАК ЧИТАЕТСЯ, по стоячим правилам: вердикт - ПАРНЫЙ счёт окон против СЕМЬИ
на чистом OOS (окна, не пересекающие IS-окно кампании); медианы и худшее -
справочно; колонка сделок обязательна (медиана за окно). Суммы не печатаются
- хвост alpha ~1.35 делает сумму нечитаемой.

Сборщик НЕ считает ноги: он переиспользует t159_v2_judge.judge(quiet=True)
над уже отсуженными каталогами. Каталог без суда печатается строкой
"НЕ ОТСУЖЕН" - молчаливое отсутствие строки читалось бы как отсутствие
символа (см. отказ ворот происхождения, та же ловушка).
"""
import argparse
import importlib.util
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SYMBOLS = ("AUDCAD", "CADCHF", "EURCAD", "EURUSD",
           "GBPCHF", "GBPJPY", "GBPUSD", "NZDCAD")
PLANS = (("income_per_floor", "V6_%s_V2"),
         ("capped_income", "V8_%s_CAP"),
         ("consistent_income", "V9_%s_CONS"))


def _judge_mod():
    spec = importlib.util.spec_from_file_location(
        "t159_v2_judge", os.path.join(ROOT, "scripts", "t159_v2_judge.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def block_of(jmod, catalog: str):
    """Парный блок против СЕМЬИ на чистом OOS; None если суда нет."""
    d = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE",
                     os.path.basename(catalog))
    if not os.path.exists(os.path.join(d, "champion.json")):
        return None
    try:
        out = jmod.judge(os.path.join(ROOT, "run_catalog",
                                      os.path.basename(catalog)), quiet=True)
    except Exception as exc:                                  # noqa: BLE001
        return {"error": str(exc)[:80]}
    blocks = out.get("blocks") or {}
    clean = blocks.get("чистый OOS") or {}
    fam = clean.get("СЕМЬЯ")
    if not fam:
        # чистых окон нет - падаем на все, но ГОВОРИМ об этом
        fam = (blocks.get("все окна") or {}).get("СЕМЬЯ")
        if fam:
            fam = dict(fam, tainted=True)
    return fam


def fmt_row(label: str, b) -> str:
    if b is None:
        return "  %-18s НЕ ОТСУЖЕН" % label
    if "error" in b:
        return "  %-18s ОТКАЗ СУДА: %s" % (label, b["error"])
    taint = "  (IS-окна!)" if b.get("tainted") else ""
    # Ключи sign_block настоящие, а не выдуманные: plus/med (поймано первым
    # прогоном на живых судах - самопроверка гоняла синтетический блок со
    # своими именами и потому не могла этого увидеть; синтетика проверяет
    # ЛОГИКУ, контракт проверяет только живой источник).
    return ("  %-18s %2d  %d/%d   %+9.0f   %+11.0f   %2d/%-2d   %5s%s"
            % (label, b["n"], b["plus"], b["n"], b["med"],
               b["worst_mine"], b.get("hang_lost", 0),
               b.get("hang_gained", 0),
               ("%d" % b["trades_mine"]) if b.get("trades_mine") is not None
               else "-", taint))


def assemble(jmod=None) -> str:
    jmod = jmod or _judge_mod()
    w = []
    w.append("СВОДНАЯ ТАБЛИЦА ТРЁХ ЦЕЛЕВЫХ ФУНКЦИЙ - парно против СЕМЬИ, "
             "чистый OOS")
    w.append("=" * 78)
    w.append("  %-18s %2s  %-5s %10s   %11s   %-5s   %5s"
             % ("функция", "n", "окна+", "парн.мед.", "худшее v2",
                "вис./появ", "сдел."))
    score = {name: [0, 0] for name, _ in PLANS}   # символов выиграно/судимо
    for sym in SYMBOLS:
        w.append("")
        w.append("%s" % sym)
        for name, pat in PLANS:
            b = block_of(jmod, pat % sym)
            w.append(fmt_row(name, b))
            if b and "error" not in b and b.get("n"):
                score[name][1] += 1
                if b["plus"] * 2 > b["n"]:
                    score[name][0] += 1
    w.append("")
    w.append("СЧЁТ ПО СИМВОЛАМ (выиграно больше половины окон у семьи):")
    for name, _ in PLANS:
        won, judged = score[name]
        w.append("  %-18s %d из %d" % (name, won, judged))
    w.append("")
    w.append("Вердикт - парный счёт окон; медианы и худшее справочно; сделки "
             "- медиана за окно.")
    return "\n".join(w)


def self_test() -> int:
    class FakeJudge:
        def judge(self, catalog, quiet=True):
            base = os.path.basename(catalog)
            if "V6" in base:
                fam = {"n": 8, "plus": 6, "med": 100.0,
                       "worst_mine": -500.0, "worst_other": -1.0,
                       "hang_lost": 1, "hang_gained": 0, "trades_mine": 40,
                       "hang_mine": 1, "hang_other": 0, "trades_other": 30}
                return {"blocks": {"чистый OOS": {"СЕМЬЯ": fam}}}
            if "V8" in base:
                # чистых окон нет - блок обязан прийти с пометкой
                fam = {"n": 5, "plus": 2, "med": -50.0,
                       "worst_mine": -900.0, "worst_other": -2.0,
                       "hang_lost": 0, "hang_gained": 2, "trades_mine": 10,
                       "hang_mine": 2, "hang_other": 0, "trades_other": 30}
                return {"blocks": {"все окна": {"СЕМЬЯ": fam}}}
            raise RuntimeError("нет ростера")

    fake = FakeJudge()
    import types
    jm = types.SimpleNamespace(judge=fake.judge)

    # champion.json нужен block_of - подложим для трёх каталогов одного символа
    import tempfile, shutil
    global ROOT
    real_root = ROOT
    d = tempfile.mkdtemp()
    try:
        for cat in ("V6_AUDCAD_V2", "V8_AUDCAD_CAP"):
            os.makedirs(os.path.join(d, "run_catalog", "T159_V2_JUDGE", cat))
            json.dump({"champion": "x"}, io.open(
                os.path.join(d, "run_catalog", "T159_V2_JUDGE", cat,
                             "champion.json"), "w", encoding="utf-8"))
        ROOT = d
        b6 = block_of(jm, "V6_AUDCAD_V2")
        assert b6 and b6["plus"] == 6 and not b6.get("tainted")
        b8 = block_of(jm, "V8_AUDCAD_CAP")
        assert b8 and b8.get("tainted"), (
            "падение на все окна обязано нести пометку: %r" % b8)
        b9 = block_of(jm, "V9_AUDCAD_CONS")
        assert b9 is None, "несуществующий суд обязан дать НЕ ОТСУЖЕН"
        # строка отказа суда не роняет таблицу
        os.makedirs(os.path.join(d, "run_catalog", "T159_V2_JUDGE",
                                 "V9_AUDCAD_CONS"))
        json.dump({}, io.open(os.path.join(
            d, "run_catalog", "T159_V2_JUDGE", "V9_AUDCAD_CONS",
            "champion.json"), "w", encoding="utf-8"))
        b9b = block_of(jm, "V9_AUDCAD_CONS")
        assert b9b and "error" in b9b
        assert "нет ростера" in fmt_row("x", b9b)
    finally:
        ROOT = real_root
        shutil.rmtree(d, ignore_errors=True)
    print("самопроверка t187_objective_table: OK (чистый OOS первичен, "
          "падение на все окна помечено, несудимый каталог не молчит, отказ "
          "суда не роняет таблицу)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="docs/reports/T187_objective_table.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    text = assemble()
    print(text)
    out = os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(text + "\n")
    print("\nзаписано: %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
