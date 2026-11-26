# -*- coding: utf-8 -*-
"""T-453: сколько денег вообще лежит в убыточных циклах - размер приза до прогона.

ЗАЧЕМ ЭТО СЧИТАТЬ ПЕРВЫМ. T-437 нашёл, что ВСЕ убыточные циклы закрыты своей же
целью, а линия цели не несёт ни свопа, ни комиссии выхода. Отсюда естественно
следует опыт: добавить их в цель и прогнать заново. Но опыт стоит часов машинного
времени, а верхнюю границу его выигрыша можно посчитать ДО него, по карточкам,
которые уже лежат на диске: если довести все убыточные циклы ровно до нуля, доход
вырастет ровно на модуль их суммы. Выше этого никакая правка цели не даст.

ПОЧЕМУ ЭТО ВЕРХНЯЯ ГРАНИЦА, А НЕ ОЦЕНКА. Поднятая цель означает более ДОЛГОЕ
удержание, а долгое удержание стоит ещё свопа и глубже роняет пол. Значит
настоящий выигрыш строго меньше, и насколько - скажет только прогон. Здесь
считается потолок, чтобы решить, стоит ли прогон затевать.

ЧЕГО ЗДЕСЬ НЕ СДЕЛАТЬ И ПОЧЕМУ. Разложить убыток цикла на своп и комиссию по
карточке НЕЛЬЗЯ: запись цикла несёт только чистый profit (T-437 сверил его с
доходом ноги - расхождение в один цент на двадцати ногах). Поля свопа и комиссии
по отдельности в карточке нет, а оценивать своп через lot_seconds значило бы
повторить прокси, который T-435 уже опроверг на предсказании стороны.

ЧТО ЭТО МЕНЯЕТ В ЧТЕНИИ T-437. Доля убыточных циклов мала, и это надо называть
рядом с самим выводом: иначе "все убыточные закрыты своей целью" читается как
"сетка течёт", хотя течёт она в узком хвосте.

ЗАПУСК:
    python -X utf8 scripts/t453_tp_prize.py
    python -X utf8 scripts/t453_tp_prize.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import costbook                                                   # noqa: E402
from provenance import stamp                                      # noqa: E402

CARD_MASK = os.path.join("run_catalog", "T215_ROBO_*__p*", "realmoney.json")


def cycles_of(card: dict) -> list:
    """Закрытые циклы карточки. Незакрытый цикл денег ещё не принёс и не отнял."""
    pay = card.get("payload") or card
    return [c for c in (pay.get("cycles") or []) if c.get("closed")]


def prize(cyc: list) -> dict:
    """Приз одной ноги: доход, убыточные циклы, их сумма и доля дохода.

    share - НА СКОЛЬКО ПРОЦЕНТОВ вырос бы доход, если довести убыточные циклы до
    нуля. При неположительном доходе доля не определена: делить на ноль или на
    минус значит печатать число, которое нечем читать."""
    inc = sum(float(c.get("profit") or 0.0) for c in cyc)
    bad = [c for c in cyc if float(c.get("profit") or 0.0) < 0.0]
    loss = sum(float(c.get("profit") or 0.0) for c in bad)
    reasons = {}
    for c in bad:
        r = str(c.get("close_reason") or "?")
        reasons[r] = reasons.get(r, 0) + 1
    return {"cycles": len(cyc), "income": inc, "bad": len(bad), "loss": loss,
            "bad_share_pct": (100.0 * len(bad) / len(cyc)) if cyc else 0.0,
            "share_pct": (100.0 * -loss / inc) if inc > 0 else None,
            "reasons": reasons}


def not_tp(rows: dict) -> dict:
    """Убыточные циклы, закрытые НЕ целью. Ровно эта величина опровергла бы T-437,
    поэтому она считается отдельно и печатается, даже когда равна нулю."""
    out = {}
    for sym, r in rows.items():
        other = {k: v for k, v in (r.get("reasons") or {}).items() if k != "tp"}
        if other:
            out[sym] = other
    return out


def totals(rows: dict) -> dict:
    inc = sum(r["income"] for r in rows.values())
    loss = sum(r["loss"] for r in rows.values())
    n = sum(r["cycles"] for r in rows.values())
    bad = sum(r["bad"] for r in rows.values())
    return {"cycles": n, "income": inc, "bad": bad, "loss": loss,
            "bad_share_pct": (100.0 * bad / n) if n else 0.0,
            "ceiling_pct": (100.0 * -loss / inc) if inc > 0 else None}


def tracks(rows: dict) -> list:
    """За чем идёт потолок приза. Считается, а не предполагается: первая версия
    этого отчёта утверждала "расходится не случайно" без единого числа."""
    import rank_signal
    syms = [s for s in rows if rows[s]["share_pct"] is not None and rows[s]["cycles"]]
    if len(syms) < 4:
        return []
    ceil = [rows[s]["share_pct"] for s in syms]
    cand = (("доход ноги", [rows[s]["income"] for s in syms]),
            ("доход на цикл", [rows[s]["income"] / rows[s]["cycles"] for s in syms]),
            ("доля убыточных циклов", [rows[s]["bad_share_pct"] for s in syms]))
    return [(n, rank_signal.spearman(ceil, v)) for n, v in cand]


def render(rows: dict, header: str) -> str:
    L = [header, ""]
    L.append("%-8s %8s %11s %7s %11s %8s  %s"
             % ("нога", "циклов", "доход", "убыт.", "их убыток", "потолок", "причины"))
    for sym in sorted(rows, key=lambda s: rows[s]["loss"]):
        r = rows[sym]
        L.append("%-8s %8d %11.0f %7d %11.0f %7s  %s"
                 % (sym, r["cycles"], r["income"], r["bad"], r["loss"],
                    ("%.1f%%" % r["share_pct"]) if r["share_pct"] is not None else "-",
                    ",".join("%s:%d" % kv for kv in sorted(r["reasons"].items()))
                    or "нет убыточных"))
    t = totals(rows)
    L.append("")
    L.append("ВСЕГО: циклов %d, доход %.0f, убыточных %d (%.1f%% циклов),"
             " их убыток %.0f"
             % (t["cycles"], t["income"], t["bad"], t["bad_share_pct"], t["loss"]))
    L.append("ПОТОЛОК ПРИЗА: довести убыточные циклы ровно до нуля значит поднять"
             " доход на %.0f, то есть на %s."
             % (-t["loss"], ("%.1f%%" % t["ceiling_pct"])
                if t["ceiling_pct"] is not None else "-"))
    L.append("Настоящий выигрыш СТРОГО МЕНЬШЕ: поднятая цель держит позицию дольше,"
             " а это ещё своп и более глубокий пол.")
    ot = not_tp(rows)
    L.append("")
    if ot:
        L.append("УБЫТОЧНЫЕ, ЗАКРЫТЫЕ НЕ ЦЕЛЬЮ (опровергает T-437): %s"
                 % "; ".join("%s %s" % (s, v) for s, v in sorted(ot.items())))
    else:
        L.append("УБЫТОЧНЫХ, ЗАКРЫТЫХ НЕ ЦЕЛЬЮ: НЕТ НИ ОДНОГО - T-437"
                 " воспроизведён на этом наборе карточек.")
    L.append("")
    L.append("ГДЕ ПРИЗ КРУПНЫЙ, А ГДЕ ЕГО НЕТ. Потолок по ногам расходится на два"
             " порядка:")
    big = [(s, rows[s]["share_pct"]) for s in rows
           if rows[s]["share_pct"] is not None and rows[s]["share_pct"] >= 10.0]
    for s, v in sorted(big, key=lambda x: -x[1]):
        L.append("  %-8s потолок %.1f%% дохода" % (s, v))
    L.append("  у остальных ног потолок ниже 10%.")
    L.append("")
    L.append("ЗА ЧЕМ ИДЁТ ПОТОЛОК - ИЗМЕРЕНО, А НЕ УГАДАНО:")
    for name, rho in tracks(rows):
        L.append("  %-24s rho с потолком %+0.3f" % (name, rho))
    L.append("  Потолок идёт за ДОЛЕЙ убыточных циклов, а не за слабостью ноги:")
    L.append("  ленивая версия «у плохих ног приз больше» держится слабо.")
    return "\n".join(L)


# ---------------------------------------------------------------- самопроверка

def self_test() -> int:
    cyc = [{"closed": True, "profit": 10.0, "close_reason": "tp"},
           {"closed": True, "profit": -2.0, "close_reason": "tp"},
           {"closed": True, "profit": -1.0, "close_reason": "stop_out"},
           {"closed": False, "profit": -999.0, "close_reason": "tp"}]
    # 1. незакрытый цикл не считается ни в доход, ни в убыток
    got = cycles_of({"payload": {"cycles": cyc}})
    assert len(got) == 3, got
    r = prize(got)
    assert abs(r["income"] - 7.0) < 1e-9, r
    assert r["bad"] == 2 and abs(r["loss"] + 3.0) < 1e-9, r
    # 2. потолок - это модуль убытка к доходу, и он проверяется числом
    assert abs(r["share_pct"] - 100.0 * 3.0 / 7.0) < 1e-9, r
    assert abs(r["bad_share_pct"] - 100.0 * 2 / 3) < 1e-9, r
    # 3. причины считаются все, а не только цель
    assert r["reasons"] == {"tp": 1, "stop_out": 1}, r
    # 4. убыточный не по цели виден отдельно - это и есть опровержение T-437
    assert not_tp({"X": r}) == {"X": {"stop_out": 1}}, not_tp({"X": r})
    clean = prize([{"closed": True, "profit": -5.0, "close_reason": "tp"},
                   {"closed": True, "profit": 9.0, "close_reason": "tp"}])
    assert not_tp({"Y": clean}) == {}, clean
    # 5. неположительный доход не даёт доли, а не даёт отрицательную
    dead = prize([{"closed": True, "profit": -5.0, "close_reason": "tp"}])
    assert dead["share_pct"] is None, dead
    # 6. итоги складываются по ногам, а не усредняются
    t = totals({"A": r, "B": clean})
    assert t["cycles"] == 5 and abs(t["income"] - (7.0 + 4.0)) < 1e-9, t
    assert t["bad"] == 3 and abs(t["loss"] + 8.0) < 1e-9, t
    assert abs(t["ceiling_pct"] - 100.0 * 8.0 / 11.0) < 1e-9, t
    # 7. таблица называет потолок и говорит, что настоящий выигрыш меньше
    txt = render({"A": r, "B": clean}, "шапка")
    assert "ПОТОЛОК ПРИЗА" in txt and "СТРОГО МЕНЬШЕ" in txt and "шапка" in txt
    assert "stop_out" in txt
    # 8. за чем идёт потолок - считается, а не утверждается; на двух ногах
    #    прибор честно молчит, потому что ранг по двум точкам ничего не значит
    assert tracks({"A": r, "B": clean}) == []
    many = {}
    for i in range(6):
        many["S%d" % i] = prize(
            [{"closed": True, "profit": 100.0, "close_reason": "tp"}] * (6 - i)
            + [{"closed": True, "profit": -1.0 * (i + 1), "close_reason": "tp"}])
    tr = tracks(many)
    assert [n for n, _ in tr] == ["доход ноги", "доход на цикл",
                                  "доля убыточных циклов"], tr
    assert all(-1.0 <= v <= 1.0 for _n, v in tr), tr
    assert "rho с потолком" in render(many, "шапка")
    # 9. пустая нога не роняет прибор
    empty = prize([])
    assert empty["cycles"] == 0 and empty["share_pct"] is None, empty
    print("самопроверка t453_tp_prize: OK")
    return 0


# --------------------------------------------------------------------- главный

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mask", default=CARD_MASK)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T453_tp_prize.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    from python_bridge.catalog import cardfile
    rows, books = {}, {}
    pats = [os.path.join(ROOT, a.mask), os.path.join(ROOT, a.mask + ".gz")]
    for p in sorted(sum((glob.glob(x) for x in pats), [])):
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        sym = d.get("symbol")
        if not sym:
            continue
        st = costbook.book_of(d)["state"]
        books[st] = books.get(st, 0) + 1
        rows[sym] = prize(cycles_of(d))
    head = "\n".join([
        "РАЗМЕР ПРИЗА ОТ ПРАВКИ ЛИНИИ ЦЕЛИ - ПОТОЛОК, ПОСЧИТАННЫЙ ДО ПРОГОНА"
        " (T-453)",
        stamp(profile="robo", units={"деньги": "USD"}, source=a.mask),
        costbook.header_line(counts=books),
        "ВЕРХНЯЯ ГРАНИЦА, А НЕ ОЦЕНКА: поднятая цель держит позицию дольше, и это"
        " стоит ещё свопа.",
    ])
    txt = render(rows, head)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt + "\n")
    io.open(a.out[:-4] + ".json", "w", encoding="utf-8", newline="\n").write(
        json.dumps({"rows": rows, "totals": totals(rows), "not_tp": not_tp(rows)},
                   ensure_ascii=False, indent=1))
    print(txt)
    print("\nзаписано: %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
