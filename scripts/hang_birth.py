# -*- coding: utf-8 -*-
"""T-025: предсказуемо ли РОЖДЕНИЕ висяка - по состоянию в момент ОТКРЫТИЯ.

ЗАЧЕМ. Направление режимных фильтров объявили закрытым (Т51/Т78), но мерили его
по РЕАЛИЗОВАННОМУ помесячному P&L, который положителен по построению: 100%
закрытий идут по тейку. То есть фильтр судили ровно по той части результата, где
и так всё хорошо, а про висяк - где живёт ВЕСЬ убыток - тот замер не сказал
ничего. Здесь целевая величина другая: не доходность, а ПОЯВЛЕНИЕ висяка.

ЧТО СЧИТАЕТСЯ ВИСЯКОМ. Корзина, дошедшая до ПОТОЛКА лестницы
(`levels >= max_open_orders` своей стороны). Это механизм, а не порог по
деньгам: весь убыток стратегии сидит на упоре (766 корзин из 720 831 забирают
2 964 678 при +963 938 у остальных), и ни одна из них не остановилась мельче
14-го колена.

ЧЕГО ЗДЕСЬ НЕТ И ПОЧЕМУ - УТЕЧКА БУДУЩЕГО. Признак берётся ТОЛЬКО из того, что
известно в момент открытия. Поэтому:

* глубина противоположной корзины НЕ используется: карточка хранит её ИТОГОВУЮ
  глубину, а не глубину на тот момент, и признак «противоположная ушла на 12
  колен» знал бы будущее. Используются только факты, наблюдаемые в момент
  открытия: СКОЛЬКО противоположных корзин открыто и КАК ДАВНО открыта самая
  старая;
* спреда среди признаков нет: H1-бары его не несут, а тиковый проход по всей
  выборке стоит несопоставимо дороже ответа, который здесь ищется. Названо
  прямо, а не пропущено молча.

КАК СУДИТСЯ РАЗДЕЛИМОСТЬ. Для каждого признака - AUC против метки висяка, и
рядом ПЕРЕСТАНОВОЧНЫЙ НУЛЬ: та же AUC на перемешанных метках, K раз, из неё
берётся 95-й процентиль |AUC - 0.5|. Признак считается разделяющим, только если
он этот нуль превысил. При базовой доле в доли процента любая AUC «на глаз
больше 0.5» - это шум, и нуль здесь единственная защита от того, чтобы принять
его за сигнал.

ЧТО ЭТОТ ОТВЕТ НЕ ЗНАЧИТ (порядок чтения из постановки T-025). Даже сильная
разделимость НЕ означает готовый фильтр: при базовой доле порядка 0.01-0.1%
ложные срабатывания похоронят доход - та же арифметика, что убила слепые правила
закрытия. Цель этапа - ответить, есть ли сигнал ВООБЩЕ. Экономика считается
отдельно и только если ответ положительный.

ЗАПУСК:
    python -X utf8 scripts/hang_birth.py --self-test
    python -X utf8 scripts/hang_birth.py [--cards run_catalog/T80_DEPTH_V2_VC0]
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from objective_rerank import _avg_ranks  # noqa: E402

DEFAULT_CARDS = os.path.join("run_catalog", "T80_DEPTH_V2_VC0")
OUT_DIR = os.path.join(ROOT, "run_catalog", "T025_HANG_BIRTH")
SUMMARY = os.path.join(ROOT, "docs", "reports", "T025_hang_birth.json")

ATR_PERIOD = 14
ADX_PERIOD = 14
PRIOR_HOURS = (4, 24)      # ход за предыдущие N часов
N_PERMUTATIONS = 400


# --------------------------------------------------------------------------
# AUC и её перестановочный нуль
# --------------------------------------------------------------------------

def auc(x: np.ndarray, y: np.ndarray) -> float:
    """AUC признака x против бинарной метки y (Манн-Уитни через ранги).

    0.5 - никакой связи; отклонение в любую сторону есть разделимость (знак
    говорит только о направлении). NaN, если один из классов пуст.
    """
    n1 = int(y.sum())
    n0 = int(y.size - n1)
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = _avg_ranks(x)
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def permutation_null(x: np.ndarray, n_pos: int, k: int = N_PERMUTATIONS,
                     seed: int = 42) -> float:
    """95-й процентиль |AUC - 0.5| на ПЕРЕМЕШАННЫХ метках.

    Это и есть шумовой пол разделимости для ЭТОЙ выборки и ЭТОЙ базовой доли.
    Считается по рангам один раз: перемешать метки - то же самое, что взять
    случайное подмножество рангов нужного размера.
    """
    n = x.size
    n0 = n - n_pos
    if n_pos == 0 or n0 == 0:
        return float("nan")
    r = _avg_ranks(x)
    rng = np.random.default_rng(seed)
    out = np.empty(k)
    for i in range(k):
        idx = rng.choice(n, size=n_pos, replace=False)
        out[i] = (r[idx].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n0)
    return float(np.percentile(np.abs(out - 0.5), 95))


# --------------------------------------------------------------------------
# Признаки в момент открытия
# --------------------------------------------------------------------------

def opposite_state(cycles: list) -> tuple:
    """(сколько противоположных корзин открыто, часов с последнего их входа).

    Только наблюдаемое в момент открытия: факт «корзина открыта» и когда
    противоположная сторона входила последний раз. Глубина противоположной
    корзины СОЗНАТЕЛЬНО не берётся - карточка хранит её ИТОГОВУЮ глубину, и это
    была бы утечка будущего.

    ПОИСКОМ ПО ОТСОРТИРОВАННЫМ ВРЕМЕНАМ, а не двойным циклом. Первая редакция
    была квадратичной, и на этой же выборке (612 663 корзины, порядка 6800 на
    карточку) это давало бы десятки миллионов сравнений на карточку - прогон на
    часы ради ответа, который считается за секунды. Поймано ДО запуска, ровно
    тем вопросом, ради которого правило про мини-прогон и существует.
    """
    far = np.datetime64("2262-01-01")
    opens = np.array([np.datetime64(str(c["open_time"])[:19]) for c in cycles])
    closes = np.array([np.datetime64(str(c["close_time"])[:19])
                       if c.get("close_time") else far for c in cycles])
    dirs = np.array([int(c.get("direction") or 0) for c in cycles])
    n = opens.size
    cnt = np.zeros(n, dtype=np.float64)
    since = np.full(n, np.nan)
    for d in np.unique(dirs):
        mine = dirs == d
        other = ~mine
        if not other.any():
            continue
        o_sorted = np.sort(opens[other])
        c_sorted = np.sort(closes[other])
        t = opens[mine]
        opened = np.searchsorted(o_sorted, t, side="right")
        closed = np.searchsorted(c_sorted, t, side="right")
        cnt[mine] = (opened - closed).astype(np.float64)
        prev = opened - 1
        ok = prev >= 0
        h = np.full(t.size, np.nan)
        h[ok] = ((t[ok] - o_sorted[prev[ok]]) / np.timedelta64(1, "h"))
        since[mine] = h
    return cnt, since


def h1_features(symbol: str, period, opens: np.ndarray) -> dict:
    """ATR, ADX и ход за предыдущие N часов В МОМЕНТ каждого открытия."""
    from python_bridge import tick_cache
    from python_bridge.indicators import adx, atr
    from datetime import datetime

    df = tick_cache.load_or_fetch_rates(
        symbol, "H1", datetime.fromisoformat(period[0]),
        datetime.fromisoformat(period[1]), require_cache=True)
    if df is None or len(df) < ATR_PERIOD * 4:
        raise ValueError(f"{symbol}: мало H1-баров")
    pip = tick_cache.load_pip_size(symbol)
    # ОСЬ ВРЕМЕНИ - ИЗ КОЛОНКИ 'time', А НЕ ИЗ ИНДЕКСА. load_or_fetch_rates
    # отдаёт кадр с RangeIndex, эпоха лежит в колонке. По индексу ось выходила
    # 1970-01-01T00:00:00..02:36:32, все открытия оказывались за её концом,
    # searchsorted упирался в конец, а np.clip превращал промах в ПОСЛЕДНИЙ
    # бар - один и тот же для всей карточки. Замер 16.08 на T3_EURCAD: idx
    # принимал 1 значение вместо 716, atr 20.5192 и adx 40.9126 на все 846
    # корзин; ATR/ADX/ход становились константой карточки, а adverse_* -
    # стороной корзины, потому что adverse = move * (-direction).
    times = df["time"].to_numpy(dtype="int64").astype("datetime64[s]")
    close = df["close"].to_numpy(dtype=np.float64)
    a = atr(df, ATR_PERIOD).to_numpy(dtype=np.float64) / pip
    dx = adx(df, ADX_PERIOD).to_numpy(dtype=np.float64)
    # Промах мимо оси - сломанный прибор, а не край выборки. Молчаливый clip
    # и был тем, что делал признак постоянным, поэтому проверка ДО него.
    op = opens.astype("datetime64[s]")
    if op.min() < times[0] or op.max() > times[-1] + np.timedelta64(1, "h"):
        raise ValueError(
            f"{symbol}: открытия вне оси H1 - корзины {op.min()}..{op.max()}, "
            f"бары {times[0]}..{times[-1]}")
    # индекс последнего ЗАКРЫТОГО бара к открытию - без заглядывания. MT5 'time'
    # is the bar's OPEN time: the bar that opened before the basket may still be
    # forming, and its close/ATR/ADX/move carried up to 59 minutes of the future
    # (T-505, rv-drivers-1 F02: a basket at 12:30 saw the 13:00 close). A bar is
    # usable when it has CLOSED at or before the open: time + 1 h <= open.
    idx = np.searchsorted(times + np.timedelta64(1, "h"), op, side="right") - 1
    idx = np.clip(idx, 0, len(times) - 1)
    feats = {"atr_pips": a[idx], "adx": dx[idx]}
    for n in PRIOR_HOURS:
        prev = np.clip(idx - n, 0, len(times) - 1)
        move = (close[idx] - close[prev]) / pip
        feats[f"move_{n}h_pips"] = move
        with np.errstate(invalid="ignore", divide="ignore"):
            feats[f"move_{n}h_atr"] = move / np.where(a[idx] > 0, a[idx],
                                                      np.nan)
    return feats


def build_table(cards_dir: str):
    """(symbol -> {feature: array, 'y': array}), плюс диагностика."""
    per_sym: dict = collections.defaultdict(lambda: collections.defaultdict(list))
    diag = collections.Counter()
    for p in cardfile.card_paths(os.path.join(ROOT, cards_dir)) + cardfile.card_paths(os.path.join(ROOT, cards_dir, "*")):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            diag["нечитаемых"] += 1
            continue
        cfg = doc.get("config") or {}
        symbol = doc.get("symbol")
        for tr in doc.get("test_runs") or []:
            if tr.get("engine") == "mt5":
                continue
            cyc = tr.get("cycles") or []
            period = tr.get("period")
            if not cyc or not period:
                continue
            opp_cnt, opp_since = opposite_state(cyc)
            opens = np.array([np.datetime64(str(c["open_time"])[:19])
                              for c in cyc])
            try:
                feats = h1_features(symbol, period, opens)
            except Exception as exc:            # noqa: BLE001
                diag[f"без H1: {type(exc).__name__}"] += 1
                break
            caps = {1: cfg.get("max_open_orders_base_buy"),
                    -1: cfg.get("max_open_orders_base_sell")}
            y = []
            for i, c in enumerate(cyc):
                cap = caps.get(int(c.get("direction") or 0))
                lv = int(c.get("levels") or 0)
                y.append(1 if (cap and lv >= int(cap)) else 0)
            d = per_sym[symbol]
            d["y"].append(np.array(y, dtype=np.int8))
            dirs = np.array([int(c.get("direction") or 0) for c in cyc],
                            dtype=np.float64)
            for k, v in feats.items():
                v = np.asarray(v, dtype=np.float64)
                d[k].append(v)
                # ХОД ОТНОСИТЕЛЬНО СТОРОНЫ. Знаковый ход, пулленный по обеим
                # сторонам, спрашивает не то: для покупки «против нас» - это
                # вниз, для продажи - вверх, и объединённый признак меряет
                # состав сторон вперемешку с самим эффектом. Умножение на
                # -direction делает величину сравнимой: положительное значение
                # всегда значит «рынок пошёл ПРОТИВ этой корзины».
                if k.startswith("move_"):
                    d[k.replace("move_", "adverse_")].append(v * (-dirs))
            d["hour"].append(opens.astype("datetime64[h]").astype(np.int64) % 24)
            d["dow"].append(((opens.astype("datetime64[D]").astype(np.int64)
                              + 4) % 7).astype(np.float64))
            d["opp_open"].append(opp_cnt)
            d["opp_since_h"].append(opp_since)
            diag["карточек"] += 1
            break
    out = {}
    for sym, d in per_sym.items():
        out[sym] = {k: np.concatenate(v) for k, v in d.items()}
    return out, diag


FEATURES = ("atr_pips", "adx",
            "adverse_4h_pips", "adverse_4h_atr",
            "adverse_24h_pips", "adverse_24h_atr",
            "move_4h_pips", "move_24h_pips", "hour", "dow",
            "opp_open", "opp_since_h")


def judge(sym: str, data: dict) -> dict:
    y = data["y"].astype(np.int8)
    n, n1 = y.size, int(y.sum())
    res = {"symbol": sym, "n": n, "n_hang": n1,
           "base_rate_pct": 100.0 * n1 / n if n else float("nan"),
           "features": {}}
    if n1 == 0 or n1 == n:
        res["error"] = ("ни одного висяка в выборке" if n1 == 0
                        else "все корзины висяки")
        return res
    for f in FEATURES:
        x = data.get(f)
        if x is None or x.size != n:
            continue
        good = np.isfinite(x)
        if good.sum() < 100 or int(y[good].sum()) == 0:
            continue
        # ПОСТОЯННЫЙ признак - это «не измерено», а не «измерено и пусто».
        # Он даёт ровно AUC 0.5 при нулевом нуле, и без этой ветки читался бы
        # как честный отрицательный ответ. На пер-сторонних карточках так
        # выглядит opp_open: противоположной стороны там нет вовсе.
        if np.nanmin(x[good]) == np.nanmax(x[good]):
            res["features"][f] = {"auc": float("nan"), "null95": float("nan"),
                                  "excess": float("nan"), "separates": False,
                                  "constant": True,
                                  "value": float(np.nanmin(x[good]))}
            continue
        a = auc(x[good], y[good])
        null = permutation_null(x[good], int(y[good].sum()))
        res["features"][f] = {"auc": a, "null95": null,
                              "excess": abs(a - 0.5) - null,
                              "separates": bool(abs(a - 0.5) > null),
                              "constant": False,
                              # час и день недели ЦИКЛИЧНЫ: AUC по их коду -
                              # тест на монотонный тренд, а не на категорию.
                              # Слабее, чем кажется, и потому назван.
                              "cyclic_code": f in ("hour", "dow")}
    return res


# --------------------------------------------------------------------------
# Самопроверка
# --------------------------------------------------------------------------

def self_test() -> int:
    fails = []

    def check(name, cond, detail=""):
        print(f"  {'OK  ' if cond else 'ПРОВАЛ'} {name}"
              + (f" - {detail}" if detail else ""))
        if not cond:
            fails.append(name)

    rng = np.random.default_rng(7)
    n = 20000
    y = (rng.random(n) < 0.002).astype(np.int8)   # базовая доля 0.2%
    check("базовая доля мала, как в задаче", 10 < int(y.sum()) < 100,
          f"{int(y.sum())} висяков из {n}")

    perfect = y.astype(np.float64) + rng.random(n) * 1e-6
    check("признак, равный метке, даёт AUC около 1.0",
          auc(perfect, y) > 0.999, f"{auc(perfect, y):.4f}")

    noise = rng.random(n)
    a_noise = auc(noise, y)
    null = permutation_null(noise, int(y.sum()))
    check("шум НЕ превышает перестановочный нуль",
          abs(a_noise - 0.5) <= null,
          f"|AUC-0.5| = {abs(a_noise - 0.5):.4f} против нуля {null:.4f}")
    check("нуль не выродился в ноль", null > 0.01, f"{null:.4f}")

    # слабый, но настоящий сигнал ОБЯЗАН пробить нуль - иначе прибор слеп
    weak = rng.random(n) + 0.35 * y
    check("слабый настоящий сигнал пробивает нуль",
          abs(auc(weak, y) - 0.5) > permutation_null(weak, int(y.sum())),
          f"AUC {auc(weak, y):.4f}")

    check("пустой класс даёт NaN, а не число",
          np.isnan(auc(noise, np.zeros(n, dtype=np.int8))))

    # утечка будущего: в списке признаков не должно быть глубины противоположной
    check("глубины противоположной стороны нет среди признаков",
          not any("depth" in f for f in FEATURES))

    print()
    if fails:
        print(f"САМОПРОВЕРКА ПРОВАЛЕНА: {', '.join(fails)}")
        return 1
    print("САМОПРОВЕРКА ПРОЙДЕНА")
    return 0


# --------------------------------------------------------------------------

def render(results: list, diag) -> str:
    L = []
    A = L.append
    A("T-025: ПРЕДСКАЗУЕМО ЛИ РОЖДЕНИЕ ВИСЯКА")
    A("=" * 78)
    A("Висяк = корзина, дошедшая до ПОТОЛКА лестницы. Признаки берутся только")
    A("из состояния В МОМЕНТ ОТКРЫТИЯ; глубины противоположной корзины среди")
    A("них нет намеренно - карточка хранит её ИТОГОВУЮ глубину, и это была бы")
    A("утечка будущего. Спреда нет: H1-бары его не несут.")
    A("")
    A("Разделяющим считается признак, чей |AUC - 0.5| БОЛЬШЕ перестановочного")
    A("нуля (95-й процентиль на перемешанных метках). При базовой доле в доли")
    A("процента без этого нуля любое отклонение читалось бы как сигнал.")
    A("")
    A("диагностика чтения: " + ", ".join(f"{k} {v}" for k, v in
                                         sorted(diag.items())))
    A("")
    for r in results:
        A("-" * 78)
        A(f"{r['symbol']}: корзин {r['n']}, из них висяков {r['n_hang']} "
          f"({r['base_rate_pct']:.4f}%)")
        if r.get("error"):
            A(f"    {r['error']}")
            A("")
            continue
        A(f"    {'признак':<16}{'AUC':>9}{'нуль95':>9}{'превышение':>12}"
          f"  вердикт")
        def _key(kv):
            a = kv[1]["auc"]
            return 0.0 if a != a else -abs(a - 0.5)

        for f, v in sorted(r["features"].items(), key=_key):
            if v.get("constant"):
                A(f"    {f:<16}{'постоянный':>30}  НЕ ИЗМЕРЕНО "
                  f"(значение {v['value']:g})")
                continue
            A(f"    {f:<16}{v['auc']:>9.4f}{v['null95']:>9.4f}"
              f"{v['excess']:>+12.4f}  "
              + ("РАЗДЕЛЯЕТ" if v["separates"] else "шум")
              + ("  [цикличный код: тест только на монотонный тренд]"
                 if v.get("cyclic_code") else ""))
        sep = [f for f, v in r["features"].items() if v["separates"]]
        const = [f for f, v in r["features"].items() if v.get("constant")]
        A("")
        A(f"    разделяющих признаков: {len(sep)} из "
          f"{len(r['features']) - len(const)} измеримых"
          + (" - " + ", ".join(sep) if sep else ""))
        if const:
            A(f"    НЕ ИЗМЕРЕНО (признак постоянен): {', '.join(const)}")
        A("")
    A("-" * 78)
    A("ЧТО ЭТОТ ОТВЕТ НЕ ЗНАЧИТ. Даже разделяющий признак НЕ равен готовому")
    A("фильтру: при базовой доле в доли процента ложные срабатывания съедят")
    A("доход раньше, чем фильтр спасёт от висяка. Экономика считается отдельно")
    A("и только если разделимость есть.")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", default=DEFAULT_CARDS)
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    tables, diag = build_table(args.cards)
    if not tables:
        print(f"в {args.cards} нет пригодных карточек: {dict(diag)}",
              file=sys.stderr)
        return 1
    results = [judge(s, d) for s, d in sorted(tables.items())]
    text = render(results, diag)
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "report.txt"), "w",
              encoding="utf-8") as fh:
        fh.write(text)
    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        json.dump({"diag": dict(diag), "results": results}, fh,
                  ensure_ascii=False, indent=1)
    print(text)
    print(f"[записано] {os.path.join(args.out_dir, 'report.txt')}")
    print(f"[записано] {SUMMARY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
