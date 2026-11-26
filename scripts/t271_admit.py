# -*- coding: utf-8 -*-
"""ДОПУСК ПЕРЕД ОТБОРОМ: паспорт ноги на её книге, потом состав среди допущенных.

ЗАЧЕМ (T-271 x T-272, 16.09.2026). Отбор состава по вкладу в корзину работает, но
16.09 выяснилось, что ПЕРЕД ним должен стоять допуск, и он структурный, а не денежный:
судья паспорта смотрит возраст корзины и мёртвую сторону, денег не видит вовсе - и всё
равно поднимает доходность корзины на всех трёх книгах.

ПОЧЕМУ ЭТО ПРИБОР, А НЕ ТРИ КОМАНДЫ РУКАМИ. Ровно потому, что руками это сделано уже
трижды за один день (robo, cent, alfa), и каждый раз приходилось помнить: маска
карточек своя у каждой книги, символ судье называется ЯВНО (иначе валидатор краснеет
на пустом аргументе), а снятие ног считается ПЕРЕСЧЁТОМ совместного капитала, а не
вычитанием.

ЧТО СЧИТАЕТСЯ:
  1. допуск - champion_judge --profile lab-4y по ЧЕТЫРЁХЛЕТНЕЙ карточке T215 каждой
     ноги, на ТОЙ КНИГЕ, на которой торгуют (пад и плечо у книг разные, и патология
     выражается издержками);
  2. вклад каждой ноги в корзину - t272_objective_rank, доход ЛИКВИДАЦИОННЫЙ;
  3. корзина ДО и ПОСЛЕ снятия отвергнутых: доходность, капитал, доход, p10.

ЗАМЕРЕНО 16.09 НА ТРЁХ КНИГАХ (эти числа - приёмка прибора, он обязан их повторять):
  robo, пад 0.3: отказ CADCHF; доходность 84.7 -> 88.1%, p10 41.0 -> 43.3%
  cent, пад 1.6: отказы AUDNZD и CADCHF; 80.5 -> 89.4%, p10 42.0 -> 44.7%
  alfa, пад 4.8: отказы GBPCHF и GBPUSD; 52.5 -> 71.6%, p10 31.2 -> 42.4%
Один и тот же AUDNZD на робо паспорт ПРОХОДИТ (корзина 145 дней), а на центе и альфе
отвергнут - это не шум, а свойство книги.

ЧЕГО ДОПУСК НЕ ДЕЛАЕТ, и об этом прибор говорит в отчёте: он НЕ лечит перенос отбора.
Составы с AUDNZD на робо дают на чужой половине процентили 6-35, хотя нога допущена.

table:ok - таблица поноговая и описательная (вердикт судьи плюс вклад), а не сравнение
двух рук одного прогона; парного счёта по окнам у вердикта не бывает. Числитель и
знаменатель корзины разложены явно.

    python -X utf8 scripts/t271_admit.py --profile robo
    python -X utf8 scripts/t271_admit.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
#: маска четырёхлетних карточек по книге - та же, что у t268_mutual_aid.PROFILES
CARDS = {"robo": "T215_ROBO_%s__p*", "cent": "T215_CENT_%s__p*",
         "alfa": "T215_REALMONEY_%s__p*"}


def leg_cards(profile: str, root: str = ROOT) -> dict:
    """{symbol: путь к четырёхлетней карточке}. Берём ДЕЙСТВУЮЩЕГО чемпиона.

    У символа в каталоге может лежать НЕСКОЛЬКО карточек от разных прогонов (у EURGBP
    их две, и одна из них отвергается паспортом, будучи недействующей). Поэтому
    каталог выбирается по run_id действующего чемпиона, а не первым попавшимся.
    """
    import glob
    import t268_mutual_aid as m
    import t215_realmoney as rm
    # ОТСТРАНЁННЫЕ СИМВОЛЫ ПРОПУСКАЮТСЯ, А НЕ РОНЯЮТ ПРИБОР (поймано 16.09 на робо:
    # в планке лежит CADJPY, и champion_of на нём поднимает SymbolBanned). Тот же
    # фильтр стоит в t268.load_legs, поэтому без него состав книги и список карточек
    # разошлись бы: у корзины 12 ног, а судить прибор пытался бы 13.
    try:
        from symbol_bans import is_banned, allowed_by_env
    except ImportError:                                        # noqa: BLE001
        is_banned = lambda s: False                            # noqa: E731
        allowed_by_env = lambda s: False                       # noqa: E731
    rm.set_profile(profile)
    plank_path = m.PROFILES.get(profile, m.PROFILES["robo"])[0]
    out = {}
    for leg in json.load(io.open(os.path.join(root, plank_path), encoding="utf-8")):
        if not (isinstance(leg, dict) and leg.get("capital_so50")):
            continue
        sym = leg["symbol"]
        if is_banned(sym) and not allowed_by_env(sym):
            continue
        eff = rm.champion_of(sym) or {}
        rid = str(eff.get("run_id") or "")[:8]
        pat = os.path.join(root, "run_catalog", CARDS[profile] % sym, "realmoney.json")
        hits = sorted(glob.glob(pat))
        pick = [h for h in hits if rid and rid in h] or hits
        if pick:
            out[sym] = pick[0]
    return out


#: вердикт судьи. Список критериев кончается ДВУМЯ пробелами перед словом
#: "предупреждения" или концом строки - поймано самопроверкой 16.09: шаблон
#: [^ ]+ съедал запятую и терял второй критерий из двух.
VERDICT = re.compile(r"\[профиль [^\]]+\]\s+(ПАСПОРТ ВЫДАН|ОТКАЗ:\s*(.+?))(?:\s{2,}|$)")


def judge_one(card: str, symbol: str, profile: str = "lab-4y") -> tuple:
    """(допущена ли, список проваленных критериев). Символ называется ЯВНО."""
    cmd = [sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "champion_judge.py"),
           "--card", card, "--profile", profile, "--symbol", symbol]
    try:
        txt = subprocess.run(cmd, capture_output=True, text=True, timeout=600,
                             cwd=ROOT).stdout
    except (subprocess.TimeoutExpired, OSError) as exc:      # noqa: BLE001
        return None, ["судья не ответил: %s" % type(exc).__name__]
    m = VERDICT.search(txt or "")
    if not m:
        return None, ["вердикта в выводе судьи нет"]
    if m.group(1).startswith("ПАСПОРТ"):
        return True, []
    return False, [s.strip() for s in (m.group(2) or "").split(",") if s.strip()]


def render(profile: str, rows: list, before: dict, after: dict) -> str:
    L = []
    L.append("ДОПУСК ПЕРЕД ОТБОРОМ (T-271 x T-272), книга %s" % profile)
    L.append("Паспорт судит СТРУКТУРУ - возраст корзины и мёртвую сторону, - денег не")
    L.append("видит вовсе. Судится на ТОЙ книге, на которой торгуют.")
    L.append("")
    hdr = "%-8s %-12s %-28s %10s" % ("нога", "паспорт", "что провалено", "вклад,пп")
    L.append(hdr)
    L.append("-" * len(hdr))
    for r in sorted(rows, key=lambda r: (r["ok"] is not False, -(r["вклад"] or 0))):
        L.append("%-8s %-12s %-28s %10s"
                 % (r["symbol"], "ок" if r["ok"] else "ОТКАЗ",
                    ", ".join(r["fail"])[:28],
                    "-" if r["вклад"] is None else "%.3f" % (100.0 * r["вклад"])))
    L.append("-" * len(hdr))
    L.append("")
    drop = [r["symbol"] for r in rows if r["ok"] is False]
    L.append("ОТВЕРГНУТО: %s" % (", ".join(sorted(drop)) or "никого"))
    L.append("")
    hdr2 = "%-22s %12s %12s %12s %8s" % ("корзина", "доход", "капитал", "доходность", "p10")
    L.append(hdr2)
    L.append("-" * len(hdr2))
    for name, b in (("все ноги", before), ("после допуска", after)):
        if not b:
            continue
        L.append("%-22s %12.0f %12.0f %11.1f%% %7.1f%%"
                 % (name, b["доход"], b["капитал"], 100.0 * b["доходность"],
                    100.0 * b.get("p10", 0.0)))
    L.append("-" * len(hdr2))
    L.append("")
    L.append("ЧЕГО ДОПУСК НЕ ДЕЛАЕТ: он НЕ лечит перенос отбора. Составы с ногой,")
    L.append("прошедшей паспорт, всё равно могут проваливать честный суд - на робо")
    L.append("такие дают на чужой половине процентили 6-35 (T-272 пункт 3).")
    L.append("И абсолютный доход после снятия может УПАСТЬ: выигрыш здесь в доходности")
    L.append("НА КАПИТАЛ, то есть верен настолько, насколько связывает капитал.")
    return NL.join(L) + NL


def self_test() -> int:
    """Проверяется РАЗБОР вердикта и сборка отчёта, а не прогон судьи."""
    ok, fail = None, None
    txt_ok = "AUDCAD  [профиль lab-4y]  ПАСПОРТ ВЫДАН  предупреждения: axes_live"
    m = VERDICT.search(txt_ok)
    assert m and m.group(1).startswith("ПАСПОРТ"), txt_ok
    txt_no = "AUDNZD  [профиль lab-4y]  ОТКАЗ: both_legs, no_dead_side  предупреждения: axes_live"
    m2 = VERDICT.search(txt_no)
    assert m2 and not m2.group(1).startswith("ПАСПОРТ"), txt_no
    crit = [s.strip() for s in m2.group(2).split(",") if s.strip()]
    assert crit == ["both_legs", "no_dead_side"], crit
    # ВЕРДИКТА НЕТ - ЭТО НЕ "ДОПУЩЕНА": молчание судьи обязано читаться как неизвестность
    assert VERDICT.search("шум без вердикта") is None
    rows = [{"symbol": "AAA", "ok": True, "fail": [], "вклад": 0.05},
            {"symbol": "BBB", "ok": False, "fail": ["no_dead_side"], "вклад": -0.03}]
    before = {"доход": 100.0, "капитал": 50.0, "доходность": 0.5, "p10": 0.2}
    after = {"доход": 95.0, "капитал": 40.0, "доходность": 0.6, "p10": 0.25}
    t = render("тест", rows, before, after)
    assert "ОТВЕРГНУТО: BBB" in t, t[:400]
    assert "после допуска" in t and "НЕ лечит перенос" in t, t[-400:]
    print("самопроверка t271_admit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--out", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    import t268_mutual_aid as m
    import t272_objective_rank as R
    cards = leg_cards(a.profile)
    if not cards:
        raise SystemExit("[T-271] карточек книги %s не найдено" % a.profile)
    legs = m.load_legs(profile=a.profile)
    res = R.measure(legs) if len(legs) >= 3 else {"ноги": [], "корзина": {}}
    contrib = {r["symbol"]: r["новая"] for r in res["ноги"]}
    rows = []
    for sym in sorted(cards):
        ok, fail = judge_one(cards[sym], sym)
        print("[T-271] %s: %s %s" % (sym, "ок" if ok else "ОТКАЗ", ",".join(fail)),
              flush=True)
        rows.append({"symbol": sym, "ok": ok, "fail": fail,
                     "вклад": contrib.get(sym)})
    drop = {r["symbol"] for r in rows if r["ok"] is False}
    before = res["корзина"]
    after = {}
    if drop and len(legs) - len(drop & set(legs)) >= 3:
        kept = {s: v for s, v in legs.items() if s not in drop}
        res2 = R.measure(kept)
        after = res2["корзина"]
    txt = render(a.profile, rows, before, after)
    out = a.out or os.path.join(ROOT, "docs", "reports", "T271_admit_%s.txt" % a.profile)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline=NL) as f:
        f.write(txt)
    if a.json:
        with io.open(a.json, "w", encoding="utf-8", newline=NL) as f:
            json.dump({"rows": rows, "before": before, "after": after}, f,
                      ensure_ascii=False, indent=1, default=str)
    print(txt)
    print("отчёт: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
