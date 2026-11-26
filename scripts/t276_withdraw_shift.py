# -*- coding: utf-8 -*-
"""T-276: сколько кэша и КАК РОВНО он идёт - машина вывода по каждому дню рождения.

ЗАЧЕМ. Оператор 11.09 назвал мишень: «деньги вложили, получили прибыль, вывели», и
стабильность важнее суммы. Машина вывода уже меряет это на ОДНОМ окне: 25 515 в год при
54% ПУСТЫХ месяцев и засухе в пять месяцев. Но одно окно - это один день рождения, а
вопрос оператора про машину, которая работает ВСЕГДА. Марафон даёт 163 старта на ногу;
здесь они собираются в корзину по общему старту, и каждая корзина прогоняется через
машину вывода. На выходе не число, а РАСПРЕДЕЛЕНИЕ: сколько кэша в худший год, сколько
пустых месяцев в худший год, какова самая длинная засуха за все старты.

ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ T-269. Тот считал доход и пол - величины, которых на счету не
существует: доход включает плавающую прибыль, которую нельзя снять. Здесь считается
ТОЛЬКО вынутый кэш, и правило вывода то же, что в жизни: свободная маржа, а не закрытая
прибыль (см. `t268_mutual_aid.withdrawal_machine`).

ОГОВОРКА, КОТОРУЮ НЕЛЬЗЯ ТЕРЯТЬ. Окна перекрываются: соседние старты делят почти всю
ленту. Это не независимые наблюдения, а одна история, нарезанная мелко - доли считать
можно, доверительные интервалы по числу окон нельзя.

    python -X utf8 scripts/t276_withdraw_shift.py --profile cent
    python -X utf8 scripts/t276_withdraw_shift.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def pct(vals: list, p: float) -> float:
    if not vals:
        return 0.0
    xs = sorted(vals)
    if len(xs) == 1:
        return float(xs[0])
    k = (len(xs) - 1) * (p / 100.0)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (k - lo))


def starts_of(profile: str) -> dict:
    """{старт: {символ: путь к карточке}} по каталогам марафона нужного профиля."""
    import t260_daily_runner as dr
    from t268_mutual_aid import load_legs
    out = {}
    for sym in sorted(load_legs(profile=profile)):
        cat = dr.catalog_dir(sym, profile)
        for p in glob.glob(os.path.join(cat, "d*.json")) + \
                glob.glob(os.path.join(cat, "d*.json.gz")):
            st = os.path.basename(p)[1:9]
            out.setdefault(st, {})[sym] = p
    return out


def basket_of(paths: dict) -> dict:
    """Карточки одного старта -> структура для машины вывода."""
    from python_bridge.catalog import cardfile
    from t275_close_early import legs_of
    cards = {}
    for sym, p in paths.items():
        try:
            cards[sym] = cardfile.read_json(p)
        except Exception:                                      # noqa: BLE001
            continue
    return legs_of(cards)


def rows_for(profile: str = "cent", capital: float = 0.0, need: int = 0,
             every_days: float = 30.0) -> list:
    """По одному ряду на старт, где посчитаны ВСЕ ноги."""
    from t268_mutual_aid import load_legs, joint_capital, withdrawal_machine
    base = load_legs(profile=profile)
    if not capital:
        capital = joint_capital(base)
    need = need or len(base)
    out = []
    for st, paths in sorted(starts_of(profile).items()):
        if len(paths) < need:
            continue
        lg = basket_of(paths)
        if len(lg) < need:
            continue
        r = withdrawal_machine(lg, capital, every_days=every_days)
        out.append({"start": st, "cash": r["cash"], "dry_share": r["dry_share"],
                    "longest_dry": r["longest_dry"], "alive": r["alive"],
                    "worst_level": r["worst_level"], "payouts": r["payouts"],
                    "paid": r["paid"], "pay_median": r["pay_median"],
                    "pays": r["pay_series"]})
    return out


def buffer_for(pays: list, salary: float) -> float:
    """Минимальный НАЧАЛЬНЫЙ буфер, при котором оклад salary платится каждый месяц.

    ЗАЧЕМ. Поток выплат рваный - на центовом окне 54% месяцев пустые, - но это свойство
    правила «выводи что есть», а не стратегии: фиксированный оклад из накопителя делает
    доход ровным. Размер накопителя нельзя брать с одного окна (там засуха 4 месяца, а по
    распределению стартов доходит до 6), поэтому он считается для КАЖДОГО дня рождения, и
    наружу идёт худший.

    Возвращает inf, если оклад не платится ни при каком буфере (поток меньше оклада)."""
    if salary <= 0:
        return 0.0
    if sum(pays) < salary * len(pays):
        return float("inf")
    lo, hi = 0.0, salary * len(pays)
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        b, ok = mid, True
        for t in pays:
            b += t
            if b + 1e-9 < salary:
                ok = False
                break
            b -= salary
        if ok:
            hi = mid
        else:
            lo = mid
    return hi


def monthly_pays(legs: dict, capital: float, every_days: float = 30.0) -> list:
    """Поток выплат помесячно - БЕРЁТСЯ У МАШИНЫ ВЫВОДА, а не считается здесь.

    До 24.09 здесь жила вторая копия старого правила (раз в месяц, свободная маржа),
    и она не останавливалась на стоп-ауте. Правило денег в проекте одно (T-443, T-457):
    копилка, каждый тейк сразу."""
    from t268_mutual_aid import withdrawal_machine
    return withdrawal_machine(legs, capital, every_days=every_days)["pay_series"]


def _rule_label() -> str:
    from t268_mutual_aid import rule_label
    return rule_label()


def render(rows: list, capital: float, profile: str) -> str:
    from provenance import stamp
    starts = sorted({r.get("payouts") for r in rows}) if rows else []
    L = ["МАШИНА ВЫВОДА ПО ДНЮ РОЖДЕНИЯ (T-276, профиль %s)" % profile,
         "считается ТОЛЬКО вынутый кэш; депозит %.0f, вывод: %s" % (capital, _rule_label()),
         stamp(profile=profile,
               units={"стартов": len(rows), "выплат в окне": (starts[-1] if starts else 0)},
               source="марафон T-260"),
         ""]
    if not rows:
        return chr(10).join(L + ["стартов с полным составом ног не нашлось"]) + chr(10)
    cash = [r["cash"] for r in rows]
    dry = [r["dry_share"] for r in rows]
    lng = [r["longest_dry"] for r in rows]
    dead = [r for r in rows if not r["alive"]]
    L += ["стартов: %d" % len(rows),
          "",
          "%-22s %10s %10s %10s %10s" % ("показатель", "p10", "медиана", "p90", "худший"),
          "%-22s %10.0f %10.0f %10.0f %10.0f" % (
              "кэш за год", pct(cash, 10), pct(cash, 50), pct(cash, 90), min(cash)),
          "%-22s %9.0f%% %9.0f%% %9.0f%% %9.0f%%" % (
              "пустых месяцев", pct(dry, 10), pct(dry, 50), pct(dry, 90), max(dry)),
          "%-22s %10.0f %10.0f %10.0f %10.0f" % (
              "самая длинная засуха", pct(lng, 10), pct(lng, 50), pct(lng, 90), max(lng)),
          "",
          "стартов, где корзина УМЕРЛА: %d из %d (%.1f%%)" % (
              len(dead), len(rows), 100.0 * len(dead) / len(rows)),
          "стартов, где кэш ОТРИЦАТЕЛЕН или ноль: %d" % sum(1 for c in cash if c <= 0),
          "доходность на депозит: медиана %.1f%% в год, p10 %.1f%%" % (
              100.0 * pct(cash, 50) / capital if capital else 0.0,
              100.0 * pct(cash, 10) / capital if capital else 0.0),
          "",
          ""]
    # БУФЕР ПОД ОКЛАД: считается для КАЖДОГО старта, наружу идёт худший
    streams = [r.get("pays") or [] for r in rows if r.get("pays")]
    if streams:
        L += ["%-10s %12s %12s %10s %s" % (
            "оклад/мес", "буфер медиана", "буфер худший", "недоступен", "буфер в окладах")]
        for frac in (1.0, 0.8, 0.6, 0.5):
            sal = pct(cash, 10) / 12.0 * frac
            bufs = [buffer_for(st, sal) for st in streams]
            ok = [b for b in bufs if b != float("inf")]
            bad = len(bufs) - len(ok)
            if not ok:
                L.append("%-10.0f %12s %12s %10d %s" % (sal, "-", "-", bad, "оклад не платится"))
                continue
            L.append("%-10.0f %12.0f %12.0f %10d %12.1f" % (
                sal, pct(ok, 50), max(ok), bad, max(ok) / sal if sal else 0.0))
        L += ["",
              "оклад берётся от p10 годового кэша (плохой год), делённого на 12: платить",
              "по медиане значит обещать то, чего в плохой год не будет. «Недоступен» -",
              "сколько стартов не выдерживают оклад НИ ПРИ КАКОМ буфере: их поток меньше",
              "оклада, и там нужен не буфер, а меньший оклад."]
    # ЧИТАТЬ ТАК печатается ВСЕГДА, а не внутри блока буфера: оговорка про перекрытие
    # окон не должна исчезать вместе с таблицей, которой в этом прогоне может не быть.
    L += ["",
          "ЧИТАТЬ ТАК: медиана отвечает «сколько обычно», p10 - «сколько в плохой год»,",
          "а пустые месяцы и засуха - «насколько ровно». Машина стабильных денег это НЕ",
          "высокая медиана, а приемлемый p10 при короткой засухе. Окна ПЕРЕКРЫВАЮТСЯ:",
          "это одна история, нарезанная мелко - доли считать можно, доверительные",
          "интервалы по числу окон нельзя."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    assert pct([1.0], 50) == 1.0 and pct([], 90) == 0.0
    assert abs(pct([0.0, 10.0], 50) - 5.0) < 1e-9
    rows = [{"start": "20220601", "cash": 100.0, "dry_share": 50.0, "longest_dry": 3,
             "alive": 12, "worst_level": 400.0, "payouts": 12, "paid": 6,
             "pay_median": 20.0},
            {"start": "20220608", "cash": 0.0, "dry_share": 100.0, "longest_dry": 12,
             "alive": 0, "worst_level": 30.0, "payouts": 12, "paid": 0,
             "pay_median": 0.0}]
    txt = render(rows, 1000.0, "cent")
    assert "стартов: 2" in txt
    assert "УМЕРЛА: 1 из 2" in txt, txt
    assert "кэш ОТРИЦАТЕЛЕН или ноль: 1" in txt, txt
    assert "ПЕРЕКРЫВАЮТСЯ" in txt
    assert "стартов с полным составом" in render([], 1000.0, "cent")
    # БУФЕР: ровный поток не требует буфера, рваный требует, недостаточный - бесконечен
    assert buffer_for([10.0] * 12, 10.0) < 1e-6, buffer_for([10.0] * 12, 10.0)
    assert buffer_for([0.0, 20.0] * 6, 10.0) >= 10.0 - 1e-6
    assert buffer_for([1.0] * 12, 10.0) == float("inf")
    assert buffer_for([5.0], 0.0) == 0.0
    # и он ДЕЙСТВИТЕЛЬНО хватает: проигрываем поток с найденным буфером
    st = [0.0, 30.0, 0.0, 0.0, 40.0, 0.0]
    b = buffer_for(st, 10.0)
    cur = b
    for t in st:
        cur += t
        assert cur + 1e-9 >= 10.0, (cur, b)
        cur -= 10.0
    # СБОРКА КОРЗИНЫ из карточек идёт тем же разбором, что и у T-275
    from t275_close_early import legs_of
    fake = {"X": {"payload": {
        "hourly_curves": {"long": {"hour_epoch": [0, 3600], "floating_close": [0.0, -2.0],
                                   "margin_close": [5.0, 5.0]},
                          "short": {"floating_close": [], "margin_close": []}},
        "cycles": [{"closed": True, "close_time": "2022-06-01T00:30:00", "profit": 4.0}]}}}
    lg = legs_of(fake)
    assert lg["X"]["hours"][1] == (3600, -2.0, 5.0), lg["X"]["hours"]
    print("самопроверка t276_withdraw_shift: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--capital", type=float, default=0.0)
    ap.add_argument("--every-days", type=float, default=30.0)
    ap.add_argument("--need", type=int, default=0, help="минимум ног в старте")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from t268_mutual_aid import load_legs, joint_capital
    cap = a.capital or joint_capital(load_legs(profile=a.profile))
    rows = rows_for(a.profile, cap, a.need, a.every_days)
    txt = render(rows, cap, a.profile)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T276_withdraw_shift_%s.txt" % a.profile)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
