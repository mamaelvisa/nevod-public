# -*- coding: utf-8 -*-
"""T-260: перепись ТРУДНЫХ УЧАСТКОВ - сколько их и сколько они стоят.

ОТКУДА. Идея оператора 08.09: пустить агента чинить сетку на месте завала -
дойти до точки слива, перезапустить сетку с этого места другими параметрами
(шире колено, слабее мульт) и повторять, пока участок не будет пройден; «как
шахтёр, который разбивает узкий проход отбойным молотком». Оператор ожидает,
что таких участков «вылезет очень много».

ЗАЧЕМ СЧИТАТЬ ИХ ДО ОПЫТА. Починка, подобранная под участок, проходит его
всегда - это свойство подбора, а не сетки. Единственное, что делает такой опыт
измерением, - число участков, на которых правило можно проверить БЕЗ подгонки:
часть эпизодов уходит на подбор, остальные судят. Поэтому первый вопрос не
«какими параметрами чинить», а «сколько у нас эпизодов и сколько из них
независимы».

ЧТО СЧИТАЕТСЯ. Эпизод - непрерывный участок, где плавающий убыток ноги глубже
доли depth от её капитала so50. Соседние эпизоды ближе gap дней склеиваются:
один провал с передышкой - это один трудный участок, а не три. Для каждого:
дата начала, длительность, глубина, и сколько ног провалились ОДНОВРЕМЕННО -
последнее и есть поправка на независимость: пять ног в одном обвале дают один
рыночный эпизод, а не пять.

    python -X utf8 scripts/t260_crisis_census.py
    python -X utf8 scripts/t260_crisis_census.py --depth 0.5 --gap-days 14
    python -X utf8 scripts/t260_crisis_census.py --self-test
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
CARDS = os.path.join("run_catalog", "T215_ROBO_*__p*", "realmoney.json")
#: карточки бывают сжатыми (T-231): глоб по одной форме молча даёт ноль
CARDS_GZ = CARDS + ".gz"
PLANK = os.path.join("docs", "reports", "T215_plank_robo.json")


def episodes(hours: list, thresh: float, gap_days: int = 14) -> list:
    """Участки, где плавающая глубже -thresh; разрывы короче gap_days склеены."""
    out, cur = [], None
    # допуск в час: соседние часы одного провала - это ОДИН участок, даже когда
    # склейка выключена (gap_days=0), иначе перепись насчитает эпизод на каждый час
    gap = gap_days * 86400 + 3600
    for e, fl in hours:
        if fl <= -thresh:
            if cur and e - cur["end"] <= gap:
                cur["end"], cur["depth"] = e, min(cur["depth"], fl)
            else:
                if cur:
                    out.append(cur)
                cur = {"start": e, "end": e, "depth": fl}
        elif cur and e - cur["end"] > gap:
            out.append(cur)
            cur = None
    if cur:
        out.append(cur)
    for ep in out:
        ep["days"] = (ep["end"] - ep["start"]) / 86400.0
        ep["from"] = dt.datetime.utcfromtimestamp(ep["start"]).strftime("%Y-%m-%d")
    return out


def clusters(all_eps: list, gap_days: int = 30) -> list:
    """Рыночные эпизоды: перекрывающиеся во времени провалы РАЗНЫХ ног - один участок."""
    items = sorted(all_eps, key=lambda x: x["start"])
    out = []
    for ep in items:
        if out and ep["start"] <= out[-1]["end"] + gap_days * 86400:
            out[-1]["end"] = max(out[-1]["end"], ep["end"])
            out[-1]["legs"].add(ep["symbol"])
        else:
            out.append({"start": ep["start"], "end": ep["end"], "legs": {ep["symbol"]},
                        "from": ep["from"]})
    for c in out:
        c["days"] = (c["end"] - c["start"]) / 86400.0
    return out


def collect(depth: float, gap_days: int, root: str = ROOT) -> dict:
    from t252_window_shift import load_card
    plank = {}
    p = os.path.join(root, PLANK)
    if os.path.exists(p):
        for leg in json.load(io.open(p, encoding="utf-8")):
            if isinstance(leg, dict) and leg.get("capital_so50"):
                plank[leg["symbol"]] = float(leg["capital_so50"])
    legs, all_eps = [], []
    for path in sorted(glob.glob(os.path.join(root, CARDS)) + glob.glob(os.path.join(root, CARDS_GZ))):
        card = load_card(path)
        cap = plank.get(card["symbol"])
        if not cap:
            continue
        eps = episodes(card.get("hours") or [], depth * cap, gap_days)
        for ep in eps:
            ep["symbol"] = card["symbol"]
        legs.append({"symbol": card["symbol"], "capital": cap, "n": len(eps), "eps": eps})
        all_eps += eps
    return {"legs": legs, "clusters": clusters(all_eps), "depth": depth, "gap": gap_days}


def render(data: dict) -> str:
    L = ["ПЕРЕПИСЬ ТРУДНЫХ УЧАСТКОВ (T-260): провал плавающей глубже %d%% капитала ноги" % int(100 * data["depth"]),
         "склейка разрывов короче %d дней; прогонов ноль, счёт по часовым кривым карточек" % data["gap"],
         "",
         "%-8s %9s %8s %10s %10s %s" % ("нога", "капитал", "эпизодов", "глубже, $", "дней макс", "даты начал")]
    tot = 0
    for leg in data["legs"]:
        tot += leg["n"]
        deep = min([e["depth"] for e in leg["eps"]], default=0.0)
        long = max([e["days"] for e in leg["eps"]], default=0.0)
        dates = ", ".join(e["from"] for e in leg["eps"][:6]) + (" ..." if leg["n"] > 6 else "")
        L.append("%-8s %9.0f %8d %10.0f %10.1f %s" % (leg["symbol"], leg["capital"], leg["n"], deep, long, dates))
    cl = data["clusters"]
    multi = [c for c in cl if len(c["legs"]) > 1]
    L += ["",
          "эпизодов по ногам: %d; РЫНОЧНЫХ участков (перекрывающиеся склеены): %d" % (tot, len(cl)),
          "из них общих для нескольких ног: %d - столько раз ноги проваливались ВМЕСТЕ" % len(multi)]
    for c in sorted(cl, key=lambda c: -len(c["legs"]))[:8]:
        L.append("  %s  %5.1f дн  ног %d: %s" % (c["from"], c["days"], len(c["legs"]), ", ".join(sorted(c["legs"]))))
    L += ["",
          "ЧИТАТЬ ТАК: правило починки, у которого k свободных ручек, судится только на",
          "участках, НЕ участвовавших в подборе. Число рыночных участков - это и есть весь",
          "запас доказательств: подбор на половине оставляет вторую половину на суд."]
    return "\n".join(L) + "\n"


def self_test() -> int:
    H = 3600
    hours = [(i * H, 0.0) for i in range(10)]
    hours += [(10 * H + i * H, -100.0) for i in range(5)]
    hours += [(20 * H + i * H, 0.0) for i in range(5)]
    eps = episodes(hours, 50.0, gap_days=0)
    assert len(eps) == 1 and eps[0]["depth"] == -100.0, eps
    far = [(0, -100.0), (100 * 86400, -100.0)]
    assert len(episodes(far, 50.0, gap_days=14)) == 2
    assert len(episodes(far, 50.0, gap_days=200)) == 1
    a = {"start": 0, "end": 86400, "symbol": "A", "from": "2020-01-01", "depth": -1.0, "days": 1.0}
    b = {"start": 43200, "end": 2 * 86400, "symbol": "B", "from": "2020-01-01", "depth": -1.0, "days": 1.5}
    c = clusters([a, b], gap_days=0)
    assert len(c) == 1 and c[0]["legs"] == {"A", "B"}, c
    txt = render({"legs": [{"symbol": "A", "capital": 1000.0, "n": 1, "eps": [a]}],
                  "clusters": c, "depth": 0.5, "gap": 14})
    assert "РЫНОЧНЫХ участков" in txt and "ног 2" in txt
    print("самопроверка t260_crisis_census: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--depth", type=float, default=0.5, help="доля капитала so50")
    ap.add_argument("--gap-days", type=int, default=14)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T260_crisis_census.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt = render(collect(a.depth, a.gap_days))
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
