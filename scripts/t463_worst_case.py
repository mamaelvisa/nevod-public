# -*- coding: utf-8 -*-
"""T-463: худший случай - чемпион и его мутации в облаке соседних миров.

ЗАЧЕМ. Оператор 25.09: "Какой worst case-тест предложишь конфигам-чемпионам и их
небольшим мутациям? Уже были пойманы сетапы, которые меняли знак из-за двух пипсов
разницы на лентах брокеров, не хотелось бы ходить по такому тонкому льду". Одно число
бэктеста - один бросок: сетка хаотична (T-431: ворота, закрывающие торговлю меньше
0.1% времени, сдвинули пол AUDCAD на 48%; чемпион AUDNZD +1 324 на робо и -7 045 на
центовой книге при спреде больше на 1.3 пипса). Судить конфиг надо облаком.

ОБЛАКО = КОНФИГИ x МИРЫ.
  КОНФИГИ: чемпион ноги и его мутации - одна ручка геометрии на +/-1 минимальный шаг
    (шаг сетки и тейк на 1 пипс, стартовый и стоповый множитель на 1, коэффициент лота
    на 0.05, число колен только вниз на 1), по обеим сторонам. Лот не мутируется: это
    масштаб, а не геометрия, и минимальный шаг брокера удваивает его. Мутация, на
    которую ругается валидатор паспорта (SupervisorConfig.validate), в опыт не идёт.
  МИРЫ: надбавка к спреду ленты, ПРИБАВЛЯЕМАЯ к спреду каждого тика (bid - pad/2,
    ask + pad/2; core-digger 25.09, spread_prep.py:43-47 - не порог и не замена).
    База - книга robo (0.3 пипса); +2 пипса (2.3) - ровно "два пипса разницы между
    брокерами". Порог спреда у всех пяти чемпионов 50 пипсов, фильтр в опыте не
    участвует - миры отличаются только ценой исполнения и траекторией.
  МИР "ПАСПОРТ" (надбавка РОВНО ноль) - СПРАВКА, В ВЕРДИКТ НЕ ИДЁТ. Паспорта чемпионов
    посчитаны именно так (spread_pad_pips 0.0 у всех пяти), а ноль - особый путь
    движка: конвейер надбавки пропускается целиком (T-448, tick_core.py:3419). Он нужен
    трижды: чемпион в нём обязан повторить паспортную карточку до цента (сверка, что
    драйвер гоняет то же, что паспорт); мутации в нём показывают, острый ли пик у
    чемпиона там, где его выбирали; и он - мера хаоса (ниже).
  ПОЧЕМУ МИРОВ ТРИ, А НЕ ДЕВЯТЬ (уточнено до прогона 25.09). Дрожание 0.31-0.35 снято:
    движок сравнивает спред в ЦЕЛЫХ пунктах (tick_core.py:977-981, :1049), у надбавок
    0.30-0.34 те же решения - такой мир отвечал бы на другой вопрос. И каждое значение
    надбавки строит на ферме свою копию ленты (~2 ГБ на символ): девять миров - до
    80 ГБ, а на /data свободно 41 при поле политики 15 (fleet_policy.DISK_FLOOR_GB) и
    запасе тревоги 10. Мир +3 пипса отложен по той же причине (долг T-463, этап 2).
  ХАОС СЧИТАЕТСЯ РАЗЛОЖЕНИЕМ: наклон дохода по надбавке (0.3 -> 2.3) даёт цену пипса;
    паспорт (0.0) минус база, поправленная на цену 0.3 пипса, - это сдвиг от смены
    ПУТИ, а не от денег. Для тех же ног шум в одну миллиардную пипса уже измерен
    (T-449).
Флаги прогона - те же, что у паспортных кампаний (T-462 сверил их на 237 карточках).

ПРАВИЛО ВЫВОДА, ЗАПИСАННОЕ ДО ПРОГОНА (T-463): нога УСТОЙЧИВА, если чемпион и не
меньше 80% мутаций живы (доход плюсовой, стоп-аута нет) в базе и на +2 пипса;
ТОНКИЙ ЛЁД - если сам чемпион не жив там же. Это ворота, а не рейтинг: самая
устойчивая мутация новым чемпионом НЕ назначается.

    python -X utf8 scripts/t463_worst_case.py --plan
    python -X utf8 scripts/t463_worst_case.py --mini       # EURUSD: чемпион и мутация, 3 мира
    python -X utf8 scripts/t463_worst_case.py --judge-mini
    python -X utf8 scripts/t463_worst_case.py --disk       # хватит ли места на ферме
    python -X utf8 scripts/t463_worst_case.py --run        # весь пилот
    python -X utf8 scripts/t463_worst_case.py --report
    python -X utf8 scripts/t463_worst_case.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
STUDY = "t463_worst_case"
LEGS = ("USDJPY", "NZDCHF", "EURCAD", "NZDUSD", "EURUSD")
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
CATALOG = os.path.join(ROOT, "run_catalog", "T463_WORST_CASE")
# манифест - в подкаталоге: card_paths не рекурсивен, и файл в корне каталога
# читатели "первого *.json" принимали за карточку (experiment_manifest, 17.09)
MANIFEST = os.path.join(CATALOG, "_manifest", "t463_manifest.json")
LOCK = os.path.join(ROOT, "logs", "t463_worst_case.lock")
REGISTRY = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T463_worst_case.txt")

BASE_PAD = 0.3
PASSPORT_PAD = 0.0
PLUS2_PAD = 2.3
#: мир -> (надбавка к спреду, род); "паспорт" - справка и мера хаоса, не вердикт
WORLDS = ((PASSPORT_PAD, "паспорт"), (BASE_PAD, "база"), (PLUS2_PAD, "спред+2"))
JUDGED = ("база", "спред+2")
MINI_WORLDS = WORLDS
#: расширение (оператор 25.09: "почисти восстановимые данные и расширяй кампанию под
#: освободившееся место"): мир +3 пипса - справка и проверка предсказания (4)
PLUS3_PAD = 3.3
WORLD_PLUS3 = (PLUS3_PAD, "спред+3")
WORLDS_EXT = WORLDS + (WORLD_PLUS3,)
PILOT_MEASURE = ("четыре ноги корзины матери (T-450) и EURUSD двух демо-ботов - по роли, "
                 "а не по метрике")
ALL_MEASURE = ("все ноги реестра чемпионов T-215, кроме отстранённых "
               "(docs/symbol_bans.yaml) - полный список, не отбор")
#: диск фермы: пол политики (воркеры не стартуют ниже) и запас тревоги health_sweep
FARM_CACHE = "/data/tick_cache"
FARM_FLOOR_GB, FARM_HEADROOM_GB = 15.0, 10.0
#: сверка паспорта "до цента": доход и пол - в пределах цента, сделки - точно
TOL = 0.01
#: ручка -> (шаг, в какие стороны); целые ручки округляются
KNOBS = (("grid_step_base_pips", 1, (+1, -1)), ("take_proffit_base_pips", 1, (+1, -1)),
         ("mult_start_base", 1, (+1, -1)), ("mult_stop_base", 1, (+1, -1)),
         ("multi_lots_factor_base", 0.05, (+1, -1)), ("max_open_orders_base", 1, (-1,)))
INT_KNOBS = {"grid_step_base_pips", "take_proffit_base_pips", "mult_start_base",
             "mult_stop_base", "max_open_orders_base"}
#: правило вывода
SHARE_OK = 0.80


def all_legs() -> tuple:
    """Все ноги реестра чемпионов, кроме отстранённых от кампаний (CADJPY, XAUUSD)."""
    import symbol_bans
    reg = json.load(io.open(REGISTRY, encoding="utf-8"))
    return tuple(sorted(e["symbol"] for e in reg if not symbol_bans.is_banned(e["symbol"])))


def champion_card(symbol: str) -> tuple:
    """(карточка чемпиона ноги, запись реестра)."""
    from python_bridge.catalog import cardfile
    reg = json.load(io.open(REGISTRY, encoding="utf-8"))
    e = next(x for x in reg if x.get("symbol") == symbol)
    rid = str(e["run_id"])[:8]
    p = next(q for q in cardfile.card_paths(os.path.join(ROOT, "run_catalog", e["catalog"]))
             if rid in os.path.basename(q) and not q.endswith(".cert.json"))
    return cardfile.read_json(p), e


def passport_flags() -> list:
    """Флаги паспортной кампании - с карточки чемпиона EURUSD (T-462: у всех 237 один
    набор). Карточки V9 (EURCAD) несут флаги пятимесячной кампании и не годятся."""
    card, _e = champion_card("EURUSD")
    tr = (card.get("test_runs") or [{}])[0] or {}
    flags = list(tr.get("worker_flags") or [])
    if "--reference-deposit" not in flags:
        raise SystemExit("[t463] у карточки EURUSD нет паспортных флагов")
    return flags


def validate(symbol: str, cfg: dict) -> list:
    from python_bridge.config import SupervisorConfig
    try:
        return list(SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items()
                                                       if k != "symbol"}).validate())
    except Exception as exc:                                   # noqa: BLE001
        return ["валидатор не вызвался: %s" % str(exc)[:60]]


def mutations(symbol: str, cfg: dict, check=validate) -> list:
    """[(метка, конфиг)] - чемпион и все допустимые одношаговые мутации."""
    out = [("champion", dict(cfg))]
    for knob, step, dirs in KNOBS:
        for side in ("buy", "sell"):
            f = "%s_%s" % (knob, side)
            if f not in cfg or cfg[f] is None:
                continue
            for d in dirs:
                v = cfg[f] + d * step
                v = int(round(v)) if knob in INT_KNOBS else round(float(v), 6)
                if v <= 0 or (knob in INT_KNOBS and v < 1):
                    continue
                m = dict(cfg)
                m[f] = v
                if check(symbol, m):
                    continue
                out.append(("%s%+d" % (f, d), m))
    return out


def build_jobs(legs=LEGS, worlds=WORLDS, limit_configs: int = 0) -> tuple:
    jobs, manifest = {}, {}
    for sym in legs:
        card, e = champion_card(sym)
        cfg = {k: v for k, v in (card.get("config") or {}).items() if k != "symbol"}
        cfg.pop("spread_pad_pips", None)
        muts = mutations(sym, cfg)
        if limit_configs:
            muts = muts[:limit_configs]
        for label, mc in muts:
            for pad, kind in worlds:
                wc = dict(mc)
                wc["spread_pad_pips"] = pad
                key = "%s__%s__p%03d" % (sym, label, int(round(pad * 100)))
                jobs[key] = (sym, wc)
                manifest[key] = {"symbol": sym, "label": label, "pad": pad, "world": kind,
                                 "champion": str(e["run_id"])[:8]}
    return jobs, manifest


def base_configs(jobs: dict, manifest: dict) -> dict:
    """{символ: чемпион в базе 0.3}. Если базы среди заданий нет (подача одного мира
    +3), она выводится из чемпиона любого мира заменой одной надбавки - все миры
    чемпиона отличаются только ею, и это проверяется ниже."""
    base = {}
    for key, m in sorted(manifest.items(), key=lambda km: abs(km[1]["pad"] - BASE_PAD)):
        if m["label"] == "champion" and m["symbol"] not in base:
            base[m["symbol"]] = dict(jobs[key][1], spread_pad_pips=BASE_PAD)
    return base


def manifest_check(jobs: dict, manifest: dict) -> None:
    """Каждая рука отличается от базы своей ноги (чемпион на 0.3) только надбавкой к
    спреду и, у мутации, одной объявленной ручкой. Иначе подача не начинается."""
    base = base_configs(jobs, manifest)
    for key, (sym, cfg) in jobs.items():
        b = base[sym]
        diff = {k for k in set(b) | set(cfg) if b.get(k) != cfg.get(k)}
        allowed = {"spread_pad_pips"}
        lab = manifest[key]["label"]
        if lab != "champion":
            allowed.add(lab[:-2])
        extra = diff - allowed
        if extra:
            raise SystemExit("[t463] рука %s отличается от базы полями %s - подача отменена"
                             % (key, sorted(extra)))


def pad_tag(pad: float) -> str:
    """Как значение надбавки пишется в имени копии ленты: 0.3 -> p0d3, 2.3 -> p2d3."""
    return "p" + ("%g" % pad).replace(".", "d")


def farm_disk(legs=LEGS, pads=None, ls_text: str = None) -> dict:
    """Хватит ли места на ферме: каждая новая надбавка строит копию ленты (bid и ask,
    каждая размером с сырой ask.npy). Считает недостающие копии по листингу кэша и
    сравнивает остаток с полом политики плюс запасом тревоги. ls_text - для
    самопроверки: строки "размер имя" и строка "AVAIL байты"."""
    import subprocess
    pads = [p for p in (pads if pads is not None else [w[0] for w in WORLDS]) if p > 0]
    if ls_text is None:
        cmd = ("cd %s && df -B1 --output=avail . | tail -1 | sed 's/^/AVAIL /' && "
               "ls -l | awk '{print $5, $9}'" % FARM_CACHE)
        r = subprocess.run(
            ["ssh", "-i", os.path.expanduser("~/.ssh/remote_ed25519"),
             "-o", "UserKnownHostsFile=" + os.path.expanduser("~/.ssh/known_hosts"),
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "worker@192.0.2.40", cmd],
            capture_output=True, text=True, timeout=120, errors="replace")
        ls_text = r.stdout or ""
    avail, sizes = None, {}
    for ln in ls_text.splitlines():
        parts = ln.split()
        if len(parts) == 2 and parts[0] == "AVAIL":
            avail = float(parts[1]) / 2**30
        elif len(parts) == 2 and parts[0].isdigit():
            sizes[parts[1]] = int(parts[0])
    need, missing = 0.0, []
    for sym in legs:
        raw = sorted((n for n in sizes if n.startswith(sym + "_" + DATE_FROM + "_")
                      and n.endswith(".parquet.ask.npy")), key=lambda n: -sizes[n])
        if not raw:
            # сырых массивов ещё нет: построятся три (times/bid/ask) и копии надбавок;
            # размер массива ~0.87 паркета (EURUSD: 0.88 ГБ на 1.02 ГБ паркета)
            pq = sorted((n for n in sizes if n.startswith(sym + "_" + DATE_FROM + "_")
                         and n.endswith(".parquet")), key=lambda n: -sizes[n])
            arr = 0.87 * sizes[pq[0]] / 2**30 if pq else 1.2
            gb = arr * (3 + 2 * len(pads))
            need += gb
            missing.append((sym, None, "сырых массивов нет: %.1f ГБ вместе с копиями" % gb))
            continue
        stem_ = raw[0][:-len(".ask.npy")]
        if not any(n.startswith(stem_ + ".brp_") for n in sizes):
            # слой размаха баров (T-222) строится первым же прогоном ноги
            gb = sizes[raw[0]] / 2**30
            need += gb
            missing.append((sym, "brp", "%.1f ГБ" % gb))
        for pad in pads:
            # суффикс имени копии несёт порог спреда и разрядность (_f0_m50d0_b10d0) -
            # ищем по началу имени, а не по полному суффиксу
            pre = "%s.sp_%s_" % (stem_, pad_tag(pad))
            if not any(n.startswith(pre) and n.endswith(".ask.npy") for n in sizes):
                gb = 2.0 * sizes[raw[0]] / 2**30
                need += gb
                missing.append((sym, pad, "%.1f ГБ" % gb))
    left = None if avail is None else avail - need
    ok = left is not None and left >= FARM_FLOOR_GB + FARM_HEADROOM_GB
    return {"avail_gb": avail, "need_gb": need, "left_gb": left, "missing": missing,
            "ok": ok}


def syms_of(jobs: dict) -> list:
    return sorted({s for s, _c in jobs.values()})


LOCK_BUSY = 3


def run(legs=LEGS, limit_configs: int = 0, worlds=WORLDS, slots: int = 14,
        legs_measure: str = PILOT_MEASURE, all_listed=None) -> int:
    from python_bridge.study import dispatch_multi_symbol, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    jobs, manifest = build_jobs(legs, worlds, limit_configs)
    manifest_check(jobs, manifest)
    flags = passport_flags()
    disk = farm_disk(syms_of(jobs), sorted({m["pad"] for m in manifest.values()}))
    print("[t463] диск фермы: свободно %s ГБ, новые копии ленты %.1f ГБ, останется %s ГБ "
          "(нужно не меньше %.0f)" % (
              "?" if disk["avail_gb"] is None else "%.1f" % disk["avail_gb"], disk["need_gb"],
              "?" if disk["left_gb"] is None else "%.1f" % disk["left_gb"],
              FARM_FLOOR_GB + FARM_HEADROOM_GB), flush=True)
    if not disk["ok"]:
        raise SystemExit("[t463] места на ферме не хватит или оно не измерено - подача "
                         "отменена: %s" % disk["missing"])
    import experiment_manifest as EM
    for sym in syms_of(jobs):
        # штатный манифест опыта (T-320) на одну руку ноги: мутация в мире +2 пипса
        # против чемпиона в базе; поштучно все руки сверяет manifest_check выше
        base = base_configs(jobs, manifest)[sym]
        arm_key = next((k for k, (s, c) in jobs.items() if s == sym
                        and manifest[k]["label"] != "champion"), None)
        if arm_key is None:
            arm_key = next(k for k, (s, c) in jobs.items() if s == sym)
        lab = manifest[arm_key]["label"]
        levers = ["spread_pad_pips"] + ([lab[:-2]] if lab != "champion" else [])
        EM.check_or_die(dict(base, symbol=sym), dict(jobs[arm_key][1], symbol=sym), levers,
                        mode="refuse", task="T-463", legs=list(all_listed or legs),
                        legs_measure=legs_measure,
                        catalog=CATALOG,
                        out=os.path.join(CATALOG, "_manifest", "experiment_%s.json" % sym))
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)
    old = {}
    if os.path.exists(MANIFEST):
        old = json.load(io.open(MANIFEST, encoding="utf-8"))
    old.update(manifest)
    io.open(MANIFEST, "w", encoding="utf-8", newline=NL).write(
        json.dumps(old, ensure_ascii=False, indent=1))
    try:
        os.makedirs(LOCK)
    except FileExistsError:
        print("[t463] замок %s занят - другой экземпляр уже идёт, выхожу" % LOCK, flush=True)
        return LOCK_BUSY
    syms = syms_of(jobs)
    print("[t463] ног %d, заданий %d, слотов %d, флаги: %s -> %s"
          % (len(syms), len(jobs), slots, " ".join(flags), CATALOG), flush=True)
    try:
        res, fail = dispatch_multi_symbol(
            STUDY, jobs, DATE_FROM, DATE_TO, flags, CATALOG,
            remote_max_workers=slots,
            mem_per_worker_mb=max(mem_per_worker_for(s, DATE_FROM, DATE_TO) for s in syms),
            job_timeout=10800, allow_local_fallback=False)
    finally:
        try:
            os.rmdir(LOCK)
        except OSError:
            pass
    return study_exit(STUDY, res, fail)


def farm_drop_pads(legs, pads, dry: bool = False) -> dict:
    """Удалить на ферме копии ленты с надбавкой (пересобираемый кэш, cache_gc.py:91-102)
    у названных ног и надбавок; открытый кем-то файл пропускается (lsof). Одобрено
    оператором 25.09: "почисти восстановимые данные". Исходные ленты не трогаются:
    шаблон берёт только *.parquet.sp_<надбавка>_*.npy."""
    import subprocess
    pats = " ".join("%s_*.parquet.sp_%s_*.npy" % (sym, pad_tag(p))
                    for sym in legs for p in pads if p > 0)
    if not pats:
        return {"removed": 0, "skipped_open": 0, "freed_gb": 0.0}
    cmd = ("cd %s && a=$(df -B1 --output=avail . | tail -1); n=0; k=0; "
           "for f in %s; do [ -f \"$f\" ] || continue; "
           "if lsof \"$f\" >/dev/null 2>&1; then k=$((k+1)); continue; fi; "
           "%s n=$((n+1)); done; b=$(df -B1 --output=avail . | tail -1); "
           "echo \"$n $k $a $b\"" % (FARM_CACHE, pats, "" if dry else "rm -f -- \"$f\" &&"))
    r = subprocess.run(
        ["ssh", "-i", os.path.expanduser("~/.ssh/remote_ed25519"),
         "-o", "UserKnownHostsFile=" + os.path.expanduser("~/.ssh/known_hosts"),
         "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "worker@192.0.2.40", cmd],
        capture_output=True, text=True, timeout=300, errors="replace")
    try:
        n, k, a, b = (r.stdout or "").split()[-4:]
        return {"removed": int(n), "skipped_open": int(k),
                "freed_gb": (float(b) - float(a)) / 2**30}
    except ValueError:
        return {"removed": 0, "skipped_open": 0, "freed_gb": 0.0,
                "error": (r.stderr or r.stdout or "")[-300:]}


def plan_batches(legs, pads, disk_of) -> list:
    """Нарезка ног на пакеты, каждый из которых помещается на диск фермы вместе с
    запасом. disk_of(список ног) -> результат farm_disk. Нога, не помещающаяся даже
    одна, идёт одна: подача сама откажет с объяснением, молча её не пропускаем."""
    out, cur = [], []
    for sym in legs:
        if cur and not disk_of(cur + [sym])["ok"]:
            out.append(cur)
            cur = []
        cur.append(sym)
    if cur:
        out.append(cur)
    return out


def extend(slots: int = 14) -> int:
    """Расширение T-463: мир +3 пипса для пилота и все остальные ноги в четырёх мирах,
    пакетами по месту на ферме; после пакета его копии ленты с надбавкой удаляются."""
    rest = [s for s in all_legs() if s not in LEGS]
    listed = list(LEGS) + rest
    pads = [w[0] for w in WORLDS_EXT]
    # этап 1: мир +3 для пилота (его базы и +2 уже посчитаны)
    code = run(LEGS, worlds=(WORLD_PLUS3,), slots=slots, legs_measure=ALL_MEASURE,
               all_listed=listed)
    if code == LOCK_BUSY:
        return code
    print("[t463] уборка копий пилота: %s" % farm_drop_pads(LEGS, pads), flush=True)
    # этап 2: остальные ноги пакетами. Пакет режется ПЕРЕД каждой подачей по текущему
    # месту: новые ноги оставляют сырые массивы и слой brp навсегда (их читает каждый
    # прогон ноги), и нарезка, сделанная заранее, упёрлась бы в пол на поздних пакетах
    worst, remaining, i = code, list(rest), 0
    while remaining:
        i += 1
        b = plan_batches(remaining, pads, lambda ls: farm_disk(ls, pads))[0]
        print("[t463] пакет %d: %s (осталось ног после него %d)"
              % (i, ",".join(b), len(remaining) - len(b)), flush=True)
        code = run(tuple(b), worlds=WORLDS_EXT, slots=slots, legs_measure=ALL_MEASURE,
                   all_listed=listed)
        if code == LOCK_BUSY:
            return code
        worst = max(worst, code)
        print("[t463] уборка копий пакета %d: %s" % (i, farm_drop_pads(b, pads)), flush=True)
        remaining = remaining[len(b):]
    return worst


# ------------------------------------------------------------------- суд

#: каталоги переотбора, где лежат паспортные прогоны чемпионов из кампаний V9
RESELECT_CATALOGS = ("T214_RESELECT_d90000",)


def passport_reference(sym: str) -> dict:
    """Паспортный прогон чемпиона - с ним обязан сойтись мир "паспорт". Точные числа
    берутся из прогона карточки (t411.passport_run); у чемпионов из кампаний V9 его
    нет, и тогда - из карточки переотбора T-214, названной в реестре (result_card).
    Флаги берутся вместе с числами: сверка до цента имеет смысл только в том же мире
    флагов (T-465: у EURCAD переотбор шёл с --interleaved, и разница 15%)."""
    import t411_piggy_dd as T
    from python_bridge.catalog import cardfile
    card, e = champion_card(sym)
    tr = T.passport_run(card)
    if tr:
        m = tr.get("metrics") or tr
        return {"income": m.get("net_profit_liquidation"),
                "floor": abs(m.get("equity_max_drawdown") or 0.0),
                "trades": m.get("trades"), "tol": TOL, "source": "прогон карточки",
                "flags": list(tr.get("worker_flags") or [])}
    top = next((t for t in (e.get("top") or []) if t.get("rank") == 1), None)
    if not top:
        return {}
    rc = top.get("result_card")
    for cat in RESELECT_CATALOGS:
        hits = [q for q in cardfile.card_paths(os.path.join(ROOT, "run_catalog", cat))
                if os.path.basename(q).split(".")[0] == rc]
        if hits:
            c = cardfile.read_json(hits[0])
            m = (c.get("payload") or {}).get("metrics") or {}
            return {"income": m.get("net_profit_liquidation"),
                    "floor": abs(m.get("equity_max_drawdown") or 0.0),
                    "trades": m.get("trades"), "tol": TOL,
                    "source": "карточка %s/%s" % (cat, rc),
                    "flags": list(c.get("worker_flags") or [])}
    return {"income": top.get("liquidation"), "floor": top.get("floor"),
            "trades": top.get("trades"), "tol": 0.5, "source": "реестр, до единицы",
            "flags": None}


def flag_names(flags) -> set:
    """Имена флагов без значений: "50" и "50.0" - одно и то же значение, а
    --interleaved - другой мир."""
    return {f for f in (flags or []) if str(f).startswith("--")}


def load_results() -> dict:
    """{ключ задания: строка манифеста + итоги прогона} по карточкам каталога."""
    from python_bridge.catalog import cardfile
    import t411_piggy_dd as T
    man = json.load(io.open(MANIFEST, encoding="utf-8"))
    out = {}
    for p in cardfile.card_paths(CATALOG):
        key = os.path.basename(p).split(".")[0]
        if key not in man:
            continue
        card = cardfile.read_json(p)
        pl = card.get("payload") or {}
        m = pl.get("metrics") or {}
        so = ((pl.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")
        r = {"income": m.get("net_profit_liquidation"),
             "floor": abs(m.get("equity_max_drawdown") or 0.0) or None,
             "trades": m.get("trades"), "stopped_out": bool(so),
             "pad_seen": pl.get("spread_pad_pips"), "ticks": pl.get("tick_count"),
             "tape": pl.get("tick_cache_sha256")}
        got = T.leg_of(card)
        if got:
            leg, fmin, _m = got
            r["floor_piggy_h"] = T.equity_dd(leg, fmin, "tp")
            r["floor_conf_h"] = T.equity_dd(leg, fmin, "confiscate")
        out[key] = dict(man[key], **r)
    return out


def integrity(res: dict, refs: dict = None, notes: list = None, ours=None) -> list:
    """Нарушения, при которых числа опыта читать НЕЛЬЗЯ: надбавка не дошла до движка,
    лента в мирах не одна (T-241: совпавшее число - ещё не тот же вход), мир "паспорт"
    не повторил паспорт чемпиона В ТОМ ЖЕ МИРЕ ФЛАГОВ. Паспорт из другого мира флагов
    не нарушение, а примечание со своими числами (notes) - сверять его не с чем."""
    bad, by = [], {}
    for k, r in sorted(res.items()):
        by.setdefault(r["symbol"], []).append(r)
        if r.get("pad_seen") is None or abs(float(r["pad_seen"]) - r["pad"]) > 1e-9:
            bad.append("%s: надбавка в движке %s, а заявлена %s" % (k, r.get("pad_seen"),
                                                                   r["pad"]))
    for sym, rows in sorted(by.items()):
        tapes = {(r.get("ticks"), r.get("tape")) for r in rows}
        if len(tapes) != 1:
            bad.append("%s: лента не одна - %s" % (sym, sorted(map(str, tapes))[:3]))
        ref = refs.get(sym) if refs is not None else passport_reference(sym)
        pas = [r for r in rows if r["label"] == "champion" and r["world"] == "паспорт"]
        if pas and ref and ref.get("flags") is not None:
            mine = flag_names(ours if ours is not None else passport_flags())
            theirs = flag_names(ref["flags"])
            if mine != theirs:
                if notes is not None:
                    notes.append(
                        "%s: паспорт реестра посчитан в другом мире флагов (у него лишние %s, "
                        "у нас лишние %s; %s) - сверка до цента не применима, T-465. Реестр: "
                        "доход %s, сделок %s; наш мир паспорта: доход %s, сделок %s"
                        % (sym, sorted(theirs - mine) or "-", sorted(mine - theirs) or "-",
                           ref.get("source"), ref["income"], ref["trades"],
                           pas[0]["income"], pas[0]["trades"]))
                continue
        if pas and ref:
            r, tol = pas[0], ref.get("tol", TOL)
            same = (r["income"] is not None and r["floor"] is not None
                    and abs(r["income"] - ref["income"]) <= tol
                    and abs(r["floor"] - ref["floor"]) <= tol and r["trades"] == ref["trades"])
            if not same:
                bad.append("%s: мир паспорт НЕ повторил паспорт: доход %s / %s, пол %s / %s, "
                           "сделок %s / %s" % (sym, r["income"], ref["income"], r["floor"],
                                               ref["floor"], r["trades"], ref["trades"]))
    return bad


def alive(r: dict) -> bool:
    """Мир пройден: доход плюсовой и счёт не остановлен стоп-аутом."""
    return r.get("income") is not None and r["income"] > 0 and not r.get("stopped_out")


def decompose(rows: list, label: str) -> dict:
    """Разложение одного конфига: цена пипса по наклону база -> +2 и сдвиг от смены
    ПУТИ - паспорт (0.0) против базы, поправленной на цену 0.3 пипса."""
    def at(pad):
        return next((r for r in rows if r["label"] == label and abs(r["pad"] - pad) < 1e-9
                     and r.get("income") is not None), None)
    p0, b, p2 = at(PASSPORT_PAD), at(BASE_PAD), at(PLUS2_PAD)
    if not (b and p2):
        return {}
    slope = (p2["income"] - b["income"]) / (PLUS2_PAD - BASE_PAD)
    out = {"usd_per_pip": slope}
    if p0 and b["income"]:
        expected = b["income"] - slope * (BASE_PAD - PASSPORT_PAD)
        out["path_usd"] = p0["income"] - expected
        out["path_pct"] = 100.0 * out["path_usd"] / abs(b["income"])
    return out


def judge_leg(rows: list) -> dict:
    """Вердикт ноги по правилу, записанному до прогона."""
    judged = [r for r in rows if r["world"] in JUDGED]
    # неполный конфиг (нет одного из судимых миров) не проходит ворота молча
    worlds_of = {}
    for r in judged:
        worlds_of.setdefault(r["label"], set()).add(r["world"])
    incomplete = sorted(lab for lab, ws in worlds_of.items() if ws != set(JUDGED))
    champ = [r for r in judged if r["label"] == "champion"]
    labels = sorted({r["label"] for r in judged if r["label"] != "champion"})
    champ_ok = (bool(champ) and "champion" not in incomplete
                and all(alive(r) for r in champ))
    mut_ok = [lab for lab in labels if lab not in incomplete
              and all(alive(r) for r in judged if r["label"] == lab)]
    share = (len(mut_ok) / len(labels)) if labels else 1.0

    def at(label, pad):
        return next((r for r in rows if r["label"] == label and abs(r["pad"] - pad) < 1e-9),
                    None)

    base, pas, plus2 = at("champion", BASE_PAD), at("champion", PASSPORT_PAD), \
        at("champion", PLUS2_PAD)
    plus3 = at("champion", PLUS3_PAD)
    flips = sorted({r["label"] for r in judged if r["label"] != "champion" and not alive(r)})
    allinc = sorted(r["income"] for r in judged if r["income"] is not None)
    worst_nb = None
    for lab in labels:
        w = [r["income"] for r in judged if r["label"] == lab and r["income"] is not None]
        if w and (worst_nb is None or min(w) < worst_nb[1]):
            worst_nb = (lab, min(w))
    dc = decompose(rows, "champion")
    paths = sorted(abs(d["path_pct"]) for d in (decompose(rows, lab) for lab in labels)
                   if "path_pct" in d)
    # сдвиг базы от мутации на один шаг - чувствительность к геометрии
    geo = sorted(abs(100.0 * (r["income"] - base["income"]) / abs(base["income"]))
                 for r in rows if base and base["income"] and r["label"] != "champion"
                 and abs(r["pad"] - BASE_PAD) < 1e-9 and r["income"] is not None)

    def beaten_by(pad):
        # сколько соседей обошли чемпиона в одном мире - острота пика, не отбор
        # rank:ok - описание окрестности чемпиона, ничего не выбирается
        xs = [r for r in rows if abs(r["pad"] - pad) < 1e-9 and r["income"] is not None]
        c = next((r for r in xs if r["label"] == "champion"), None)
        if not c:
            return None
        return (sum(1 for r in xs if r["label"] != "champion" and r["income"] > c["income"]),
                len(xs) - 1)

    def med(xs):
        return xs[len(xs) // 2] if xs else None

    return {
        "verdict": ("ТОНКИЙ ЛЁД" if not champ_ok else
                    ("УСТОЙЧИВА" if share >= SHARE_OK else "НЕ ДОБРАЛА ДОЛЮ")),
        "champion_positive": champ_ok, "mutations": len(labels), "incomplete": incomplete,
        "mutations_positive_share": share, "sign_flippers": flips,
        "deaths": sum(1 for r in rows if r.get("stopped_out")),
        "base": base, "passport": pas, "plus2": plus2,
        "plus2_loss_pct": (100.0 * (base["income"] - plus2["income"]) / abs(base["income"])
                           if base and plus2 and base["income"] else None),
        "plus3": plus3,
        "plus3_loss_pct": (100.0 * (base["income"] - plus3["income"]) / abs(base["income"])
                           if base and plus3 and base["income"] else None),
        "usd_per_pip": dc.get("usd_per_pip"), "path_pct": dc.get("path_pct"),
        "path_pct_mut_median": med(paths), "path_pct_mut_max": paths[-1] if paths else None,
        "geo_pct_median": med(geo), "geo_pct_max": geo[-1] if geo else None,
        "worst_income": allinc[0] if allinc else None,
        "p10_income": allinc[len(allinc) // 10] if allinc else None,
        "worlds_positive_share": (sum(1 for r in judged if alive(r)) / len(judged)
                                  if judged else None),
        "worst_neighbour": worst_nb,
        "beaten_in_passport": beaten_by(PASSPORT_PAD), "beaten_in_base": beaten_by(BASE_PAD),
    }


def _n(x, fmt="%.0f"):
    return "-" if x is None else fmt % x


def render(res: dict) -> str:
    from provenance import stamp
    by = {}
    for r in res.values():
        by.setdefault(r["symbol"], []).append(r)
    notes = []
    bad = integrity(res, notes=notes)
    L = ["T-463: ХУДШИЙ СЛУЧАЙ - ЧЕМПИОН И МУТАЦИИ В ОБЛАКЕ СОСЕДНИХ МИРОВ",
         stamp(profile="лента robo + надбавка к спреду, флаги паспортной кампании",
               window="%s..%s" % (DATE_FROM, DATE_TO),
               units={"деньги": "USD, депозит 90000", "прогонов": len(res)},
               source="run_catalog/T463_WORST_CASE"),
         "=" * 100,
         "ПРАВИЛО (записано до прогона): УСТОЙЧИВА - чемпион и не меньше 80% мутаций",
         "живы (доход плюсовой, стоп-аута нет) в базе 0.3 и на +2 пипса (2.3); ТОНКИЙ",
         "ЛЁД - сам чемпион не жив там же. Это ворота, а не рейтинг. Мир 'паспорт'",
         "(надбавка 0, особый путь движка T-448) - справка и мера хаоса.",
         ""]
    if bad:
        L.append("!! ЧИСЛА ЧИТАТЬ НЕЛЬЗЯ - нарушена целостность опыта (%d):" % len(bad))
        L.extend("   " + x for x in bad[:20])
        L.append("")
    else:
        L.append("ЦЕЛОСТНОСТЬ: надбавка дошла до движка во всех прогонах, лента у ноги одна,")
        L.append("мир 'паспорт' повторил паспорт каждого чемпиона, посчитанный в том же мире флагов.")
        L.append("")
    if notes:
        L.append("ПРИМЕЧАНИЯ К СВЕРКЕ (не нарушения):")
        L.extend("   " + x for x in notes)
        L.append("")
    worlds = [w for w in WORLDS if any(abs(r["pad"] - w[0]) < 1e-9 for r in res.values())]
    order = list(LEGS) + sorted(s for s in by if s not in LEGS)
    for sym in order:
        rows = by.get(sym) or []
        if not rows:
            continue
        v = judge_leg(rows)
        b, p2, pp = v["base"] or {}, v["plus2"] or {}, v["passport"] or {}
        L.append("%s - %s" % (sym, v["verdict"]))
        L.append("   чемпион: паспорт %s (пол %s, сделок %s) -> база 0.3 %s (пол %s, сделок %s)"
                 " -> +2 пипса %s (пол %s, сделок %s)" % (
                     _n(pp.get("income")), _n(pp.get("floor")), pp.get("trades"),
                     _n(b.get("income")), _n(b.get("floor")), b.get("trades"),
                     _n(p2.get("income")), _n(p2.get("floor")), p2.get("trades")))
        L.append("   чемпион жив во всех мирах до +2: %s; мутаций %d, живых во всех %.0f%%; "
                 "стоп-аутов %d" % ("да" if v["champion_positive"] else "НЕТ", v["mutations"],
                                    100.0 * v["mutations_positive_share"], v["deaths"]))
        L.append("   +2 пипса съедают %s дохода; пипс стоит %s долл.; смена пути (паспорт "
                 "против базы за вычетом цены 0.3 пипса) %s у чемпиона, у мутаций медиана %s, "
                 "худшая %s" % (_n(v["plus2_loss_pct"], "%.1f%%"), _n(v["usd_per_pip"]),
                                _n(v["path_pct"], "%+.1f%%"),
                                _n(v["path_pct_mut_median"], "%.1f%%"),
                                _n(v["path_pct_mut_max"], "%.1f%%")))
        L.append("   шаг геометрии сдвигает доход базы: медиана %s, худший %s" % (
            _n(v["geo_pct_median"], "%.1f%%"), _n(v["geo_pct_max"], "%.1f%%")))
        if v.get("plus3"):
            L.append("   +3 пипса (справка): доход %s (сделок %s), съедают %s дохода" % (
                _n(v["plus3"].get("income")), v["plus3"].get("trades"),
                _n(v["plus3_loss_pct"], "%.1f%%")))
        if v["incomplete"]:
            L.append("   НЕПОЛНЫЕ (нет судимого мира, ворота не пройдены): %s"
                     % ", ".join(v["incomplete"]))
        wn = v["worst_neighbour"]
        L.append("   худший мир %s, 10-й процентиль %s, живых миров %s; худший сосед %s (%s)" % (
            _n(v["worst_income"]), _n(v["p10_income"]),
            _n(100.0 * v["worlds_positive_share"] if v["worlds_positive_share"] is not None
               else None, "%.0f%%"), wn[0] if wn else "-", _n(wn[1] if wn else None)))
        bp, bb = v["beaten_in_passport"], v["beaten_in_base"]
        L.append("   острота пика: чемпиона обходят соседей - в паспорте %s, в базе %s" % (
            "%d из %d" % bp if bp else "-", "%d из %d" % bb if bb else "-"))
        if v["sign_flippers"]:
            L.append("   не живы в базе или на +2: %s" % ", ".join(v["sign_flippers"]))
        # матрица: доход по мирам, сделки в базе и на +2 (правило TRADES)
        head = "   %-30s" % "конфиг" + "".join("%9s" % ("%.2f" % w[0]) for w in worlds) \
            + "%8s%8s" % ("сд.0.3", "сд.2.3")
        L.append(head)
        for lab in ["champion"] + sorted({r["label"] for r in rows} - {"champion"}):
            cells = []
            for w in worlds:
                r = next((x for x in rows if x["label"] == lab and abs(x["pad"] - w[0]) < 1e-9),
                         None)
                cells.append("%9s" % ("-" if not r or r["income"] is None else
                                      ("%.0f%s" % (r["income"], "!" if r.get("stopped_out")
                                                   else ""))))
            tb = next((x["trades"] for x in rows if x["label"] == lab
                       and abs(x["pad"] - BASE_PAD) < 1e-9), None)
            t2 = next((x["trades"] for x in rows if x["label"] == lab
                       and abs(x["pad"] - PLUS2_PAD) < 1e-9), None)
            L.append("   %-30s" % lab + "".join(cells) + "%8s%8s" % (tb, t2))
        L.append("")
    L.append("'!' после числа - прогон остановлен стоп-аутом (мир не пройден при любом знаке).")
    return NL.join(L) + NL


def judge_mini(res: dict) -> int:
    """Суд над мини-прогоном: сработал ли изменённый путь, и каким числом это видно."""
    bad = integrity(res)
    rows = list(res.values())

    def at(label, pad):
        return next((r for r in rows if r["label"] == label and abs(r["pad"] - pad) < 1e-9),
                    None)

    c0, c3, c23 = at("champion", PASSPORT_PAD), at("champion", BASE_PAD), \
        at("champion", PLUS2_PAD)
    mut = sorted({r["label"] for r in rows} - {"champion"})
    m3 = at(mut[0], BASE_PAD) if mut else None
    for name, x in (("чемпион 0.0", c0), ("чемпион 0.3", c3), ("чемпион 2.3", c23),
                    ("%s 0.3" % (mut[0] if mut else "-"), m3)):
        print("   %-40s доход %s пол %s сделок %s надбавка в движке %s стоп-аут %s" % (
            name, _n((x or {}).get("income"), "%.2f"), _n((x or {}).get("floor"), "%.2f"),
            (x or {}).get("trades"), (x or {}).get("pad_seen"), (x or {}).get("stopped_out")))
    if not (c0 and c3 and c23 and m3):
        bad.append("не все четыре контрольные руки на месте")
    else:
        if c3["income"] == c0["income"] and c3["trades"] == c0["trades"]:
            bad.append("база 0.3 совпала с паспортом 0.0 - конвейер надбавки не сработал")
        if c23["income"] == c3["income"]:
            bad.append("+2 пипса совпали с базой - надбавка не дошла до денег")
        if m3["income"] == c3["income"] and m3["trades"] == c3["trades"]:
            bad.append("мутация совпала с чемпионом - ручка не дошла до движка")
    for x in bad:
        print("   !! " + x)
    print("[t463] мини-прогон: %s" % ("СУД ПРОЙДЕН" if not bad else "СУД НЕ ПРОЙДЕН"))
    return 0 if not bad else 1


def self_test() -> int:
    ok = lambda s, c: []                                        # noqa: E731
    cfg = {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 1,
           "multi_lots_factor_base_buy": 1.5, "max_open_orders_base_buy": 15}
    muts = mutations("EURUSD", cfg, check=ok)
    labels = [m[0] for m in muts]
    assert labels[0] == "champion"
    assert "grid_step_base_pips_buy+1" in labels and "grid_step_base_pips_buy-1" in labels
    assert "grid_step_base_pips_sell-1" not in labels, "шаг 0 недопустим"
    assert "max_open_orders_base_buy+1" not in labels, "колена только вниз"
    m = dict(muts)["multi_lots_factor_base_buy+1"]
    assert abs(m["multi_lots_factor_base_buy"] - 1.55) < 1e-9, m
    # мутация, на которую ругается валидатор, не идёт
    bad = lambda s, c: ["плохо"] if c.get("grid_step_base_pips_buy") == 11 else []  # noqa: E731
    assert "grid_step_base_pips_buy+1" not in dict(mutations("EURUSD", cfg, check=bad))
    # манифест: лишнее поле в руке отменяет подачу
    jobs = {"X__champion__p030": ("X", {"a": 1, "spread_pad_pips": 0.3}),
            "X__a+1__p230": ("X", {"a": 2, "spread_pad_pips": 2.3})}
    man = {"X__champion__p030": {"symbol": "X", "label": "champion", "pad": 0.3},
           "X__a+1__p230": {"symbol": "X", "label": "a+1", "pad": 2.3}}
    manifest_check(jobs, man)
    jobs["X__a+1__p230"][1]["b"] = 5
    try:
        manifest_check(jobs, man)
        raise AssertionError("лишнее поле обязано отменять подачу")
    except SystemExit:
        pass

    # правило вывода: мир "паспорт" и +3 пипса в вердикт не идут
    def row(label, p, w, inc, so=False):
        return {"symbol": "X", "label": label, "pad": p, "world": w, "income": inc,
                "floor": 10.0, "trades": 5, "stopped_out": so, "pad_seen": p,
                "ticks": 100, "tape": "t"}
    inc = {PASSPORT_PAD: 110.0, BASE_PAD: 100.0, PLUS2_PAD: 80.0}
    rows = [row("champion", p, w, inc[p]) for p, w in WORLDS]
    rows += [row("a+1", p, w, 50.0) for p, w in WORLDS]
    rows += [row("a-1", p, w, -1.0 if p == PLUS2_PAD else 50.0) for p, w in WORLDS]
    v = judge_leg(rows)
    assert v["champion_positive"] and abs(v["mutations_positive_share"] - 0.5) < 1e-9, v
    assert v["verdict"] == "НЕ ДОБРАЛА ДОЛЮ" and v["sign_flippers"] == ["a-1"], v
    assert v["beaten_in_base"] == (0, 2), v["beaten_in_base"]
    # разложение: наклон -10 долл. на пипс, ожидание в паспорте 103, факт 110 -> +7%
    assert abs(v["usd_per_pip"] + 10.0) < 1e-9 and abs(v["path_pct"] - 7.0) < 1e-9, v
    assert abs(v["plus2_loss_pct"] - 20.0) < 1e-9 and abs(v["geo_pct_max"] - 50.0) < 1e-9, v
    r2 = [dict(r) for r in rows if r["label"] != "a-1"]
    assert judge_leg(r2)["verdict"] == "УСТОЙЧИВА"
    r2[0]["income"] = -5.0                                      # чемпион минус в паспорте
    assert judge_leg(r2)["verdict"] == "УСТОЙЧИВА", "паспорт - справка, не вердикт"
    r2[1]["stopped_out"] = True                                 # стоп-аут в базе при плюсе
    assert judge_leg(r2)["verdict"] == "ТОНКИЙ ЛЁД", "стоп-аут - смерть при любом знаке"
    # диск фермы: копия есть - не нужна; нет - два размера сырой ленты
    ls = ("AVAIL %d\n" % (41 * 2**30) + "%d X_2022-06-01_2026-07-28_h.parquet.ask.npy\n"
          % (2**30) + "%d X_2022-06-01_2026-07-28_h.parquet.sp_p0d3_f0_m50d0_b10d0.ask.npy\n"
          % (2**30))
    ls_nobrp = ls
    ls += "%d X_2022-06-01_2026-07-28_h.parquet.brp_t1_p0d0001_q1en05.npy\n" % (2**30)
    d = farm_disk(("X",), [0.0, 0.3, 2.3], ls_text=ls)
    assert abs(d["need_gb"] - 2.0) < 1e-9 and d["ok"] and d["missing"][0][1] == 2.3, d
    d = farm_disk(("X",), [0.3, 2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3],
                  ls_text=ls.replace("AVAIL %d" % (41 * 2**30), "AVAIL %d" % (30 * 2**30)))
    assert not d["ok"], "остаток ниже пола с запасом обязан отменять подачу"
    assert not farm_disk(("X",), [2.3], ls_text="")["ok"], "неизмеренное - не норма"
    assert pad_tag(0.3) == "p0d3" and pad_tag(2.3) == "p2d3" and pad_tag(3.3) == "p3d3"
    # слой brp считается, если его нет
    d = farm_disk(("X",), [0.3], ls_text=ls_nobrp)
    assert any(m[1] == "brp" for m in d["missing"]), d
    # нарезка пакетов: помещается по два
    fake = lambda ls_: {"ok": len(ls_) <= 2}                   # noqa: E731
    assert plan_batches(["A", "B", "C", "D", "E"], [0.3], fake) == [["A", "B"], ["C", "D"],
                                                                     ["E"]]
    assert plan_batches(["A"], [0.3], lambda ls_: {"ok": False}) == [["A"]]
    # неполный конфиг ворота не проходит: у a+1 нет мира +2
    r3 = [dict(r) for r in rows if not (r["label"] == "a+1" and r["pad"] == PLUS2_PAD)]
    v3 = judge_leg([x for x in r3 if x["label"] != "a-1"])
    assert v3["incomplete"] == ["a+1"] and v3["mutations_positive_share"] == 0.0, v3
    # база выводится из чемпиона любого мира: подача одного мира +3
    jb = {"X__champion__p330": ("X", {"a": 1, "spread_pad_pips": 3.3})}
    mb = {"X__champion__p330": {"symbol": "X", "label": "champion", "pad": 3.3}}
    assert base_configs(jb, mb)["X"]["spread_pad_pips"] == BASE_PAD
    manifest_check(jb, mb)
    assert "CADJPY" not in all_legs() and "XAUUSD" not in all_legs()
    # целостность: надбавка не дошла, лента не одна, паспорт не повторён
    res = {"k%02d" % i: dict(r) for i, r in enumerate(rows)}
    ref = {"X": {"income": inc[PASSPORT_PAD], "floor": 10.0, "trades": 5, "tol": TOL}}
    assert integrity(res, refs=ref) == [], integrity(res, refs=ref)
    res["k01"]["pad_seen"] = 0.0
    res["k02"]["ticks"] = 99
    assert len(integrity(res, refs=ref)) == 2, integrity(res, refs=ref)
    res["k01"]["pad_seen"], res["k02"]["ticks"] = res["k01"]["pad"], 100
    res["k00"]["trades"] = 6
    assert "НЕ повторил" in integrity(res, refs=ref)[0]
    ref_other = {"X": dict(ref["X"], flags=["--interleaved", "--check-stop-out"])}
    nts = []
    assert integrity(res, refs=ref_other, notes=nts, ours=["--check-stop-out"]) == []
    assert nts and "другом мире флагов" in nts[0] and "--interleaved" in nts[0], nts
    ref_same = {"X": dict(ref["X"], flags=["--check-stop-out", "--a", "1"])}
    assert "НЕ повторил" in integrity(res, refs=ref_same, ours=["--a", "2.0", "--check-stop-out"])[0]
    assert all(p >= 0 for p, _w in WORLDS) and PASSPORT_PAD == 0.0
    assert "паспорт" not in JUDGED
    print("самопроверка t463_worst_case: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="EURUSD: чемпион и одна мутация в мирах 0.0 / 0.3 / 2.3")
    ap.add_argument("--judge-mini", action="store_true")
    ap.add_argument("--disk", action="store_true")
    ap.add_argument("--extend", action="store_true",
                    help="мир +3 для пилота и все ноги реестра пакетами по диску фермы")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--slots", type=int, default=14)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        jobs, man = build_jobs()
        manifest_check(jobs, man)
        by = {}
        for m in man.values():
            by.setdefault(m["symbol"], set()).add(m["label"])
        for sym in LEGS:
            print("[t463] %s: конфигов %d (чемпион и %d мутаций) x миров %d"
                  % (sym, len(by.get(sym, ())), len(by.get(sym, ())) - 1, len(WORLDS)))
        print("[t463] всего заданий %d; флаги: %s" % (len(jobs), " ".join(passport_flags())))
        return 0
    if a.mini:
        return run(("EURUSD",), limit_configs=2, worlds=MINI_WORLDS, slots=2)
    if a.judge_mini:
        return judge_mini(load_results())
    if a.disk:
        d = farm_disk()
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0 if d["ok"] else 1
    if a.run:
        return run(LEGS, slots=a.slots)
    if a.extend:
        return extend(slots=a.slots)
    if a.report:
        res = load_results()
        txt = render(res)
        io.open(OUT_TXT, "w", encoding="utf-8", newline=NL).write(txt)
        io.open(os.path.splitext(OUT_TXT)[0] + ".json", "w", encoding="utf-8",
                newline=NL).write(json.dumps(res, ensure_ascii=False, indent=1))
        print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
