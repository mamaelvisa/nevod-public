# -*- coding: utf-8 -*-
"""БЕСПОКОЙНОСТЬ ноги: сколько времени она проводит у своего пола, а не как глубоко падает.

ЗАЧЕМ (остаток T-290, 14.09.2026). Капитал корзины мы считаем по ПОЛУ - худшему моменту
плавающей. Одно число про один час за два года. Две ноги с одинаковым полом ведут себя
по-разному: одна подходит к нему однажды и уходит, другая живёт у него месяцами. Для
денег это разные вещи: у первой капитал заперт на часы, у второй - постоянно, и любое
снятие у второй бьёт по подушке ровно тогда, когда она нужна.

ЧТО СЧИТАЕТСЯ по часовым кривым карточки (hourly_curves.<side>.floating_min):
  * ДОЛЯ ВРЕМЕНИ ниже четверти, половины и трёх четвертей собственного пола;
  * ЭПИЗОДЫ - заходы ниже половины пола: сколько их и как долго длятся;
  * ГЛУБИНА СРЕДНЕГО ЧАСА против пола - насколько типичный час далёк от худшего.
Все доли считаются от СОБСТВЕННОГО пола ноги, поэтому ноги разного размера сравнимы.

ЧИТАТЬ ТАК: высокая доля времени у пола означает, что заявленный капитал нужен ноге
ПОСТОЯННО, а не изредка; низкая - что пол это редкий выброс, и такую ногу дешевле
держать в корзине, чем говорит её пол.

    python -X utf8 scripts/t290_restlessness.py --profile robo --months 24
    python -X utf8 scripts/t290_restlessness.py --legs AUDCAD,GBPUSD --top-starts 20
    python -X utf8 scripts/t290_restlessness.py --self-test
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
OUT = os.path.join(ROOT, "docs", "reports", "T290_restlessness.txt")
LEGS = ("AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
        "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD")
#: порог эпизода: заход ниже этой доли собственного пола
EPISODE_LEVEL = 0.5


def hourly_floating(card):
    """[плавающая по часам] - обе стороны сложены, порядок по времени."""
    pl = card.get("payload") or {}
    hc = pl.get("hourly_curves") or {}
    acc = {}
    for side in ("long", "short"):
        s = hc.get(side) or {}
        for h, v in zip(s.get("hour_epoch") or [], s.get("floating_min") or []):
            if v is None:
                continue
            acc[int(h)] = acc.get(int(h), 0.0) + float(v)
    return [acc[h] for h in sorted(acc)]


def episodes(series, floor, level=EPISODE_LEVEL):
    """(сколько заходов ниже доли пола, их длительности в часах)."""
    if floor <= 0:
        return 0, []
    mark = -abs(floor) * level
    runs, cur = [], 0
    for v in series:
        if v <= mark:
            cur += 1
        elif cur:
            runs.append(cur)
            cur = 0
    if cur:
        runs.append(cur)
    return len(runs), runs


def restlessness(series):
    """Меры беспокойности одной карточки. Пол считается по этой же кривой."""
    if not series:
        return None
    floor = abs(min(series))
    if floor <= 0:
        return {"floor": 0.0, "hours": len(series), "share_25": 0.0, "share_50": 0.0,
                "share_75": 0.0, "episodes": 0, "episode_med_h": 0.0, "mean_depth": 0.0}
    n = float(len(series))
    share = lambda q: sum(1 for v in series if v <= -floor * q) / n
    cnt, runs = episodes(series, floor)
    runs.sort()
    med = runs[len(runs) // 2] if runs else 0.0
    return {"floor": floor, "hours": len(series),
            "share_25": share(0.25), "share_50": share(0.5), "share_75": share(0.75),
            "episodes": cnt, "episode_med_h": float(med),
            "mean_depth": sum(min(0.0, v) for v in series) / n / -floor}


def med(xs):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def render(rows, profile, months):
    L = ["БЕСПОКОЙНОСТЬ НОГ (T-290): сколько времени нога живёт у своего пола",
         "Профиль %s, окно %d мес. Доли считаются от СОБСТВЕННОГО пола каждой ноги,"
         % (profile, months),
         "поэтому ноги разного размера сравнимы между собой.",
         "table:ok - здесь не изучается рычаг: это разложение ОДНОГО числа (пола) на",
         "распределение во времени, и сравнивать не с чем, кроме самой ноги.",
         ""]
    if not rows:
        return NL.join(L + ["карточек нет - считать нечего"]) + NL
    hdr = ("%-8s %6s %10s %8s %8s %8s %9s %9s %9s"
           % ("нога", "окон", "пол", "у 25%", "у 50%", "у 75%", "эпизодов", "медэп,ч", "ср.глуб"))
    L += [hdr, "-" * len(hdr)]
    for r in sorted(rows, key=lambda x: -x["share_50"]):
        L.append("%-8s %6d %10.0f %7.0f%% %7.0f%% %7.0f%% %9.0f %9.0f %8.0f%%"
                 % (r["leg"], r["cards"], r["floor"], 100 * r["share_25"],
                    100 * r["share_50"], 100 * r["share_75"], r["episodes"],
                    r["episode_med_h"], 100 * r["mean_depth"]))
    L += ["-" * len(hdr), ""]
    L.append("КОЛОНКИ: 'у 50%' - доля часов, когда плавающая ниже ПОЛОВИНЫ пола ноги;")
    L.append("'эпизодов' - сколько раз за окно она туда заходила; 'медэп' - медианная")
    L.append("длительность захода; 'ср.глуб' - средний час в долях пола.")
    L.append("")
    top = max(rows, key=lambda x: x["share_50"])
    low = min(rows, key=lambda x: x["share_50"])
    L.append("САМАЯ БЕСПОКОЙНАЯ: %s - %.0f%% времени ниже половины своего пола,"
             % (top["leg"], 100 * top["share_50"]))
    L.append("  то есть её капитал заперт постоянно, а не изредка.")
    L.append("САМАЯ СПОКОЙНАЯ:   %s - %.0f%%: её пол это редкий выброс, и в корзине"
             % (low["leg"], 100 * low["share_50"]))
    L.append("  она дешевле, чем говорит её собственное число пола.")
    return NL.join(L) + NL


def self_test():
    # ПОЛ БЕРЁТСЯ ИЗ САМОЙ КРИВОЙ, доли считаются от него
    s = [0.0, -100.0, -50.0, -10.0, 0.0]
    r = restlessness(s)
    assert r["floor"] == 100.0, r
    # ниже четверти пола (-25) лежат -100 и -50, но не -10
    assert abs(r["share_25"] - 2 / 5.0) < 1e-9, r
    # ниже половины (-50) - те же два, потому что РОВНО -50 считается тоже
    assert abs(r["share_50"] - 2 / 5.0) < 1e-9, r
    # ниже трёх четвертей (-75) - только -100
    assert abs(r["share_75"] - 1 / 5.0) < 1e-9, r
    # средний час: (0 - 100 - 50 - 10 + 0) / 5 / 100 = 0.32 пола
    assert abs(r["mean_depth"] - 0.32) < 1e-9, r
    # ДВЕ НОГИ С ОДНИМ ПОЛОМ, НО РАЗНЫМ ПОВЕДЕНИЕМ - ради этого прибор и написан
    quiet = [0.0] * 99 + [-100.0]
    noisy = [-60.0] * 99 + [-100.0]
    assert restlessness(quiet)["floor"] == restlessness(noisy)["floor"] == 100.0
    assert restlessness(quiet)["share_50"] < 0.02
    assert restlessness(noisy)["share_50"] > 0.98
    # ЭПИЗОДЫ СЧИТАЮТСЯ ЗАХОДАМИ, а не часами
    cnt, runs = episodes([0.0, -60.0, -60.0, 0.0, -80.0, 0.0], 100.0)
    assert cnt == 2 and runs == [2, 1], (cnt, runs)
    # ПУСТАЯ КРИВАЯ не притворяется спокойной
    assert restlessness([]) is None
    # НУЛЕВОЙ ПОЛ не делит на ноль
    assert restlessness([0.0, 0.0])["episodes"] == 0
    # ОБЕ СТОРОНЫ СКЛАДЫВАЮТСЯ, порядок по времени
    card = {"payload": {"hourly_curves": {
        "long": {"hour_epoch": [2, 1], "floating_min": [-1.0, -5.0]},
        "short": {"hour_epoch": [1, 2], "floating_min": [-3.0, 0.0]}}}}
    assert hourly_floating(card) == [-8.0, -1.0]
    txt = render([{"leg": "A", "cards": 5, "floor": 100.0, "share_25": 0.5,
                   "share_50": 0.3, "share_75": 0.1, "episodes": 4,
                   "episode_med_h": 12.0, "mean_depth": 0.2}], "robo", 24)
    assert "БЕСПОКОЙНАЯ" in txt and "table:ok" in txt, txt
    assert "считать нечего" in render([], "robo", 24)
    print("самопроверка t290_restlessness: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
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
    rows = []
    for s in legs:
        cat = dr.catalog_dir(s, a.profile, a.months)
        files = sorted(glob.glob(os.path.join(cat, "d*.json"))
                       + glob.glob(os.path.join(cat, "d*.json.gz")))
        if a.top_starts:
            files = files[:a.top_starts]
        per = []
        for p in files:
            try:
                r = restlessness(hourly_floating(cardfile.read_json(p)))
            except (OSError, ValueError):
                continue
            if r:
                per.append(r)
        if not per:
            continue
        rows.append({"leg": s, "cards": len(per),
                     "floor": med([x["floor"] for x in per]),
                     "share_25": med([x["share_25"] for x in per]),
                     "share_50": med([x["share_50"] for x in per]),
                     "share_75": med([x["share_75"] for x in per]),
                     "episodes": med([x["episodes"] for x in per]),
                     "episode_med_h": med([x["episode_med_h"] for x in per]),
                     "mean_depth": med([x["mean_depth"] for x in per])})
        print("  %s: %d карточек" % (s, len(per)), flush=True)
    txt = render(rows, a.profile, a.months)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline="\n").write(json.dumps(rows, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
