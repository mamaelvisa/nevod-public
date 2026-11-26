# -*- coding: utf-8 -*-
"""T-281: пересчитать НЕСКОЛЬКО окон марафона в ОТДЕЛЬНЫЙ каталог и сверить их с
карточками, которые уже лежат в корпусе.

ЗАЧЕМ ОТДЕЛЬНЫЙ КАТАЛОГ. Марафонный каталог run_catalog/T260_CENT_<SYM>_M24 - это
УЛИКА: 672 карточки, с которых снят слепок. Чтобы заставить ферму посчитать те же окна
заново, марафонный драйвер пришлось бы лишить карточек (pending() пропускает готовые),
то есть уничтожить улику ради замера. Здесь карточки пишутся в свой каталог, корпус не
трогается, а сверка идёт ПО ИМЕНИ КАРТОЧКИ тем же отпечатком, что и слепок
(t281_card_parity.fingerprint): два слоя, сперва вход, потом выход.

ЧТО ЭТО ДАЁТ. Ровно то, чего требует приёмка T-281: (1) живые воркеры на ферме, на
которых меряется Pss_Anon/Pss_File (scripts/t262_mem_profile.py), и (2) доказательство
бит-в-бит на НАСТОЯЩИХ окнах марафона, а не на игрушечных.

    python -X utf8 scripts/t281_memprobe.py --run --tag before --starts 8
    python -X utf8 scripts/t281_memprobe.py --compare --tag before
    python -X utf8 scripts/t281_memprobe.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t281_memprobe"


def scratch_dir(tag: str, symbol: str, months: int) -> str:
    return os.path.join(ROOT, "run_catalog",
                        "T281_MEM_%s_%s_M%d" % (tag.upper(), symbol.upper(), months))


def corpus_dir(symbol: str, months: int) -> str:
    return os.path.join(ROOT, "run_catalog",
                        "T260_CENT_%s_M%d" % (symbol.upper(), months))


def plan(symbol: str, months: int, n: int, step_days: int = 14) -> list:
    """Первые n стартов марафона - ровно те, что уже посчитаны в корпусе."""
    import t260_daily_runner as r
    return r.starts_for(r.DATE_FROM, r.DATE_TO, months, step_days)[:n]


def run(symbol: str, months: int, n: int, tag: str, parallel: int = 8,
        remote_max_workers: int = 24, slot_mb: int = 0) -> int:
    import concurrent.futures as cf
    import t260_daily_runner as r
    from python_bridge.study import dispatch_configs, study_exit
    r.PROFILE = "cent"
    globals_months = months
    r.MONTHS = months
    r.MONTHS_USED = months
    cfg, rid = r.champion_config(symbol)
    if not cfg:
        print("[memprobe] у %s нет чемпиона" % symbol)
        return 2
    # ТОТ ЖЕ КЛАПАН, ЧТО У МАРАФОНА: без него считалась бы другая дорога кэша, и
    # замер описывал бы не ту ветку, которую правит T-281.
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    fl = r.flags()
    cat = scratch_dir(tag, symbol, months)
    os.makedirs(cat, exist_ok=True)
    starts = plan(symbol, months, n)
    print("[memprobe] %s: чемпион %s, окон %d, окно %d мес, каталог %s"
          % (symbol, rid, len(starts), months, os.path.relpath(cat, ROOT)), flush=True)
    print("[memprobe] флаги: %s" % " ".join(fl), flush=True)
    # ЦЕНА СЛОТА ПАРАМЕТРОМ (13.09, T-281). Объявленная цена - это цена ДОПОЛНИТЕЛЬНОГО
    # воркера, то есть его ПРИВАТНАЯ память: общая лента после правки лежит одна на всех
    # и с каждым новым воркером не дорожает. Замер 13.09: приватных 1 597 МБ против пика
    # RSS 6 431 - разница и есть общие страницы, которые платятся однажды.
    mem_mb = int(slot_mb or (6000 if months <= 12 else 13000))

    def _one(start):
        end = r.window_end(start, months)
        name = r.card_name(start)
        try:
            res, fail = dispatch_configs(
                STUDY, {name: cfg}, symbol.upper(), start, end, fl, cat,
                mem_per_worker_mb=mem_mb, remote_max_workers=remote_max_workers,
                local_per_worker_gb=3.0, job_timeout=10800,
                allow_local_fallback=False,
                # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333). local_cap=0 - это НЕ то же самое, что
                # стоящий рядом allow_local_fallback=False: тот ключ про случай, когда
                # фермы НЕТ, а местный полк считается ДО ветки фоллбэка, по СВОБОДНОЙ
                # памяти, и каждый клиент считает его за себя, не видя остальных. Здесь
                # клиентов сразу восемь (--parallel), то есть ровно тот случай, что
                # обошёлся дорого: 17.09 пять одновременных подач дали 16 воркеров на
                # 37 ГБ, и годовой прогон рядом получил 11 процессорных минут за 40
                # календарных - был задушен вчетверо; 18.09 повторилось на ОДНОЙ подаче,
                # семь воркеров при потолке четыре. Для этого прибора полк вдобавок
                # БЕССМЫСЛЕНЕН по существу: мерить память он ходит к живым remote_worker
                # на ферме через /proc/<pid>/smaps_rollup (scripts/t262_mem_profile.py),
                # а на машине оператора нет ни /proc, ни того, что меряется, - местная
                # карточка не даёт замеру ничего и только душит соседей.
                local_cap=0)
            return res or {}, fail or {}
        except Exception as exc:                               # noqa: BLE001
            print("[memprobe] %s: подача упала: %s: %s"
                  % (name, type(exc).__name__, exc), flush=True)
            return {}, {name: str(exc)}

    res_all, fail_all = {}, {}
    with cf.ThreadPoolExecutor(max_workers=max(1, int(parallel))) as ex:
        for res, fail in ex.map(_one, starts):
            res_all.update(res)
            fail_all.update(fail)
    print("[memprobe] посчитано %d, провалов %d" % (len(res_all), len(fail_all)), flush=True)
    return study_exit(STUDY, res_all, fail_all)


def fingerprints(dirpath: str) -> dict:
    """{имя карточки без расширения: отпечаток} - тем же прибором, что и слепок."""
    import glob
    from t281_card_parity import fingerprint
    from python_bridge.catalog import cardfile
    out = {}
    for p in sorted(glob.glob(os.path.join(dirpath, "d*.json"))
                    + glob.glob(os.path.join(dirpath, "d*.json.gz"))):
        base = os.path.basename(p)
        base = base[:-3] if base.endswith(".gz") else base
        base = base[:-5] if base.endswith(".json") else base
        try:
            card = cardfile.read_json(p)
        except Exception:                                      # noqa: BLE001
            continue
        f = fingerprint(card)
        # ПАД РЯДОМ С ОТПЕЧАТКОМ (T-285): именно он отвечает на вопрос "с каким
        # спредом это посчитано", и у старых карточек его нет - это видно как None,
        # а не как ноль, и путать эти два ответа нельзя.
        f["pad"] = (card.get("payload") or {}).get("spread_pad_pips")
        out[base] = f
    return out


def compare(symbol: str, months: int, tag: str) -> dict:
    """Сверка ПО ИМЕНИ: слой входа главнее слоя выхода (урок T-241)."""
    fresh = fingerprints(scratch_dir(tag, symbol, months))
    old = fingerprints(corpus_dir(symbol, months))
    both = sorted(set(fresh) & set(old))
    same, input_moved, output_moved = [], [], []
    for k in both:
        a, b = old[k], fresh[k]
        if a["input_sha"] != b["input_sha"]:
            input_moved.append((k, a, b))
        elif a["output_sha"] != b["output_sha"]:
            output_moved.append((k, a, b))
        else:
            same.append(k)
    return {"pairs": len(both), "fresh_only": sorted(set(fresh) - set(old)),
            "same": same, "input_moved": input_moved, "output_moved": output_moved,
            "fresh": fresh, "old": old}


def render(res: dict, symbol: str, months: int, tag: str) -> str:
    L = ["T-281: ПЕРЕСЧЁТ ОКОН МАРАФОНА ПРОТИВ КОРПУСА (%s, %s, %d мес)"
         % (tag, symbol, months),
         "сверено пар: %d, совпало БИТ В БИТ: %d, вход сдвинулся: %d, ВЫХОД сдвинулся: %d"
         % (res["pairs"], len(res["same"]), len(res["input_moved"]),
            len(res["output_moved"])),
         ""]
    if not res["pairs"]:
        L.append("ПАР НЕТ - сверять нечего, это не успех, а отсутствие замера")
        return chr(10).join(L) + chr(10)
    if res["input_moved"]:
        L.append("ВХОД СДВИНУЛСЯ - о выходе этих карточек говорить нельзя:")
        for k, a, b in res["input_moved"][:12]:
            L.append("  %s: тиков %s -> %s" % (k, a["ticks"], b["ticks"]))
        L.append("")
    if res["output_moved"]:
        L.append("ВЫХОД СДВИНУЛСЯ ПРИ ТОМ ЖЕ ВХОДЕ - провал детерминизма:")
        for k, a, b in res["output_moved"][:12]:
            L.append("  %s: доход %s -> %s, циклов %s -> %s"
                     % (k, a["net"], b["net"], a["cycles"], b["cycles"]))
        L.append("")
    if not res["input_moved"] and not res["output_moved"]:
        L.append("ВСЕ ПЕРЕСЧИТАННЫЕ ОКНА ДАЛИ ТОТ ЖЕ ВЫХОД НА ТОМ ЖЕ ВХОДЕ")
    # ЧИСЛО, КОТОРОГО НЕ МОЖЕТ БЫТЬ ИНАЧЕ: пад в карточке (T-285)
    pads = sorted({str(f.get("pad")) for f in res["fresh"].values()})
    L += ["", "spread_pad_pips в свежих карточках: %s" % ", ".join(pads)]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    from t281_card_parity import fingerprint
    card = {"worker_flags": ["--no-slice-cache"],
            "payload": {"symbol": "AUDCAD", "date_from": "2022-06-01",
                        "date_to": "2024-06-01", "tick_count": 55455482,
                        "tick_cache_sha256": "abc", "metrics": {"net_profit": 1.0},
                        "cycles": [], "engine_seconds": 1.0,
                        "peak_memory_mb": 8270.2, "provenance": {"host": "farmnode"}}}
    f = fingerprint(card)
    faster = json.loads(json.dumps(card))
    faster["payload"]["engine_seconds"] = 0.5
    faster["payload"]["peak_memory_mb"] = 2100.0
    res = {"pairs": 1, "fresh_only": [], "same": ["d20220601"],
           "input_moved": [], "output_moved": [],
           "fresh": {"d20220601": fingerprint(faster)}, "old": {"d20220601": f}}
    assert res["fresh"]["d20220601"]["output_sha"] == f["output_sha"], \
        "быстрее и легче - НЕ другой результат, иначе прибор мерит секундомер"
    txt = render(res, "AUDCAD", 24, "after")
    assert "ТОТ ЖЕ ВЫХОД НА ТОМ ЖЕ ВХОДЕ" in txt, txt
    # ПУСТАЯ СВЕРКА НЕ СМЕЕТ ЧИТАТЬСЯ КАК УСПЕХ
    empty = render({"pairs": 0, "fresh_only": [], "same": [], "input_moved": [],
                    "output_moved": [], "fresh": {}, "old": {}}, "AUDCAD", 24, "after")
    assert "не успех" in empty, empty
    # ИМЕНА КАТАЛОГОВ: замер не смеет писать в марафонный каталог
    assert scratch_dir("before", "audcad", 24) != corpus_dir("AUDCAD", 24)
    assert "T260_CENT_AUDCAD_M24" in corpus_dir("AUDCAD", 24)
    print("самопроверка t281_memprobe: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--starts", type=int, default=8)
    ap.add_argument("--tag", default="before")
    ap.add_argument("--slot-mb", type=int, default=0,
                    help="объявленная цена слота, МБ (по умолчанию по длине окна)")
    ap.add_argument("--parallel", type=int, default=8)
    ap.add_argument("--remote-max-workers", type=int, default=24)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.run:
        return run(a.symbol, a.months, a.starts, a.tag, a.parallel,
                   a.remote_max_workers, a.slot_mb)
    if a.compare:
        res = compare(a.symbol, a.months, a.tag)
        txt = render(res, a.symbol, a.months, a.tag)
        out = os.path.join(ROOT, "docs", "reports",
                           "T281_memprobe_%s.txt" % a.tag)
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print(txt, end="")
        return 1 if res["output_moved"] or not res["pairs"] else 0
    ap.error("нужен --run, --compare или --self-test")


if __name__ == "__main__":
    sys.exit(main())
