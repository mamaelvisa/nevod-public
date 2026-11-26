# -*- coding: utf-8 -*-
"""T-366 ступень 3: ЦЕНА И ВЫПЛАТА СПАСЕНИЯ - гард советника на популяции смертей и ложных тревог.

ВОПРОС ОПЕРАТОРА 20.09: какие действия спасут депозит или его значимую часть, когда сетка уходит
в штопор. Ступень 2 нашла ПРИЗНАК на ходу: суммарный плавающий убыток обеих сторон дошёл до доли
theta депозита (копилка, theta 70%: поймано 98% смертей, запас медиана 718 ч, ложные тревоги у
14.5% выживших; theta 90%: 78%, 64 ч, 4.1%). Здесь признак становится ДЕЙСТВИЕМ, и действие уже
есть в советнике: guard_close_all_by_drawdown_money закрывает обе корзины по рынку, когда
совокупная плавающая просадка обеих сторон в валюте счёта достигает суммы (docs/fields.yaml; у
всех чемпионов он стоит нулём, то есть корпус его не мерил ни разу). Сумма = theta x депозит.

ДРАЙВЕР - --interleaved У ВСЕХ РУК, И ЭТО НЕ ВЫБОР, А УСЛОВИЕ. Мини-прогон 28.09 08:33 на рецепте
карточек вернул копию контроля: гард не сработал НИ РАЗУ при плавающем минимуме -11311 против
порога 7000. Причина (core-digger, 28.09): run_one_trial строит AccountGuards только в ветке
--interleaved (python_bridge/loadtest/supervisor_worker.py:765-797); без неё каждая сторона идёт
своим VectorizedTickGridEngine, где гардов нет вовсе, и об этом не говорит ничто. Флаг включает
и другое - межсторонние ворота свободной маржи и общие таймеры, - поэтому контроль тоже идёт с
ним: гард сравнивается с тем же драйвером, а не с прежней карточкой. Живой счёт - один счёт на
обе стороны, то есть этот драйвер и есть ближний к торговле.

РУКИ на каждую карточку выборки (конфиг и рецепт - той же карточки, окно - её окно):
  ctl   - без изменений, но БЕЗ обрезки на стоп-ауте (п.6 приёмки: иначе неизвестно, восстановился
          бы счёт сам, и спасение сравнивалось бы с обрывом ленты). Её исход и делит карточки на
          классы: умерла на этом драйвере - суд выплаты; выжила - суд премии. Совпадение часа
          гибели с записанным на раздельном драйвере печатается как сведение о драйвере.
  g70   - гард на 0.7 x депозит, торговля продолжается;
  g90   - гард на 0.9 x депозит, торговля продолжается;
  g70s  - гард на 0.7 x депозит и ОСТАНОВКА торговли после него (guard_close_all_by_drawdown_
          stop_trade): чистое "унести остаток".
Обрезка снята у ВСЕХ рук: смерть судит машина вывода t268 (копилка, mode "tp") по кривым и циклам
карточки, одним правилом для всех - второго правила денег здесь нет.

ПОПУЛЯЦИЯ - только карточки с ТОЧНЫМ рецептом (конфиг, worker_flags и окно записаны в самой
карточке): 488 смертей и 140 ложных тревог из 12 кампаний. У остальных 1290 смертей рецепта в
карточке нет, и угадывать его значит мерить не тот прогон - они названы в отчёте числом.
Выборка стратифицирована по кампаниям (не больше CAP_DEAD смертей и CAP_FA тревог на кампанию,
жребий SEED): без неё 64% смертей дали бы две кампании GBPJPY.

СУД - тремя величинами п.5, а не доходом на пол: (а) сколько смертей превращено в выживания;
(б) какая доля депозита уцелела: W = выведенное в копилку + эквити в конце окна или в час гибели,
в долях депозита; (в) ПРЕМИЯ - W руки минус W контроля у ложных тревог (у выживших без тревоги
гард не срабатывает по построению, премия там ноль). Счёт парный по карточкам.

ГРАНИЦА КОРПУСА, названа до прогона: смертей много, независимых причин - столько, сколько
кризисов в окнах фолдов 2022-2025; перенос доли спасённых на следующий кризис не измеряется.

    python -X utf8 scripts/t366_rescue.py --self-test
    python -X utf8 scripts/t366_rescue.py --census          # перепись рецептов (2-3 мин, чтение карточек)
    python -X utf8 scripts/t366_rescue.py --plan
    python -X utf8 scripts/t366_rescue.py --mini            # одна смерть и одна тревога, все руки
    python -X utf8 scripts/t366_rescue.py --run
    python -X utf8 scripts/t366_rescue.py --report
"""
# table:ok - суд тремя величинами п.5 (спасено / уцелело / премия), парно по карточкам; сделки в таблице
# pad:ok - рецепт и конфиг каждой карточки как есть: смерть отобрана в своём мире издержек, и рука обязана быть в том же
import argparse
import collections
import hashlib
import io
import json
import os
import random
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DETECT = os.path.join(ROOT, "docs", "reports", "T366_detect.json")
CENSUS = os.path.join(ROOT, "logs", "t366_rescue_census.json")
CAT = os.path.join(ROOT, "run_catalog", "T366_RESCUE")
STUDY = "t366_rescue"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T366_rescue.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T366_rescue.json")
ARMS = ("ctl", "g70", "g90", "g70s")
THETA = {"g70": 0.7, "g90": 0.9, "g70s": 0.7}
CAP_DEAD, CAP_FA, SEED = 10, 5, 366
TRUNC = "--truncate-at-stop-out"
IL = "--interleaved"
TIE = 0.005                              # W within half a percent of the deposit reads as a tie


# ------------------------------------------------------------------- population --

def census() -> list:
    """Every piggy death and every false-alarm survivor of T366_detect, with its recipe - read from
    the card itself (config, worker_flags, window); nothing is guessed."""
    from python_bridge.catalog import cardfile
    d = json.load(io.open(DETECT, encoding="utf-8"))
    rows = []
    for path, v in d.items():
        if v.get("status") != "ok":
            continue
        dead = v.get("piggy_death") is not None
        fa = (not dead) and any((v.get("alarm_at") or {}).get(t) for t in ("0.7", "0.9"))
        if not (dead or fa):
            continue
        card = cardfile.read_json(path)
        tr = card.get("payload") or ((card.get("test_runs") or [{}])[0])
        wf = tr.get("worker_flags") or card.get("worker_flags")
        per = tr.get("period") or ([str(tr.get("date_from"))[:10], str(tr.get("date_to"))[:10]]
                                   if tr.get("date_from") else None)
        rows.append({"path": path, "campaign": v.get("campaign"), "symbol": v.get("symbol"),
                     "dead": dead, "cfg": bool(card.get("config")), "flags": wf, "period": per,
                     "deposit": v.get("deposit"), "piggy_death": v.get("piggy_death"),
                     "a70": (v.get("alarm_at") or {}).get("0.7"), "a90": (v.get("alarm_at") or {}).get("0.9")})
    io.open(CENSUS, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False))
    return rows


def usable(r: dict) -> bool:
    return bool(r.get("cfg") and r.get("flags") and r.get("period") and r.get("deposit"))


def sample(rows: list, cap_dead: int = CAP_DEAD, cap_fa: int = CAP_FA, seed: int = SEED) -> list:
    """Stratified by campaign, deterministic: sorted paths, one seeded shuffle per campaign and class."""
    out = []
    by = collections.defaultdict(list)
    for r in rows:
        if usable(r):
            by[(r["campaign"], r["dead"])].append(r)
    for (camp, dead), rs in sorted(by.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        rs = sorted(rs, key=lambda r: r["path"])
        random.Random("%s|%s|%d" % (camp, dead, seed)).shuffle(rs)
        out += rs[:cap_dead if dead else cap_fa]
    return out


def key_of(r: dict, arm: str) -> str:
    h = hashlib.sha1(r["path"].replace("\\", "/").encode("utf-8")).hexdigest()[:10]
    return "%s__%s__%s" % (r["campaign"], h, arm)


def arm_cfgs(cfg: dict, deposit: float) -> dict:
    base = {k: v for k, v in cfg.items() if k != "symbol"}
    out = {"ctl": dict(base)}
    for arm, th in THETA.items():
        c = dict(base)
        c["guard_close_all_by_drawdown_money"] = round(th * float(deposit), 2)
        c["guard_close_all_by_drawdown_stop_trade"] = arm.endswith("s")
        out[arm] = c
    return out


def flags_of(r: dict) -> list:
    out = [f for f in r["flags"] if f != TRUNC]
    return out + ([IL] if IL not in out else [])


def group_dir(r: dict) -> str:
    fl = hashlib.sha1(" ".join(flags_of(r)).encode("utf-8")).hexdigest()[:6]
    return os.path.join(CAT, "%s_%s_%s_%s" % (r["symbol"], r["period"][0], r["period"][1], fl))


def jobs_of(rows: list) -> dict:
    """{(symbol, d0, d1, flags tuple, dir): {key: cfg}} - one dispatch per group."""
    from python_bridge.catalog import cardfile
    import farm_repro_check as FR
    out = collections.defaultdict(dict)
    for r in rows:
        card = cardfile.read_json(r["path"])
        cfg, _src = FR.resolve_config(card, r["path"])
        g = (r["symbol"], r["period"][0], r["period"][1], tuple(flags_of(r)), group_dir(r))
        for arm, c in arm_cfgs(cfg, r["deposit"]).items():
            out[g][key_of(r, arm)] = c
    return dict(out)


def run(rows: list, threads: int = 3, job_timeout: int = 7200) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    groups = jobs_of(rows)
    first = next(iter(groups.values()))
    ctl_k = next(k for k in first if k.endswith("__ctl"))
    for arm in ("g70s",):
        EM.check_or_die(first[ctl_k], first[ctl_k[:-len("ctl")] + arm],
                        ["guard_close_all_by_drawdown_money", "guard_close_all_by_drawdown_stop_trade"],
                        mode="refuse", task="T-366", catalog=CAT, legs=sorted({g[0] for g in groups}),
                        legs_measure="перепись T366_detect: смерти и ложные тревоги с точным рецептом",
                        recipe={"window": "окно каждой карточки", "deposit": "депозит каждой карточки",
                                "profile": "рецепт карточки без --truncate-at-stop-out",
                                "objective": "выплата и премия гарда закрытия по просадке"})
    print("[T-366] групп %d, заданий %d, предел задания %d с" % (
        len(groups), sum(len(j) for j in groups.values()), job_timeout), flush=True)
    lock, rc = threading.Lock(), [0]
    todo = sorted(groups.items(), key=lambda kv: kv[0][4])

    def worker():
        while True:
            with lock:
                if not todo:
                    return
                (sym, d0, d1, flags, cat), jobs = todo.pop(0)
            try:
                # 2 h per job: an 18-month interleaved arm runs 1-8 min, but a guard whose threshold the
                # floating hugs for weeks makes the fast driver check it tick by tick (mini 28.09: g90
                # past 30 min, py-spy in tick_prelude/_accrued_open_costs) - a timeout is reported, not hidden
                res, fail = dispatch_configs(
                    STUDY, jobs, sym, d0, d1, list(flags), cat,
                    mem_per_worker_mb=mem_per_worker_for(sym, d0, d1),
                    local_per_worker_gb=3.0, local_cap=0, job_timeout=job_timeout,
                    allow_local_fallback=False, remote_max_workers=12)
                r = study_exit(STUDY, res, fail)
            except SystemExit as e:                                  # one group must not stop the rest
                r = int(e.code or 1)
            except Exception as e:                                   # noqa: BLE001
                print("[T-366] группа %s %s..%s упала: %r" % (sym, d0, d1, e), flush=True)
                r = 1
            with lock:
                rc[0] = rc[0] or r
    ts = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, threads))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return rc[0]


# ---------------------------------------------------------------------- judging --

def outcome(card: dict, deposit: float, machine=None) -> dict:
    """The piggy machine on one card: alive, death hour, cash, equity at the end (or at death),
    W = cash + that equity in deposits, the guard's firing hour (a single-instant realized loss of at
    least half the smallest guard), trades."""
    import t366_tailspin as TS
    pl = TS.layout(card)
    hc = pl.get("hourly_curves") or {}
    ep, f = TS.combined(hc)
    mar = TS.combined_margin(hc)
    cyc = []
    by_t = collections.defaultdict(float)
    guard = []
    for c in pl.get("cycles") or []:
        if isinstance(c, dict) and c.get("closed") and c.get("close_time") and c.get("profit") is not None:
            e = TS._epoch(c["close_time"])
            if e is not None:
                cyc.append((e, float(c["profit"])))
                by_t[int(e)] += float(c["profit"])
                if c.get("close_reason") == "guard_close_all":        # the engine names the guard's close
                    guard.append(int(e))
    cyc.sort()
    hours = [(int(e), float(fl), float(mar[i] if i < len(mar) else 0.0)) for i, (e, fl) in enumerate(zip(ep, f))]
    if machine is None:
        import t268_mutual_aid as M
        machine = lambda legs, capital, track: M.withdrawal_machine(legs, capital=capital, mode="tp",   # noqa: E731
                                                                    track=track)
    track = []
    r = machine({"X": {"hours": hours, "cycles": cyc}}, float(deposit), track)
    eq_last = track[-1][1] if track else float(deposit)
    # the close_reason is the proof; the single-instant loss is only the fallback for cards without it
    fired = min(guard) if guard else min(
        (t for t, p in by_t.items() if p <= -0.5 * min(THETA.values()) * float(deposit)), default=None)
    m = pl.get("metrics") or pl
    return {"alive": bool(r["alive"]), "dead_at": r.get("dead_at"), "cash": r["cash"],
            "eq_last": eq_last, "W": (r["cash"] + eq_last) / float(deposit), "fired_at": fired,
            "trades": int(m.get("trades") or len(cyc)), "f_end": float(f[-1]) if f else 0.0,
            # the ENGINE's own stop-out under the run's rule (ledger sweep = confiscation): printed next to
            # the piggy verdict, because a rescue that survives the piggy can still die under confiscation
            "so_engine": bool(((pl.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")),
            "engine_seconds": float(pl.get("engine_seconds") or 0.0)}


def judge(rows: list) -> list:
    from python_bridge.catalog import cardfile
    out = []
    for r in rows:
        rec = {"campaign": r["campaign"], "symbol": r["symbol"], "dead": r["dead"], "path": r["path"],
               "deposit": r["deposit"], "arms": {}}
        for arm in ARMS:
            p = os.path.join(group_dir(r), key_of(r, arm) + ".json")
            if not (os.path.exists(p) or os.path.exists(p + ".gz")):
                continue
            rec["arms"][arm] = outcome(cardfile.read_json(p if os.path.exists(p) else p + ".gz"), r["deposit"])
        ctl = rec["arms"].get("ctl")
        if ctl is not None:
            rec["il_dead"] = not ctl["alive"]
            rec["same_hour"] = bool(r["dead"] and ctl["dead_at"] is not None and r.get("piggy_death") is not None
                                    and abs(float(ctl["dead_at"]) - float(r["piggy_death"])) <= 3600.0)
        out.append(rec)
    return out


def word(a: float, b: float) -> str:
    if abs(a - b) <= TIE:
        return "ничья"
    return "выиграла" if a > b else "проиграла"


def _table(rs: list, arms: tuple, premium: bool) -> list:
    import statistics as st
    L = ["%-5s %6s %9s %9s %9s %9s %9s %9s %s" % (
        "рука", "карточек", "сработал", "дожили", "дожили*", "W медиана", "d W мед." if premium else "W контр.",
        "сделок", "парно против контроля (выигр/ничья/прогр)")]
    for arm in arms:
        xs = [r for r in rs if arm in r["arms"] and "ctl" in r["arms"]]
        if not xs:
            continue
        a = [r["arms"][arm] for r in xs]
        dW = [r["arms"][arm]["W"] - r["arms"]["ctl"]["W"] for r in xs]
        cnt = collections.Counter(word(r["arms"][arm]["W"], r["arms"]["ctl"]["W"]) for r in xs)
        L.append("%-5s %6d %9s %9d %9d %9.3f %9.3f %9.0f %s" % (
            arm, len(xs), "-" if arm == "ctl" else str(sum(1 for x in a if x["fired_at"] is not None)),
            sum(1 for x in a if x["alive"]), sum(1 for x in a if not x.get("so_engine")),
            st.median([x["W"] for x in a]),
            st.median(dW) if premium else st.median([r["arms"]["ctl"]["W"] for r in xs]),
            st.median([x["trades"] for x in a]),
            "-" if arm == "ctl" else "%d / %d / %d" % (cnt.get("выиграла", 0), cnt.get("ничья", 0),
                                                       cnt.get("проиграла", 0))))
    return L


def render(recs: list, rows_all: list) -> str:
    import provenance
    import statistics as st
    usable_dead = sum(1 for r in rows_all if r["dead"] and usable(r))
    usable_fa = sum(1 for r in rows_all if not r["dead"] and usable(r))
    done = [r for r in recs if "ctl" in r["arms"]]
    L = ["T-366 СТУПЕНЬ 3: ВЫПЛАТА И ПРЕМИЯ ГАРДА ЗАКРЫТИЯ ПО ПРОСАДКЕ",
         provenance.stamp(profile="рецепт каждой карточки без --truncate-at-stop-out, плюс --interleaved у всех рук; "
                                  "гард guard_close_all_by_drawdown_money = theta x депозит",
                          units={"карточек": len(done), "деньги": "доли депозита"},
                          window="окна фолдов своих кампаний",
                          source="T366_detect.json (смерти по копилке и ложные тревоги) -> run_catalog/T366_RESCUE"),
         "популяция с точным рецептом в карточке: смертей %d, ложных тревог %d; выборка - по кампаниям, ниже."
         % (usable_dead, usable_fa),
         "у 1290 смертей переписи рецепта в карточке нет, и они не мерились.",
         ""]
    sd = [r for r in done if r["dead"]]
    sf = [r for r in done if not r["dead"]]
    L.append("(0) ДРАЙВЕР. Смерти отобраны на РАЗДЕЛЬНОМ драйвере, суд идёт на --interleaved (гард живёт только там).")
    L.append("    смертей раздельного драйвера %d: на общем умерли в тот же час %d, в другой час %d, дожили до конца окна %d"
             % (len(sd), sum(1 for r in sd if r.get("same_hour")),
                sum(1 for r in sd if r.get("il_dead") and not r.get("same_hour")),
                sum(1 for r in sd if not r.get("il_dead"))))
    L.append("    ложных тревог раздельного драйвера %d: на общем умерли %d, дожили %d"
             % (len(sf), sum(1 for r in sf if r.get("il_dead")), sum(1 for r in sf if not r.get("il_dead"))))
    A = [r for r in done if r.get("il_dead")]
    B = [r for r in done if not r.get("il_dead")]
    L.append("")
    L.append("(а) и (б) ВЫПЛАТА: карточки, чей контроль УМЕР на общем драйвере (%d). W - выведенное в копилку" % len(A))
    L.append("    плюс эквити в конце окна или в час гибели, в депозитах; 'дожили' - машина копилки дожила до конца окна")
    L += ["    " + x for x in _table(A, ARMS, premium=False)]
    # MEANS of the paired difference, not only medians and sums (T-366.6: "+0.357 on a dead account, -0.197 on a survivor" was quoted
    # from a hand calculation; the report printed neither). Survivors are averaged over ALL of them, an arm that never fired adds 0.
    mean_a, mean_b = {}, {}
    for arm in ARMS[1:]:
        va = [r["arms"][arm]["W"] - r["arms"]["ctl"]["W"] for r in A if arm in r["arms"]]
        vb = [r["arms"][arm]["W"] - r["arms"]["ctl"]["W"] for r in B if arm in r["arms"]] if B else []
        if va:
            mean_a[arm] = sum(va) / len(va)
            L.append("    %s: средняя разность W против контроля %+.3f депозита на УМЕРШИЙ контроль (карточек %d)" % (arm, mean_a[arm], len(va)))
        if vb:
            mean_b[arm] = sum(vb) / len(vb)
    L.append("    дожили* - по стоп-ауту САМОГО ДВИЖКА, то есть по конфискации (--use-ledger-sweep): выигрыш уходит,")
    L.append("    убыток гарда остаётся навсегда; судит копилка, конфискация - для сверки, насколько вывод зависит от правила")
    if A:
        rec_ = sum(1 for r in A if r["arms"]["ctl"]["f_end"] > -0.1 * r["deposit"])
        L.append("    п.6, ВОССТАНОВИЛСЯ БЫ САМ: у %d из %d умерших контролей к концу окна плавающий убыток мельче 0.1"
                 " депозита - висяк рассосался бы, не будь стоп-аута" % (rec_, len(A)))
    L.append("")
    L.append("(в) ПРЕМИЯ: карточки, чей контроль ДОЖИЛ на общем драйвере (%d). d W - W руки минус W контроля" % len(B))
    L += ["    " + x for x in _table(B, ARMS[1:], premium=True)]
    if B:
        for arm in ARMS[1:]:
            v = [r["arms"][arm]["W"] - r["arms"]["ctl"]["W"] for r in B
                 if arm in r["arms"] and r["arms"][arm]["fired_at"] is not None]
            if v:
                L.append("    %s: где гард сработал (%d), премия медианой %+.3f депозита, суммой %+.3f"
                         % (arm, len(v), st.median(v), sum(v)))
            if arm in mean_b:
                L.append("    %s: средняя разность на ВЫЖИВШИЙ (по всем %d) %+.3f депозита%s" % (
                    arm, len(B), mean_b[arm],
                    ("; безубыток - доля умирающих счетов %.2f, при которой гард окупается" % (-mean_b[arm] / (mean_a[arm] - mean_b[arm]))
                     if arm in mean_a and mean_a[arm] > 0 > mean_b[arm] else "")))
    L.append("")
    L.append("ПО КАМПАНИЯМ (выплата: дожили g70 / g90 / g70s из умерших; премия: d W g70 / g90 медианой)")
    for camp in sorted({r["campaign"] for r in done}):
        a_ = [r for r in A if r["campaign"] == camp]
        b_ = [r for r in B if r["campaign"] == camp]
        sv = ["%d" % sum(1 for r in a_ if arm in r["arms"] and r["arms"][arm]["alive"]) for arm in ("g70", "g90", "g70s")]
        pm = []
        for arm in ("g70", "g90"):
            v = [r["arms"][arm]["W"] - r["arms"]["ctl"]["W"] for r in b_ if arm in r["arms"]]
            pm.append("%+.3f" % st.median(v) if v else "-")
        L.append("  %-28s умерло %2d: %s; дожило %2d: %s" % (camp, len(a_), " / ".join(sv), len(b_), " / ".join(pm)))
    L.append("")
    L.append("ГРАНИЦА КОРПУСА: смертей много, независимых причин - столько, сколько кризисов в окнах фолдов")
    L.append("2022-2025; доля спасённых измерена, её перенос на следующий кризис - нет.")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------- self-test --

def self_test() -> int:
    rows = []
    for camp in ("A", "B"):
        for i in range(15):
            rows.append({"path": "run_catalog/%s/c%02d.json" % (camp, i), "campaign": camp, "symbol": "EURUSD",
                         "dead": i < 12, "cfg": True, "flags": ["--check-stop-out", TRUNC, "--reference-deposit", "10000"],
                         "period": ["2022-06-01", "2023-12-01"], "deposit": 10000.0})
    rows.append(dict(rows[0], path="run_catalog/A/nocfg.json", cfg=False))
    s = sample(rows, cap_dead=10, cap_fa=2)
    assert len(s) == 24 and sum(1 for r in s if r["dead"]) == 20, len(s)
    assert s == sample(rows, cap_dead=10, cap_fa=2)                         # deterministic
    assert all(r["cfg"] for r in s)
    # no truncation, and the interleaved driver added once - the only one where the guard exists
    assert flags_of(rows[0]) == ["--check-stop-out", "--reference-deposit", "10000", IL]
    assert flags_of(dict(rows[0], flags=[IL, TRUNC])) == [IL]
    a = arm_cfgs({"symbol": "EURUSD", "lots_base_buy": 0.01}, 10000.0)
    assert set(a) == set(ARMS) and "symbol" not in a["ctl"] and "guard_close_all_by_drawdown_money" not in a["ctl"]
    assert a["g90"]["guard_close_all_by_drawdown_money"] == 9000.0 and a["g70s"]["guard_close_all_by_drawdown_stop_trade"] is True
    assert a["g70"]["guard_close_all_by_drawdown_stop_trade"] is False
    assert key_of(rows[0], "g70") != key_of(rows[1], "g70") and key_of(rows[0], "g70").endswith("__g70")

    # outcome() on a toy card through a stand-in machine: a guard firing at hour 2 (two cycles closing at
    # the same instant for -7000 in total) is found; W = cash + last equity in deposits
    H = 3600
    card = {"payload": {"hourly_curves": {
        "long": {"hour_epoch": [0, H, 2 * H, 3 * H], "floating_min": [0.0, -3000.0, -7000.0, 0.0],
                 "margin_close": [100.0, 100.0, 100.0, 0.0]},
        "short": {"hour_epoch": [0, H, 2 * H, 3 * H], "floating_min": [0.0, 0.0, 0.0, 0.0],
                  "margin_close": [0.0, 0.0, 0.0, 0.0]}},
        "cycles": [{"closed": True, "close_time": "1970-01-01T02:00:05", "profit": -4000.0},
                   {"closed": True, "close_time": "1970-01-01T02:00:05", "profit": -3000.0},
                   {"closed": True, "close_time": "1970-01-01T00:30:00", "profit": 50.0}],
        "metrics": {"trades": 3}}}

    def toy(legs, capital, track):
        track.append((3 * H, 3000.0, 3000.0, 50.0))
        return {"alive": 1, "dead_at": None, "cash": 50.0}
    o = outcome(card, 10000.0, toy)
    assert o["fired_at"] == 2 * H + 5 and o["alive"] and abs(o["W"] - 0.305) < 1e-9 and o["trades"] == 3, o
    assert word(0.30, 0.302) == "ничья" and word(0.4, 0.3) == "выиграла"
    print("t366_rescue self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--census", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--threads", type=int, default=3)
    # 28.09 (re-run 19:16): 16 of 596 jobs hit the 2 h limit - the arms whose floating hugs the guard threshold for weeks
    # (the fast driver then checks the guard tick by tick). A re-run skips finished cards and needs a longer limit.
    ap.add_argument("--job-timeout", type=int, default=7200)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.census or not os.path.exists(CENSUS):
        rows_all = census()
        print("[T-366] перепись: %d строк -> %s" % (len(rows_all), CENSUS))
        if a.census:
            return 0
    rows_all = json.load(io.open(CENSUS, encoding="utf-8"))
    rows = sample(rows_all)
    if a.mini:
        d = next(r for r in rows if r["dead"] and r["campaign"].startswith("T58_GBPUSD"))
        f = next(r for r in rows if (not r["dead"]) and r["campaign"] == d["campaign"])
        rows = [d, f]
    if a.plan or a.mini:
        g = jobs_of(rows)
        by = collections.Counter(r["campaign"] for r in rows)
        print("[T-366] выборка: смертей %d, тревог %d, групп %d, заданий %d"
              % (sum(1 for r in rows if r["dead"]), sum(1 for r in rows if not r["dead"]), len(g),
                 sum(len(j) for j in g.values())))
        for c, n in sorted(by.items()):
            print("  %-28s %d" % (c, n))
        if a.plan:
            return 0
    if a.mini or a.run:
        rc = run(rows, threads=1 if a.mini else a.threads, job_timeout=a.job_timeout)
        if rc:
            return rc
    recs = judge(rows)
    text = render(recs, rows_all)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(recs, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
