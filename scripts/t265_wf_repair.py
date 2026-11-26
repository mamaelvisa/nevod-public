# -*- coding: utf-8 -*-
"""T-265: «день сурка» для скользящего WF - что чинит провалившийся фолд.

ЗАМЫСЕЛ. Петля ремонта, придуманная для сеточных завалов, переносится на walk-forward
без изменений, но ручки там другие. На сетке отказ механический - тонет корзина, и
крутить надо геометрию. В WF отказ ОТБОРОЧНЫЙ: выбранный по истории конфиг проиграл на
следующем куске. Отматывать надо к моменту ОТБОРА, а ручки - это правила отбора.

ПОЧЕМУ ЭТО ПОЧТИ БЕСПЛАТНО. Всё нужное уже посчитано: в wf_state каждого фолда лежит
верхушка по истории (is_top) и результат КАЖДОГО кандидата на следующем окне (oos_rows).
Переигрывание отбора - арифметика по готовым карточкам, ноль секунд фермы. Дневной
марафон стоит суток; этот прибор - минут.

ПРАВИЛА ПРИЧИННЫ. Каждое правило смотрит ТОЛЬКО на историю (is_recf из wf_state и
метрики IS-карточек кандидата), никогда на исход OOS. Правило, подглядывающее в
будущее, измеряло бы ясновидение - этой ошибкой уже оплачен один прибор 08.09.

ЧТО СЧИТАЕТСЯ. Для каждого правила: парный счёт против нынешней процедуры (первый по
is_recf) на ТЕХ ЖЕ фолдах, сколько провалов оно чинит и сколько удач ломает, и - главное
- то же самое с разделением по РЫНОЧНЫМ ЭПИЗОДАМ: подбор на ранних, суд на поздних.
Фолды перекрываются и делят одни и те же эпизоды, поэтому делить по фолдам нельзя.

    python -X utf8 scripts/t265_wf_repair.py
    python -X utf8 scripts/t265_wf_repair.py --campaigns T58_AUDCAD,T58_NZDUSD
    python -X utf8 scripts/t265_wf_repair.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CAMPAIGN_GLOBS = ("run_catalog/T58_*/wf_state.json",
                  "run_catalog/T40*_*PASSFOLD/wf_state.json")
REGISTRY = os.path.join("run_catalog", "WF_REPAIR", "profiles.json")


# --- правила отбора: только по истории ----------------------------------------

def _is_card(campaign_dir: str, fold_key: str, run8: str) -> dict:
    """IS-карточка кандидата (метрики истории). {} - карточки нет на диске."""
    from python_bridge.catalog import cardfile
    pat = os.path.join(campaign_dir, "%s_IS" % fold_key, "*%s*.json*" % run8)
    for p in sorted(glob.glob(pat)):
        try:
            c = cardfile.read_json(p)
        except Exception:                                     # noqa: BLE001
            continue
        tr = (c.get("test_runs") or [{}])[0]
        return {k: v for k, v in tr.items() if not isinstance(v, (list, dict))}
    return {}


def rule_rank(k: int):
    """k-й по историческому recovery factor. rank1 - нынешняя процедура."""
    def pick(top: list, cards: dict):
        return top[k - 1]["run_id"] if len(top) >= k else None
    pick.__doc__ = "ранг %d по is_recf" % k
    return pick


def rule_min_drawdown(top: list, cards: dict):
    """Из верхушки - с наименьшей просадкой по эквити НА ИСТОРИИ.

    Это и есть «осторожный» отбор: та же верхушка, но берём не самый доходный, а
    самый спокойный. Ровно та ручка, которой у процедуры сейчас нет."""
    best, best_dd = None, None
    for t in top:
        m = cards.get(str(t.get("run_id"))[:8]) or {}
        dd = m.get("equity_max_drawdown")
        if dd is None:
            continue
        if best_dd is None or float(dd) < best_dd:
            best, best_dd = t["run_id"], float(dd)
    return best


def rule_max_trades(top: list, cards: dict):
    """Из верхушки - с наибольшим числом сделок на истории: больше свидетельств."""
    best, best_n = None, None
    for t in top:
        m = cards.get(str(t.get("run_id"))[:8]) or {}
        n = m.get("trades")
        if n is None:
            continue
        if best_n is None or float(n) > best_n:
            best, best_n = t["run_id"], float(n)
    return best


def rule_best_dd_per_profit(top: list, cards: dict):
    """Из верхушки - с лучшим отношением прибыли к просадке НА ИСТОРИИ.

    ПРИБЫЛЬ ЛИКВИДАЦИОННАЯ (T-315, 15.09.2026). objective.py:14-21 зовёт net_profit НЕ
    ТОЙ величиной: висящая корзина в неё не входит, и кандидат, спрятавший убыток в
    незакрытую корзину, выигрывал бы отбор у того, кто убыток зафиксировал - то есть
    правило чинило бы фолд заведомо худшим конфигом. Старая величина берётся ТОЛЬКО как
    откат, и только если честной в карточке нет вовсе.
    """
    best, best_r = None, None
    for t in top:
        m = cards.get(str(t.get("run_id"))[:8]) or {}
        p = m.get("net_profit_liquidation")
        if p is None:
            p = m.get("net_profit")
        dd = m.get("equity_max_drawdown")
        if p is None or not dd:
            continue
        r = float(p) / float(dd)
        if best_r is None or r > best_r:
            best, best_r = t["run_id"], r
    return best


RULES = {
    "ранг1 (сейчас)": rule_rank(1),
    "ранг2": rule_rank(2),
    "ранг3": rule_rank(3),
    "мин.просадка": rule_min_drawdown,
    "макс.сделок": rule_max_trades,
    "прибыль/просадка": rule_best_dd_per_profit,
}
BASE = "ранг1 (сейчас)"


# --- разбор кампании ----------------------------------------------------------

def fold_rows(campaign_dir: str, with_cards: bool = True) -> list:
    """[{fold, oos_from, oos_to, top, oos, cards}] по одной кампании."""
    p = os.path.join(campaign_dir, "wf_state.json")
    try:
        st = json.load(io.open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for key, f in sorted((st.get("folds") or {}).items(),
                         key=lambda kv: int("".join(c for c in kv[0] if c.isdigit()) or 0)):
        top = [t for t in (f.get("is_top") or []) if t.get("run_id")]
        oos = {}
        for r in (f.get("oos_rows") or []):
            if r.get("error") or r.get("oos_net_liq") is None:
                continue
            oos[str(r["run_id"])[:8]] = float(r["oos_net_liq"])
        if not top or not oos:
            continue
        cards = {}
        if with_cards:
            for t in top:
                r8 = str(t["run_id"])[:8]
                cards[r8] = _is_card(campaign_dir, key, r8)
        win = f.get("oos") or [None, None]
        out.append({"fold": key, "oos_from": win[0], "oos_to": win[1] if len(win) > 1 else None,
                    "top": top, "oos": oos, "cards": cards})
    return out


def apply_rules(folds: list) -> list:
    """[{fold, окно, правило -> исход}] - исход None, если правило не выбрало никого
    или у выбранного нет строки OOS (это НЕ ноль: молчание не результат)."""
    rows = []
    for f in folds:
        got = {}
        for name, rule in RULES.items():
            rid = rule(f["top"], f["cards"])
            got[name] = f["oos"].get(str(rid)[:8]) if rid else None
        rows.append({"fold": f["fold"], "oos_from": f["oos_from"], "oos_to": f["oos_to"],
                     "outcomes": got})
    return rows


def episodes(root: str = ROOT) -> list:
    """Рыночные эпизоды переписи: по ним делится подбор и суд."""
    try:
        from t260_crisis_census import collect
        return [(c["start"], c["end"]) for c in collect(0.5, 14, root)["clusters"]]
    except Exception:                                         # noqa: BLE001
        return []


def episode_of(day: str, eps: list):
    """Номер эпизода, в который попадает окно OOS; None - вне эпизодов."""
    if not day or not eps:
        return None
    try:
        t = int(dt.datetime.strptime(str(day)[:10], "%Y-%m-%d")
                .replace(tzinfo=dt.timezone.utc).timestamp())
    except ValueError:
        return None
    for i, (a, b) in enumerate(sorted(eps)):
        if a <= t <= b:
            return i
    return None


def tally(rows: list, only_folds: list = None) -> dict:
    """Парный счёт каждого правила против нынешней процедуры."""
    out = {}
    use = rows if only_folds is None else [r for r in rows if r["fold"] in set(only_folds)]
    for name in RULES:
        if name == BASE:
            continue
        won = lost = ties = fixed = broke = 0
        s_rule = s_base = 0.0
        for r in use:
            b, v = r["outcomes"].get(BASE), r["outcomes"].get(name)
            if b is None or v is None:
                continue
            s_base += b
            s_rule += v
            if v > b:
                won += 1
            elif v < b:
                lost += 1
            else:
                ties += 1
            if b < 0 <= v:
                fixed += 1
            if v < 0 <= b:
                broke += 1
        out[name] = {"won": won, "lost": lost, "ties": ties, "fixed": fixed, "broke": broke,
                     "sum_rule": s_rule, "sum_base": s_base, "n": len(use)}
    return out


def split_by_episode(rows: list, eps: list) -> tuple:
    """(фолды подбора, фолды суда). Делим по ЭПИЗОДАМ, а не по фолдам: фолды
    перекрываются и делят одни и те же рыночные эпизоды, поэтому «починили фолд,
    проверили на следующем» проверкой не является."""
    tagged = [(r["fold"], episode_of(r["oos_from"], eps)) for r in rows]
    seen = sorted({e for _, e in tagged if e is not None})
    if len(seen) < 2:
        return [f for f, _ in tagged], []
    half = seen[:max(1, len(seen) // 2)]
    fit = [f for f, e in tagged if e in half]
    judge = [f for f, e in tagged if e is not None and e not in half]
    return fit, judge


def render(name: str, rows: list, whole: dict, fit: dict, judge: dict, n_fit: int, n_judge: int) -> str:
    L = ["ПЕТЛЯ РЕМОНТА ОТБОРА (T-265): %s, фолдов %d" % (name, len(rows)),
         "правила смотрят ТОЛЬКО на историю; счёт парный против нынешней процедуры",
         "",
         "%-20s %6s %7s %6s %7s %12s %12s %10s" % (
             "правило", "выигр", "проигр", "чинит", "ломает", "сумма правила",
             "сумма базы", "пар")]
    # СУММА БАЗЫ - У КАЖДОГО ПРАВИЛА СВОЯ (10.09). Правило сравнивается только на тех
    # фолдах, где выбрали ОБА, и набор этих пар у правил разный: у «прибыль/просадка»
    # он вдесятеро меньше, потому что не везде есть IS-карточки. Печатать одну базовую
    # сумму на всех значило сравнивать разные выборки - таблица врала бы молча.
    for rule, v in whole.items():
        pairs = v["won"] + v["lost"] + v.get("ties", 0)
        L.append("%-20s %6d %7d %6d %7d %12.0f %12.0f %10d" % (
            rule, v["won"], v["lost"], v["fixed"], v["broke"],
            v["sum_rule"], v["sum_base"], pairs))
    if judge:
        L += ["", "РАЗДЕЛЁННЫЕ ЭПИЗОДЫ: подбор на %d фолдах, суд на %d" % (n_fit, n_judge),
              "%-20s %14s %14s" % ("правило", "чинит (подбор)", "чинит (суд)")]
        for rule in whole:
            L.append("%-20s %14d %14d" % (rule, fit.get(rule, {}).get("fixed", 0),
                                          judge.get(rule, {}).get("fixed", 0)))
    L += ["",
          "ЧИТАТЬ ТАК: правило, которое чинит провалы на подборе и НЕ чинит на суде, -",
          "подгонка. Правило, которое чинит на обоих и ломает мало удач, - кандидат в",
          "процедуру отбора, и дальше его судит паспорт, а не эта таблица."]
    return "\n".join(L) + "\n"


def self_test() -> int:
    top = [{"run_id": "aaa11111", "is_recf": 3.0}, {"run_id": "bbb22222", "is_recf": 2.0},
           {"run_id": "ccc33333", "is_recf": 1.0}]
    cards = {"aaa11111": {"equity_max_drawdown": 900.0, "trades": 100, "net_profit": 500.0},
             "bbb22222": {"equity_max_drawdown": 300.0, "trades": 400, "net_profit": 450.0},
             "ccc33333": {"equity_max_drawdown": 500.0, "trades": 50, "net_profit": 100.0}}
    assert rule_rank(1)(top, cards) == "aaa11111"
    assert rule_rank(3)(top, cards) == "ccc33333"
    assert rule_rank(9)(top, cards) is None, "правило обязано молчать, когда кандидата нет"
    assert rule_min_drawdown(top, cards) == "bbb22222"
    assert rule_max_trades(top, cards) == "bbb22222"
    assert rule_best_dd_per_profit(top, cards) == "bbb22222"
    assert rule_min_drawdown(top, {}) is None, "без карточек правило молчит, а не выдумывает"

    folds = [{"fold": "fold0", "oos_from": "2024-01-01", "oos_to": "2024-04-01", "top": top,
              "oos": {"aaa11111": -100.0, "bbb22222": 50.0, "ccc33333": -10.0}, "cards": cards},
             {"fold": "fold1", "oos_from": "2025-01-01", "oos_to": "2025-04-01", "top": top,
              "oos": {"aaa11111": 200.0, "bbb22222": -30.0, "ccc33333": 10.0}, "cards": cards}]
    rows = apply_rules(folds)
    t = tally(rows)
    assert t["мин.просадка"]["fixed"] == 1, t          # чинит провал fold0
    assert t["мин.просадка"]["broke"] == 1, t          # и ломает удачу fold1
    assert abs(t["ранг2"]["sum_base"] - 100.0) < 1e-9, t
    eps = [(int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp()),
            int(dt.datetime(2024, 2, 1, tzinfo=dt.timezone.utc).timestamp())),
           (int(dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc).timestamp()),
            int(dt.datetime(2025, 2, 1, tzinfo=dt.timezone.utc).timestamp()))]
    fit, judge = split_by_episode(rows, eps)
    assert fit == ["fold0"] and judge == ["fold1"], (fit, judge)
    txt = render("TEST", rows, t, tally(rows, fit), tally(rows, judge), len(fit), len(judge))
    assert "РАЗДЕЛЁННЫЕ ЭПИЗОДЫ" in txt and "подгонка" in txt
    print("самопроверка t265_wf_repair: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--campaigns", default="", help="через запятую; пусто - все найденные")
    ap.add_argument("--no-cards", action="store_true", help="только ранги, без чтения IS-карточек")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T265_wf_repair.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    dirs = []
    if a.campaigns:
        dirs = [os.path.join(ROOT, "run_catalog", c.strip()) for c in a.campaigns.split(",") if c.strip()]
    else:
        for g in CAMPAIGN_GLOBS:
            dirs += [os.path.dirname(p) for p in sorted(glob.glob(os.path.join(ROOT, g)))]
    eps = episodes()
    all_rows, parts, reg = [], [], {}
    for d in dirs:
        rows = apply_rules(fold_rows(d, with_cards=not a.no_cards))
        if not rows:
            continue
        name = os.path.basename(d)
        whole = tally(rows)
        fit, judge = split_by_episode(rows, eps)
        parts.append(render(name, rows, whole, tally(rows, fit), tally(rows, judge), len(fit), len(judge)))
        reg[name] = {"folds": len(rows), "whole": whole,
                     "fit_folds": fit, "judge_folds": judge}
        all_rows += rows
        print("[T-265] %s: фолдов %d" % (name, len(rows)), flush=True)
    if not all_rows:
        print("кампаний с пригодными фолдами не найдено")
        return 1
    whole = tally(all_rows)
    fit, judge = split_by_episode(all_rows, eps)
    head = render("ВСЕ КАМПАНИИ", all_rows, whole, tally(all_rows, fit), tally(all_rows, judge),
                  len(fit), len(judge))
    txt = head + "\n" + "\n".join(parts)
    print(head, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    rp = os.path.join(ROOT, REGISTRY)
    os.makedirs(os.path.dirname(rp), exist_ok=True)
    io.open(rp, "w", encoding="utf-8", newline="\n").write(
        json.dumps({"campaigns": reg, "all": whole}, ensure_ascii=False, indent=1))
    print("отчёт:", os.path.relpath(a.out, ROOT), "| реестр:", REGISTRY)
    return 0


if __name__ == "__main__":
    sys.exit(main())
