# -*- coding: utf-8 -*-
"""T-491 ROW 22 (red team, FINDINGS T-481.2): WHICH FLAGGED ROWS COULD THE T-481 FLOOR DEFECT HAVE MOVED - MEASURED ARM BY ARM.

FINDINGS T-481.2 said the registry rows carrying the signature 'floor above the deposit' are losing runs, so "the top of the list
(champion selection) is not touched". The red team (row 22) read the census: 714 of the 3 027 flagged rows are PROFITABLE by the
registry's own `profit` column, and for a profitable run an inflated floor LOWERS income/floor - the claim was derived from a sign,
not measured.

A registry row is ONE ARM of a card (a deposit and its floor). Here every flagged row is found inside its card by (deposit, floor) and
classified from the card itself, per arm:
  T481    the arm's own stop-out block says stopped AND the run carries --truncate-at-stop-out - the ONLY case the engine fix changes
          (T-481.1: the floor of a run without truncation is unchanged to the cent);
  stopped stop-out without truncation (a post-run check on an unconstrained tester: the floor is what the tester drew);
  alive   no stop-out (the floor is real, whatever its ratio to the deposit).
The money is the arm's LIQUIDATION profit (net_profit_liquidation), which the champion criterion reads - the registry's `profit` counts
closed baskets only and is the wrong quantity for this question.

For every T481 arm that is profitable by liquidation its place among the rows of its own catalog (liquidation / floor of each card's
scoring arm) is taken before and after the correction (floor = deposit - equity at the breach: T-481.1, "exactly the real drawdown at
the breach"); every T481 row of the catalog is corrected together, so the comparison is paired.

    python -X utf8 scripts/t491_row22_truncated.py --self-test
    python -X utf8 scripts/t491_row22_truncated.py
"""
# table:ok - a census of registry rows by an engine-defect footprint, no arms compared and no money verdict
# book:ok - the money here is only the SIGN and the place of a run inside its OWN catalog (one cost world per catalog, compared before and after one engine correction); nothing is compared across cost books
import argparse
import collections
import glob
import io
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T491_row22_truncated.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T491_row22_truncated.json")
QUERY = ("SELECT r.file_path, t.run_id, t.deposit, t.equity_dd, t.profit "
         "FROM runs r JOIN test_runs t ON t.run_id = r.run_id")
#: a catalog is ranked whole only when it is small: the 2 500-card campaigns are not read card by card
MAX_RANKED_ROWS = 1500
T481, STOPPED, ALIVE = "T481", "stopped", "alive"


def is_flagged(deposit, floor) -> bool:
    """The T-481 footprint of the census: the equity floor exceeds the deposit (a lower bound of the defect)."""
    return bool(deposit) and floor is not None and abs(float(floor)) > float(deposit) * 1.0000001


def find_arm(card: dict, deposit, floor):
    """(index, arm) of the card's test run with this deposit and floor, or (None, None)."""
    for i, t in enumerate(card.get("test_runs") or []):
        try:
            if (abs(float(t.get("deposit") or 0) - float(deposit)) < 1e-6
                    and abs(abs(float(t.get("equity_max_drawdown") or 0)) - abs(float(floor))) < 0.02):
                return i, t
        except (TypeError, ValueError):
            continue
    return None, None


def stop_parts(card: dict, arm: dict) -> tuple:
    """(outer, outcome) of one arm's stop-out block. Optimizer cards keep it inside the arm, dispatcher cards in the payload.
    The equity left at the breach (combined_equity_usd) sits in the OUTER dict, the verdict (stopped_out) and the profit
    withdrawn by then in `outcome` - the census of 29.09 first read the equity from the wrong level and corrected nothing."""
    so = arm.get("stop_out") if isinstance(arm.get("stop_out"), dict) else None
    if so is None:
        so = (card.get("payload") or {}).get("stop_out")
    so = so if isinstance(so, dict) else {}
    return so, (so.get("outcome") if isinstance(so.get("outcome"), dict) else so)


def run_flags(card: dict) -> list:
    first = ((card.get("test_runs") or [{}])[0]) or {}
    return card.get("worker_flags") or first.get("worker_flags") or []


def classify_arm(card: dict, arm: dict) -> str:
    so, out = stop_parts(card, arm)
    if not out.get("stopped_out"):
        return ALIVE
    flags = run_flags(card)
    if "--truncate-at-stop-out" in flags:
        return T481
    if not flags:
        # an older card with no recorded flags: the numbers tell a truncation - a run cut at the breach reports
        # income = equity at the breach + profit withdrawn by then - deposit (t481_verdict_census.classify: V6_GBPCAD
        # 1eca9e76, -9 650.18 = 349.82 - 10 000); the absence of flags alone proves nothing, the match does
        liq, dep, eq = liquidation(arm), arm.get("deposit"), so.get("combined_equity_usd")
        try:
            cut = float(eq) + float(out.get("withdrawn_profit_at_breach") or 0.0) - float(dep)
            if liq is not None and abs(liq - cut) <= max(1.0, 0.001 * float(dep)):
                return T481
        except (TypeError, ValueError):
            pass
    return STOPPED


def liquidation(arm: dict):
    v = arm.get("net_profit_liquidation", arm.get("net_profit"))
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def corrected_floor(card: dict, arm: dict):
    """Floor of a truncated arm once the breach is counted once: the deposit less the equity left at the breach."""
    eq = stop_parts(card, arm)[0].get("combined_equity_usd")
    try:
        f = float(arm.get("deposit")) - float(eq)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def score(liq, floor):
    if liq is None or not floor:
        return None
    return liq / abs(float(floor))


def ranks(rows: list, key: str) -> dict:
    """Place (1 = best) of every row by rows[i][key]; equal scores share the better place, a row with no score goes last."""
    vals = [(r[key] if r[key] is not None else float("-inf")) for r in rows]
    return {i: 1 + sum(1 for v in vals if v > vals[i]) for i in range(len(rows))}


def catalog_rows(root: str, cat: str, load) -> list:
    """Every card of a small catalog as a scored row (arm 0 = the scoring arm); a T481 arm also gets its corrected score."""
    db = os.path.join(root, "run_catalog", cat, "registry.sqlite3")
    con = sqlite3.connect("file:%s?mode=ro" % db.replace(chr(92), "/"), uri=True)
    try:
        got = con.execute("SELECT r.file_path, t.run_id FROM runs r JOIN test_runs t ON t.run_id = r.run_id").fetchall()
    finally:
        con.close()
    seen, out = set(), []
    for fp, rid in got:
        if fp in seen:
            continue
        seen.add(fp)
        card = load(os.path.join(root, fp.replace(chr(92), os.sep)))
        trs = card.get("test_runs") or []
        if not trs:
            continue
        arm = trs[0]
        liq, fl = liquidation(arm), arm.get("equity_max_drawdown")
        cf = corrected_floor(card, arm) if classify_arm(card, arm) == T481 else None
        out.append({"run_id": rid, "liq": liq, "floor": fl, "before": score(liq, fl),
                    "after": score(liq, cf) if cf else score(liq, fl), "t481": cf is not None})
    return out


def scan(root: str = ROOT, load=None) -> dict:
    """Read every flagged registry row from its card and classify its arm; collect the T481 arms profitable by liquidation."""
    if load is None:
        import champion_judge
        load = champion_judge.load_card
    regs = sorted(glob.glob(os.path.join(root, "run_catalog", "**", "registry.sqlite3"), recursive=True))
    cnt, prof, per_cat = collections.Counter(), collections.Counter(), collections.Counter()
    hot, unread = [], 0
    for p in regs:
        cat = os.path.relpath(os.path.dirname(p), os.path.join(root, "run_catalog")).replace(chr(92), "/")
        try:
            con = sqlite3.connect("file:%s?mode=ro" % p.replace(chr(92), "/"), uri=True)
            try:
                rows = con.execute(QUERY).fetchall()
            finally:
                con.close()
        except sqlite3.Error:
            continue
        seen, last = set(), (None, None)
        for fp, rid, dep, dd, pr in rows:
            if not is_flagged(dep, dd) or (fp, dep, dd, pr) in seen:
                continue
            seen.add((fp, dep, dd, pr))
            try:
                if last[0] != fp:
                    last = (fp, load(os.path.join(root, fp.replace(chr(92), os.sep))))
                card = last[1]
            except Exception:                                  # noqa: BLE001 - an unreadable card is counted, not hidden
                unread += 1
                continue
            i, arm = find_arm(card, dep, dd)
            if arm is None:
                cnt["arm not found"] += 1
                continue
            cls, liq = classify_arm(card, arm), liquidation(arm)
            sign = "liq>0" if (liq is not None and liq > 0) else "liq<=0"
            cnt[(cls, sign)] += 1
            if sum(v for k, v in cnt.items() if isinstance(k, tuple)) % 250 == 0:
                print("  прочитано рук: %d (реестр %s)" % (sum(v for k, v in cnt.items() if isinstance(k, tuple)), cat),
                      file=sys.stderr, flush=True)
            if (pr or 0.0) >= 0.0:
                prof[(cls, sign)] += 1
            if cls == T481 and liq is not None and liq > 0:
                hot.append({"catalog": cat, "run_id": rid, "arm": i, "deposit": float(dep), "floor": float(dd), "liq": liq,
                            "floor_corrected": corrected_floor(card, arm), "registry_profit": pr})
                per_cat[cat] += 1
    return {"registries": len(regs), "counts": cnt, "profitable_by_registry": prof, "hot": hot, "unread": unread,
            "hot_catalogs": per_cat}


def place_hot(root: str, res: dict, load=None) -> None:
    """Rank every hot row (T481 arm, profitable by liquidation) among its catalog before and after the correction."""
    if load is None:
        import champion_judge
        load = champion_judge.load_card
    cache = {}
    for h in res["hot"]:
        h["rank_before"] = h["rank_after"] = h["of"] = None
        if h["arm"] != 0:                       # a small-deposit arm of a card is not what the campaign scored
            h["scoring"] = False
            continue
        h["scoring"] = True
        cat = h["catalog"]
        if cat not in cache:
            db = os.path.join(root, "run_catalog", cat, "registry.sqlite3")
            con = sqlite3.connect("file:%s?mode=ro" % db.replace(chr(92), "/"), uri=True)
            try:
                n = con.execute("SELECT COUNT(DISTINCT file_path) FROM runs").fetchone()[0]
            finally:
                con.close()
            cache[cat] = catalog_rows(root, cat, load) if n <= MAX_RANKED_ROWS else None
        rows = cache[cat]
        if rows is None:
            continue
        rb, ra = ranks(rows, "before"), ranks(rows, "after")
        idx = next((k for k, r in enumerate(rows) if r["run_id"] == h["run_id"] and r["floor"] is not None
                    and abs(abs(float(r["floor"])) - abs(h["floor"])) < 0.02), None)
        h["of"] = len(rows)
        if idx is not None:
            h["rank_before"], h["rank_after"] = rb[idx], ra[idx]
        # who holds place 1 in the catalog before and after (every T481 row of the catalog corrected together)
        top_b = sorted(k for k, v in rb.items() if v == 1)
        top_a = sorted(k for k, v in ra.items() if v == 1)
        h["top1_before"] = ",".join(rows[k]["run_id"][:8] for k in top_b)
        h["top1_after"] = ",".join(rows[k]["run_id"][:8] for k in top_a)
        h["top1_changed"] = h["top1_before"] != h["top1_after"]


def champion_arms(root: str, load=None) -> dict:
    """Flagged rows of the champion catalogs: whose run, which arm (arm 0 is the scoring arm of the campaign)."""
    if load is None:
        import champion_judge
        load = champion_judge.load_card
    out = collections.Counter()
    path = os.path.join(root, "run_catalog", "T215_CHAMPIONS", "champions.json")
    for c in json.load(io.open(path, encoding="utf-8")):
        db = os.path.join(root, "run_catalog", c["catalog"], "registry.sqlite3")
        con = sqlite3.connect("file:%s?mode=ro" % db.replace(chr(92), "/"), uri=True)
        try:
            got = con.execute(QUERY).fetchall()
        finally:
            con.close()
        for fp, rid, dep, dd, pr in got:
            if not is_flagged(dep, dd):
                continue
            i, _arm = find_arm(load(os.path.join(root, fp.replace(chr(92), os.sep))), dep, dd)
            out[("champion run" if rid == c["run_id"] else "another run",
                 "scoring arm 0" if i == 0 else "other arm")] += 1
    return dict(out)


def money(x) -> str:
    """A floor as text: the imported community catalogs carry floors of 1e63 and more (a runaway account), which would
    print as sixty-digit numbers and break the table."""
    return "%.0f" % x if abs(x) < 1e12 else "%.1e" % x


def render(res: dict, champ: dict) -> str:
    import provenance
    cnt, prof = res["counts"], res["profitable_by_registry"]
    total = sum(v for k, v in cnt.items() if isinstance(k, tuple))
    n_t481 = cnt.get((T481, "liq>0"), 0) + cnt.get((T481, "liq<=0"), 0)
    L = ["T-491 СТРОКА 22: КАКИЕ ПОМЕЧЕННЫЕ СТРОКИ ДВОЙНОЙ СЧЁТ ПОЛА T-481 МОГ СДВИНУТЬ - ЗАМЕР ПО РУКАМ КАРТОЧЕК",
         provenance.stamp(profile="реестры run_catalog/**/registry.sqlite3 и карточки рук",
                          units={"реестров": res["registries"], "помеченных рук": total,
                                 "карточек не прочитано": res["unread"]},
                          window="все окна реестров", source="run_catalog/**"), "",
         "Помечена рука с полом больше депозита. Класс берётся из самой карточки: T481 - стоп-аут С обрезкой (единственный случай,",
         "который правка движка меняет), stopped - стоп-аут без обрезки, alive - стоп-аута нет. Деньги - ЛИКВИДАЦИОННЫЙ доход руки.",
         "", "  %-10s %14s %14s %18s" % ("класс", "ликвид. > 0", "ликвид. <= 0", "из них profit >= 0")]
    for cls in (T481, STOPPED, ALIVE):
        L.append("  %-10s %14d %14d %18d" % (cls, cnt.get((cls, "liq>0"), 0), cnt.get((cls, "liq<=0"), 0),
                                              prof.get((cls, "liq>0"), 0) + prof.get((cls, "liq<=0"), 0)))
    L += ["", "ИТОГО помеченных рук %d; из них T481 %d, прибыльных по ликвидации среди T481: %d (%.1f%%)" % (
              total, n_t481, cnt.get((T481, "liq>0"), 0), 100.0 * cnt.get((T481, "liq>0"), 0) / max(n_t481, 1)),
          "Рук с profit >= 0 по полю реестра: %d; T481 среди них: %d" % (
              sum(prof.values()), prof.get((T481, "liq>0"), 0) + prof.get((T481, "liq<=0"), 0)),
          "Рук, которые карточка не отдала (рука не найдена / карточка не читается): %d / %d" % (
              cnt.get("arm not found", 0), res["unread"]), "",
          "T481-РУКИ, ПРИБЫЛЬНЫЕ ПО ЛИКВИДАЦИИ (единственные, чей счёт исправление могло бы сдвинуть вверх), место среди карточек каталога:",
          "  %-34s %-9s %4s %8s %11s %10s %9s %8s %7s" % (
              "каталог", "прогон", "рука", "депозит", "пол записан", "пол верный", "ликвид.", "место", "после")]
    moved = 0
    for h in sorted(res["hot"], key=lambda x: (x["catalog"], x["run_id"], x["deposit"])):
        rb, ra = h.get("rank_before"), h.get("rank_after")
        moved += 1 if (rb is not None and ra is not None and rb != ra) else 0
        if not h.get("scoring", True):
            place, after = "не оценочная рука", "-"
        elif rb is None:
            place, after = "не считали", "-"
        else:
            place, after = "%s/%s" % (rb, h.get("of")), str(ra)
        L.append("  %-34s %-9s %4d %8.0f %11s %10s %9s %8s %7s" % (
            h["catalog"][:34], h["run_id"][:8], h["arm"], h["deposit"], money(h["floor"]),
            "%.0f" % h["floor_corrected"] if h["floor_corrected"] else "?", money(h["liq"]), place, after))
    n_rank = sum(1 for h in res["hot"] if h.get("rank_before") is not None)
    tops = {}
    for h in res["hot"]:
        if h.get("scoring") and h.get("top1_before") is not None:
            tops[h["catalog"]] = (h["top1_before"], h["top1_after"], h["top1_changed"], h["of"])
    community = [c for c in tops if c.endswith("_community")]
    L += ["", "МЕСТО СДВИНУЛОСЬ у %d из %d T481-рук, прибыльных по ликвидации и имеющих место среди оценочных рук каталога (всего таких %d)"
          % (moved, n_rank, len(res["hot"])), "",
          "МЕСТО 1 КАТАЛОГА (каждый T481 каталога исправлен вместе): каталогов с такими руками, у которых считали место: %d; из них место 1 "
          "СМЕНИЛО прогон: %d; без импортированных community-каталогов (не кампании отбора): %d из %d" % (
              len(tops), sum(1 for v in tops.values() if v[2]),
              sum(1 for c, v in tops.items() if v[2] and c not in community), len(tops) - len(community))]
    for c, v in sorted(tops.items()):
        if v[2]:
            L.append("  место 1 сменилось: %-34s (из %d карточек) %s -> %s" % (c[:34], v[3], v[0], v[1]))
    L += ["",
          "ФЛАГИ В КАТАЛОГАХ ЧЕМПИОНОВ (T215_CHAMPIONS): чья карточка и какая рука; рука 0 - оценочная рука кампании:"]
    for k, v in sorted(champ.items()):
        L.append("  %-14s %-16s %4d" % (k[0], k[1], v))
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    # --- classification per ARM: one card, three arms, three classes
    flags = ["--check-stop-out", "--truncate-at-stop-out"]
    card = {"worker_flags": flags, "test_runs": [
        {"deposit": 10000.0, "equity_max_drawdown": 30000.0, "net_profit_liquidation": 500.0,
         "stop_out": {"combined_equity_usd": 120.0, "outcome": {"stopped_out": True}}},
        {"deposit": 500.0, "equity_max_drawdown": 900.0, "net_profit_liquidation": 40.0,
         "stop_out": {"outcome": {"stopped_out": False}}},
        {"deposit": 700.0, "equity_max_drawdown": 800.0, "net_profit_liquidation": -20.0, "stop_out": {}}]}
    i, a0 = find_arm(card, 10000.0, 30000.0)
    assert i == 0 and classify_arm(card, a0) == T481
    i1, a1 = find_arm(card, 500.0, 900.0)
    assert i1 == 1 and classify_arm(card, a1) == ALIVE
    assert find_arm(card, 123.0, 1.0) == (None, None)
    nt = {"worker_flags": ["--check-stop-out"], "test_runs": [dict(a0)]}    # the same stopped arm, run NOT truncated
    assert classify_arm(nt, nt["test_runs"][0]) == STOPPED
    # a card with NO recorded flags: a truncation is told by the numbers (income = equity at breach + withdrawn - deposit)
    old_cut = {"test_runs": [{"deposit": 10000.0, "equity_max_drawdown": 25000.0, "net_profit_liquidation": -9650.0,
                              "stop_out": {"combined_equity_usd": 350.0,
                                           "outcome": {"stopped_out": True, "withdrawn_profit_at_breach": 0.0}}}]}
    assert classify_arm(old_cut, old_cut["test_runs"][0]) == T481
    old_cut["test_runs"][0]["net_profit_liquidation"] = 2500.0              # the numbers do NOT match a truncation
    assert classify_arm(old_cut, old_cut["test_runs"][0]) == STOPPED
    assert abs(corrected_floor(card, a0) - 9880.0) < 1e-9 and corrected_floor(card, a1) is None
    assert is_flagged(10000, 30000) and not is_flagged(10000, 9999) and not is_flagged(0, 5) and not is_flagged(1, None)
    assert money(1234.4) == "1234" and money(6.3e63) == "6.3e+63" and money(-2.5e12) == "-2.5e+12"
    # --- ranks: equal scores share the better place, a missing score goes last
    rs = [{"k": 1.0}, {"k": 3.0}, {"k": 3.0}, {"k": None}]
    assert ranks(rs, "k") == {0: 3, 1: 1, 2: 1, 3: 4}, ranks(rs, "k")
    # --- a synthetic root: one small catalog whose flagged truncated row is profitable and OVERTAKES a clean row once corrected
    d = tempfile.mkdtemp()
    cat = os.path.join(d, "run_catalog", "C1")
    os.makedirs(cat)

    def mk(rid, dep, fl, liq, stop=None, eq=None):
        t = {"deposit": dep, "equity_max_drawdown": fl, "net_profit_liquidation": liq, "net_profit": liq}
        if stop is not None:
            t["stop_out"] = {"combined_equity_usd": eq, "outcome": {"stopped_out": stop}}
        p = os.path.join(cat, rid + ".json")
        io.open(p, "w", encoding="utf-8").write(json.dumps({"run_id": rid, "worker_flags": flags, "test_runs": [t]}))
        return p
    pa = mk("aaaa1111", 10000.0, 40000.0, 800.0, True, 100.0)     # flagged, truncated, profitable: 800/40000 = 0.02 -> 800/9900 = 0.081
    pb = mk("bbbb2222", 10000.0, 9000.0, 300.0, False, None)     # clean: 300/9000 = 0.033
    pc = mk("cccc3333", 10000.0, 20000.0, -900.0, True, 100.0)   # flagged, truncated, losing
    con = sqlite3.connect(os.path.join(cat, "registry.sqlite3"))
    con.execute("CREATE TABLE runs (run_id TEXT, file_path TEXT)")
    con.execute("CREATE TABLE test_runs (run_id TEXT, deposit REAL, equity_dd REAL, profit REAL)")
    for rid, p, dep, fl, pr in (("aaaa1111", pa, 10000.0, 40000.0, 800.0), ("bbbb2222", pb, 10000.0, 9000.0, 300.0),
                                ("cccc3333", pc, 10000.0, 20000.0, -900.0)):
        con.execute("INSERT INTO runs VALUES (?, ?)", (rid, os.path.relpath(p, d)))
        con.execute("INSERT INTO test_runs VALUES (?, ?, ?, ?)", (rid, dep, fl, pr))
    con.commit()
    con.close()

    def load(p):
        return json.loads(io.open(p, encoding="utf-8").read())
    res = scan(d, load)
    assert res["counts"][(T481, "liq>0")] == 1 and res["counts"][(T481, "liq<=0")] == 1, res["counts"]
    assert len(res["hot"]) == 1 and res["hot"][0]["run_id"] == "aaaa1111"
    place_hot(d, res, load)
    h = res["hot"][0]
    # before: 0.02 < 0.033 -> place 2 of 3; after: 0.0808 > 0.033 -> place 1 (the loser stays last): the correction MOVES it up
    assert (h["rank_before"], h["rank_after"], h["of"]) == (2, 1, 3), h
    print("самопроверка t491_row22_truncated: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = scan()
    place_hot(ROOT, res)
    champ = champion_arms(ROOT)
    text = render(res, champ)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(text)
    counts = {"%s|%s" % k: v for k, v in res["counts"].items() if isinstance(k, tuple)}
    io.open(OUT_JSON, "w", encoding="utf-8", newline=chr(10)).write(json.dumps(
        {"counts": counts, "hot": res["hot"], "champions": {"%s|%s" % k: v for k, v in champ.items()},
         "unread": res["unread"]}, ensure_ascii=False, indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
