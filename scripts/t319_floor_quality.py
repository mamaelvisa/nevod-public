# -*- coding: utf-8 -*-
"""T-319: КАЧЕСТВО ПОЛА - отличить просадку от висяка числом, а не на глаз.

ВОПРОС ОПЕРАТОРА 16.09: как отфильтровать случаи, когда "пол" - это длинный висяк.
Сам по себе пол этого не различает ПО ПОСТРОЕНИЮ: 10 тысяч на два дня и 10 тысяч на
два года - одно число, и в знаменателе целевой функции они стоят одинаково.

ЧЕТЫРЕ ПРИЗНАКА, И КАЖДЫЙ ОТВЕЧАЕТ НА СВОЙ ВОПРОС:
  РАЗРЫВ      - сколько дохода не изъято. Закрытая прибыль минус ликвидационная: если
                плавающая на конце отрицательна, доход бумажный. На корпусе 24 месяцев
                величины расходятся в 39.9% карточек, знак меняется в 9.1%.
  ВОЗРАСТ     - самая долгая корзина и возраст той, что открыта на срезе. У восьми
                чемпионов из пятнадцати корзина жила 1150-1500 дней на четырёх годах.
  КОНЦЕНТРАЦИЯ- сколько НЕЗАВИСИМЫХ эпизодов делают пол. Пол, сделанный одним
                эпизодом, это одно наблюдение, а не свойство ноги: "пол вырос в 6.5
                раза" однажды оказалось ОДНОЙ незакрытой корзиной sell на 15 колен,
                корреляция пола с её плавающей 0.991.
                ЭТОТ ПРИЗНАК ЗДЕСЬ НЕ НОВЫЙ, И ЧЕСТНЕЕ СКАЗАТЬ ЭТО ПРЯМО: его уже
                измерил scripts/t269_floor_episodes.py 10.09 на 13 ногах - худший
                эпизод опережает второй на 1-70% (медиана 13%), ни у одной ноги не
                вдвое. Колонка "2я/1я" здесь - НЕЗАВИСИМАЯ ПЕРЕПРОВЕРКА тем же
                корпусом другой реализацией, и она с той цифрой сходится (медиана
                0.89, то есть худший опережает второй на 12%). Ценность её в этом, а
                не в новизне; новое в приборе - возврат, возраст и разрыв.
  ВОЗВРАТ     - часы от дна до безубытка. Просадка возвращается, висяк нет; это и
                отличает "рискованно" от "непредсказуемо".

ЭТО ФИЛЬТР ДОПУСКА, А НЕ СЛАГАЕМОЕ ЦЕЛИ. Смешать признаки в одно число - значит снова
спрятать, какая половина двинулась, ровно против правила разложенного вердикта. Нога
либо проходит допуск и участвует в отборе состава (T-272), либо не участвует.

ПОРОГ БЕРЁТСЯ КВАНТИЛЕМ КОРПУСА, А НЕ ИЗ ГОЛОВЫ: у золота показатель хвоста экскурсий
около 1.35 - среднее есть, дисперсии нет, и "максимум бэктеста плюс запас" границей не
является.

table:ok - таблица здесь ПОНОГОВАЯ и описательная (признаки одной ноги на одном
корпусе), а не сравнение двух рук на одном окне; парного счёта у описания нет, и
verdict_table.render устроен вокруг метрик карточки, которых у эпизода кривой нет.
Числитель и знаменатель разложены явно, колонка сделок на месте.

    python -X utf8 scripts/t319_floor_quality.py --profile robo
    python -X utf8 scripts/t319_floor_quality.py --self-test
"""
from __future__ import annotations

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

NL = chr(10)
#: доля глубины пола, начиная с которой эпизод считается "у дна"
NEAR_FLOOR = 0.80


def _epoch(s) -> int:
    return int(dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
               .replace(tzinfo=dt.timezone.utc).timestamp())


def _hours_of(hc: dict) -> list:
    """[(epoch, floating)] of a card's hourly curves, both sides summed. A CLOSED hour (None: no ticks - a weekend, a holiday) carries the last live floating (scripts/t354_short_ladder.carry_floating):
    read as 0 it cut a basket that stands through the weekend into two underwater episodes and dropped its standing floating from the income (T-522, dw-12 A-F6)."""
    import t354_short_ladder as S
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ep = lo.get("hour_epoch") or []
    fl_l, fl_s = S.carry_floating(lo.get("floating_close")), S.carry_floating(sh.get("floating_close"))
    return [(int(e), float((fl_l[i] if i < len(fl_l) else 0.0) + (fl_s[i] if i < len(fl_s) else 0.0))) for i, e in enumerate(ep)]


def load_rich(profile: str = "robo", root: str = ROOT) -> dict:
    """{symbol: {hours, cycles}} - как t268.load_legs, но цикл сохраняется ЦЕЛИКОМ.

    t268 роняет открытые корзины и время ОТКРЫТИЯ, а здесь именно они и есть предмет:
    висяк виден возрастом и тем, что он не закрылся.
    """
    from python_bridge.catalog import cardfile
    import t268_mutual_aid as m
    try:
        from symbol_bans import is_banned, allowed_by_env
    except ImportError:                                        # noqa: BLE001
        is_banned = lambda s: False                            # noqa: E731
        allowed_by_env = lambda s: False                       # noqa: E731
    plank_path, cards_mask = m.PROFILES.get(profile, m.PROFILES["robo"])
    plank = {}
    for leg in json.load(io.open(os.path.join(root, plank_path), encoding="utf-8")):
        if isinstance(leg, dict) and leg.get("capital_so50"):
            if is_banned(leg["symbol"]) and not allowed_by_env(leg["symbol"]):
                continue
            plank[leg["symbol"]] = leg
    out = {}
    pats = [os.path.join(root, cards_mask), os.path.join(root, cards_mask + ".gz")]
    for p in sorted(sum((glob.glob(x) for x in pats), [])):
        d = cardfile.read_json(p)
        sym = d.get("symbol")
        if sym not in plank:
            continue
        payload = d.get("payload") or {}
        hc = payload.get("hourly_curves") or {}
        ep = (hc.get("long") or {}).get("hour_epoch") or []
        if not ep:
            continue
        hours = _hours_of(hc)
        cyc = []
        for c in (payload.get("cycles") or []):
            try:
                op = _epoch(c["open_time"]) if c.get("open_time") else None
                cl = _epoch(c["close_time"]) if c.get("close_time") else None
            except (KeyError, ValueError, TypeError):
                op = cl = None
            cyc.append({"open": op, "close": cl, "closed": bool(c.get("closed")),
                        "profit": float(c.get("profit") or 0.0),
                        "hours": float(c.get("lifetime_hours") or 0.0),
                        "levels": c.get("levels")})
        out[sym] = {"hours": hours, "cycles": cyc}
    return out


def episodes(hours: list) -> list:
    """Подводные эпизоды кривой: [{с, дно, до, глубина, часов, возврат}].

    Эпизод - максимальный участок ПОДРЯД ИДУЩИХ часов с плавающей ниже нуля. Возврат
    считается от ДНА (а не от начала эпизода) до первого часа с плавающей >= 0; если
    такого часа нет до конца корпуса - возврат None, и это ровно случай висяка.
    """
    out = []
    cur = None
    for idx, (e, fl) in enumerate(hours):
        if fl < 0.0:
            if cur is None:
                cur = {"с": e, "дно": e, "глубина": fl, "часов": 0, "i_дна": idx}
            cur["часов"] += 1
            if fl < cur["глубина"]:
                cur["глубина"], cur["дно"], cur["i_дна"] = fl, e, idx
        elif cur is not None:
            cur["до"] = e
            cur["возврат"] = (e - hours[cur["i_дна"]][0]) / 3600.0
            out.append(cur)
            cur = None
    if cur is not None:                       # не вернулось до конца корпуса
        cur["до"] = None
        cur["возврат"] = None
        out.append(cur)
    return out


def quality(leg: dict) -> dict:
    """Четыре признака одной ноги. Ничего не смешивается в одно число НАМЕРЕННО."""
    hours = leg.get("hours") or []
    eps = episodes(hours)
    closed = sum(c["profit"] for c in (leg.get("cycles") or []) if c["closed"])
    floating_end = hours[-1][1] if hours else 0.0
    liq = closed + floating_end
    deep = sorted(eps, key=lambda x: x["глубина"])
    floor = abs(deep[0]["глубина"]) if deep else 0.0
    second = abs(deep[1]["глубина"]) if len(deep) > 1 else 0.0
    under = sum(e["часов"] for e in eps) or 1
    near = sum(1 for e in eps if floor and abs(e["глубина"]) >= NEAR_FLOOR * floor)
    opened = [c for c in (leg.get("cycles") or []) if not c["closed"]]
    return {
        "пол": floor,
        "эпизодов": len(eps),
        "у_дна": near,
        "вторая_к_первой": (second / floor) if floor else 0.0,
        "доля_часов_худшего": (deep[0]["часов"] / float(under)) if deep else 0.0,
        "возврат_ч": deep[0]["возврат"] if deep else None,
        "часов_под_водой": sum(e["часов"] for e in eps),
        "доход_закрытый": closed,
        "доход_ликвид": liq,
        "разрыв": floating_end,
        "разрыв_доля": (abs(floating_end) / abs(closed)) if closed else 0.0,
        "сделок": sum(1 for c in (leg.get("cycles") or []) if c["closed"]),
        "корзина_макс_ч": max([c["hours"] for c in (leg.get("cycles") or [])] or [0.0]),
        "открытых": len(opened),
        "открытая_ч": max([c["hours"] for c in opened] or [0.0]),
    }


def quantile(vals: list, q: float) -> float:
    xs = sorted(v for v in vals if v is not None)
    if not xs:
        return 0.0
    if len(xs) == 1:
        return xs[0]
    pos = q * (len(xs) - 1)
    i = int(pos)
    j = min(i + 1, len(xs) - 1)
    return xs[i] + (xs[j] - xs[i]) * (pos - i)


def render(rows: dict, profile: str) -> str:
    L = []
    L.append("КАЧЕСТВО ПОЛА (T-319), профиль %s, ног %d" % (profile, len(rows)))
    L.append("Пол не различает просадку и висяк по построению. Различают ЭТИ признаки,")
    L.append("и они стоят ФИЛЬТРОМ ДОПУСКА, а не слагаемым цели.")
    L.append("")
    hdr = ("%-8s %10s %6s %5s %8s %8s %10s %9s %9s %7s"
           % ("нога", "пол", "эпиз", "удна", "2я/1я", "доляч", "возврат,ч",
              "разрыв", "корзмакс,ч", "сделок"))
    L.append(hdr)
    L.append("-" * len(hdr))
    for s in sorted(rows, key=lambda s: -rows[s]["пол"]):
        r = rows[s]
        ret = "НЕ ВЕРНУЛСЯ" if r["возврат_ч"] is None else "%.0f" % r["возврат_ч"]
        L.append("%-8s %10.0f %6d %5d %8.2f %8.2f %10s %9.0f %10.0f %7d"
                 % (s, r["пол"], r["эпизодов"], r["у_дна"], r["вторая_к_первой"],
                    r["доля_часов_худшего"], ret, r["разрыв"], r["корзина_макс_ч"],
                    r["сделок"]))
    L.append("-" * len(hdr))
    L.append("")
    L.append("ЧИТАТЬ ТАК. 'эпиз' - сколько раз нога вообще уходила под воду; 'удна' -")
    L.append("сколько эпизодов достают до 80% глубины пола; '2я/1я' - вторая глубина к")
    L.append("первой; 'доляч' - какая доля подводных часов принадлежит ХУДШЕМУ эпизоду.")
    L.append("Пол на ОДНОМ наблюдении выглядит так: удна 1, 2я/1я мала, доляч велика.")
    L.append("'разрыв' - плавающая на конце корпуса: отрицательная значит, что часть")
    L.append("дохода не изъята и живёт в открытой корзине.")
    L.append("")
    # ПОРОГ - КВАНТИЛЬ КОРПУСА, А НЕ ЧИСЛО ИЗ ГОЛОВЫ
    sec = [r["вторая_к_первой"] for r in rows.values()]
    shr = [r["доля_часов_худшего"] for r in rows.values()]
    L.append("КВАНТИЛИ КОРПУСА (отсюда берутся пороги допуска, а не из головы):")
    for q in (0.10, 0.25, 0.50, 0.75, 0.90):
        L.append("  q%02d: вторая/первая %.2f, доля часов худшего %.2f"
                 % (int(q * 100), quantile(sec, q), quantile(shr, q)))
    lone = [s for s, r in rows.items()
            if r["у_дна"] <= 1 and r["вторая_к_первой"] < quantile(sec, 0.25)]
    stuck = [s for s, r in rows.items() if r["возврат_ч"] is None]
    paper = [s for s, r in rows.items() if r["разрыв"] < 0 and r["разрыв_доля"] > 0.10]
    L.append("")
    L.append("ПОЛ НА ОДНОМ ЭПИЗОДЕ (удна 1 и вторая глубина ниже нижней четверти): %s"
             % (", ".join(sorted(lone)) or "нет"))
    L.append("ДНО НЕ ВЕРНУЛОСЬ ДО КОНЦА КОРПУСА: %s" % (", ".join(sorted(stuck)) or "нет"))
    L.append("ДОХОД БУМАЖНЫЙ БОЛЕЕ ЧЕМ НА ДЕСЯТУЮ: %s" % (", ".join(sorted(paper)) or "нет"))
    return NL.join(L) + NL


def self_test() -> int:
    """Проверяется РАЗБОР ЭПИЗОДОВ на заведомых кривых, а не прогон по корпусу."""
    H = 3600
    # две просадки, обе вернулись; вторая глубже
    hours = [(0, 0.0), (H, -10.0), (2 * H, -5.0), (3 * H, 1.0),
             (4 * H, -40.0), (5 * H, -20.0), (6 * H, 2.0)]
    eps = episodes(hours)
    assert len(eps) == 2, eps
    assert eps[0]["глубина"] == -10.0 and eps[1]["глубина"] == -40.0, eps
    # возврат считается ОТ ДНА, а не от начала эпизода: дно второго на 4H, выход на 6H
    assert abs(eps[1]["возврат"] - 2.0) < 1e-9, eps[1]
    # висяк: ушла под воду и не вернулась
    eps2 = episodes([(0, 0.0), (H, -5.0), (2 * H, -50.0)])
    assert len(eps2) == 1 and eps2[0]["возврат"] is None, eps2
    assert eps2[0]["до"] is None, eps2
    # ПОЛ НА ОДНОМ ЭПИЗОДЕ ОБЯЗАН БЫТЬ ВИДЕН: один глубокий против одного мелкого
    leg = {"hours": hours,
           "cycles": [{"open": 0, "close": H, "closed": True, "profit": 100.0,
                       "hours": 1.0, "levels": 3}]}
    q = quality(leg)
    assert q["пол"] == 40.0 and q["эпизодов"] == 2, q
    assert q["у_дна"] == 1, q                      # только глубокий достаёт до 80%
    assert abs(q["вторая_к_первой"] - 0.25) < 1e-9, q
    assert q["сделок"] == 1 and q["разрыв"] == 2.0, q
    # РАЗРЫВ ЛОВИТ БУМАЖНЫЙ ДОХОД: закрытая прибыль есть, плавающая минус
    leg2 = {"hours": [(0, 0.0), (H, -300.0)],
            "cycles": [{"open": 0, "close": H, "closed": True, "profit": 100.0,
                        "hours": 1.0, "levels": 1},
                       {"open": H, "close": None, "closed": False, "profit": 0.0,
                        "hours": 900.0, "levels": 15}]}
    q2 = quality(leg2)
    assert q2["доход_закрытый"] == 100.0 and q2["доход_ликвид"] == -200.0, q2
    assert q2["разрыв"] == -300.0 and q2["разрыв_доля"] == 3.0, q2
    assert q2["открытых"] == 1 and q2["открытая_ч"] == 900.0, q2
    assert q2["возврат_ч"] is None, q2
    assert abs(quantile([1.0, 2.0, 3.0], 0.5) - 2.0) < 1e-9
    txt = render({"AAA": q, "BBB": q2}, "тест")
    assert "ПОЛ НА ОДНОМ ЭПИЗОДЕ" in txt and "ДНО НЕ ВЕРНУЛОСЬ" in txt, txt[-400:]
    assert "BBB" in txt.split("ДНО НЕ ВЕРНУЛОСЬ")[1][:60], txt[-400:]
    print("самопроверка t319_floor_quality: OK")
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
    legs = load_rich(a.profile)
    if len(legs) < 3:
        raise SystemExit("[T-319] ног %d - описывать нечего" % len(legs))
    rows = {s: quality(v) for s, v in legs.items()}
    txt = render(rows, a.profile)
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T319_floor_quality_%s.txt" % a.profile)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline=NL) as f:
        f.write(txt)
    if a.json:
        with io.open(a.json, "w", encoding="utf-8", newline=NL) as f:
            json.dump(rows, f, ensure_ascii=False, indent=1, default=str)
    print(txt)
    print("отчёт: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
