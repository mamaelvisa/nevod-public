# -*- coding: utf-8 -*-
"""T-309: ЦЕНА УЗКИХ ВОРОТ СПРЕДА, НАЗВАННАЯ ЧИСЛОМ И РАЗЛОЖЕННАЯ ПО ВИДАМ РАБОТЫ.

ЗАЧЕМ. Свип T-311 показал, что тот же символ на том же окне считается вдесятеро
дольше при max_spread 5, чем при 50, и пик стоимости стоит на пороге ВНУТРИ
распределения спреда. Оператор говорит, что особенность известна эпохе ядра.
Она там действительно записана - но как ТРЕБОВАНИЕ КОРРЕКТНОСТИ, а не как цена:
PROGRESS.txt:1584 (08.07.2026) "гейт-заблокированный кандидат -> поиск с T+1",
и словом "degenerate" в докстроках tick_core_fast.py:382-384 и
tick_core_fast_interleaved.py:17-19. ЦЕНЫ не назвал никто. Этот прибор её называет.

МЕХАНИЗМ (чтение ядра, T-309, подтверждено по строкам). Событийный драйвер прыгает
курсором к следующему ИНТЕРЕСНОМУ тику. У стороны с сеткой кандидат считается ТОЛЬКО
как ценовой кросс дистанции (tick_core_fast_interleaved.py:296-300) - члена про спред
там нет вовсе. Если дистанция пробита, а ворота отказывают (tick_core.py:1430-1452),
мутации нет, якорь не двигается, и на следующем тике кандидатом снова оказывается
текущий тик: обход вырождается в потиковый, с полным прелюдом и _step_tick ОБЕИХ
сторон. У плоской стороны прыжок через взведённую паузу спреда ЕСТЬ
(tick_core_fast_interleaved.py:232-234), но работает он, только пока пауза взведена.

ЧТО СЧИТАЕТСЯ. Две руки на ОДНОМ окне и ОДНОМ конфиге - порог ворот и только он.
  1. посещённые тики (_step_tick) против длины ленты - прямая мера вырождения;
  2. итерации драйвера с разбивкой на потиковые и прыжковые, и по ветке
     (pending / сетка / плоская) - то есть КУДА уходит вырождение;
  3. отказы ворот по видам - штатный счётчик движка gate_denials;
  4. события: добавления колен, постановки лестниц, сдвиги отложенных, снятия,
     срабатывания, тейки;
  5. секунды по функциям - cProfile, рядом с числом вызовов.

ВАЖНОЕ ПРЕДУПРЕЖДЕНИЕ К ЛЮБОМУ ВЫВОДУ ОТСЮДА. Узкие ворота уменьшают
_min_distance_from_market (tick_core.py:1996: max(2*спред, max_spread*bit_mult))
примерно в 10 раз. Эта формула стоит на ДОПУЩЕНИИ stops_level = freeze_level = 0
(ENGINE_PARITY.md:170, помечено UNVERIFIED). Значит кампания на max_spread 5 ставит
рунги там, где реальный брокер с ненулевым stops_level мог бы отказать, а движок
такого отказа не моделирует. Это ровно класс, на котором сломался GBPJPY. Прибор
меряет СТОИМОСТЬ, а не право так торговать.

Запуск:
  python -X utf8 scripts/t309_gate_cost.py --symbol AUDNZD --profile alfa \
      --start 2022-06-01 --months 12 --arms 5,50
  python -X utf8 scripts/t309_gate_cost.py --self-test
"""
from __future__ import annotations

import argparse
import inspect
import io
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# виды работы: имя в отчёте -> метод TickGridEngine
EVENTS = [
    ("добавление колена", "_add_level"),
    ("постановка лестницы", "_build_gap_ladder"),
    ("повтор отказанной", "_service_pending_ladder_retry"),
    ("сдвиг отложенных", "_align_pending_stops"),
    ("пересчёт брекетов", "_refresh_pending_brackets"),
    ("снятие дальних", "_apply_far_pending_delete"),
    ("срабатывания рунгов", "_process_pending_fills"),
    ("тейк корзины", "_tp_and_hit"),
    ("потиковый pending-шаг", "_pending_mode_step"),
    ("проверка ворот спреда", "_is_spread_valid"),
    ("мин.дистанция", "_min_distance_from_market"),
]


class Counters(object):
    """Счётчики одной руки. Плоско, чтобы отчёт печатался без разбора."""

    def __init__(self):
        self.calls = {}            # вид работы -> вызовов
        self.steps = 0             # вызовов _step_tick (= посещений тика стороной)
        self.iters = 0             # итераций драйвера (вызовов candidate)
        self.pertick = 0           # из них вернувших текущий тик (вырождение)
        self.by_branch = {}        # ветка -> [итераций, из них потиковых]
        self.engines = []          # живые движки - за gate_denials после прогона

    def bump(self, key):
        self.calls[key] = self.calls.get(key, 0) + 1

    def branch(self, name, degenerate):
        row = self.by_branch.setdefault(name, [0, 0])
        row[0] += 1
        if degenerate:
            row[1] += 1


def _arg_pos(func, name):
    """Позиция параметра по ИМЕНИ - чтобы не угадывать порядок аргументов."""
    try:
        params = list(inspect.signature(func).parameters)
    except (TypeError, ValueError):
        return None
    return params.index(name) if name in params else None


_ENG_CACHE = {}


def _fields(obj):
    """Имена полей объекта - и для __dict__, и для __slots__. _SideWalk на слотах,
    и vars() на нём падает: поймано мини-прогоном 16.09 до длинного замера."""
    names = []
    try:
        names.extend(vars(obj).keys())
    except TypeError:
        pass
    for cls in type(obj).__mro__:
        sl = getattr(cls, "__slots__", ())
        if isinstance(sl, str):
            sl = (sl,)
        names.extend(sl or ())
    return names


def _engine_of(walk):
    """Движок, привязанный к _SideWalk: ищем по ПРИЗНАКУ, а не по имени поля, и
    запоминаем. candidate зовётся миллионы раз - перебор полей в горячем цикле
    сам стал бы предметом замера."""
    key = id(walk)
    if key in _ENG_CACHE:
        return _ENG_CACHE[key]
    found = None
    for name in _fields(walk):
        v = getattr(walk, name, None)
        if hasattr(v, "_pending_machinery_live") and hasattr(v, "gate_denials"):
            found = v
            break
    _ENG_CACHE[key] = found
    return found


def install(C):
    """Обернуть горячие точки счётчиками. ДО первого run_interleaved_fast: драйвер
    связывает step_short/step_long один раз (tick_core_fast_interleaved.py:685)."""
    from python_bridge.engine import tick_core
    from python_bridge.engine import tick_core_fast_interleaved as drv
    _ENG_CACHE.clear()          # руки считаются подряд в одном процессе
    undo = []

    def wrap(cls, meth, before):
        orig = getattr(cls, meth, None)
        if orig is None:
            return None

        def inner(self, *a, **k):
            before(self, a, k)
            return orig(self, *a, **k)
        setattr(cls, meth, inner)
        undo.append((cls, meth, orig))
        return orig

    def counter_for(label):
        def before(s, a, k):
            C.bump(label)
        return before

    eng_cls = tick_core.TickGridEngine
    for label, meth in EVENTS:
        if not hasattr(eng_cls, meth):
            print("[T-309] НЕТ ТОЧКИ TickGridEngine.%s - вид работы '%s' считаться "
                  "не будет" % (meth, label), flush=True)
            continue
        wrap(eng_cls, meth, counter_for(label))

    def bump_step(s, a, k):
        C.steps += 1
    wrap(eng_cls, "_step_tick", bump_step)

    eng_init = eng_cls.__init__

    def init(self, *a, **k):
        eng_init(self, *a, **k)
        C.engines.append(self)
    eng_cls.__init__ = init
    undo.append((eng_cls, "__init__", eng_init))

    # ГЛАВНАЯ ТОЧКА: кандидат следующего интересного тика. Вернул текущий i -
    # значит прыжка не случилось, эта итерация потиковая.
    walk_cls = getattr(drv, "_SideWalk", None)
    if walk_cls is None or not hasattr(walk_cls, "candidate"):
        remove(undo)
        raise SystemExit("[T-309] в драйвере нет _SideWalk.candidate - прибор смотрит "
                         "не туда, разбивки по веткам не будет")
    cand = walk_cls.candidate
    pos_i = _arg_pos(cand, "i")
    if pos_i is None:
        remove(undo)
        raise SystemExit("[T-309] у _SideWalk.candidate нет параметра 'i' - позиция "
                         "курсора угадыванию не подлежит")
    pos_i -= 1                       # self в *a не попадает

    def candidate(self, *a, **k):
        i = k.get("i", a[pos_i] if pos_i < len(a) else None)
        eng = _engine_of(self)
        if eng is not None and eng._pending_machinery_live():
            br = "pending"
        elif eng is not None and getattr(eng, "orders", None):
            br = "сетка"
        else:
            br = "плоская"
        out = cand(self, *a, **k)
        C.iters += 1
        deg = (out == i)
        if deg:
            C.pertick += 1
        C.branch(br, deg)
        return out
    walk_cls.candidate = candidate
    undo.append((walk_cls, "candidate", cand))
    return undo


def remove(undo):
    for cls, meth, orig in reversed(undo or []):
        setattr(cls, meth, orig)


def window(start: str, months: float) -> tuple:
    d0 = datetime.strptime(start, "%Y-%m-%d")
    d1 = d0 + timedelta(days=int(round(float(months) * 30.44)))
    return start, d1.strftime("%Y-%m-%d")


def config_for(symbol: str, profile: str, max_spread: float) -> tuple:
    """Конфиг чемпиона ТОЙ ЖЕ дорогой, что дневной марафон - включая пад профиля."""
    import t260_daily_runner as R
    R.PROFILE = profile
    R.MAX_SPREAD_PIPS = float(max_spread)
    R.TAKE_FLOOR_FROM = None
    cfg, rid = R.champion_config(symbol)
    if not cfg:
        raise SystemExit("[T-309] у %s нет чемпиона - мерить нечего" % symbol)
    return cfg, rid, R.flags()


def flags_to_kwargs(fl: list) -> dict:
    """Флаги воркера -> именованные аргументы run_one_trial. Разбираем ЯВНО: молча
    пропущенный флаг сделал бы руки разными не тем, что изучается."""
    out = {"use_interleaved": False, "use_ledger_sweep": False, "check_stop_out": False,
           "truncate_at_stop_out": False, "enable_swap": False, "enable_commission": False,
           "enable_costs": False, "delay_min_ms": 50, "delay_max_ms": 200,
           "account_leverage": 500, "stop_out_level_percent": 50.0,
           "reference_deposit": 10000.0, "grace_period_days": 21, "direction": "both"}
    names = {"--interleaved": "use_interleaved", "--use-ledger-sweep": "use_ledger_sweep",
             "--check-stop-out": "check_stop_out",
             "--truncate-at-stop-out": "truncate_at_stop_out",
             "--enable-swap": "enable_swap", "--enable-commission": "enable_commission",
             "--enable-costs": "enable_costs"}
    vals = {"--delay-min-ms": ("delay_min_ms", int), "--delay-max-ms": ("delay_max_ms", int),
            "--account-leverage": ("account_leverage", int),
            "--stop-out-level-percent": ("stop_out_level_percent", float),
            "--reference-deposit": ("reference_deposit", float),
            "--grace-period-days": ("grace_period_days", int),
            "--direction": ("direction", str)}
    i = 0
    while i < len(fl):
        f = fl[i]
        if f in names:
            out[names[f]] = True
        elif f in vals:
            key, cast = vals[f]
            out[key] = cast(fl[i + 1])
            i += 1
        elif f == "--no-slice-cache":
            os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
        else:
            raise SystemExit("[T-309] флаг %s не разобран - руки были бы разными не "
                             "порогом ворот, а неизвестно чем" % f)
        i += 1
    return out


def arm(symbol: str, profile: str, start: str, months: float, max_spread: float,
        cprofile: bool = True) -> dict:
    """Одна рука: тот же конфиг, тот же профиль, отличается ТОЛЬКО порог ворот."""
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    cfg, rid, fl = config_for(symbol, profile, max_spread)
    d_from, d_to = window(start, months)
    kw = flags_to_kwargs(fl)
    C = Counters()
    undo = install(C)
    pr = None
    try:
        if cprofile:
            import cProfile
            pr = cProfile.Profile()
            pr.enable()
        t0 = time.time()
        res = run_one_trial(cfg, symbol.upper(),
                            datetime.strptime(d_from, "%Y-%m-%d"),
                            datetime.strptime(d_to, "%Y-%m-%d"), **kw)
        wall = time.time() - t0
        if pr is not None:
            pr.disable()
    finally:
        remove(undo)

    den = {}
    for e in C.engines:
        for k, v in (getattr(e, "gate_denials", None) or {}).items():
            den[k] = den.get(k, 0) + int(v)
    m = (res or {}).get("metrics") or res or {}
    out = {"max_spread": float(max_spread), "run_id": rid, "wall": wall,
           "шагов": C.steps, "итераций": C.iters, "потиковых": C.pertick,
           "ветки": {k: list(v) for k, v in C.by_branch.items()},
           "виды": dict(C.calls), "отказы": den,
           "пауза_спреда_сек": cfg.get("max_spread_stop_trading_timing"),
           "пад": cfg.get("spread_pad_pips"),
           "доход": m.get("net_profit_liquidation"),
           "доход_закрытый": m.get("net_profit"),
           "сделок": m.get("trades"), "окно": [d_from, d_to]}
    if pr is not None:
        import pstats
        s = io.StringIO()
        st = pstats.Stats(pr, stream=s)
        st.sort_stats("tottime").print_stats(18)
        out["профиль"] = s.getvalue()
    return out


def ratio(a, b) -> str:
    try:
        b = float(b)
    except (TypeError, ValueError):
        return "-"
    if not b:
        return "-"
    return "x%.1f" % (float(a) / b)


def render(arms: list) -> str:
    """Две руки рядом. Отношение считается ПО КАЖДОЙ величине, а не по одной."""
    arms = sorted(arms, key=lambda r: r["max_spread"])
    a, b = arms[0], arms[-1]
    L = []
    L.append("ЦЕНА УЗКИХ ВОРОТ СПРЕДА (T-309): %s, окно %s..%s"
             % (a.get("символ", ""), a["окно"][0], a["окно"][1]))
    L.append("конфиг один и тот же (чемпион %s), пад %s пипса, пауза спреда %s с;"
             % (a.get("run_id"), a.get("пад"), a.get("пауза_спреда_сек")))
    L.append("руки отличаются ТОЛЬКО порогом ворот: %g против %g пипсов"
             % (a["max_spread"], b["max_spread"]))
    L.append("")
    L.append("WALL ЗДЕСЬ - НЕ МЕРА ЦЕНЫ, И ЕГО ОТНОШЕНИЕ ЗАВЫШЕНО. Обёртки счётчиков и")
    L.append("cProfile стоят на КАЖДОМ вызове, а у узкой руки вызовов на порядок больше,")
    L.append("то есть обвязка дорожает вместе с изучаемым. Чистая цена уже измерена")
    L.append("отдельно: медиана 7.21x по 163 парам окон (T-309, разведка 15.09). Отсюда")
    L.append("берутся СЧЁТЧИКИ (они точны) и ДОЛИ секунд ВНУТРИ одной руки.")
    L.append("")
    rows = [("величина", "порог %g" % a["max_spread"], "порог %g" % b["max_spread"],
             "во сколько раз")]
    rows.append(("секунды (wall)", "%.1f" % a["wall"], "%.1f" % b["wall"],
                 ratio(a["wall"], b["wall"])))
    for key in ("шагов", "итераций", "потиковых"):
        rows.append((key, "%d" % a[key], "%d" % b[key], ratio(a[key], b[key])))
    if a["итераций"] and b["итераций"]:
        rows.append(("доля потиковых", "%.1f%%" % (100.0 * a["потиковых"] / a["итераций"]),
                     "%.1f%%" % (100.0 * b["потиковых"] / b["итераций"]), "-"))
    rows.append(("сделок", str(a.get("сделок")), str(b.get("сделок")),
                 ratio(a.get("сделок") or 0, b.get("сделок") or 0)))
    rows.append(("доход ликвид.", "%.0f" % (a.get("доход") or 0),
                 "%.0f" % (b.get("доход") or 0), "-"))
    w = [max(len(str(r[i])) for r in rows) for i in range(4)]
    for r in rows:
        L.append("  ".join(str(r[i]).ljust(w[i]) for i in range(4)))
    L.append("")
    L.append("ИТЕРАЦИИ ПО ВЕТКАМ (в скобках - из них потиковых):")
    for br in sorted(set(list(a["ветки"]) + list(b["ветки"]))):
        ra = a["ветки"].get(br, [0, 0])
        rb = b["ветки"].get(br, [0, 0])
        L.append("  %-10s %10d (%d)   %10d (%d)   %s"
                 % (br, ra[0], ra[1], rb[0], rb[1], ratio(ra[1], rb[1])))
    L.append("")
    L.append("ОТКАЗЫ ВОРОТ ПО ВИДАМ (штатный счётчик движка gate_denials):")
    for k in sorted(set(list(a["отказы"]) + list(b["отказы"]))):
        L.append("  %-18s %12d %12d   %s"
                 % (k, a["отказы"].get(k, 0), b["отказы"].get(k, 0),
                    ratio(a["отказы"].get(k, 0), b["отказы"].get(k, 0))))
    L.append("")
    L.append("ВЫЗОВЫ ПО ВИДАМ РАБОТЫ:")
    for k in [e[0] for e in EVENTS]:
        if k in a["виды"] or k in b["виды"]:
            L.append("  %-24s %12d %12d   %s"
                     % (k, a["виды"].get(k, 0), b["виды"].get(k, 0),
                        ratio(a["виды"].get(k, 0), b["виды"].get(k, 0))))
    for r in (a, b):
        if r.get("профиль"):
            L.append("")
            L.append("СЕКУНДЫ ПО ФУНКЦИЯМ, порог %g (cProfile, tottime):" % r["max_spread"])
            L.append(r["профиль"])
    return "\n".join(L)


def self_test() -> int:
    """Проверяется РАЗБОР, а не прогон: прогон стоит минуты и в самопроверке не место."""
    fl = ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
          "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
          "--delay-min-ms", "0", "--delay-max-ms", "0", "--account-leverage", "40",
          "--stop-out-level-percent", "50", "--reference-deposit", "90000",
          "--grace-period-days", "21", "--no-slice-cache"]
    kw = flags_to_kwargs(list(fl))
    assert kw["use_interleaved"] and kw["account_leverage"] == 40, kw
    assert kw["reference_deposit"] == 90000 and kw["delay_max_ms"] == 0, kw
    try:
        flags_to_kwargs(["--net-takogo-flaga"])
        raise AssertionError("неизвестный флаг обязан ронять разбор, а не молчать")
    except SystemExit:
        pass
    assert window("2022-06-01", 12) == ("2022-06-01", "2023-06-01"), window("2022-06-01", 12)
    C = Counters()
    C.bump("x")
    C.bump("x")
    C.branch("сетка", True)
    C.branch("сетка", False)
    assert C.calls["x"] == 2 and C.by_branch["сетка"] == [2, 1], (C.calls, C.by_branch)
    assert ratio(10, 2) == "x5.0" and ratio(1, 0) == "-"

    # ПОИСК ДВИЖКА ОБЯЗАН РАБОТАТЬ НА СЛОТАХ: _SideWalk именно такой, и на нём
    # первая версия прибора упала в мини-прогоне (vars() требует __dict__).
    class _FakeEng(object):
        gate_denials = {}

        def _pending_machinery_live(self):
            return False

    class _Slotted(object):
        __slots__ = ("eng", "other")

        def __init__(self):
            self.eng = _FakeEng()
            self.other = 1
    w = _Slotted()
    _ENG_CACHE.clear()
    assert _engine_of(w) is w.eng, "движок на слотах не найден"
    assert _engine_of(w) is w.eng, "повторный вызов обязан брать из памяти"
    _ENG_CACHE.clear()
    fake = [{"max_spread": 5.0, "run_id": "aa", "wall": 100.0, "шагов": 10, "итераций": 10,
             "потиковых": 9, "ветки": {"сетка": [10, 9]}, "виды": {"добавление колена": 3},
             "отказы": {"add_spread": 7}, "окно": ["2022-06-01", "2023-06-01"],
             "доход": 1.0, "сделок": 2, "пад": 4.8, "пауза_спреда_сек": 60},
            {"max_spread": 50.0, "run_id": "aa", "wall": 10.0, "шагов": 2, "итераций": 2,
             "потиковых": 0, "ветки": {"сетка": [2, 0]}, "виды": {"добавление колена": 3},
             "отказы": {"add_spread": 0}, "окно": ["2022-06-01", "2023-06-01"],
             "доход": 1.0, "сделок": 2, "пад": 4.8, "пауза_спреда_сек": 60}]
    txt = render(fake)
    assert "x10.0" in txt and "add_spread" in txt, txt[:400]
    # обёртка обязана СНИМАТЬСЯ: иначе следующая рука считалась бы поверх чужих счётчиков
    from python_bridge.engine import tick_core
    before = tick_core.TickGridEngine._step_tick
    C2 = Counters()
    undo = install(C2)
    assert tick_core.TickGridEngine._step_tick is not before, "обёртка не встала"
    remove(undo)
    assert tick_core.TickGridEngine._step_tick is before, "обёртка не снялась"
    print("самопроверка t309_gate_cost: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="AUDNZD")
    ap.add_argument("--profile", default="alfa", choices=("robo", "cent", "alfa"))
    ap.add_argument("--start", default="2022-06-01")
    ap.add_argument("--months", type=float, default=12.0)
    ap.add_argument("--arms", default="5,50", help="пороги ворот через запятую")
    ap.add_argument("--no-cprofile", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T309_gate_cost.txt"))
    ap.add_argument("--json", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    arms = []
    for ms in [float(x) for x in a.arms.split(",") if x.strip()]:
        print("[T-309] рука max_spread=%g: %s %s %s +%g мес"
              % (ms, a.symbol, a.profile, a.start, a.months), flush=True)
        r = arm(a.symbol, a.profile, a.start, a.months, ms, cprofile=not a.no_cprofile)
        r["символ"] = a.symbol.upper()
        print("[T-309]   wall %.1f с, шагов %d, потиковых %d из %d итераций"
              % (r["wall"], r["шагов"], r["потиковых"], r["итераций"]), flush=True)
        arms.append(r)
    txt = render(arms)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(txt + chr(10))
    if a.json:
        with io.open(a.json, "w", encoding="utf-8", newline=chr(10)) as f:
            json.dump(arms, f, ensure_ascii=False, indent=1, default=str)
    print(txt)
    print("отчёт: %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
