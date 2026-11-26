# -*- coding: utf-8 -*-
"""Theory 4: does an ASYMMETRIC lot - smaller on the side that hangs - buy
more floor than it costs in income?

WHERE IT COMES FROM. On 04.09 the sell side was found to carry the hanging
(floating-at-termination) loss 2.4x more often (0.40 vs 0.17 percent of
baskets) and 2.4x larger (-1467 vs -624 average), worse on 7 symbols of 8. If
the floor is dominated by sell hangs while income is shared more evenly, then
shrinking the sell lot should cut the floor by more than it cuts income - and
income/floor improves. That is the whole claim.

THE CONTROL IS THE OTHER SIDE. The identical cut applied to BUY is the null:
if the mechanism is side-specific, sell-cut beats buy-cut; if both move
income/floor the same way, the result is just "less lot" and there is no
asymmetric lever. Prediction written BEFORE the run, per the standing rule:
sell_half improves income/floor, buy_half worsens it or leaves it flat.

WHY CADJPY FIRST. Its champion carries 0.02 on both sides, so halving lands
exactly on the 0.01 minimum lot. On EURGBP the champion already runs 0.02/0.01
- the optimizer found the asymmetry by itself there - and halving the sell lot
would quantise to zero (the degenerate-lot trap of T-180).

THE VERDICT IS DECOMPOSED, per the standing rule: income and floor are shown
separately, because a ratio can improve by shrinking the denominator alone.

МИР ИЗДЕРЖЕК НАЗВАН ВСЛУХ (T-335, 18.09): руки отличаются ЛОТОМ, то есть ОБОРОТОМ, и
бесплатная лента подыгрывает более оборотистой руке. Платная рука ставится флагом
--padded и живёт в ОТДЕЛЬНОМ каталоге; разбор в _book_pad ниже.

Usage:
    python -X utf8 scripts/side_lot_sweep.py --symbol CADJPY
    python -X utf8 scripts/side_lot_sweep.py --symbol CADJPY --padded --profile robo
    python -X utf8 scripts/side_lot_sweep.py --symbol CADJPY --report
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)

from python_bridge.study import dispatch_configs, study_exit   # noqa: E402
from python_bridge.fleet_policy import mem_per_worker_for   # noqa: E402  (T-212)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 10_000   # переопределяется --deposit


def _flags(deposit: int = DEPOSIT) -> list:
    # без --static-mode: валютные чемпионы пользуются ADX-гейтом (см.
    # t206_volpause_sweep.py, там это стоило четырёх упавших рук)
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(deposit), "--grace-period-days", "21"]


def _champion_card(symbol: str) -> str:
    """The effective champion: T215_CHAMPIONS (passported) first, T187 (nominal)
    otherwise - one resolver for every driver (scripts/champions.py, 05.09).
    T-215: a nominal champion runs only with --uncertified, and says so."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from champions import champion_card, describe
    from champion_judge import require_cert
    path = champion_card(symbol)
    print("[champions] " + describe(symbol), flush=True)
    require_cert(path, allow_uncertified="--uncertified" in sys.argv)
    return path


def _book_pad(symbol: str, profile: str, announce: bool = True) -> float:
    """Пад книги для ПЛАТНОЙ руки - один источник на проект (t215_realmoney.book_pad).

    ПОЧЕМУ ПАД НУЖЕН, ХОТЯ ВСЕ РУКИ СВИПА И БЕЗ НЕГО ЖИВУТ В ОДНОМ МИРЕ (T-335, 17-18.09).
    Общий ноль сократился бы в сравнении, будь пад пропорциональным налогом. Замер это
    отменил: тот же конфиг чемпиона в двух мирах даёт разницу дохода от -2% (AUDCAD,
    платная лента ДОРОЖЕ) до +8% (EURGBP), знак не устойчив, часть колен не открывается
    вовсе - пад это ДРУГОЙ ПУТЬ, а не надбавка. Здесь руки отличаются именно ЛОТОМ, то
    есть ОБОРОТОМ, а оборот и делает бесплатную ленту опасной: она подыгрывает более
    оборотистой руке. По уже лежащим карточкам тесных клеток пять из двадцати семи
    (docs/reports/T335_arm_margins.txt) - в них пад вердикт перевернуть может, в
    остальных разрыв между руками в разы, и там его перепрогон ничего не изменит.

    Ноль - отказ, а не молчаливое согласие: у символа вне книги пада просто нет."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from t215_realmoney import book_pad
    pad = book_pad(symbol, profile)
    if pad <= 0.0:
        raise SystemExit("[side_lot] %s/%s: пад книги неизвестен - платная рука отменена"
                         % (symbol, profile))
    if announce:
        print("[side_lot] %s: ПЛАТНАЯ рука, пад книги %.2f пипса (книга %s)"
              % (symbol, pad, profile), flush=True)
    return pad


def _pad_suffix(symbol: str, padded: bool, profile: str) -> str:
    """Хвост каталога платного мира. ПЛАТНЫЙ И БЕСПЛАТНЫЙ МИРЫ ЖИВУТ ОТДЕЛЬНО (T-335):
    судья читает каталог целиком и смешал бы два мира в одной таблице, а двадцать семь
    уже посчитанных клеток - бесплатные и остаются под прежним именем."""
    if not padded:
        return ""
    pad = _book_pad(symbol, profile, announce=False)
    return "_PAD%s" % ("%.2f" % pad).replace(".", "p")


def jobs_for(symbol: str, factor: float, padded: bool = False, profile: str = "robo") -> dict:
    base = cardfile.read_json(_champion_card(symbol))["config"]
    base = {k: v for k, v in base.items() if k != "symbol"}
    if padded:
        base["spread_pad_pips"] = _book_pad(symbol, profile)
    return arms_for(base, factor, symbol)


def arms_for(base: dict, factor: float, symbol: str = "") -> dict:
    """control + the arms whose lot actually CHANGES after 0.01 quantisation.

    05.09: `--factor 1.5` on lots 0.01 gave 0.015 -> 0.01, and both EURCAD arms
    ran as exact copies of the control (30 farm-minutes for three identical
    cards). A run that returns the baseline is the failure the mini-run rule
    exists to catch - so an unchanged arm is SKIPPED and said so, and a factor
    that changes nothing is refused before any job is built."""
    lb, ls = base["lots_base_buy"], base["lots_base_sell"]
    nb, ns = round(lb * factor, 2), round(ls * factor, 2)
    # МИНА T-180: лот ниже 0.01 квантуется в ноль и сторона молча перестаёт
    # торговать, выигрывая отбор. Отказ здесь, а не молчание там.
    for name, v in (("buy", nb), ("sell", ns)):
        if v < 0.01:
            raise SystemExit("%s: лот %s x %g = %s < 0.01 - сторона выродится в ноль; "
                             "возьмите другой символ или множитель" % (symbol, name, factor, v))
    print("[side_lot] %s: buy %g -> %g, sell %g -> %g" % (symbol, lb, nb, ls, ns), flush=True)
    arms = {"control": dict(base)}
    if ns != ls:
        arms["sell_x%g" % factor] = dict(base, lots_base_sell=ns)
    else:
        print("[side_lot] %s: рука sell_x%g пропущена - лот %g x %g квантуется в тот же %g"
              % (symbol, factor, ls, factor, ns), flush=True)
    if nb != lb:
        arms["buy_x%g" % factor] = dict(base, lots_base_buy=nb)
    else:
        print("[side_lot] %s: рука buy_x%g пропущена - лот %g x %g квантуется в тот же %g"
              % (symbol, factor, lb, factor, nb), flush=True)
    if len(arms) == 1:
        raise SystemExit("%s: множитель %g не меняет ни одного лота после квантования 0.01 "
                         "(buy %g, sell %g) - прогон был бы копией контроля" % (symbol, factor, lb, ls))
    return arms


def _deposit_of(cat: str):
    # депозит ищется ГДЕ УГОДНО в имени, а не только в хвосте: после него идут хвосты
    # паспортного чемпиона (_p<run_id>) и платного мира (_PAD...), и якорь на конец
    # молча отдавал None - то есть отменял проверку стоп-аута по полу (T-335, 18.09)
    import re
    mm = re.search(r"_d(\d+)", os.path.basename(cat.rstrip("/\\")))
    return int(mm.group(1)) if mm else None


def report_catalog(symbol: str, factor=None, deposit=None, root: str = ROOT,
                   padded: bool = False, profile: str = "robo") -> str:
    """The catalog a --report reads. EXACT name first (factor, deposit and the
    passported-champion suffix), the newest T4_SIDELOT_<SYM>* only as a fallback:
    05.09 `--factor 1.5 --report` printed the x2 catalog, because the glob's
    last-sorted hit was `..._x2_d100000_p646fcc15`, not `..._x1.5_...`.

    МИР ИЗДЕРЖЕК ВЫБИРАЕТСЯ ЯВНО (T-335, 18.09): каталог платной руки несёт хвост _PAD,
    и запасной перебор по маске отсеивает чужой мир - иначе --report печатал бы платные
    карточки под видом бесплатных ровно тем же обходом, что и с множителем 05.09."""
    base = os.path.join(root, "run_catalog")
    tail = _pad_suffix(symbol, padded, profile) if padded else ""
    if factor is not None and deposit is not None:
        try:
            from champions import effective
            eff = effective(symbol)
            suffix = ("_p" + eff["run_id"]) if eff.get("passported") else ""
        except Exception:  # noqa: BLE001 - lists absent in a test tree
            suffix = ""
        for sfx in ((suffix, "") if suffix else ("",)):
            exact = os.path.join(base, "T4_SIDELOT_%s_x%g_d%d%s%s"
                                 % (symbol, factor, deposit, sfx, tail))
            if os.path.isdir(exact):
                return exact
    hits = [h for h in sorted(glob.glob(os.path.join(base, "T4_SIDELOT_%s*" % symbol)))
            if ("_PAD" in os.path.basename(h)) == bool(padded)]
    if hits:
        return hits[-1]
    # НЕНАЙДЕННОЕ ИМЯ НАЗЫВАЕТСЯ ПОЛНОСТЬЮ: в платном мире каталогов пока нет ни одного,
    # и короткое "T4_SIDELOT_<SYM>" в сообщении «карточек нет» указало бы не на ту клетку
    if factor is not None and deposit is not None:
        return os.path.join(base, "T4_SIDELOT_%s_x%g_d%d%s" % (symbol, factor, deposit, tail))
    return os.path.join(base, "T4_SIDELOT_%s%s" % (symbol, tail))


def report(symbol: str, factor=None, deposit=None, padded: bool = False,
           profile: str = "robo") -> None:
    cat = report_catalog(symbol, factor, deposit, padded=padded, profile=profile)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from edge_columns import edge_metrics, EDGE_HEADER, edge_cells, card_cycles   # noqa: E402
    rows = []
    cyc_of = {}
    for p in cardfile.card_paths(cat):
        try:
            card = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        m = (card.get("payload") or {}).get("metrics") or {}
        if m:
            name = cardfile.stem(p)        # a fixed-width slice turned control.json.gz into "control.js" (rv-drivers-2 A4)
            rows.append((name, m))
            cyc_of[name] = card_cycles(card)
    if not rows:
        print("карточек нет: %s" % cat)
        return
    # T-216: одна честная таблица - парный счёт в обеих крайностях среза,
    # разложение доход/пол (проценты только от положительной базы: CADJPY
    # 04.09 печатал "+191.9%" от минуса), сделки, возраст корзины, стоп-аут по
    # полу больше депозита (EURUSD 04.09: пол 69 768 при депозите 30 000 - это
    # смерть счёта, не "хуже"). Всё это теперь в verdict_table.render.
    from verdict_table import render           # noqa: E402
    dep = _deposit_of(cat)
    full = [(name, m, cyc_of.get(name, [])) for name, m in rows]
    # МИР ИЗДЕРЖЕК СТОИТ В ЗАГОЛОВКЕ (T-335): таблицу читают отдельно от команды,
    # которая её напечатала, а бесплатная лента подыгрывает оборотистой руке
    world = "ПЛАТНЫЙ (пад книги %s)" % profile if "_PAD" in os.path.basename(cat) \
        else "бесплатный (пад 0, как у карточки чемпиона)"
    print(render(full, DATE_TO, float(dep) if dep else float("inf"),
                 title="АСИММЕТРИЯ ЛОТА: %s, %s..%s, мир издержек %s"
                       % (symbol, DATE_FROM, DATE_TO, world)), end="")
    floors = [abs(m.get("equity_max_drawdown") or 0.0) or 1.0 for _, m in rows]
    if len(floors) >= 2 and max(floors) - min(floors) < 0.01 * max(floors):
        # одинаковый пол при разном лоте - он не отвечает на лот, значит мерится
        # не висяк (общий эпизод или обрыв окна); результат недействителен
        print("  ВНИМАНИЕ: пол одинаков у всех рук - он не отвечает на лот, значит "
              "мерится не висяк (общий эпизод или обрыв окна); результат недействителен")
    print()
    print("ЧИТАТЬ ТАК: предсказание до прогона - sell_x улучшает доход/пол (пол")
    print("падает сильнее дохода), buy_x ухудшает или не меняет. Если обе руки")
    print("двигают отношение одинаково - это 'меньше лота', а не асимметрия.")


PROXY_PREDICTION = {          # записано 04.09 ДО результатов свипов (прокси по карточке)
    "EURGBP": "buy", "EURUSD": "buy", "EURCHF": "buy", "GBPCHF": "sell",
}


def paired(padded: bool = False) -> None:
    """Один стол на все символы: какая сторона свободна и попал ли прокси.

    ВЕРДИКТ ПАРНЫЙ по символам, как велит стоящее правило; сводные проценты -
    справка. «Свободна» - сторона, чьё удвоение подняло доход при росте пола
    не более чем на 10 процентов. Прокси по карточке чемпиона записан ДО
    прогонов и здесь засчитывается как есть - иначе он история, а не замер.

    ОДИН СТОЛ - ОДИН МИР ИЗДЕРЖЕК (T-335, 18.09). Маска _x2_d* ловит и платные
    каталоги с хвостом _PAD, а смешать в одной таблице руку, платящую спред, с рукой,
    которая его не платит, - это ровно та подмена вопроса, которая 17.09 стоила 125
    заданий фермы. Поэтому мир выбирается флагом и печатается в шапке."""
    rows = []
    # ROWS ARE KEYED BY CATALOG, NOT BY SYMBOL (rv-drivers-2 A5): a symbol can have two
    # deposit catalogs (_x2_d30000 and _x2_d60000); a symbol-keyed dict let the last one
    # win and judged the first one's cards against the other's deposit. Each row carries
    # its own catalog and deposit.
    cats = [c for c in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T4_SIDELOT_*_x2_d*")))
            if ("_PAD" in os.path.basename(c)) == bool(padded)]
    n_of_sym: dict = {}
    for c in cats:
        s_ = os.path.basename(c).split("_")[2]
        n_of_sym[s_] = n_of_sym.get(s_, 0) + 1
    for cat in cats:
        sym = os.path.basename(cat).split("_")[2]
        dep = _deposit_of(cat)
        label = sym if n_of_sym[sym] == 1 else "%s@d%s" % (sym, dep)
        m = {}
        for p in cardfile.card_paths(cat):
            try:
                card = cardfile.read_json(p)
            except (OSError, ValueError):
                continue
            mm = (card.get("payload") or {}).get("metrics") or {}
            if mm:
                m[cardfile.stem(p)] = (
                    mm.get("net_profit_liquidation") or mm.get("net_profit") or 0.0,
                    abs(mm.get("equity_max_drawdown") or 0.0) or 1.0)
        if "control" not in m:
            rows.append((label, None, {}, dep))
            continue
        c_inc, c_fl = m["control"]
        verdict = {}
        for arm, side in (("sell_x2", "sell"), ("buy_x2", "buy")):
            if arm in m and c_inc > 0:
                inc, fl = m[arm]
                verdict[side] = (100.0 * (inc / c_inc - 1), 100.0 * (fl / c_fl - 1))
        rows.append((label, (c_inc, c_fl), verdict, dep))
    print("СВОБОДНАЯ СТОРОНА ПО СИМВОЛАМ (удвоение при депозите 30 000, полное окно), "
          "мир издержек %s" % ("ПЛАТНЫЙ (пад книги)" if padded else "бесплатный (пад 0)"))
    print("%-8s %10s %10s   %-22s %-22s %-9s %s"
          % ("символ", "контр.дох", "контр.пол", "sell x2 дох/пол", "buy x2 дох/пол", "свободна", "прокси"))
    hit = tot = free_n = 0
    for sym, base, v, dep in rows:
        if base is None or not v:
            print("%-8s %10s %10s   %-22s %-22s %-9s %s" % (sym, "-", "-", "считается", "", "", ""))
            continue
        cells = {}
        free = []
        for side in ("sell", "buy"):
            if side in v:
                di, df = v[side]
                # стоп-аут (пол больше депозита) - не процент, а смерть счёта
                fl_abs = base[1] * (1 + df / 100.0)
                if dep and fl_abs > dep:
                    cells[side] = "СТОП-АУТ (пол %.0f)" % fl_abs
                else:
                    cells[side] = "%+6.1f%% / %+6.1f%%" % (di, df)
                    if di > 0 and df <= 10.0:
                        free.append(side)
            else:
                cells[side] = "считается"
        fr = ",".join(free) if free else "нет"
        pred = PROXY_PREDICTION.get(sym.split("@")[0])
        if free and pred:
            tot += 1
            hit += int(pred in free)
        if free and len(v) == 2:
            free_n += 1          # считаем только среди досчитанных до обеих рук
        print("%-8s %10.0f %10.0f   %-22s %-22s %-9s %s"
              % (sym, base[0], base[1], cells["sell"], cells["buy"], fr,
                 ("прокси %s: %s" % (pred, "попал" if pred in free else "МИМО")) if pred and free else ""))
    done = sum(1 for _s, b, v, _d in rows if b and len(v) == 2)
    print()
    print("ПАРНО: свободная сторона есть у %d символов из %d досчитанных до обеих рук; "
          "прокси попал %d из %d (где уже видна хоть одна рука)" % (free_n, done, hit, tot))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paired", action="store_true", help="сводный стол по всем символам")
    ap.add_argument("--symbol", default="CADJPY")
    ap.add_argument("--factor", type=float, default=0.5,
                    help="множитель лота; 2.0 удваивает и НИКОГДА не вырождает лот в ноль")
    ap.add_argument("--deposit", type=int, default=DEPOSIT,
                    help="эталонный депозит; три пола исключают стоп-аут как артефакт")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить чемпиона без паспорта; результат помечается как замер на номинальном")
    ap.add_argument("--padded", action="store_true",
                    help="T-335: положить пад книги во ВСЕ руки - платный мир издержек, "
                         "отдельный каталог с хвостом _PAD")
    ap.add_argument("--profile", default="robo", help="книга, чей пад кладётся при --padded")
    a = ap.parse_args()
    if a.paired:
        paired(a.padded)
        return 0
    if a.report:
        report(a.symbol, a.factor, a.deposit, padded=a.padded, profile=a.profile)
        return 0
    # АТОМАРНЫЙ ЗАМОК НА СИМВОЛ: сторожа, ждущие флаг предыдущей цепочки,
    # неотличимы в списке процессов от своих оболочек, а два диспетчера по
    # одному символу - это обрыв канала (T-210). mkdir атомарен: первый
    # берёт замок, остальные выходят. Висящий замок - след упавшего свипа.
    j = jobs_for(a.symbol, a.factor, a.padded, a.profile)   # passport gate fires here, BEFORE the lock
    lock = os.path.join(ROOT, "logs", "side_lot_%s.lock" % a.symbol)
    try:
        os.makedirs(lock)
    except FileExistsError:
        print("[side_lot] замок %s занят - другой экземпляр уже идёт, выхожу" % lock, flush=True)
        return 0
    # a PASSPORTED champion (T215 list) gets its own catalog, suffixed by its
    # run_id - the T187 catalogs of the nominal champions stay intact and the
    # resumable-by-key rule cannot mistake one champion's arms for another's
    from champions import effective
    _eff = effective(a.symbol)
    _suffix = ("_p" + _eff["run_id"]) if _eff.get("passported") else ""
    # ПЛАТНЫЙ МИР - В СВОЙ КАТАЛОГ (T-335): двадцать семь уже посчитанных клеток
    # бесплатные, и подложить к ним платную карточку значит смешать два мира в одной
    # таблице судьи - ровно та подмена вопроса, что стоила 125 заданий фермы 17.09
    _suffix += _pad_suffix(a.symbol, a.padded, a.profile)
    cat = os.path.join(ROOT, "run_catalog", "T4_SIDELOT_%s_x%g_d%d%s" % (a.symbol, a.factor, a.deposit, _suffix))
    print("[side_lot] %d рук, депозит %d -> %s" % (len(j), a.deposit, cat), flush=True)
    try:
        # local_cap=0 - МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН, и это НЕ то же самое, что стоящий рядом
        # allow_local_fallback=False. Тот ключ про случай, когда фермы НЕТ вовсе; местный
        # полк считается РАНЬШЕ ветки фоллбэка - вызовом _size_local_workers по СВОБОДНОЙ
        # памяти, и каждый клиент считает его за себя, не видя соседей. Цена измерена
        # дважды: 17.09 пять одновременных подач дали 16 воркеров на 37 ГБ, и шедший рядом
        # годовой прогон получил 11 процессорных минут за 40 календарных - был задушен
        # вчетверо; 18.09 то же повторилось на ОДНОЙ подаче (семь воркеров при потолке
        # четыре, рядом с воротами детерминизма, снимали руками). Здесь полк не нужен по
        # существу: свип меряет РЫЧАГ (асимметричный лот), а не машину, и его руки - это
        # четырёхлетние ноги, место которым на ферме; машина оператора берёт 2-4 ядра и не
        # для этого. Это T-333.
        res, fail = dispatch_configs(
            "side_lot", j, a.symbol, DATE_FROM, DATE_TO, _flags(a.deposit), cat,
            mem_per_worker_mb=mem_per_worker_for(a.symbol, DATE_FROM, DATE_TO),
            local_per_worker_gb=3.0,
            job_timeout=10800, allow_local_fallback=False, local_cap=0)
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass
    return study_exit("side_lot", res, fail)


if __name__ == "__main__":
    sys.exit(main())
