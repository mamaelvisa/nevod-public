# -*- coding: utf-8 -*-
"""T-253: what the chain really pays for - carrying baskets, or CHANGING the config
under them.

THE SETUP. Three histories over the SAME ten quarterly OOS windows of one campaign,
one leg, one deposit:

  (A) ПЕРЕОТБОР  - the walk-forward chain: every fold picks a champion on its own IS
      window (by param_hash the SAME config is picked at about 40% of the boundaries). THREE
      accountings of it are printed, because the stored rows support no exact one in the
      *_CARRY campaign (T-520; dw-06 F02, second half). A champion there inherits only its OWN
      earlier leg (walk_forward._carry_leg: a config first appearing in fold N+1 starts FLAT),
      never the baskets a DIFFERENT previous champion left open - where the champion stays,
      the baskets are carried on; where it switches, they are abandoned (and a switching
      champion that ran earlier in the top list inherits that phantom leg).
        A carry-liq  = sum of oos_net_liq per fold (the column published until 02.10): prices a
                       carried basket twice - a LOWER bound at the boundaries where the champion stays;
        A carry-net  = oos_net of every fold but the last plus oos_net_liq of the last
                       (t221.chain_value, the dw-06 F02 fix): never prices the baskets a
                       SWITCHING champion abandons - an UPPER bound (column "A carry");
        A flat       = the same fold champions run from a FLAT start and liquidated at the end
                       of the fold (the base campaign of *_CARRY): exact where the champion
                       switches; where it stays it liquidates what the chain would carry and
                       restarts flat - a different path (column "A плоск").
      The two readings that do not double count (A flat, A carry) span the plausible value of
      the chain; a verdict against B is printed only where B lies OUTSIDE that span.
  (B) ЗАМОРОЖЕННАЯ - one config (the passported champion) trades all ten windows in
      a single continuous run: it inherits only its OWN baskets. Income of a window
      is the change of account value, so the open baskets are valued at both ends.
  (C) ХОЛОДНЫЕ   - the same one config launched fresh at the start of every window,
      inheriting nothing.

(B) minus (C) is the price of inheriting YOUR OWN baskets (T-252 п.2 said it is a
gain, not a penalty). (A) minus (B) is what re-selection costs on top of it. If (A)
is far below (B) while (B) is at least (C), then the chain does not pay for
inheritance - it pays for a new champion trading on a ladder built by another
geometry, and the fix is either to forbid re-selection inside a chain or to close
the previous champion's baskets at the fold boundary.

    python -X utf8 scripts/t253_chain_reselect.py --symbol AUDCAD
    python -X utf8 scripts/t253_chain_reselect.py --self-test
"""
# pad:ok - ВСЕ ТРИ РУКИ ЖИВУТ В ОДНОМ МИРЕ ИЗДЕРЖЕК, и профильная карточка в сравнении
# не участвует ни разу. Проверено по источникам 18.09, а не по памяти:
#   (A) переотбор - oos_rows кампании T58_<символ>[_CARRY]; конфиги паспортной кампании
#       несут spread_pad_pips 0.0 по построению (проверено на карточках fold*_IS пяти
#       ног: AUDCAD, EURUSD, NZDUSD, USDCAD, GBPUSD - у всех ровно 0.0);
#   (B) и (C) - карточки run_catalog/T252_COLD_<символ>/cold_* и frozen_*, собранные из
#       конфига паспортного чемпиона, а у чемпионов всех шести ног пад тоже 0.0
#       (AUDCAD, EURUSD, NZDUSD, USDCAD, GBPUSD, EURCAD), и подаются они набором флагов
#       ниже, где про спред нет ни слова.
# Значит разность A-B-C - это цена ПЕРЕОТБОРА и НАСЛЕДОВАНИЯ, а не цена ленты: пад,
# будь он положен, лёг бы на все три руки одинаковой дорогой. Профильную ленту сюда
# нельзя положить и по другой причине: рука (A) взята из уже посчитанной кампании, её
# перепрогон с падом - это вся цепь заново, десять фолдов на ногу.
# КАТАЛОГ БЕСПЛАТНОГО МИРА ЗДЕСЬ НАЗВАН ЯВНО. С 18.09 у t252_warm_cold платные холодные
# карточки лежат ОТДЕЛЬНО (T252_COLD_<символ>_PAD0p30), а T252_COLD_<символ> остаётся
# бесплатным миром; этот драйвер читает и пишет ТОЛЬКО бесплатный каталог, поэтому
# докладка платных карточек не смешается с рукой (A) молча.
# ГРАНИЦА КОРПУСА: вывод про цену переотбора получен на лабораторной ленте. Пад - не
# пропорциональный налог, а ДРУГОЙ ПУТЬ (часть колен не открывается вовсе, T-335.2:
# от -2.0% до +8.1% дохода на пяти ногах), поэтому ВЕЛИЧИНУ разрыва отсюда в платный
# мир переносить нельзя; узнать её можно только перепрогоном всей цепи.
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# ONE chain-sum rule for the project (dw-06, rv-drivers-4 F02): column A used to
# be a plain sum of oos_net_liq per fold, which prices a basket hanging over a
# fold boundary twice (t221: -80 true, t253: -180 on the same wf_state).
from t221_carry_judge import chain_value  # noqa: E402


def reselect_rows(campaign: str, root: str = ROOT) -> list:
    """(A): по фолду - окно, чемпион и его OOS net_liq на цепи."""
    p = os.path.join(root, "run_catalog", campaign, "wf_state.json")
    st = json.load(io.open(p, encoding="utf-8"))
    out = []
    folds = sorted((st.get("folds") or {}).items(), key=lambda kv: int(kv[0][4:]))
    for n_fold, (key, f) in enumerate(folds):
        rows = f.get("oos_rows") or []
        # ЧЕМПИОН ФОЛДА - ПЕРВЫЙ ПО IS, а не лучший по факту OOS. Брать лучший из
        # топ-5 задним числом значит мерить не процедуру, а ясновидение: 08.09 этот
        # прибор так и считал, и сторона «переотбор» выходила завышенной.
        top = (f.get("is_top") or [])
        want = str((top[0] or {}).get("run_id") or "")[:8] if top else ""
        pick = None
        for r in rows:
            if r.get("error") or r.get("oos_net_liq") is None:
                continue
            if want and str(r.get("run_id") or "")[:8] == want:
                pick = r
                break
        out.append({"fold": key, "oos": f.get("oos"),
                    "run_id": (pick or {}).get("run_id") or (want or None),
                    "net_liq": float(pick["oos_net_liq"]) if pick else None,
                    # the fold's share of the chain sum (t221 rule): oos_net,
                    # and oos_net_liq on the last fold of the chain
                    "chain": (chain_value(pick, n_fold == len(folds) - 1)
                              if pick else None)})
    return out


def flat_rows(campaign: str, root: str = ROOT) -> list:
    """(A flat): the same fold champions run from a FLAT start and liquidated at the end of the fold - the BASE campaign of a *_CARRY one (run_frozen strips the suffix the same way). A flat start
    inherits nothing, so oos_net_liq of a fold is exactly its liquidation value and the sum over folds double-counts nothing. [] when there is no base campaign."""
    base = campaign[:-6] if campaign.endswith("_CARRY") else campaign
    if base == campaign:
        return []
    try:
        rows = reselect_rows(base) if root == ROOT else reselect_rows(base, root)      # the one-argument call keeps a patched reader (tests) working
        return [{"fold": r["fold"], "oos": r["oos"], "run_id": r["run_id"], "net_liq": r["net_liq"]} for r in rows]
    except (OSError, ValueError):
        return []


def champion_hashes(campaign: str, root: str = ROOT) -> dict:
    """{fold: param_hash of the fold's champion} - the CONFIG identity (walk_forward: the identity of a config is the param_hash of its card, not the run_id, which differs by fold for the
    same config). None where the card is not found."""
    from python_bridge.catalog import cardfile
    p = os.path.join(root, "run_catalog", campaign, "wf_state.json")
    st = json.load(io.open(p, encoding="utf-8"))
    out = {}
    for key, f in (st.get("folds") or {}).items():
        top = (f.get("is_top") or [])
        rid = str((top[0] or {}).get("run_id") or "")[:8] if top else ""
        h = None
        base = campaign[:-6] if campaign.endswith("_CARRY") else campaign
        for cat in (f.get("catalog") or "", os.path.join(root, "run_catalog", base, "%s_IS" % key)):
            hits = glob.glob(os.path.join(cat, "*%s*" % rid)) if (rid and cat) else []
            if hits:
                try:
                    h = cardfile.read_json(hits[0]).get("param_hash")
                except (OSError, ValueError):
                    h = None
                break
        out[key] = h
    return out


def same_champion_boundaries(hashes: dict) -> list:
    """The folds N whose champion is ALSO the champion of fold N+1 (same param_hash): there the chain carries the baskets on, there is no abandoning at the boundary."""
    keys = sorted(hashes, key=lambda k: int(k[4:]))
    return [a for a, b in zip(keys, keys[1:]) if hashes.get(a) and hashes.get(a) == hashes.get(b)]


def stay_counts(campaign: str, rows_a: list):
    """(boundaries between folds that have a chain row where the champion is the same config, boundaries) or None when the cards cannot be read."""
    try:
        h = champion_hashes(campaign)
    except (OSError, ValueError, KeyError):
        return None
    keys = sorted((r["fold"] for r in rows_a if r.get("net_liq") is not None), key=lambda k: int(k[4:]))
    same = sum(1 for x, y in zip(keys, keys[1:]) if h.get(x) and h.get(x) == h.get(y))
    return same, max(len(keys) - 1, 0)


def interval_verdict(b: float, a_flat: float, a_carry: float) -> str:
    """B against the INTERVAL the two chain accountings span: a verdict only where the interval does not contain B."""
    lo, hi = min(a_flat, a_carry), max(a_flat, a_carry)
    if b > hi:
        return "B лучше"
    if b < lo:
        return "A лучше"
    return "неопределённо"


def frozen_rows(symbol: str, windows: list, root: str = ROOT, name: str = "cold_202312") -> list:
    """(B): срезы ОДНОГО непрерывного прогона по тем же окнам."""
    from t252_window_shift import load_card, window_stats
    hits = [p for ext in (".json", ".json.gz")
            for p in glob.glob(os.path.join(root, "run_catalog", "T252_COLD_%s" % symbol.upper(), name + ext))]
    if not hits:
        return []
    card = load_card(hits[0])
    out = []
    for w in windows:
        a = w["oos"][0]
        idx = [i for i, m in enumerate(card["months"]) if m["from"][:7] == a[:7]]
        st = window_stats(card, idx[0], 3) if idx else {}
        out.append({"fold": w["fold"], "oos": w["oos"],
                    "income": st.get("income"), "floor": st.get("floor_float")})
    return out


def cold_rows(symbol: str, windows: list, root: str = ROOT) -> list:
    """(C): отдельный прогон на каждое окно, с плоского старта."""
    from t252_window_shift import load_card, window_stats
    out = []
    for w in windows:
        a = w["oos"][0]
        nm = "cold_%s" % a.replace("-", "")[:6]
        hits = [p for ext in (".json", ".json.gz")
                for p in glob.glob(os.path.join(root, "run_catalog", "T252_COLD_%s" % symbol.upper(), nm + ext))]
        st = {}
        if hits:
            card = load_card(hits[0])
            if card["months"]:
                st = window_stats(card, 0, min(3, len(card["months"])))
        out.append({"fold": w["fold"], "oos": w["oos"],
                    "income": st.get("income"), "floor": st.get("floor_float")})
    return out


#: непрерывный прогон по всем окнам OOS: границы берутся из самой цепи
def run_frozen(symbol: str, campaign: str, fold: str = "fold0", rank: int = 1,
               deposit: int = 10000, remote_max_workers: int = 4) -> int:
    """Заморозить ФОЛДОВОГО чемпиона и провести его сквозь все окна OOS.

    ЗАЧЕМ ОТДЕЛЬНО ОТ ПАСПОРТНОГО: сравнение «переотбор против замороженного
    паспортного» мешает два отличия - смену конфига каждый фолд И то, что
    паспортный чемпион отобран на четырёх годах, а фолдовый на восемнадцати
    месяцах. Заморозив ФОЛДОВОГО, отличие остаётся одно."""
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    from t252_rank_stability import pick_configs
    base = campaign[:-6] if campaign.endswith("_CARRY") else campaign
    jobs = pick_configs(symbol, base, folds=(fold,), per_fold=rank)
    if not jobs:
        print("[t253] не нашёл конфиг %s#%d в %s" % (fold, rank, base))
        return 2
    name, cfg = sorted(jobs)[rank - 1], None
    cfg = jobs[name]
    rows = reselect_rows(campaign)
    date_from, date_to = rows[0]["oos"][0], rows[-1]["oos"][1]
    cat = os.path.join(ROOT, "run_catalog", "T252_COLD_%s" % symbol.upper())
    os.makedirs(cat, exist_ok=True)
    out_name = "frozen_%s" % name
    if any(os.path.exists(os.path.join(cat, out_name + e)) for e in (".json", ".json.gz")):
        print("[t253] %s уже посчитан" % out_name)
        return 0
    flags = ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
             "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500", "--stop-out-level-percent", "50",
             "--reference-deposit", str(deposit), "--grace-period-days", "21"]
    print("[t253] заморожен %s: %s..%s -> %s" % (name, date_from, date_to, out_name), flush=True)
    # local_cap=0 - МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН, и это НЕ то же самое, что стоящий рядом
    # allow_local_fallback=False. Тот ключ про случай, когда фермы НЕТ; местный полк
    # считается РАНЬШЕ ветки фоллбэка, по СВОБОДНОЙ памяти, и каждый клиент считает его
    # за себя, не видя соседей. 17.09 пять одновременных подач так дали 16 воркеров на
    # 37 ГБ, и годовой прогон рядом получил 11 процессорных минут за 40 календарных -
    # был задушен вчетверо; 18.09 то же повторилось на ОДНОЙ подаче: семь воркеров при
    # потолке четыре, рядом с идущими воротами детерминизма, и снимать их пришлось
    # руками. Это T-333, и выключается это только здесь.
    # ПОЧЕМУ ИМЕННО НОЛЬ, А НЕ ЧИСЛО. Исключение законно там, где драйвер МЕРИТ саму
    # машину или саму ферму и потому обязан считать локально. Здесь измеряется цена
    # ПЕРЕОТБОРА внутри цепи - величина из карточек прогона, к железу безразличная, - а
    # задание отсюда уходит ровно одно и тяжёлое: один конфиг сквозь десять кварталов
    # OOS. Такому место на ферме; машина оператора берёт 2-4 ядра и не для этого.
    res, fail = dispatch_configs("t253_frozen", {out_name: cfg}, symbol.upper(), date_from, date_to,
                                 flags, cat,
                                 mem_per_worker_mb=mem_per_worker_for(symbol.upper(), date_from, date_to),
                                 remote_max_workers=remote_max_workers, local_per_worker_gb=3.0,
                                 job_timeout=10800, allow_local_fallback=False,
                                 local_cap=0)
    return study_exit("t253_frozen", res, fail)


def merge(a_rows: list, b_rows: list, c_rows: list, f_rows: list = None) -> list:
    b = {r["fold"]: r for r in b_rows}
    c = {r["fold"]: r for r in c_rows}
    f = {r["fold"]: r for r in (f_rows or [])}
    out = []
    for r in a_rows:
        # column A is the chain share when reselect_rows built the row; rows
        # assembled by hand (self-tests) carry only net_liq
        a_val = r["chain"] if "chain" in r else r.get("net_liq")
        out.append({"fold": r["fold"], "oos": r["oos"], "run_id": r.get("run_id"),
                    "a": a_val, "al": r.get("net_liq"),                   # al: the sum of oos_net_liq per fold, the column as published until 02.10 (a LOWER bound)
                    # A flat only on the folds where the carry champion row exists, so all the A columns and B are summed over the SAME folds
                    "af": ((f.get(r["fold"]) or {}).get("net_liq") if a_val is not None else None),
                    "b": (b.get(r["fold"]) or {}).get("income"),
                    "c": (c.get(r["fold"]) or {}).get("income")})
    return out


def tally(rows: list) -> dict:
    def s(key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return sum(vals) if vals else None
    paired = [r for r in rows if r.get("a") is not None and r.get("b") is not None]
    b_wins = sum(1 for r in paired if r["b"] > r["a"])
    pc = [r for r in rows if r.get("b") is not None and r.get("c") is not None]
    bc_wins = sum(1 for r in pc if r["b"] > r["c"])
    # B-A and B-C are PAIRED: summed over the folds where BOTH columns exist. sum_a/sum_b/sum_c stay as
    # per-column sums over each column's own folds, which are not comparable with one another when a
    # column has a hole (rv-drivers-4 F01, 30.09.2026: AUDCAD printed B-A 3997 where the paired value is 3707).
    pf = [r for r in rows if r.get("af") is not None and r.get("b") is not None]
    return {"sum_a": s("a"), "sum_b": s("b"), "sum_c": s("c"), "sum_af": s("af"), "sum_al": s("al"),
            "sum_a_ab": sum(r["a"] for r in paired), "sum_b_ab": sum(r["b"] for r in paired),
            "sum_b_bc": sum(r["b"] for r in pc), "sum_c_bc": sum(r["c"] for r in pc),
            "d_ba": sum(r["b"] - r["a"] for r in paired), "d_bc": sum(r["b"] - r["c"] for r in pc),
            "n_ab": len(paired), "b_beats_a": b_wins,
            "n_bc": len(pc), "b_beats_c": bc_wins,
            "sum_af_ab": sum(r["af"] for r in pf), "sum_b_af": sum(r["b"] for r in pf),
            "d_baf": sum(r["b"] - r["af"] for r in pf), "n_abf": len(pf),
            "b_beats_af": sum(1 for r in pf if r["b"] > r["af"])}


def _origin(source: str) -> str:
    """The origin line of a report (T-520): which reading of the chain column and of the closed hour produced it - a reprint under another reading must not pass for the original."""
    import provenance
    return provenance.stamp(profile="карточки цепи T58/T40A и срезы T252_COLD",
                            units={"колонка A carry": "oos_net всех фолдов кроме последнего плюс oos_net_liq последнего (t221.chain_value, dw-06 F02): не оценивает висяки покинутого чемпиона, сдвиг вверх на сменах",
                                   "колонка A плоск": "те же фолдовые чемпионы с плоского старта, ликвидация в конце фолда (база кампании без CARRY): точна на сменах чемпиона, там где он остаётся - другой путь (ликвидирует то, что цепь несла бы)",
                                   "вердикт": "только там, где B вне отрезка между A плоск и A carry; прежний столбец (сумма oos_net_liq) оценивал носимую корзину дважды",
                                   "срезы B и C": "floating_close, закрытый час несёт последнее живое значение (T-525)"},
                            window="десять кварталов OOS", source=source)


def render(symbol: str, campaign: str, rows: list, t: dict, card: str = "", stay: tuple = None) -> str:
    """stay = (boundaries where the champion is the same config, boundaries), when known."""
    L = ["ЦЕПЬ: ЧТО ИМЕННО СТОИТ ДЕНЕГ (T-253): %s, кампания %s, десять кварталов OOS" % (symbol, campaign),
         _origin("scripts/t253_chain_reselect.py --symbol %s --frozen-card %s" % (symbol, card or "cold_202312")),
         "(A) переотбор чемпиона каждый фолд: carry - цепь с наследованием СВОИХ корзин (на сменах чемпиона не оценивает покинутые), плоск - каждый фолд с плоского старта (точно на сменах, на остановках другой путь) | (B) один конфиг сквозь все окна | (C) он же с плоского старта",
         "",
         "%-7s %-24s %10s %10s %10s %10s %10s %10s %10s" % ("фолд", "окно", "A carry", "A плоск", "B заморож", "C холодн", "B-A carry", "B-A плоск", "B-C")]
    for r in rows:
        f = lambda v: ("%10.0f" % v) if v is not None else "%10s" % "-"      # noqa: E731
        d_ba = (r["b"] - r["a"]) if (r["b"] is not None and r["a"] is not None) else None
        d_baf = (r["b"] - r["af"]) if (r["b"] is not None and r.get("af") is not None) else None
        d_bc = (r["b"] - r["c"]) if (r["b"] is not None and r["c"] is not None) else None
        L.append("%-7s %-24s %s %s %s %s %s %s %s" % (
            r["fold"], "%s..%s" % tuple(r["oos"]), f(r["a"]), f(r.get("af")), f(r["b"]), f(r["c"]), f(d_ba), f(d_baf), f(d_bc)))
    L.append("")
    L.append("СУММЫ КАЖДОГО СТОЛБЦА ПО ЕГО СОБСТВЕННЫМ ФОЛДАМ (друг с другом не сопоставимы, если где-то дыра): "
             "A carry %s, A плоск %s, B (заморожен) %s, C (холодные старты) %s; A carry-liq (прежний столбец, сумма oos_net_liq по фолдам, носимая корзина оценена дважды) %s"
             % tuple(("%.0f" % t[k]) if t.get(k) is not None else "-" for k in ("sum_a", "sum_af", "sum_b", "sum_c", "sum_al")))
    if stay:
        L.append("СТЫКОВ, ГДЕ ЧЕМПИОН ТОТ ЖЕ КОНФИГ (param_hash): %d из %d - там цепь несёт корзины, A плоск их ликвидирует; на остальных стыках чемпион сменился - там A плоск точна, A carry покинутые не оценивает" % stay)
    if t["n_abf"]:
        v = interval_verdict(t["sum_b_af"], t["sum_af_ab"], t["sum_a_ab"])
        L.append("ВЕРДИКТ ПО ОТРЕЗКУ A [плоск %.0f .. carry %.0f] против B %.0f на тех же %d фолдах: %s" % (min(t["sum_af_ab"], t["sum_a_ab"]), max(t["sum_af_ab"], t["sum_a_ab"]), t["sum_b_af"], t["n_abf"], v))
    if t["n_abf"]:
        L.append("ПАРНО по фолдам: B лучше A плоского в %d из %d, сумма B-A плоского по этим %d фолдам %+.0f (A плоск %.0f, B %.0f)"
                 % (t["b_beats_af"], t["n_abf"], t["n_abf"], t["d_baf"], t["sum_af_ab"], t["sum_b_af"]))
    if t["n_ab"]:
        L.append("ПАРНО по фолдам: B лучше A carry в %d из %d, сумма B-A carry по этим %d фолдам %+.0f"
                 % (t["b_beats_a"], t["n_ab"], t["n_ab"], t["d_ba"]))
    if t["n_bc"]:
        L.append("ПАРНО по фолдам: B лучше C в %d из %d, сумма B-C по этим %d фолдам %+.0f (цена наследования СВОИХ корзин)"
                 % (t["b_beats_c"], t["n_bc"], t["n_bc"], t["d_bc"]))
    L.append("")
    L.append("ЧИТАТЬ ТАК: точного счёта цепи по сохранённым строкам нет. A плоск - переотбор с закрытием всего на границе фолда (точна на сменах чемпиона),")
    L.append("A carry - цепь с наследованием (на сменах не оценивает покинутые висяки), прежняя сумма liq по фолдам оценивала носимую корзину дважды.")
    L.append("Вердикт против B - только там, где B вне отрезка между A плоск и A carry. Разрыв B против C - цена наследования своих же корзин. Если первый велик, а второй неотрицателен, лечить надо переотбор:")
    L.append("либо не менять конфиг внутри цепи, либо закрывать корзины прежнего чемпиона на границе фолда.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # сторона A обязана брать ПЕРВОГО ПО IS, а не лучшего по факту
    st = {"folds": {"fold0": {"oos": ["2024-01-01", "2024-04-01"],
                              "is_top": [{"run_id": "aaa11111", "is_recf": 2.0}, {"run_id": "bbb22222"}],
                              "oos_rows": [{"run_id": "bbb22222", "oos_net_liq": 900.0},
                                           {"run_id": "aaa11111", "oos_net_liq": -100.0}]}}}
    import tempfile, os as _os
    d = tempfile.mkdtemp(prefix="t253_"); _os.makedirs(_os.path.join(d, "run_catalog", "C"), exist_ok=True)
    io.open(_os.path.join(d, "run_catalog", "C", "wf_state.json"), "w", encoding="utf-8").write(json.dumps(st))
    got = reselect_rows("C", root=d)
    assert got[0]["run_id"] == "aaa11111" and got[0]["net_liq"] == -100.0, got
    a = [{"fold": "fold0", "oos": ["2024-01-01", "2024-04-01"], "run_id": "x", "net_liq": -100.0},
         {"fold": "fold1", "oos": ["2024-04-01", "2024-07-01"], "run_id": "y", "net_liq": 50.0}]
    b = [{"fold": "fold0", "oos": a[0]["oos"], "income": 200.0, "floor": 10.0},
         {"fold": "fold1", "oos": a[1]["oos"], "income": 60.0, "floor": 10.0}]
    c = [{"fold": "fold0", "oos": a[0]["oos"], "income": 150.0, "floor": 10.0},
         {"fold": "fold1", "oos": a[1]["oos"], "income": 80.0, "floor": 10.0}]
    rows = merge(a, b, c)
    t = tally(rows)
    assert t["sum_a"] == -50.0 and t["sum_b"] == 260.0 and t["sum_c"] == 230.0
    assert t["b_beats_a"] == 2 and t["n_ab"] == 2
    assert t["b_beats_c"] == 1 and t["n_bc"] == 2
    txt = render("TEST", "T58_TEST", rows, t)
    assert "B лучше A carry в 2 из 2" in txt and "B лучше C в 1 из 2" in txt
    rows2 = merge(a, [], [])
    assert tally(rows2)["n_ab"] == 0 and "-" in render("TEST", "T", rows2, tally(rows2))
    # A flat (T-520): the BASE campaign of a *_CARRY one, read on the folds where the carry champion row exists; a campaign without the suffix has no flat twin
    _os.makedirs(_os.path.join(d, "run_catalog", "C_CARRY"), exist_ok=True)
    io.open(_os.path.join(d, "run_catalog", "C_CARRY", "wf_state.json"), "w", encoding="utf-8").write(json.dumps(st))
    flat_state = json.loads(json.dumps(st))
    flat_state["folds"]["fold0"]["oos_rows"] = [{"run_id": "aaa11111", "oos_net_liq": -40.0}]
    io.open(_os.path.join(d, "run_catalog", "C", "wf_state.json"), "w", encoding="utf-8").write(json.dumps(flat_state))
    assert [r["net_liq"] for r in flat_rows("C_CARRY", root=d)] == [-40.0], flat_rows("C_CARRY", root=d)
    assert flat_rows("C", root=d) == [] and flat_rows("NOPE_CARRY", root=d) == []
    af = merge(a, b, c, [{"fold": "fold0", "net_liq": -40.0}, {"fold": "fold1", "net_liq": 10.0}])
    tf = tally(af)
    assert tf["sum_af_ab"] == -30.0 and tf["d_baf"] == 290.0 and tf["b_beats_af"] == 2 and tf["n_abf"] == 2, tf
    assert "B лучше A плоского в 2 из 2" in render("TEST", "T58_TEST", af, tf) and tf["sum_al"] == -50.0
    print("самопроверка t253_chain_reselect: OK")
    return 0


#: ноги, у которых есть и цепь, и непрерывный прогон паспортного чемпиона
LEGS = (("AUDCAD", "T58_AUDCAD_CARRY"), ("EURUSD", "T58_EURUSD_CARRY"),
        ("NZDUSD", "T58_NZDUSD_CARRY"), ("USDCAD", "T58_USDCAD_CARRY"),
        ("GBPUSD", "T58_GBPUSD_CARRY"), ("EURCAD", "T40A_EURCAD_CARRY"))


def summary(legs=LEGS) -> str:
    """Одна строка на ногу: цепь с переотбором против замороженного паспортного
    чемпиона на ТЕХ ЖЕ окнах. Это уже не методический вопрос, а выбор того, что
    торговать: если заморозка бьёт цепь везде, переотбор в цепи надо выключать."""
    L = ["ЦЕПЬ С ПЕРЕОТБОРОМ ПРОТИВ ЗАМОРОЖЕННОГО ПАСПОРТНОГО ЧЕМПИОНА (T-253), десять кварталов OOS",
         _origin("scripts/t253_chain_reselect.py --summary"),
         "",
         "%-8s %-22s %10s %10s %10s %10s %10s %11s %8s %-14s" % ("нога", "кампания", "A carry", "A плоск", "B заморожен", "B-A carry", "B-A плоск", "A carry-liq", "стыков", "вердикт по отрезку")]
    tot_a = tot_af = tot_b = tot_al = 0.0
    verdicts = {}
    for sym, camp in legs:
        try:
            rows_a = reselect_rows(camp)
        except (OSError, ValueError):
            L.append("%-8s %-22s %12s" % (sym, camp, "цепи нет"))
            continue
        rows_b = frozen_rows(sym, rows_a)
        if not rows_b:
            L.append("%-8s %-22s %12s %12s" % (sym, camp, "-", "прогона нет"))
            continue
        t = tally(merge(rows_a, rows_b, [], flat_rows(camp)))
        if t["sum_a"] is None or t["sum_b"] is None:
            L.append("%-8s %-22s %12s" % (sym, camp, "неполно"))
            continue
        tot_a += t["sum_a_ab"]
        tot_af += t["sum_af_ab"]
        tot_b += t["sum_b_ab"]
        tot_al += t["sum_al"] or 0.0
        stay = stay_counts(camp, rows_a)
        word = interval_verdict(t["sum_b_af"], t["sum_af_ab"], t["sum_a_ab"]) if t["n_abf"] else "-"
        verdicts[word] = verdicts.get(word, 0) + 1
        L.append("%-8s %-22s %10.0f %10.0f %10.0f %10.0f %10.0f %11.0f %8s %-14s"
                 % (sym, camp, t["sum_a_ab"], t["sum_af_ab"], t["sum_b_ab"], t["d_ba"], t["d_baf"], t["sum_al"] or 0.0,
                    ("%d из %d" % stay) if stay else "-", word))
    L.append("")
    L.append("ИТОГО по ногам: A carry %.0f, A плоск %.0f, заморозка %.0f, A carry-liq %.0f; B-A плоск %.0f, B-A carry %.0f"
             % (tot_a, tot_af, tot_b, tot_al, tot_b - tot_af, tot_b - tot_a))
    L.append("ВЕРДИКТЫ ПО ОТРЕЗКУ: " + ", ".join("%s - %d" % (k, v) for k, v in sorted(verdicts.items())))
    L.append("ЧИТАТЬ ТАК: одинаковые окна, одинаковый депозит, отличие одно - меняем ли конфиг каждый квартал. Точного счёта цепи по сохранённым строкам нет: A плоск -")
    L.append("каждый фолд с плоского старта и ликвидация в конце (точна на сменах чемпиона), A carry - с наследованием (на сменах покинутые висяки не оцениваются), A carry-liq -")
    L.append("прежний столбец, носимая корзина оценена дважды. 'стыков' - сколько стыков из числа фолдов с цепью несут того же чемпиона (param_hash): там A плоск ликвидирует то, что цепь несла бы.")
    L.append("Вердикт против B - только там, где B вне отрезка между A плоск и A carry; иначе 'неопределённо'.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--campaign", default="", help="кампания с цепью (умолчание T58_<символ>_CARRY)")
    ap.add_argument("--frozen-card", default="cold_202312", help="имя карточки непрерывного прогона")
    ap.add_argument("--out", default="")
    ap.add_argument("--run-frozen", default="", help="посчитать непрерывный прогон фолдового чемпиона: fold0, fold4, ...")
    ap.add_argument("--frozen-rank", type=int, default=1, help="какой по счёту из верхушки IS замораживать (1, 2, 3)")
    ap.add_argument("--summary", action="store_true", help="свод по всем ногам: цепь против заморозки")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.summary:
        txt = summary()
        print(txt, end="")
        out = a.out or os.path.join(ROOT, "docs", "reports", "T253_chain_vs_frozen.txt")
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        print("отчёт:", os.path.relpath(out, ROOT))
        return 0
    campaign = a.campaign or "T58_%s_CARRY" % a.symbol.upper()
    if a.run_frozen:
        return run_frozen(a.symbol, campaign, a.run_frozen, a.frozen_rank)
    rows_a = reselect_rows(campaign)
    if not rows_a:
        print("[t253] в %s нет фолдов" % campaign)
        return 2
    rows_b = frozen_rows(a.symbol, rows_a, name=a.frozen_card)
    rows_c = cold_rows(a.symbol, rows_a)
    rows = merge(rows_a, rows_b, rows_c, flat_rows(campaign))
    t = tally(rows)
    txt = render(a.symbol, campaign, rows, t, card=a.frozen_card, stay=stay_counts(campaign, rows_a))
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports", "T253_chain_reselect_%s.txt" % a.symbol.upper())
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
