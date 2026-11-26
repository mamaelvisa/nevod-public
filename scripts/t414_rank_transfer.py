# -*- coding: utf-8 -*-
"""T-414, ПРЕДСКАЗАНИЕ (2): ПЕРЕНОСИТСЯ ЛИ ПОРЯДОК КОНФИГОВ МЕЖДУ ЛЕНТАМИ.

ЧТО БЫЛО ЗАПИСАНО ДО ОПЫТА: "жду, что ПОРЯДОК ног по доход/пол сохранится:
rho между лентами выше 0.6. Если порядок не переносится - отбор символов
вообще не про рынок, и это тяжелее падения дохода."

ПОЧЕМУ ЭТО МЕРИТСЯ КАНДИДАТАМИ, А НЕ НОГАМИ. Ног у нас пока одна: чужая
лента загружена только для EURUSD. Но вопрос под предсказанием - не про
символы, а про ОТБОР: переживает ли наше ранжирование смену поставщика
данных. Внутри одного символа это тот же самый вопрос и более острый -
кандидаты кампании отличаются друг от друга тоньше, чем разные валютные
пары, значит порядку труднее устоять.

ЦЕНА ОТВЕТА, ЕСЛИ ОН ОТРИЦАТЕЛЬНЫЙ: весь отбор конфигов брокероспецифичен,
и паспорт, выданный на ленте BrokerRа, ничего не говорит про живой счёт
у другого поставщика. Это тяжелее падения дохода на 0.8% в разы.

ОТБОР КАНДИДАТОВ НЕ ПО ДЕНЬГАМ. Берётся детерминированная выборка по
run_id (он хэш, к доходу отношения не имеет) - иначе мы бы ранжировали
верхушку, уже отобранную по деньгам, и мерили бы перенос на срезе, где
разброса почти нет.

КОНТРОЛЬНАЯ СТОРОНА - ИЗ КАРТОЧЕК, НО ЭТО ПРОВЕРЕНО, А НЕ ПРИНЯТО НА ВЕРУ.
Свежий прогон чемпиона на нашей ленте дал 4684.09 и 939 сделок - ровно то,
что записано в карточке движком версии a7e5872e. Скрипт пересчитывает
несколько карточек заново (--verify N) и отказывается работать, если хоть
одна не воспроизвелась.

ЗАПУСК:
    python -X utf8 scripts/t414_rank_transfer.py --self-test
    python -X utf8 scripts/t414_rank_transfer.py --cards 24 --verify 3
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ про перенос ранга; парного счёта у неё нет
#            по построению, вердикт выносит rank_signal.
import argparse
import glob
import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CATALOG = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_EURUSD")
SYMBOL = "EURUSD"
DEPOSIT = 90000.0
D_FROM, D_TO = "2022-06-01", "2026-07-15"
OURS = os.path.join(ROOT, "tick_cache")
THEIRS = os.path.join(ROOT, "tick_cache_duka")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T414_rank_transfer.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T414_rank_transfer.json")
REPRO_TOL = 0.01          # воспроизведение карточки: до копейки


def card_runs(catalog=CATALOG):
    """[(run_id, доход, пол)] по карточкам с ПРИГОДНЫМ прогоном окна.

    Пригодный - это python-прогон на том же окне, несущий деньги. Карточка
    без прогона или с ошибкой не кандидат: судить её нечем (класс НЕТ
    ПРОГОНА из costbook.py).
    """
    out = []
    for p in sorted(glob.glob(os.path.join(catalog, "*.json.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            c = json.load(f)
        best = None
        for tr in c.get("test_runs") or []:
            if tr.get("error"):
                continue
            per = tr.get("period") or []
            if len(per) != 2 or per[0] != D_FROM or per[1] != D_TO:
                continue
            liq = tr.get("net_profit_liquidation")
            fl = tr.get("equity_max_drawdown")
            if liq is None or not fl:
                continue
            best = (float(liq), abs(float(fl)))
        if best is not None:
            out.append((str(c.get("run_id")), best[0], best[1]))
    out.sort(key=lambda r: r[0])
    return out


def sample(rows, n):
    """Равномерная выборка по ПОРЯДКУ run_id - к деньгам безразличная."""
    if n >= len(rows):
        return list(rows)
    step = len(rows) / float(n)
    return [rows[int(i * step)] for i in range(n)]


def one(run_id, cache_dir, patch=None):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    sink = {}
    m = run_fixed_pass(RunCatalog(CATALOG), run_id, SYMBOL, DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=cache_dir, sink=sink,
                       config_patch=patch)
    liq = m.get("net_profit_liquidation")
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return {"income": float(liq), "floor": fl, "trades": m.get("trades"),
            "cycles": m.get("cycles"), "ticks": sink.get("tick_count")}


def _selftest() -> int:
    # 1. ВЫБОРКА РАВНОМЕРНА И НЕ ЗАВИСИТ ОТ ДЕНЕГ: тот же список в другом
    #    денежном порядке даёт тот же набор run_id.
    rows = [("id%02d" % i, float(i), 10.0) for i in range(20)]
    a = {r[0] for r in sample(rows, 5)}
    shuffled = [(r[0], -r[1], r[2]) for r in rows]
    b = {r[0] for r in sample(shuffled, 5)}
    assert a == b, (a, b)
    assert len(a) == 5, a

    # 2. ВЫБОРКА БОЛЬШЕ НАБОРА - ЭТО ВЕСЬ НАБОР, а не ошибка.
    assert len(sample(rows, 50)) == 20

    # 3. ВЫБОРКА БЕРЁТ ОТ НАЧАЛА ДО КОНЦА, а не первые n подряд: иначе она
    #    была бы срезом по алфавиту, а не по всему набору.
    s = [r[0] for r in sample(rows, 4)]
    assert s[0] == "id00" and s[-1] == "id15", s

    # 4. ПЕРЕНОС РАНГА СЧИТАЕТСЯ ТЕМ ЖЕ ПРИБОРОМ, ЧТО И ВЕЗДЕ.
    from rank_signal import signal
    r = signal([1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0], "идеал")
    assert abs(r["rho"] - 1.0) < 1e-9, r
    r = signal([1.0, 2.0, 3.0, 4.0], [4.0, 3.0, 2.0, 1.0], "зеркало")
    assert abs(r["rho"] + 1.0) < 1e-9, r

    print("t414_rank_transfer: 4 самопроверки пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", type=int, default=24)
    ap.add_argument("--verify", type=int, default=3,
                    help="сколько карточек пересчитать на НАШЕЙ ленте ради "
                         "проверки, что записанное воспроизводится")
    ap.add_argument("--render-only", action="store_true",
                    help="пересобрать отчёт по готовому JSON, без прогонов")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if a.render_only:
        with open(OUT_JSON, encoding="utf-8") as f:
            print(report(json.load(f)))
        return 0

    rows = card_runs()
    print("[ранг] карточек с пригодным прогоном: %d" % len(rows), flush=True)
    picked = sample(rows, a.cards)
    print("[ранг] в опыте: %d" % len(picked), flush=True)

    # ВОСПРОИЗВОДИМОСТЬ ЗАПИСАННОГО - ПРОВЕРКА, А НЕ ДОПУЩЕНИЕ.
    for rid, liq, fl in picked[:a.verify]:
        t0 = time.time()
        got = one(rid, OURS)
        ok = (abs(got["income"] - liq) < REPRO_TOL
              and abs(got["floor"] - fl) < REPRO_TOL)
        print("[ранг] сверка %s: карточка %.2f/%.2f, свежий прогон %.2f/%.2f "
              "-> %s (%.0f с)" % (rid, liq, fl, got["income"], got["floor"],
                                  "совпало" if ok else "РАЗОШЛОСЬ",
                                  time.time() - t0), flush=True)
        if not ok:
            raise SystemExit(
                "[ранг] ОТКАЗ: записанное в карточке не воспроизводится "
                "сегодняшним движком. Контрольную сторону придётся считать "
                "заново целиком, иначе разница лент смешается с разницей "
                "версий ядра.")

    res = []
    for i, (rid, liq, fl) in enumerate(picked, 1):
        t0 = time.time()
        d = one(rid, THEIRS)
        res.append({"run_id": rid, "ours_income": liq, "ours_floor": fl,
                    "ours_ratio": liq / fl, "duka_income": d["income"],
                    "duka_floor": d["floor"],
                    "duka_ratio": d["income"] / d["floor"],
                    "duka_trades": d["trades"]})
        print("[ранг] %2d/%d %s: наша %.3f -> чужая %.3f (%.0f с)"
              % (i, len(picked), rid, liq / fl, d["income"] / d["floor"],
                 time.time() - t0), flush=True)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)

    print(report(res))
    return 0


def report(res) -> str:
    """Отчёт по готовым числам - чтобы его можно было пересобрать без
    единого прогона (например, когда в шапку добавили происхождение)."""
    import provenance
    from rank_signal import signal, render
    sets = [("доход/пол", [r["ours_ratio"] for r in res],
             [r["duka_ratio"] for r in res]),
            ("доход", [r["ours_income"] for r in res],
             [r["duka_income"] for r in res]),
            ("пол", [r["ours_floor"] for r in res],
             [r["duka_floor"] for r in res])]
    stats = [signal(x, y, name) for name, x, y in sets]

    L = ["T-414, ПРЕДСКАЗАНИЕ (2): ПЕРЕНОС ПОРЯДКА КОНФИГОВ МЕЖДУ ЛЕНТАМИ",
         provenance.stamp(
             profile="LAB_MANUAL полный рецепт: своп+комиссия, "
                     "стоп-аут+обрезка, 0/0 задержка, плечо 1:500",
             units={"кандидатов": len(res), "депозит": int(DEPOSIT),
                    "лент": 2},
             window="%s..%s" % (D_FROM, D_TO),
             source="каталог %s; контроль из карточек, сверен "
                    "пересчётом; ленты tick_cache и tick_cache_duka"
                    % os.path.basename(CATALOG)),
         "каталог %s, кандидатов %d, окно %s..%s"
         % (os.path.basename(CATALOG), len(res), D_FROM, D_TO),
         "отбор кандидатов - равномерный по run_id, НЕ по деньгам",
         "", render(stats), "",
         "%-10s %11s %11s %11s %11s %8s" % ("карточка", "наша д/п",
                                            "чужая д/п", "наш доход",
                                            "чужой доход", "сделок")]
    for r in sorted(res, key=lambda z: -z["ours_ratio"]):
        L.append("%-10s %11.3f %11.3f %11.0f %11.0f %8s"
                 % (r["run_id"][:8], r["ours_ratio"], r["duka_ratio"],
                    r["ours_income"], r["duka_income"], r["duka_trades"]))
    best_ours = max(res, key=lambda z: z["ours_ratio"])
    best_duka = max(res, key=lambda z: z["duka_ratio"])
    L.append("")
    L.append("ЛУЧШИЙ НА НАШЕЙ ЛЕНТЕ: %s (%.3f); он же на чужой %.3f, место %d из %d"
             % (best_ours["run_id"][:8], best_ours["ours_ratio"],
                best_ours["duka_ratio"],
                1 + sorted(res, key=lambda z: -z["duka_ratio"]).index(best_ours),
                len(res)))
    L.append("ЛУЧШИЙ НА ЧУЖОЙ ЛЕНТЕ: %s (%.3f); на нашей %.3f"
             % (best_duka["run_id"][:8], best_duka["duka_ratio"],
                best_duka["ours_ratio"]))
    L.append("")
    L.append("ЧИТАТЬ ТАК: rho выше 0.6 значит, что отбор конфигов переживает")
    L.append("смену поставщика данных. Ниже - паспорт, выданный на ленте")
    L.append("BrokerRа, про другого поставщика не говорит ничего.")
    text = "\n".join(L) + "\n"
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    return text


if __name__ == "__main__":
    raise SystemExit(main())
