# -*- coding: utf-8 -*-
"""T-252 п.3: does the ORDER of configs survive a shift of the window?

WHY THIS IS THE DECISIVE QUESTION (operator, 08.09.2026). п.1 showed the LEVEL of
доход/пол swings by x3..x64 across windows of equal length with identical
parameters. But selection does not need a stable level, it needs a stable ORDER:
if a common drawdown hits every candidate at once, the ranking can hold while the
numbers jump. Nobody has measured that for single-leg configs. For basket
COMPOSITIONS it was measured once and the answer was brutal: the best on the
training window was the best on the test window in 0 cases out of 7, median
percentile 46 - the choice was worth as much as a coin toss (lesson Т52, kept in
task T-037).

HOW. Take configs SELECTED ON DIFFERENT WINDOWS (the IS-top of several
walk-forward folds), run each over the WHOLE tape once, then rank them inside
every 12-month window using the account-value income and the worst-floating risk
(the stable ruler of п.1). Report, for pairs of windows: Spearman of the ranks,
whether the winner stays the winner, and what percentile the winner of one window
occupies in the other. Overlapping windows share months, so the honest number is
the one for windows that do NOT overlap.

    python -X utf8 scripts/t252_rank_stability.py --symbol AUDCAD --plan
    python -X utf8 scripts/t252_rank_stability.py --symbol AUDCAD --run
    python -X utf8 scripts/t252_rank_stability.py --symbol AUDCAD --report
    python -X utf8 scripts/t252_rank_stability.py --self-test
"""
# pad:ok - все руки этого опыта живут в ОДНОМ мире издержек, а профильная карточка в
# сравнении не участвует вовсе. Конфиги берутся из ОДНОЙ кампании (T58_<символ>, у всех
# девяти spread_pad_pips 0.0 - проверено на AUDCAD 18.09), считаются здесь же одним и тем
# же набором флагов на одной ленте в свой каталог T252_RANK_<символ>, и судится только их
# ПОРЯДОК МЕЖДУ СОБОЙ: ранговая корреляция окон, а не деньги против чужой карточки. Пад
# книги был бы у всех рук одинаков по построению, а одинаковый пад порядок не двигает
# (T-335, перепрогон паузных свипов 18.09: пад снял -7.7%..-8.4% у EURGBP и -0.5%..-1.4%
# у EURUSD с ОБЕИХ рук, и ни один вердикт не перевернулся).
# ГРАНИЦА КОРПУСА: вывод про устойчивость порядка получен на лабораторной ленте. Пад -
# другой ПУТЬ, а не пропорциональный налог (часть колен не открывается вовсе), поэтому
# на платной ленте порядок мог бы оказаться иным; узнать это можно только отдельным
# опытом, переносить числа отсюда в платный мир нельзя.
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t252_rank"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 10000
#: folds whose IS-top we take: early, middle and late - configs fitted on
#: DIFFERENT market periods, which is the whole point
FOLDS = ("fold0", "fold4", "fold9")
PER_FOLD = 3


def catalog_dir(symbol: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T252_RANK_%s" % symbol.upper())


def pick_configs(symbol: str, campaign: str = None, folds=FOLDS, per_fold: int = PER_FOLD) -> dict:
    """{имя: config} - верхушки IS разных фолдов, то есть конфиги, отобранные на
    РАЗНЫХ кусках рынка. Имя несёт фолд и ранг, чтобы в отчёте было видно
    происхождение: rank_fold0_1 - лучший по IS фолда 0."""
    from python_bridge.catalog import cardfile
    campaign = campaign or "T58_%s" % symbol.upper()
    state_path = os.path.join(ROOT, "run_catalog", campaign, "wf_state.json")
    st = json.load(io.open(state_path, encoding="utf-8"))
    out = {}
    for fold in folds:
        entry = (st.get("folds") or {}).get(fold) or {}
        for rank, row in enumerate((entry.get("is_top") or [])[:per_fold], start=1):
            rid = str(row.get("run_id") or "")[:8]
            if not rid:
                continue
            hits = []
            for pat in ("*%s*.json" % rid, "*%s*.json.gz" % rid):
                hits += glob.glob(os.path.join(ROOT, entry.get("catalog", ""), pat))
            if not hits:
                continue
            cfg = (cardfile.read_json(hits[0]) or {}).get("config")
            if cfg:
                out["%s_%d_%s" % (fold, rank, rid)] = cfg
    return out


def pending(jobs: dict, cat: str) -> dict:
    """Только непосчитанные: прогон возобновляем, повтор ничего не стоит."""
    return {k: v for k, v in jobs.items()
            if not (os.path.exists(os.path.join(cat, k + ".json"))
                    or os.path.exists(os.path.join(cat, k + ".json.gz")))}


def run(symbol: str, remote_max_workers: int = 8, campaign: str = None) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    jobs = pick_configs(symbol, campaign or None)
    if not jobs:
        print("[t252rank] конфигов не нашлось - кампания %s не досчитана?" % symbol)
        return 2
    cat = catalog_dir(symbol)
    os.makedirs(cat, exist_ok=True)
    todo = pending(jobs, cat)
    print("[t252rank] %s: конфигов %d, к счёту %d, окно %s..%s, депозит %d"
          % (symbol, len(jobs), len(todo), DATE_FROM, DATE_TO, DEPOSIT), flush=True)
    if not todo:
        print("[t252rank] всё уже посчитано -> %s" % cat)
        return 0
    # ТОТ ЖЕ набор флагов, что у лаборатории (t215_realmoney.flags_for): иначе
    # сравниваем не конфиги, а условия. Депозит зовётся --reference-deposit;
    # первый запуск 08.09 упал за 9 секунд на "--deposit" - воркер напечатал
    # свою справку, и это единственное, что было в логе.
    flags = ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
             "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500", "--stop-out-level-percent", "50",
             "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]
    # local_cap=0 - МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН НАМЕРЕННО, и это НЕ то же самое, что стоящий
    # рядом allow_local_fallback=False. Тот ключ про случай, когда фермы НЕТ; местный полк
    # считается РАНЬШЕ ветки фоллбэка - вызовом _size_local_workers по СВОБОДНОЙ памяти, -
    # и каждый клиент подачи считает его ЗА СЕБЯ, не видя соседей. 17.09 пять подач,
    # стартовав с разницей в три секунды, увидели одну и ту же пустую машину и взяли по
    # семь слотов: 16 воркеров на 37 ГБ, а шедший рядом годовой прогон получил 11
    # процессорных минут за 40 календарных, то есть был задушен вчетверо. 18.09 то же
    # повторилось на ОДНОЙ подаче - семь воркеров при потолке четыре, снимали руками.
    # Этому опыту местное исполнение не нужно по существу: здесь считаются девять
    # четырёхлетних конфигов чужой кампании ради их ПОРЯДКА между собой, машина оператора
    # в предмет замера не входит, и всё тяжёлое принадлежит ферме. Это T-333.
    res, fail = dispatch_configs(STUDY, todo, symbol.upper(), DATE_FROM, DATE_TO, flags, cat,
                                 mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
                                 remote_max_workers=remote_max_workers, local_per_worker_gb=3.0,
                                 job_timeout=10800, allow_local_fallback=False,
                                 local_cap=0)
    return study_exit(STUDY, res, fail)


# ------------------------------------------------------------------ ранги


def spearman(a: list, b: list) -> float:
    """Ранговая корреляция двух порядков одной длины (без связок - у нас
    вещественные метрики, связки практически исключены)."""
    n = len(a)
    if n < 2:
        return 0.0
    ra = {k: i for i, k in enumerate(a)}
    rb = {k: i for i, k in enumerate(b)}
    d2 = sum((ra[k] - rb[k]) ** 2 for k in ra)
    return 1.0 - 6.0 * d2 / (n * (n * n - 1))


def window_ranks(cards: dict, length: int = 12, shifts: int = 38) -> list:
    """[{start, order:[имена от лучшего к худшему], scores:{имя: доход/плавающая}}]"""
    from t252_window_shift import window_stats
    out = []
    names = sorted(cards)
    n_windows = min(shifts, min(len(c["months"]) for c in cards.values()) - length + 1)
    for s in range(max(0, n_windows)):
        scores, start = {}, None
        for nm in names:
            w = window_stats(cards[nm], s, length)
            if not w:
                continue
            start = w["start"]
            f = w["floor_float"]
            scores[nm] = (w["income"] / f) if f else None
        good = {k: v for k, v in scores.items() if v is not None}
        if len(good) < 2:
            continue
        order = sorted(good, key=lambda k: -good[k])
        out.append({"start": start, "order": order, "scores": good})
    return out


def compare(rows: list, length: int = 12) -> dict:
    """Пары окон: соседние (перекрываются) и НЕПЕРЕСЕКАЮЩИЕСЯ (сдвиг >= длины)."""
    def _mi(start: str) -> int:
        y, m = int(start[:4]), int(start[5:7])
        return y * 12 + m

    adj, disj = [], []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            rho = spearman(rows[i]["order"], rows[j]["order"])
            same_top = rows[i]["order"][0] == rows[j]["order"][0]
            pct = 1.0 - rows[j]["order"].index(rows[i]["order"][0]) / max(1, len(rows[j]["order"]) - 1)
            rec = {"i": i, "j": j, "rho": rho, "same_top": same_top, "top_pct_in_other": pct}
            # РАССТОЯНИЕ ПО ДАТАМ, не по номеру строки: окна могут быть пропущены,
            # а вопрос ровно в том, делят ли два окна хоть один месяц
            (disj if abs(_mi(rows[j]["start"]) - _mi(rows[i]["start"])) >= length else adj).append(rec)
    def agg(pairs):
        if not pairs:
            return {}
        rhos = sorted(p["rho"] for p in pairs)
        return {"pairs": len(pairs), "rho_median": rhos[len(rhos) // 2],
                "rho_min": rhos[0], "rho_max": rhos[-1],
                "same_top_share": sum(1 for p in pairs if p["same_top"]) / len(pairs),
                "top_pct_median": sorted(p["top_pct_in_other"] for p in pairs)[len(pairs) // 2]}
    return {"adjacent": agg(adj), "disjoint": agg(disj)}


def _short(name: str) -> str:
    """fold0_1_ab12 -> fold0#1; имя без подчёркиваний остаётся собой."""
    parts = name.split("_")
    return ("%s#%s" % (parts[0], parts[1])) if len(parts) >= 2 else name


def render(symbol: str, rows: list, cmp: dict, cards: dict) -> str:
    L = ["УСТОЙЧИВОСТЬ ПОРЯДКА ПРИ СДВИГЕ ОКНА (T-252 п.3): %s, конфигов %d, окон %d по 12 мес"
         % (symbol, len(cards), len(rows)),
         "ранг по доход / худшая плавающая (устойчивая линейка п.1); конфиги отобраны на РАЗНЫХ фолдах",
         ""]
    L.append("%-12s %s" % ("окно", "порядок от лучшего к худшему"))
    for r in rows[::max(1, len(rows) // 12)]:
        L.append("%-12s %s" % (r["start"], " > ".join(_short(x) for x in r["order"])))
    L.append("")
    for key, name in (("adjacent", "перекрывающиеся окна"), ("disjoint", "НЕПЕРЕСЕКАЮЩИЕСЯ окна")):
        a = cmp.get(key) or {}
        if not a:
            continue
        L.append("%-24s пар %d: ранговая корреляция медиана %+.2f (от %+.2f до %+.2f), "
                 "победитель тот же в %.0f%% пар, его перцентиль в другом окне %.0f"
                 % (name, a["pairs"], a["rho_median"], a["rho_min"], a["rho_max"],
                    100 * a["same_top_share"], 100 * a["top_pct_median"]))
    L.append("")
    L.append("ЧИТАТЬ ТАК: неперекрывающиеся окна - единственная честная пара. Корреляция около нуля")
    L.append("и победитель у медианы означают, что отбор по одному окну равносилен случайному, как")
    L.append("это уже вышло с составами корзин (лучший на обучении = лучший на тесте 0 из 7, Т52).")
    return "\n".join(L) + "\n"


def load_cards(symbol: str) -> dict:
    from t252_window_shift import load_card
    out = {}
    for p in sorted(glob.glob(os.path.join(catalog_dir(symbol), "*.json*"))):
        name = os.path.basename(p).split(".json")[0]
        try:
            c = load_card(p)
        except Exception:                                       # noqa: BLE001
            continue
        if c["months"] and c["hours"]:
            out[name] = c
    return out


def self_test() -> int:
    assert abs(spearman(["a", "b", "c"], ["a", "b", "c"]) - 1.0) < 1e-9
    assert abs(spearman(["a", "b", "c"], ["c", "b", "a"]) + 1.0) < 1e-9
    rows = [{"start": "2023-01-01", "order": ["a", "b", "c"], "scores": {}},
            {"start": "2023-02-01", "order": ["a", "c", "b"], "scores": {}},
            {"start": "2024-01-01", "order": ["c", "b", "a"], "scores": {}}]
    cmp = compare(rows, length=12)
    assert cmp["adjacent"]["pairs"] == 2 and cmp["disjoint"]["pairs"] == 1
    assert cmp["disjoint"]["same_top_share"] == 0.0
    assert abs(cmp["disjoint"]["top_pct_median"] - 0.0) < 1e-9      # победитель окна 0 - последний в окне 2
    assert cmp["adjacent"]["rho_median"] > 0.4
    txt = render("TEST", rows, cmp, {"a": 1, "b": 2, "c": 3})
    assert "НЕПЕРЕСЕКАЮЩИЕСЯ" in txt and "TEST" in txt
    print("самопроверка t252_rank_stability: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--campaign", default="", help="кампания-источник верхушек (умолчание T58_<символ>)")
    ap.add_argument("--plan", action="store_true", help="какие конфиги возьмутся, без счёта")
    ap.add_argument("--run", action="store_true", help="посчитать конфиги на всей ленте")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=8)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        jobs = pick_configs(a.symbol, a.campaign or None)
        print("конфигов: %d" % len(jobs))
        for k in sorted(jobs):
            print("  " + k)
        return 0 if jobs else 2
    if a.run:
        return run(a.symbol, a.remote_max_workers, a.campaign or None)
    if a.report:
        cards = load_cards(a.symbol)
        if len(cards) < 2:
            print("[t252rank] карточек %d - считать нечего, сначала --run" % len(cards))
            return 2
        rows = window_ranks(cards)
        cmp = compare(rows)
        txt = render(a.symbol, rows, cmp, cards)
        print(txt, end="")
        out = os.path.join(ROOT, "docs", "reports", "T252_rank_stability_%s.txt" % a.symbol.upper())
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        print("отчёт:", os.path.relpath(out, ROOT))
        return 0
    ap.error("нужен один из ключей: --plan, --run, --report, --self-test")


if __name__ == "__main__":
    sys.exit(main())
