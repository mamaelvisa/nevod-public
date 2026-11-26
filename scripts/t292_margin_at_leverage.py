# -*- coding: utf-8 -*-
"""Сколько депозита требует ПЛЕЧО, а не просадка: маржа корзины на чужом плече.

ЗАЧЕМ (T-292, 14.09.2026). Весь корпус посчитан на плече 1:500 (BrokerR). У Альфы
плечо 1:40 - маржа за ту же позицию дороже в 12.5 раза. Депозит корзины мы считали от
СОВМЕСТНОГО ПОЛА (T-290) и получили 10 000 долларов на тройку; в этом счёте маржи нет
вовсе, как будто она бесплатна. Оператор назвал это первым: у альфы плечо 40 и депозита
надо намного больше.

ДВА РАЗНЫХ ОГРАНИЧЕНИЯ, и путать их нельзя:
  * ПОЛ ПЛАВАЮЩЕЙ - сколько денег должно лежать, чтобы пережить худший момент;
  * МАРЖА - сколько денег брокер замораживает под открытые позиции, и от чего считается
    stop-out (equity ниже SO% от маржи - принудительное закрытие).
Депозит обязан покрывать ОБА, и на маленьком депозите с большим числом ног связывает
второе: маржа складывается по ногам БЕЗ всякой диверсификации, в отличие от пола.

Карточка несёт hourly_curves.<side>.margin_close (маржа на закрытии часа, в валюте счёта)
и floating_min (минимум плавающей внутри часа). Требуемый депозит в час h:
    need(h) = SO x margin_lev(h) - floating(h),    margin_lev = margin_card x lev_card/lev
и ответ - максимум по всем часам всех окон. Плечо карточки берётся из её worker_flags, а
не предполагается: корпус мог быть посчитан на любом.

    python -X utf8 scripts/t292_margin_at_leverage.py --legs AUDCAD,EURUSD,USDCAD --lev 40
    python -X utf8 scripts/t292_margin_at_leverage.py --legs AUDCAD,EURUSD --lots-scale 3
    python -X utf8 scripts/t292_margin_at_leverage.py --self-test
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

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T292_margin_alfa10_lev40.txt")
#: json кладётся РЯДОМ с --out (см. main) - жёсткого пути у него нет
STOP_OUT_PCT = 0.50


def card_leverage(card, default=500.0):
    """Плечо, на котором карточка ПОСЧИТАНА. Из флагов воркера, не из предположения."""
    pl = card.get("payload") or card
    flags = pl.get("worker_flags") or card.get("worker_flags") or []
    if isinstance(flags, str):
        flags = flags.split()
    flags = [str(x) for x in flags]
    for i, f in enumerate(flags):
        if f == "--account-leverage" and i + 1 < len(flags):
            try:
                return float(flags[i + 1])
            except ValueError:
                return default
        if f.startswith("--account-leverage="):
            try:
                return float(f.split("=", 1)[1])
            except ValueError:
                return default
    return default


def hourly_margin_and_float(card):
    """{час: (маржа обеих сторон, плавающая обеих сторон)} из карточки."""
    pl = card.get("payload") or {}
    hc = pl.get("hourly_curves") or {}
    out = {}
    for side in ("long", "short"):
        s = hc.get(side) or {}
        hours = s.get("hour_epoch") or []
        marg = s.get("margin_close") or []
        flo = s.get("floating_min") or []
        for i, h in enumerate(hours):
            m = float(marg[i] or 0.0) if i < len(marg) and marg[i] is not None else 0.0  # closed:ok extremes only (need_deposit is a maximum over the hours): a closed hour repeats its live predecessor (T-525)
            f = float(flo[i] or 0.0) if i < len(flo) and flo[i] is not None else 0.0  # closed:ok extremes only (see the line above) (T-525)
            a = out.setdefault(int(h), [0.0, 0.0])
            a[0] += m
            a[1] += f
    return dict((h, (v[0], v[1])) for h, v in out.items())


def need_deposit(rows, lev_from, lev_to, scale=1.0, stop_out=STOP_OUT_PCT):
    """Максимум по часам от требования депозита. rows: [{час: (маржа, плавающая)}].

    ВОЗВРАЩАЕТ ОБЕ ПОЛОВИНЫ ОТДЕЛЬНО - правило разложения: по одному числу не видно,
    депозит упёрся в маржу или в просадку, а лечится это разными вещами."""
    k = (float(lev_from) / float(lev_to)) * float(scale)
    hours = set()
    for d in rows:
        hours |= set(d)
    worst, at, wm, wf = 0.0, None, 0.0, 0.0
    peak_m, peak_f = 0.0, 0.0
    for h in sorted(hours):
        m = sum(d.get(h, (0.0, 0.0))[0] for d in rows) * k
        f = sum(d.get(h, (0.0, 0.0))[1] for d in rows) * float(scale)
        if m > peak_m:
            peak_m = m
        if f < peak_f:
            peak_f = f
        v = stop_out * m - f
        if v > worst:
            worst, at, wm, wf = v, h, m, f
    return {"need": worst, "hour": at, "margin_at": wm, "float_at": wf,
            "peak_margin": peak_m, "floor": abs(peak_f)}


def render(res):
    lev, legs = res["lev"], res["legs"]
    L = ["ДЕПОЗИТ, КОТОРОГО ТРЕБУЕТ ПЛЕЧО (T-292): корпус 1:%.0f, пересчёт на 1:%.0f"
         % (res["lev_from"], lev),
         "Депозит обязан покрыть ОБА: пол плавающей и stop-out по марже (equity ниже %.0f%% маржи)."
         % (100 * STOP_OUT_PCT),
         "Маржа складывается по ногам БЕЗ диверсификации - в отличие от пола.",
         "Лот: x%.2f от корпусного (корпус считан на минимуме брокера 0.01)." % res["scale"],
         ""]
    hdr = "%-8s %10s %10s %11s %11s" % ("нога", "пик маржи", "пол", "надо депо", "чем связан")
    L += [hdr, "-" * len(hdr)]
    for s in legs:
        r = res["solo"][s]
        bound = "маржа" if STOP_OUT_PCT * r["peak_margin"] > r["floor"] else "просадка"
        L.append("%-8s %10.0f %10.0f %11.0f %11s"
                 % (s, r["peak_margin"], r["floor"], r["need"], bound))
    L += ["-" * len(hdr)]
    j = res["joint"]
    ssum = sum(res["solo"][s]["need"] for s in legs)
    L.append("%-8s %10.0f %10.0f %11.0f %11s"
             % ("КОРЗИНА", j["peak_margin"], j["floor"], j["need"],
                "маржа" if STOP_OUT_PCT * j["peak_margin"] > j["floor"] else "просадка"))
    L.append("%-8s %32.0f" % ("сумма одиночных", ssum))
    L += ["", "ОКОН: %d, НОГ: %d" % (res["windows"], len(legs))]
    L.append("В ХУДШИЙ ЧАС КОРЗИНЫ: маржа %.0f, плавающая %.0f - депозит %.0f"
             % (j["margin_at"], j["float_at"], j["need"]))
    L.append("")
    L.append("ЧИТАТЬ ТАК: колонка про связь говорит, что лечить. Маржа лечится только")
    L.append("деньгами или плечом; просадка - ещё и составом корзины.")
    return NL.join(L) + NL


def self_test():
    # ПЛЕЧО ЧИТАЕТСЯ ИЗ КАРТОЧКИ, а не предполагается
    assert card_leverage({"payload": {"worker_flags": ["--account-leverage", "40"]}}) == 40.0
    assert card_leverage({"payload": {"worker_flags": "--x --account-leverage=250"}}) == 250.0
    assert card_leverage({"payload": {}}) == 500.0
    # ОБЕ СТОРОНЫ СКЛАДЫВАЮТСЯ ВНУТРИ НОГИ
    card = {"payload": {"hourly_curves": {
        "long": {"hour_epoch": [1, 2], "margin_close": [10.0, 20.0],
                 "floating_min": [-5.0, -1.0]},
        "short": {"hour_epoch": [1, 2], "margin_close": [4.0, 0.0],
                  "floating_min": [-3.0, 0.0]}}}}
    h = hourly_margin_and_float(card)
    assert h == {1: (14.0, -8.0), 2: (20.0, -1.0)}, h
    # ПЕРЕСЧЁТ ПЛЕЧА БЬЁТ ТОЛЬКО ПО МАРЖЕ: плавающая от плеча не зависит
    r = need_deposit([h], 500.0, 50.0)          # маржа x10
    assert r["peak_margin"] == 200.0, r
    assert r["floor"] == 8.0, r
    assert r["need"] == 0.5 * 200.0 - (-1.0), r  # час 2: маржа 200, плавающая -1
    assert r["hour"] == 2, r
    # НА РОДНОМ ПЛЕЧЕ связывает просадка, а не маржа
    r2 = need_deposit([h], 500.0, 500.0)
    assert r2["need"] == 0.5 * 14.0 + 8.0, r2
    assert r2["hour"] == 1, r2
    # ЛОТ МАСШТАБИРУЕТ ОБЕ ПОЛОВИНЫ РОВНО
    r3 = need_deposit([h], 500.0, 500.0, scale=3.0)
    assert abs(r3["need"] - 3.0 * r2["need"]) < 1e-9, (r3, r2)
    # МАРЖА СКЛАДЫВАЕТСЯ БЕЗ ПОБЛАЖКИ, даже когда просадки в разные часы
    a = {1: (100.0, -50.0), 2: (100.0, 0.0)}
    b = {1: (100.0, 0.0), 2: (100.0, -50.0)}
    j = need_deposit([a, b], 500.0, 500.0)
    assert j["peak_margin"] == 200.0, j
    assert j["need"] == 0.5 * 200.0 + 50.0, j
    txt = render({"lev": 40.0, "lev_from": 500.0, "scale": 1.0, "legs": ["A"], "windows": 1,
                  "solo": {"A": {"peak_margin": 100.0, "floor": 10.0, "need": 60.0}},
                  "joint": {"peak_margin": 100.0, "floor": 10.0, "need": 60.0,
                            "margin_at": 100.0, "float_at": -10.0}})
    assert "чем связан" in txt and "маржа" in txt, txt
    print("самопроверка t292_margin_at_leverage: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--legs", default="AUDCAD,EURUSD,USDCAD")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--lev", type=float, default=40.0, help="целевое плечо")
    ap.add_argument("--lots-scale", type=float, default=1.0,
                    help="во сколько раз лот больше корпусного")
    ap.add_argument("--top-starts", type=int, default=0)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    dr.PROFILE, dr.MONTHS_USED = a.profile, a.months
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    files = {}
    for s in legs:
        cat = dr.catalog_dir(s, a.profile, a.months)
        d = {}
        for p in (glob.glob(os.path.join(cat, "d*.json"))
                  + glob.glob(os.path.join(cat, "d*.json.gz"))):
            d[os.path.basename(p).split(".")[0]] = p
        files[s] = d
    common = sorted(set.intersection(*[set(files[s]) for s in legs])) if legs else []
    if a.top_starts:
        common = common[:a.top_starts]
    if not common:
        print("общих стартов у %s нет" % ",".join(legs))
        return 1
    print("общих стартов %d, ног %d - читаю маржу час за часом"
          % (len(common), len(legs)), flush=True)
    solo_rows = dict((s, []) for s in legs)
    joint_rows = []
    lev_from = [None]
    for i, name in enumerate(common):
        per = []
        for s in legs:
            c = cardfile.read_json(files[s][name])
            if lev_from[0] is None:
                lev_from[0] = card_leverage(c)
            h = hourly_margin_and_float(c)
            per.append(h)
            solo_rows[s].append(need_deposit([h], lev_from[0], a.lev, a.lots_scale))
        joint_rows.append(need_deposit(per, lev_from[0], a.lev, a.lots_scale))
        if (i + 1) % 10 == 0:
            print("  посчитано %d из %d" % (i + 1, len(common)), flush=True)

    def worst(rs):
        k = max(rs, key=lambda r: r["need"])
        return {"need": k["need"], "hour": k["hour"], "margin_at": k["margin_at"],
                "float_at": k["float_at"],
                "peak_margin": max(r["peak_margin"] for r in rs),
                "floor": max(r["floor"] for r in rs)}

    res = {"lev": a.lev, "lev_from": lev_from[0], "scale": a.lots_scale, "legs": legs,
           "windows": len(common), "profile": a.profile, "months": a.months,
           "solo": dict((s, worst(solo_rows[s])) for s in legs), "joint": worst(joint_rows)}
    txt = render(res)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    # JSON ИДЁТ ЗА ТЕКСТОМ, А НЕ ПО ЖЁСТКОМУ ПУТИ: иначе второй прогон с другим --out
    # молча затирает json первого, и рядом лежат текст и цифры от РАЗНЫХ замеров
    outj = os.path.splitext(a.out)[0] + ".json"
    io.open(outj, "w", encoding="utf-8", newline="\n").write(
        json.dumps(res, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT), "и", os.path.relpath(outj, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
