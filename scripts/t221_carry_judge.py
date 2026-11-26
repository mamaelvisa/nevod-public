# -*- coding: utf-8 -*-
"""T-221 p.2: judge a carry-over recompute of a walk-forward campaign against its
flat base, leg by leg. Both catalogs carry wf_state.json with `folds[foldN].oos_rows`
(one row per OOS leg: run_id, oos_net, oos_net_liq, oos_trades ...); the *_CARRY
catalog's legs inherited the previous fold's open baskets of the same config.

Questions the accept field asks, answered by COUNTS (the standing rule):
  * how many legs changed the SIGN of their OOS net_liq;
  * in how many folds the WINNER (best net_liq) changed;
  * the campaign sum, judged the honest way for a chain - net of every fold but the
    last plus net_liq of the last (a naive net_liq sum prices the cut hang twice).

    python -X utf8 scripts/t221_carry_judge.py run_catalog/T40A_EURCAD_PASSFOLD
    python -X utf8 scripts/t221_carry_judge.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT, "docs", "reports", "T221_carry_judge.txt")


def rows_by_fold(state: dict) -> dict:
    out = {}
    for name, f in (state.get("folds") or {}).items():
        if not isinstance(f, dict):
            continue
        rows = {}
        for r in f.get("oos_rows") or []:
            if isinstance(r, dict) and r.get("run_id") and r.get("error") in (None, "", False):
                rows[r["run_id"]] = r
        if rows:
            out[name] = rows
    return out


def _n(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def chain_value(row: dict, last: bool):
    """One fold's share of a carry chain's sum: oos_net for every fold but the
    last, oos_net_liq for the last. A basket hanging over a fold boundary is
    priced at its close in the fold that closes it; adding the cut fold's
    net_liq on top would price that hang twice. The ONE copy of the rule -
    t253 column A uses it too (dw-06, rv-drivers-4 F02)."""
    return _n(row.get("oos_net_liq" if last else "oos_net"))


def chain_sum(fold_rows: list) -> float:
    """Sum of a chain from its per-fold rows IN FOLD ORDER (see chain_value);
    a fold whose needed value is missing adds nothing."""
    n = len(fold_rows)
    return sum(chain_value(r, i == n - 1) or 0.0 for i, r in enumerate(fold_rows))


def judge(base: dict, carry: dict) -> dict:
    """Paired counts over the legs both catalogs hold."""
    folds = sorted(set(rows_by_fold(base)) & set(rows_by_fold(carry)), key=lambda k: int(k[4:]) if k[4:].isdigit() else 0)
    b_all, c_all = rows_by_fold(base), rows_by_fold(carry)
    legs = sign_flips = better = worse = 0
    winner_changed = []
    per_fold = []
    chain_sum_base = chain_sum_carry = 0.0
    for i, fk in enumerate(folds):
        b, c = b_all[fk], c_all[fk]
        common = sorted(set(b) & set(c))
        if not common:
            continue
        fb = fc = 0
        for rid in common:
            nb, nc = _n(b[rid].get("oos_net_liq")), _n(c[rid].get("oos_net_liq"))
            if nb is None or nc is None:
                continue
            legs += 1
            if (nb > 0) != (nc > 0):
                sign_flips += 1
            if nc > nb:
                better += 1
            elif nc < nb:
                worse += 1
        wb = max(common, key=lambda r: _n(b[r].get("oos_net_liq")) or float("-inf"))
        wc = max(common, key=lambda r: _n(c[r].get("oos_net_liq")) or float("-inf"))
        if wb != wc:
            winner_changed.append(fk)
        last = (i == len(folds) - 1)
        sb = sum(chain_value(b[r], last) or 0.0 for r in common)
        sc = sum(chain_value(c[r], last) or 0.0 for r in common)
        chain_sum_base += sb
        chain_sum_carry += sc
        per_fold.append((fk, len(common), wb, wc, sum(_n(b[r].get("oos_net_liq")) or 0.0 for r in common),
                         sum(_n(c[r].get("oos_net_liq")) or 0.0 for r in common)))
    return {"folds": len(folds), "legs": legs, "sign_flips": sign_flips, "better": better, "worse": worse,
            "winner_changed": winner_changed, "per_fold": per_fold,
            "chain_sum_base": chain_sum_base, "chain_sum_carry": chain_sum_carry}


def render(base_name: str, v: dict) -> str:
    L = ["ПЕРЕНОС КОРЗИН МЕЖДУ ФОЛДАМИ (T-221 п.2): %s против %s_CARRY, парно по ногам OOS" % (base_name, base_name), ""]
    L.append("фолдов %d, ног %d: знак net_liq сменился у %d ног; цепь лучше плоской у %d, хуже у %d; победитель сменился в %d фолдах (%s)"
             % (v["folds"], v["legs"], v["sign_flips"], v["better"], v["worse"], len(v["winner_changed"]),
                ", ".join(v["winner_changed"]) or "-"))
    L.append("сумма кампании (net всех фолдов кроме последнего + net_liq последнего): плоская %.1f, цепь %.1f, дельта %+.1f"
             % (v["chain_sum_base"], v["chain_sum_carry"], v["chain_sum_carry"] - v["chain_sum_base"]))
    L.append("")
    L.append("%-7s %4s %-10s %-10s %10s %10s" % ("фолд", "ног", "побед.база", "побед.цепь", "sum liq б", "sum liq ц"))
    for fk, n, wb, wc, sb, sc in v["per_fold"]:
        L.append("%-7s %4d %-10s %-10s %10.1f %10.1f" % (fk, n, wb, wc, sb, sc))
    L.append("")
    L.append("ЧИТАТЬ ТАК: у цепи каждая нога стартует с корзин той же конфигурации из предыдущего фолда (грация 0),")
    L.append("у плоской - с пустого счёта и грацией 21 день; sum liq по фолду - справка, сумму цепи судят по формуле выше.")
    return "\n".join(L) + "\n"


def summarize_all(suffix: str = "_CARRY") -> int:
    """One table over every campaign that has a carry twin: the paired counts
    the accept asks for, side by side, plus the campaign totals."""
    import glob
    rows = []
    for state in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "*" + suffix, "wf_state.json"))):
        cdir = os.path.dirname(state)
        bdir = cdir[:-len(suffix)]
        if not os.path.exists(os.path.join(bdir, "wf_state.json")):
            continue
        try:
            b = json.load(io.open(os.path.join(bdir, "wf_state.json"), encoding="utf-8"))
            c = json.load(io.open(state, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        v = judge(b, c)
        rows.append((os.path.basename(bdir), v))
    L = ["ПЕРЕНОС КОРЗИН ПО ВСЕМ КАМПАНИЯМ С ЦЕПЬЮ (T-221): парно по ногам OOS, плоская база против цепи", ""]
    L.append("%-24s %5s %4s %7s %6s %5s %8s %11s %11s %8s" % ("кампания", "фолд.", "ног", "знак+-", "лучше", "хуже", "побед.см", "сумма плоск", "сумма цепь", "дельта%"))
    tot = {"folds": 0, "legs": 0, "sign_flips": 0, "better": 0, "worse": 0, "win": 0, "sb": 0.0, "sc": 0.0}
    for name, v in rows:
        sb, sc = v["chain_sum_base"], v["chain_sum_carry"]
        pct = (100.0 * (sc - sb) / abs(sb)) if sb else 0.0
        L.append("%-24s %5d %4d %7d %6d %5d %8d %11.0f %11.0f %+7.1f%%" % (
            name, v["folds"], v["legs"], v["sign_flips"], v["better"], v["worse"], len(v["winner_changed"]), sb, sc, pct))
        tot["folds"] += v["folds"]; tot["legs"] += v["legs"]; tot["sign_flips"] += v["sign_flips"]
        tot["better"] += v["better"]; tot["worse"] += v["worse"]; tot["win"] += len(v["winner_changed"])
        tot["sb"] += sb; tot["sc"] += sc
    pct = (100.0 * (tot["sc"] - tot["sb"]) / abs(tot["sb"])) if tot["sb"] else 0.0
    L.append("%-24s %5d %4d %7d %6d %5d %8d %11.0f %11.0f %+7.1f%%" % (
        "ИТОГО", tot["folds"], tot["legs"], tot["sign_flips"], tot["better"], tot["worse"], tot["win"], tot["sb"], tot["sc"], pct))
    L.append("")
    L.append("ПАРНО: знак net_liq сменился у %d ног из %d; цепь лучше плоской у %d, хуже у %d; победитель фолда сменился в %d фолдах из %d; сумма %+.1f%%."
             % (tot["sign_flips"], tot["legs"], tot["better"], tot["worse"], tot["win"], tot["folds"], pct))
    txt = "\n".join(L) + "\n"
    out = os.path.join(ROOT, "docs", "reports", "T221_carry_all.txt")
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


def self_test() -> int:
    base = {"folds": {"fold0": {"oos_rows": [{"run_id": "a", "oos_net": 10, "oos_net_liq": 5},
                                             {"run_id": "b", "oos_net": 3, "oos_net_liq": 3}]},
                      "fold1": {"oos_rows": [{"run_id": "a", "oos_net": -4, "oos_net_liq": -6},
                                             {"run_id": "b", "oos_net": 2, "oos_net_liq": 2}]}}}
    carry = {"folds": {"fold0": {"oos_rows": [{"run_id": "a", "oos_net": 10, "oos_net_liq": 5},
                                              {"run_id": "b", "oos_net": 3, "oos_net_liq": 3}]},
                       "fold1": {"oos_rows": [{"run_id": "a", "oos_net": 1, "oos_net_liq": 1},
                                              {"run_id": "b", "oos_net": 2, "oos_net_liq": -1}]}}}
    v = judge(base, carry)
    assert v["folds"] == 2 and v["legs"] == 4 and v["sign_flips"] == 2, v
    assert v["better"] == 1 and v["worse"] == 1 and v["winner_changed"] == ["fold1"], v
    assert abs(v["chain_sum_base"] - (13 + (-4))) < 1e-9 and abs(v["chain_sum_carry"] - (13 + 0)) < 1e-9, v
    txt = render("X", v)
    assert "знак net_liq сменился у 2 ног" in txt and "победитель сменился в 1 фолдах (fold1)" in txt
    print("самопроверка t221_carry_judge: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base", nargs="?", help="run_catalog/<кампания> (плоская база); цепь берётся из <кампания>_CARRY")
    ap.add_argument("--carry-suffix", default="_CARRY")
    ap.add_argument("--all", action="store_true", help="все каталоги run_catalog с близнецом <имя>_CARRY - одной таблицей")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.all:
        return summarize_all(a.carry_suffix)
    if not a.base:
        ap.error("нужен путь базы")
    base_dir = a.base.rstrip("/\\")
    b = json.load(io.open(os.path.join(base_dir, "wf_state.json"), encoding="utf-8"))
    c = json.load(io.open(os.path.join(base_dir + a.carry_suffix, "wf_state.json"), encoding="utf-8"))
    v = judge(b, c)
    txt = render(os.path.basename(base_dir), v)
    io.open(REPORT, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(REPORT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
