# -*- coding: utf-8 -*-
"""Т80/Ш2: две базы карточек рядом, ПАРНО, по одной и той же выборке.

Зачем отдельный скрипт, а не два прогона t80_depth_stats.py: прошлая сессия
четыре раза подряд сравнила «реализованное» одной стороны со «всем» другой
и четыре раза получила выдуманный эффект. Здесь сравнение строится только по
карточкам, которые есть В ОБЕИХ базах, и печатает, сколько карточек
отброшено как непарные, - чтобы асимметрия была видна, а не подразумевалась.

    python -X utf8 scripts/t80_depth_compare.py \
        run_catalog/T80_PILOT_VC15_OLD run_catalog/T80_PILOT_VC15 \
        --names "старый движок" "движок 14.08"
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(card_dir):
    """{(symbol, run_id): [cycles]} - one entry per card."""
    out = {}
    pattern = os.path.join(ROOT, card_dir, "*.json")
    for p in glob.glob(pattern):
        if os.path.basename(p) == "manifest.json":
            continue
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
        except Exception:                                      # noqa: BLE001
            continue
        cyc = []
        for tr in doc.get("test_runs") or []:
            if tr.get("engine") == "mt5":
                continue
            cyc += [c for c in (tr.get("cycles") or []) if c.get("levels")]
        if cyc:
            out[(doc.get("symbol"), doc.get("run_id"))] = cyc
    return out


def curve(cycles, max_d):
    """d -> (reached, hangs) over the given cycles."""
    rows = {}
    for d in range(1, max_d + 1):
        reached = [c for c in cycles if c["levels"] >= d]
        if not reached:
            continue
        rows[d] = (len(reached), sum(1 for c in reached if not c.get("closed")))
    return rows


def render(buf, title, a_cyc, b_cyc, name_a, name_b):
    w = buf.write
    max_d = max([c["levels"] for c in a_cyc + b_cyc] or [1])
    ca, cb = curve(a_cyc, max_d), curve(b_cyc, max_d)
    ha = sum(1 for c in a_cyc if not c.get("closed"))
    hb = sum(1 for c in b_cyc if not c.get("closed"))
    w(f"\n=== {title} ===\n")
    w(f"  {name_a}: корзин {len(a_cyc):,}, висяков {ha}\n")
    w(f"  {name_b}: корзин {len(b_cyc):,}, висяков {hb}\n")
    d_baskets = len(b_cyc) - len(a_cyc)
    rel = (100.0 * d_baskets / len(a_cyc)) if a_cyc else float("nan")
    w(f"  СДВИГ БАЗЫ: корзин {d_baskets:+,} ({rel:+.2f}%), висяков {hb - ha:+d}\n\n")
    w(f"   d {'дошло ' + name_a:>22} {'дошло ' + name_b:>22}   "
      f"{'висяков':>16}   {'P(висяк) ' + name_a:>20} {'P(висяк) ' + name_b:>20}\n")
    for d in sorted(set(ca) | set(cb)):
        ra, hga = ca.get(d, (0, 0))
        rb, hgb = cb.get(d, (0, 0))
        if d <= 5 and not (hga or hgb):
            continue
        pa = 100.0 * hga / ra if ra else float("nan")
        pb = 100.0 * hgb / rb if rb else float("nan")
        w(f" {d:>3} {ra:>22,} {rb:>22,}   {hga:>7} -> {hgb:<6}   "
          f"{pa:>19.3f}% {pb:>19.3f}%\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dir_a")
    ap.add_argument("dir_b")
    ap.add_argument("--names", nargs=2, default=["A", "B"])
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    A, B = load(a.dir_a), load(a.dir_b)
    common = sorted(set(A) & set(B))
    only_a, only_b = sorted(set(A) - set(B)), sorted(set(B) - set(A))

    buf = io.StringIO()
    buf.write("Т80/Ш2: парная сверка баз карточек\n")
    buf.write(f"  A = {a.dir_a}  ({a.names[0]})\n")
    buf.write(f"  B = {a.dir_b}  ({a.names[1]})\n")
    buf.write(f"\nкарточек: в обеих {len(common)}, только в A {len(only_a)}, "
              f"только в B {len(only_b)}\n")
    if only_a or only_b:
        buf.write("  НЕПАРНЫЕ ОТБРОШЕНЫ - сравнение идёт только по общим карточкам\n")
        for k in only_a[:10]:
            buf.write(f"    только A: {k[0]} {k[1]}\n")
        for k in only_b[:10]:
            buf.write(f"    только B: {k[0]} {k[1]}\n")
    if not common:
        buf.write("\nОБЩИХ КАРТОЧЕК НЕТ - сравнивать нечего\n")
        print(buf.getvalue())
        return 1

    by_symbol = {}
    for sym, rid in common:
        by_symbol.setdefault(sym, []).append((sym, rid))

    for sym in sorted(by_symbol):
        keys = by_symbol[sym]
        a_cyc = [c for k in keys for c in A[k]]
        b_cyc = [c for k in keys for c in B[k]]
        render(buf, f"{sym} ({len(keys)} карточек)", a_cyc, b_cyc, *a.names)
        # PER SIDE, always - not "when they differ visibly". On gold the
        # pooled row is meaningless: buy carries ~1 hang per million baskets
        # and sell carries all the rest, so pooling divides the toxic side's
        # hangs by the healthy side's population and understates the
        # classifier by an order of magnitude. k is chosen per side.
        for side, tag in ((1, "buy"), (-1, "sell")):
            sa = [c for c in a_cyc if c.get("direction") == side]
            sb = [c for c in b_cyc if c.get("direction") == side]
            if not (sa or sb):
                continue
            if not (sum(1 for c in sa if not c.get("closed"))
                    or sum(1 for c in sb if not c.get("closed"))):
                buf.write(f"\n=== {sym} [{tag}]: висяков нет ни в одной базе "
                          f"(корзин {len(sa):,} / {len(sb):,}) ===\n")
                continue
            render(buf, f"{sym} [{tag}] ({len(keys)} карточек)", sa, sb, *a.names)

    # per-card table: a paired shift is far more informative than the pooled
    # one when the sample is small - a pooled count can hide two cards moving
    # in opposite directions
    buf.write("\n=== ПОКАРТОЧНО (парно) ===\n")
    buf.write(f"  {'символ':<8} {'run_id':<10} {'корзин A':>10} {'корзин B':>10} "
              f"{'Δ':>8} {'Δ%':>8} {'висяки A':>9} {'висяки B':>9}\n")
    for sym, rid in common:
        ac, bc = A[(sym, rid)], B[(sym, rid)]
        ha = sum(1 for c in ac if not c.get("closed"))
        hb = sum(1 for c in bc if not c.get("closed"))
        d = len(bc) - len(ac)
        rel = (100.0 * d / len(ac)) if ac else float("nan")
        buf.write(f"  {sym:<8} {rid:<10} {len(ac):>10,} {len(bc):>10,} "
                  f"{d:>+8,} {rel:>+7.2f}% {ha:>9} {hb:>9}\n")

    buf.write("\nЧИТАТЬ ТАК. Сдвиг базы в доли процента означает, что правка\n"
              "движка таблицу глубин не двигает и старую можно считать годной.\n"
              "Сдвиг в разы означает, что k выбиралось по другой популяции\n"
              "корзин и таблицу надо пересчитывать целиком, а не освежать.\n")

    text = buf.getvalue()
    print(text)
    if a.out:
        out = os.path.join(ROOT, a.out) if not os.path.isabs(a.out) else a.out
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
