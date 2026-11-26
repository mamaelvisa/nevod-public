# -*- coding: utf-8 -*-
"""T-266 п.4: перекос экспозиции - рыночный или НАШ? Прогон с симметричной геометрией.

ВОПРОС ОПЕРАТОРА (10.09): раз висяки принадлежат одной стороне, не оптимизировать ли
«вечно виноватое» направление. Замер поправил посылку - висяков 97 покупок против 69
продаж, односторонних ног всего две, - но перекос ЭКСПОЗИЦИИ остался огромным (до 16 раз
по лот-часам) и устойчивым (сторона сохраняется у 11 ног из 13 между половинами ленты).

ПОЧЕМУ ЭТОГО МАЛО ДЛЯ ВЫВОДА. Чемпионы УЖЕ несимметричны по построению: у каждой стороны
свой шаг колена, своя эскалация и свой кап (у EURCAD шаг 4 против 30, множитель 2.38
против 1.74). Перекос экспозиции может быть просто следствием того, что одна сторона
геометрически «шире» - и тогда он наш собственный, а не рыночный, и оптимизировать
«виноватую» сторону значит гоняться за своим отражением.

ОПЫТ. Прогнать тех же чемпионов на той же ленте, СИММЕТРИЗОВАВ геометрию: все поля вида
X_base_buy копируются в X_base_sell (плечо «buy на обе») и наоборот («sell на обе»). Если
перекос переживает симметризацию - он рыночный. Если исчезает - наш.

ЧЕМ МЕРЯЕТСЯ ПЕРЕКОС. Отношение маржа-часов сторон: margin_close посуточно пропорциональна
открытому объёму, и при одном символе и одном плече это то же лот-часы с точностью до
множителя. Берётся из карточки, новых полей не нужно.

ЦЕНА: по 12 прогонов на плечо, окно 2022-06..2026-07.

МИР ИЗДЕРЖЕК НАЗЫВАЕТСЯ ЯВНО (T-335, 18.09). pad:ok - обе руки этого опыта берутся из
ОДНОГО мира, и мир выбирается ключом --padded целиком, для базы и для плеча сразу:
без ключа рука считается конфигом чемпиона как есть (пад 0.0, лабораторная лента), и
базой ей служит control.json той же кампании T215 - карточка того же чемпиона на той же
бесплатной ленте; с ключом рука несёт пад книги через t215_realmoney.champion_config, а
базой становится realmoney.json, которая спред платит. Прежняя редакция брала базой
ВСЕГДА realmoney.json, то есть сравнивала платную базу с бесплатным плечом.
ПОЧЕМУ ЭТО БЫЛО НЕ ВСЁ РАВНО, ХОТЯ ЗДЕСЬ СУДЯТСЯ НЕ ДЕНЬГИ, А МАРЖА-ЧАСЫ: пад убирает
часть колен, и экспозиция мира не переживает - у NZDCAD перекос чемпиона 4.06 на
бесплатной ленте против 8.26 на платной (ровно вдвое), у GBPUSD 0.94 против 0.67.
ЦЕНА ОШИБКИ ЗДЕСЬ ОКАЗАЛАСЬ НУЛЕВОЙ, И ЭТО ЗАМЕР, А НЕ НАДЕЖДА: пересчёт вердиктов на
одномировой базе (control.json) при тех же двенадцати посчитанных плечах не сдвинул НИ
ОДНОГО вердикта - 0 из 12, потому что знак перекоса тянет геометрия, а не пад. Это и
есть вывод опыта, увиденный с другой стороны.

    python -X utf8 scripts/t266_symmetry.py --plan            # что будет запущено
    python -X utf8 scripts/t266_symmetry.py --mini EURCAD     # мини-прогон одной ноги
    python -X utf8 scripts/t266_symmetry.py --arm buy_on_both
    python -X utf8 scripts/t266_symmetry.py --report
    python -X utf8 scripts/t266_symmetry.py --report --padded  # платный мир, нужен перепрогон
    python -X utf8 scripts/t266_symmetry.py --self-test
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t266_symmetry"
PROFILE = "robo"
DEPOSIT = 90000.0
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-01"
ARMS = ("buy_on_both", "sell_on_both")

#: имя карточки кампании T215, которая живёт в том же мире, что и наше плечо
BASE_ARM = {False: "control", True: "realmoney"}


def symmetrize(cfg: dict, arm: str) -> dict:
    """Копия конфига, у которой обе стороны несут геометрию одной.

    Копируются ВСЕ парные поля X_base_buy / X_base_sell без разбора: перечислять их
    руками значит однажды забыть одно и получить «почти симметричную» лестницу, чей
    остаточный перекос неотличим от рыночного."""
    if arm not in ARMS:
        raise ValueError("плечо должно быть одним из %s" % (ARMS,))
    src, dst = ("buy", "sell") if arm == "buy_on_both" else ("sell", "buy")
    out = dict(cfg)
    # ПАРА УЗНАЁТСЯ ПО ХВОСТУ _buy / _sell, а не по «_base_buy»: слово base стоит в
    # СЕРЕДИНЕ имени (grid_step_base_pips_buy), и поиск по «_base_buy» находил бы
    # только часть полей - получилась бы почти симметричная лестница, чей остаточный
    # перекос неотличим от рыночного. Поймано самопроверкой 11.09.
    tail_src, tail_dst = "_" + src, "_" + dst
    for k in cfg:
        if k.endswith(tail_src):
            twin = k[:-len(tail_src)] + tail_dst
            if twin in cfg:
                out[twin] = cfg[k]
    return out


def skew(card: dict) -> float:
    """Перекос экспозиции: маржа-часы long / маржа-часы short (0 когда стороны нет)."""
    hc = (card.get("payload") or card).get("hourly_curves") or {}
    tot = {}
    for side in ("long", "short"):
        vals = (hc.get(side) or {}).get("margin_close") or []
        tot[side] = float(sum(v for v in vals if v))
    if not tot.get("short"):
        return float("inf") if tot.get("long") else 0.0
    return tot["long"] / tot["short"]


def legs() -> list:
    """Неотстранённые ноги, у которых есть чемпион с карточкой."""
    from t215_realmoney import champion_of
    from t268_mutual_aid import load_legs
    out = []
    for sym in sorted(load_legs()):
        if (champion_of(sym) or {}).get("source"):
            out.append(sym)
    return out


def champion_config(symbol: str, padded: bool = False) -> dict:
    """Конфиг чемпиона для плеча - В НАЗВАННОМ МИРЕ ИЗДЕРЖЕК (T-335).

    padded=False - конфиг как он лежит в карточке паспортной кампании, то есть с падом
    0.0; такому плечу базой служит control.json, и оба они на лабораторной ленте.
    padded=True - канонический путь t215_realmoney.champion_config, который кладёт пад
    книги внутрь; такому плечу базой служит realmoney.json. Смешивать нельзя: это и
    была ошибка первой редакции."""
    import t215_realmoney as rm
    if padded:
        return rm.champion_config(symbol.upper(), PROFILE)
    from python_bridge.catalog import cardfile
    src = rm.champion_of(symbol)["source"]
    cfg = cardfile.read_json(cardfile.resolve(src))["config"]
    return {k: v for k, v in cfg.items() if k != "symbol"}


def catalog(symbol: str, arm: str, padded: bool = False) -> str:
    """ПОЛНЫЙ ПУТЬ каталога, а не имя: dispatch_configs делает os.makedirs от того,
    что ему дали, поэтому имя без пути создаёт каталог в корне репозитория - мини
    11.09 именно так и уехал мимо run_catalog, хотя задание отработало успешно.

    ПЛАТНЫЙ МИР ЖИВЁТ В ОТДЕЛЬНОМ КАТАЛОГЕ (T-335, как у t328_lot_x2_probe): карточки,
    посчитанные без пада книги, остаются под старым именем и читаются без ключа, иначе
    перепрогон тихо дочитает чужой мир как свой."""
    name = "T266_SYM_%s_%s" % (arm.upper(), symbol.upper())
    if padded:
        from t215_realmoney import book_pad
        pad = book_pad(symbol, PROFILE)
        if pad > 0.0:
            name += "_PAD%s" % ("%.2f" % pad).replace(".", "p")
    return os.path.join(ROOT, "run_catalog", name)


def run(symbol: str, arm: str, remote_max_workers: int = 24, padded: bool = False) -> tuple:
    """Один прогон симметризованной ноги. Возвращает (результаты, провалы)."""
    from python_bridge.study import dispatch_configs
    import t215_realmoney as rm
    rm.set_profile(PROFILE)
    base = champion_config(symbol, padded)
    cfg = symmetrize(base, arm)
    fl = rm.flags_for("realmoney", DEPOSIT)
    name = "%s_%s" % (symbol.lower(), arm)
    # МАНИФЕСТ ОПЫТА (T-320) ПЕРЕД ПОДАЧЕЙ. Здесь он на своём месте: симметризация
    # КОПИРУЕТ поля одной стороны в другую, то есть законно двигает ровно поля
    # противоположной стороны. Любое другое отличие означает, что базу подменили, и
    # увидеть это надо до фермы. Рычаг объявляется той стороной, КУДА копируют.
    dst = "sell" if arm == "buy_on_both" else "buy"
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from experiment_manifest import check_or_die
        check_or_die(dict(base, symbol=symbol.upper()),
                     dict(cfg, symbol=symbol.upper()),
                     ["*_base_%s" % dst, "*_base_pips_%s" % dst],
                     mode="warn", task="T-266", legs=[symbol.upper()],
                     legs_measure="одна нога, задана ключом --symbol",
                     recipe={"profile": PROFILE, "date_from": DATE_FROM,
                             "date_to": DATE_TO, "deposit": DEPOSIT, "arm": arm,
                             "spread_pad_pips": float(cfg.get("spread_pad_pips") or 0.0)},
                     catalog=catalog(symbol, arm, padded))
    except SystemExit:
        raise
    except Exception as exc:                                   # noqa: BLE001
        print("[T-266] манифест не построен (%s: %s) - подача продолжается"
              % (type(exc).__name__, str(exc)[:120]), flush=True)
    # local_cap=0 - МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН, и это НЕ то же самое, что стоящий рядом
    # allow_local_fallback=False. Тот ключ про случай, когда фермы НЕТ вовсе; местный
    # полк считается РАНЬШЕ, в _size_local_workers, по свободной памяти машины, и
    # считает его КАЖДЫЙ клиент за себя, не видя соседей. Цена измерена дважды: 17.09
    # пять одновременных подач дали 16 воркеров на 37 ГБ, и шедший рядом годовой прогон
    # получил 11 процессорных минут за 40 календарных - был задушен вчетверо; 18.09
    # то же повторилось на ОДНОЙ подаче - семь воркеров при потолке четыре, рядом с
    # идущими воротами детерминизма, снимали руками. Здесь полк не нужен по существу:
    # опыт судит перекос экспозиции по карточкам ЧУЖИХ прогонов, тяжёлое считает ферма,
    # а машина оператора берёт 2-4 ядра и не для этого. Это T-333.
    res, fail = dispatch_configs(
        STUDY, {name: cfg}, symbol.upper(), DATE_FROM, DATE_TO, fl,
        catalog(symbol, arm, padded), mem_per_worker_mb=9000,
        remote_max_workers=remote_max_workers, local_per_worker_gb=3.0,
        job_timeout=21600, allow_local_fallback=False, local_cap=0)
    return res or {}, fail or {}


def base_card(symbol: str, padded: bool = False):
    """Карточка исходного (несимметричного) чемпиона В ТОМ ЖЕ МИРЕ, что и плечо.

    control.json и realmoney.json кампании T215 - это ОДИН И ТОТ ЖЕ конфиг чемпиона,
    отличающийся ровно падом книги (t215_realmoney.arms_for), а на robo у них ещё и
    одинаковое плечо счёта. Поэтому выбор карточки и есть выбор мира издержек, и он
    делается тем же ключом, что и конфиг плеча."""
    import glob
    from python_bridge.catalog import cardfile
    who = BASE_ARM[bool(padded)]
    pats = [os.path.join(ROOT, "run_catalog", "T215_ROBO_*%s*__p*" % symbol.upper(),
                         who + ".json"),
            os.path.join(ROOT, "run_catalog", "T215_ROBO_*%s*__p*" % symbol.upper(),
                         who + ".json.gz")]
    hits = sorted(sum((glob.glob(p) for p in pats), []))
    return cardfile.read_json(hits[0]) if hits else None


def arm_card(symbol: str, arm: str, padded: bool = False):
    import glob
    from python_bridge.catalog import cardfile
    cat = catalog(symbol, arm, padded)
    pats = [os.path.join(cat, "*.json"), os.path.join(cat, "*.json.gz"),
            os.path.join(cat, "*", "realmoney.json"),
            os.path.join(cat, "*", "realmoney.json.gz")]
    hits = sorted(sum((glob.glob(p) for p in pats), []))
    # НЕ-КАРТОЧКИ ПРОПУСКАЮТСЯ. Манифест опыта с 17.09 уезжает в подкаталог, но
    # каталоги, посчитанные до этого, несут его рядом с картами - и он сортируется
    # раньше. Защита стоит здесь, а не в надежде на чистоту каталога.
    for h in hits:
        if "experiment_manifest" in os.path.basename(h):
            continue
        d = cardfile.read_json(h)
        if (d.get("payload") or {}).get("cycles") or d.get("cycles"):
            return d
    return None


def report_rows(arms=ARMS, padded: bool = False) -> list:
    out = []
    for sym in legs():
        base = base_card(sym, padded)
        row = {"symbol": sym, "base": skew(base) if base else None}
        for a in arms:
            c = arm_card(sym, a, padded)
            row[a] = skew(c) if c else None
        out.append(row)
    return out


def render(rows: list, padded: bool = False) -> str:
    from provenance import stamp
    have = sum(1 for r in rows if r.get("base") is not None)
    world = ("ПЛАТНАЯ лента: пад книги и у базы, и у плеча" if padded else
             "ЛАБОРАТОРНАЯ лента: пад 0.0 и у базы, и у плеча")
    L = ["ПЕРЕКОС ЭКСПОЗИЦИИ ПРИ СИММЕТРИЧНОЙ ГЕОМЕТРИИ (T-266 п.4)",
         "перекос = маржа-часы buy / маржа-часы sell; 1.0 значит стороны равны",
         "МИР ИЗДЕРЖЕК: " + world + " (база - %s.json кампании T215)" % BASE_ARM[bool(padded)],
         stamp(profile=PROFILE, units={"ног с карточкой": have, "ног всего": len(rows)},
               window=DATE_FROM + ".." + DATE_TO, source="прогоны T266_SYM"),
         "",
         "%-8s %12s %14s %14s %s" % ("нога", "чемпион", "buy на обе", "sell на обе",
                                     "вывод")]
    verdicts = []
    for r in rows:
        b = r.get("base")
        vals = [r.get(a) for a in ARMS]
        if b is None or all(v is None for v in vals):
            L.append("%-8s %12s %14s %14s %s" % (
                r["symbol"], "%.2f" % b if b else "-",
                "-" if vals[0] is None else "%.2f" % vals[0],
                "-" if vals[1] is None else "%.2f" % vals[1], "прогона нет"))
            continue
        got = [v for v in vals if v is not None]
        # ЗНАК ОБЯЗАТЕЛЕН (поймано 11.09 глазами на числах): первая редакция брала
        # |log| и объявляла «рыночным» перекос, который ПЕРЕВЕРНУЛСЯ - у AUDCAD 3.37
        # стало 0.50, у NZDUSD 0.26 стало 2.39. Перевёрнутый перекос это не выживший,
        # а ровно противоположное: экспозицию забрала другая сторона, потому что ей
        # отдали чужую геометрию. Значит перекос идёт ЗА ГЕОМЕТРИЕЙ, то есть он наш.
        lb = _log(b)
        same_dir = [v for v in got if _log(v) * lb > 0]
        far = max([abs(_log(v)) for v in same_dir], default=0.0)
        if not same_dir:
            verdict = "ПЕРЕВЕРНУЛСЯ - идёт за геометрией, значит наш"
        elif far >= 0.5 * abs(lb):
            verdict = "рыночный"
        else:
            verdict = "наш"
        verdicts.append(verdict)
        L.append("%-8s %12.2f %14s %14s %s" % (
            r["symbol"], b,
            "-" if vals[0] is None else "%.2f" % vals[0],
            "-" if vals[1] is None else "%.2f" % vals[1], verdict))
    if verdicts:
        mkt = sum(1 for v in verdicts if v == "рыночный")
        flip = sum(1 for v in verdicts if v.startswith("ПЕРЕВЕР"))
        L += ["",
              "перекос пережил симметризацию у %d ног из %d; ПЕРЕВЕРНУЛСЯ у %d" % (
                  mkt, len(verdicts), flip),
              "",
              "ЧИТАТЬ ТАК: если перекос переживает симметризацию, он свойство РЫНКА, и",
              "тогда отдельная оптимизация «виноватой» стороны обоснована. Если исчезает -",
              "перекос наш собственный, порождён разной геометрией сторон у чемпиона, и",
              "вопрос переходит к процедуре поиска, а не к рынку."]
    return chr(10).join(L) + chr(10)


def _log(x: float) -> float:
    import math
    if not x or x <= 0:
        return 0.0
    if x == float("inf"):
        return 10.0
    return math.log(x)


def self_test() -> int:
    # КАТАЛОГ - ПУТЬ, не имя: иначе карточка уезжает в корень репозитория
    assert os.path.isabs(catalog("EURCAD", "buy_on_both")), catalog("EURCAD", "buy_on_both")
    assert "run_catalog" in catalog("EURCAD", "buy_on_both")
    # ДВА МИРА ИЗДЕРЖЕК НЕ ДЕЛЯТ КАТАЛОГ И НЕ ДЕЛЯТ БАЗУ (T-335)
    free, paid = catalog("EURCAD", "buy_on_both"), catalog("EURCAD", "buy_on_both", True)
    assert free != paid and "PAD" in os.path.basename(paid), (free, paid)
    assert BASE_ARM[False] == "control" and BASE_ARM[True] == "realmoney"
    cfg = {"grid_step_base_pips_buy": 4, "grid_step_base_pips_sell": 30,
           "multi_lots_factor_base_buy": 2.38, "multi_lots_factor_base_sell": 1.74,
           "max_lot_base_buy": 9.19, "max_lot_base_sell": 13.82,
           "mult_start_base_buy": 4, "mult_start_base_sell": 4,
           "take_proffit_level1_base_buy": 0, "take_proffit_level1_base_sell": 2,
           "max_spread": 50}
    b = symmetrize(cfg, "buy_on_both")
    assert b["grid_step_base_pips_sell"] == 4 and b["grid_step_base_pips_buy"] == 4
    assert b["multi_lots_factor_base_sell"] == 2.38
    assert b["max_lot_base_sell"] == 9.19
    assert b["take_proffit_level1_base_sell"] == 0, "копируются ВСЕ парные поля"
    assert b["max_spread"] == 50, "непарные поля не трогаются"
    s = symmetrize(cfg, "sell_on_both")
    assert s["grid_step_base_pips_buy"] == 30 and s["multi_lots_factor_base_buy"] == 1.74
    # СИММЕТРИЗАЦИЯ ИДЕМПОТЕНТНА и не теряет полей
    assert symmetrize(b, "buy_on_both") == b
    assert set(b) == set(cfg) and set(s) == set(cfg)
    # ПЛЕЧО НАЗЫВАЕТСЯ ЯВНО: опечатка не должна тихо дать несимметричный конфиг
    try:
        symmetrize(cfg, "оба")
        raise AssertionError("неизвестное плечо обязано падать")
    except ValueError:
        pass
    # ПЕРЕКОС: считается по маржа-часам и переживает отсутствие стороны
    card = {"payload": {"hourly_curves": {"long": {"margin_close": [2.0, 2.0, 2.0]},
                                          "short": {"margin_close": [1.0, 1.0, 1.0]}}}}
    assert abs(skew(card) - 2.0) < 1e-9
    dead = {"payload": {"hourly_curves": {"long": {"margin_close": [1.0]},
                                          "short": {"margin_close": []}}}}
    assert skew(dead) == float("inf")
    assert skew({"payload": {"hourly_curves": {}}}) == 0.0
    txt = render([{"symbol": "TEST", "base": 8.0, "buy_on_both": 7.0,
                   "sell_on_both": None}])
    assert "рыночный" in txt and "TEST" in txt
    txt2 = render([{"symbol": "TEST", "base": 8.0, "buy_on_both": 1.05,
                    "sell_on_both": 1.02}])
    assert "наш" in txt2
    # ПЕРЕВЁРНУТЫЙ перекос НЕ рыночный, хотя по модулю не меньше исходного
    txt3 = render([{"symbol": "FLIP", "base": 3.37, "buy_on_both": 0.30,
                    "sell_on_both": None}])
    assert "ПЕРЕВЕРНУЛСЯ" in txt3 and "рыночный" not in txt3, txt3
    # ОТЧЁТ НАЗЫВАЕТ МИР ИЗДЕРЖЕК ВСЛУХ, иначе две таблицы не различить глазами
    row = [{"symbol": "TEST", "base": 8.0, "buy_on_both": 7.0, "sell_on_both": None}]
    assert "control.json" in render(row) and "ЛАБОРАТОРНАЯ" in render(row)
    assert "realmoney.json" in render(row, True) and "ПЛАТНАЯ" in render(row, True)
    print("самопроверка t266_symmetry: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arm", choices=ARMS, help="запустить плечо на всех ногах")
    ap.add_argument("--symbols", default="", help="подмножество ног (для параллельных потоков)")
    ap.add_argument("--mini", help="мини-прогон одной названной ноги (плечо buy_on_both)")
    ap.add_argument("--plan", action="store_true", help="что будет запущено")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=24)
    ap.add_argument("--padded", action="store_true",
                    help="платный мир: пад книги в плече и realmoney.json базой")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T266_symmetry_pad.txt" if a.padded else "T266_symmetry.txt")
    if a.plan:
        ls = legs()
        print("ног: %d - %s" % (len(ls), ", ".join(ls)))
        print("окно: %s..%s, депозит %.0f, профиль %s" % (DATE_FROM, DATE_TO, DEPOSIT, PROFILE))
        print("мир издержек: %s, база %s.json"
              % ("платный (пад книги)" if a.padded else "лабораторный (пад 0.0)",
                 BASE_ARM[bool(a.padded)]))
        print("плечи: %s (по %d прогонов каждое)" % (", ".join(ARMS), len(ls)))
        sym = ls[0] if ls else None
        if sym:
            cfg = champion_config(sym, a.padded)
            b = symmetrize(cfg, "buy_on_both")
            diff = [k for k in cfg if cfg[k] != b[k]]
            print("пример (%s, buy на обе): полей изменится %d" % (sym, len(diff)))
            for k in sorted(diff)[:8]:
                print("    %-36s %s -> %s" % (k, cfg[k], b[k]))
        return 0
    if a.mini:
        res, fail = run(a.mini.upper(), "buy_on_both", a.remote_max_workers, a.padded)
        print("мини %s: результатов %d, провалов %d" % (a.mini, len(res), len(fail)))
        for k, v in (fail or {}).items():
            print("   ПРОВАЛ %s: %s" % (k, str(v)[:200]))
        c = arm_card(a.mini.upper(), "buy_on_both", a.padded)
        if c:
            print("перекос после симметризации: %.2f (был %.2f)" % (
                skew(c), skew(base_card(a.mini.upper(), a.padded) or {})))
        return 0 if not fail else 1
    if a.arm:
        ok = bad = 0
        want = [x.strip().upper() for x in a.symbols.split(",") if x.strip()]
        for sym in (want or legs()):
            res, fail = run(sym, a.arm, a.remote_max_workers, a.padded)
            ok += len(res)
            bad += len(fail)
            print("[симметрия] %s %s: ok %d, провалов %d" % (sym, a.arm, len(res), len(fail)),
                  flush=True)
        print("итого: посчитано %d, провалов %d" % (ok, bad))
        return 0 if not bad else 1
    txt = render(report_rows(padded=a.padded), a.padded)
    print(txt, end="")
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
