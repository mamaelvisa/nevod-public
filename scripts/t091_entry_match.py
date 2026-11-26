# -*- coding: utf-8 -*-
"""T-091: доля корзин, у которых ЦЕНА ВХОДА совпала с тестером точно.

ЗАЧЕМ ОТДЕЛЬНЫЙ СКРИПТ. Число «2654 из 2964 пар, 89.5%» было получено 16.08
руками, в одной сессии, и не пережило её: в дереве нет ни файла, ни команды,
которой его можно повторить. Критерий T-091 требует буквально - «число доля
точных совпадений мерить ТЕМ ЖЕ скриптом, иначе сравнивать будет нечего», - а
скрипта не было. Это ровно то, о чём стоящее правило проекта: работа, сделанная
руками, обязана становиться кодом, иначе следующий замер несравним с прошлым.

ЧТО ОН МЕРИТ. Обе стороны сводятся В КОРЗИНЫ (цикл сетки: серия открытий до
момента, когда сторона снова пуста), корзины пары́тся по стороне и моменту
закрытия с допуском, и у каждой пары сравнивается цена ПЕРВОГО ордера. Точное
совпадение - разница строго меньше половины пункта, то есть после округления к
пункту цены одинаковы.

ЧЕГО ОН НЕ МЕРИТ. Деньги. Расхождение в один пункт на входе может стоить ноль
и всё равно означать, что траектории разъехались; наоборот тоже бывает. Для
денег есть verify_catalog_run.

ВХОДЫ - оба durable, ни один не снимается заново:
  * снимок лога агента (verify_catalog_run кладёт его в scripts/ сам,
    _verify_<run>_<symbol>_<from>_<to>_agentlog.log, UTF-16);
  * питоновский NEVOD_BASKET_TRACE - снимается тем же проходом,
    verify_catalog_run --basket-trace ПУТЬ.

    python -X utf8 scripts/t091_entry_match.py \
        --agent-log scripts/_verify_73730c78_XAUUSD_2026-01-01_2026-01-20_agentlog.log \
        --py-trace scratch/t091/adaptive.trace \
        --symbol XAUUSD --mt5-profit -58187.15 --deposit 1000000

ДОПУСК ПО ВРЕМЕНИ НЕ ОДИН, А СВИП. Пары при 0 с - это «секунда в секунду»;
пары при 120 с ловят те же корзины, разъехавшиеся по времени закрытия. Обе
цифры печатаются, потому что рост доли совпадений при РОСТЕ допуска и рост при
починке движка - разные события, и одно число их не различает.
"""
import argparse
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

TRACE_CLOSE = re.compile(
    r"^CLOSE (BUY|SELL)\s+(\S+) reason=(\S+) at ([\d.]+) levels=(\d+) "
    r"pendings=(\d+) lots=([\d.]+)")
TRACE_ORD = re.compile(r"^\s+ORD lvl=(\d+) lot=([\d.]+) open=([\d.]+)")


def _parse_time(raw: str) -> datetime:
    """Питон пишет ISO с наносекундами (2026-01-05T01:12:07.098000000),
    тестер - 2026.01.05 01:12:07. Обе формы приводятся к секундам."""
    s = raw.strip()
    if "T" in s:
        head = s.replace("T", " ").partition(".")[0]
        return datetime.strptime(head, "%Y-%m-%d %H:%M:%S")
    if len(s) >= 19 and s[4] == ".":
        return datetime.strptime(s[:19], "%Y.%m.%d %H:%M:%S")
    return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")


def py_baskets(trace_path: str) -> dict:
    """{'BUY': [...], 'SELL': [...]} из NEVOD_BASKET_TRACE.

    Берутся ТОЛЬКО строки CLOSE. Строки OPEN тот же след пишет для висящей
    корзины на конце прогона - у неё нет пары у тестера по построению, и
    подмешивание её в знаменатель занизило бы долю на ровном месте."""
    out = {"BUY": [], "SELL": []}
    cur = None
    with open(trace_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = TRACE_CLOSE.match(line)
            if m:
                cur = {"side": m.group(1), "close_time": _parse_time(m.group(2)),
                       "reason": m.group(3), "close_price": float(m.group(4)),
                       "levels": int(m.group(5)), "orders": []}
                out[cur["side"]].append(cur)
                continue
            if line.startswith("OPEN "):
                cur = None
                continue
            o = TRACE_ORD.match(line)
            if o and cur is not None:
                cur["orders"].append({"lvl": int(o.group(1)), "lot": float(o.group(2)),
                                      "open": float(o.group(3))})
    return out


def pair(tester: list, python_: list, tol_sec: int) -> tuple:
    """Один к одному, вперёд по времени, ближайший в пределах допуска.

    Тот же идиом, что в scripts/close_price_diff.py, и по той же причине:
    двусторонний жадный поиск по всем парам меняет ответ от порядка обхода, а
    здесь важно, чтобы число было ПОВТОРИМЫМ, а не оптимальным."""
    T = sorted(tester, key=lambda x: x["close_time"])
    P = sorted(python_, key=lambda x: x["close_time"])
    pairs, used_p, j = [], set(), 0
    for t in T:
        while j < len(P) and (P[j]["close_time"] - t["close_time"]).total_seconds() < -tol_sec:
            j += 1
        if j < len(P) and abs((P[j]["close_time"] - t["close_time"]).total_seconds()) <= tol_sec:
            pairs.append((t, P[j]))
            used_p.add(j)
            j += 1
    lone_t = len(T) - len(pairs)
    lone_p = len(P) - len(used_p)
    return pairs, lone_t, lone_p


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agent-log", required=True, help="снимок лога агента MT5 (UTF-16)")
    ap.add_argument("--py-trace", required=True, help="NEVOD_BASKET_TRACE питоновской стороны")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--mt5-profit", type=float, required=True,
                    help="profit прохода - им select_pass находит СВОЙ проход в логе агента")
    ap.add_argument("--deposit", type=float, default=10000.0,
                    help="депозит прохода; без него select_pass ищет баланс от 10000 "
                         "и молча берёт ПОСЛЕДНИЙ проход в файле")
    ap.add_argument("--tol-sec", type=int, default=5,
                    help="допуск сведения, по которому считается основная доля")
    ap.add_argument("--point", type=float, default=0.01)
    ap.add_argument("--show", type=int, default=10, help="сколько первых расхождений печатать")
    a = ap.parse_args()

    from basket_diff import mt5_baskets                       # noqa: E402
    from ladder_trace_diff import select_pass                 # noqa: E402

    lo, hi, npass = select_pass(a.agent_log, a.symbol, a.mt5_profit, deposit=a.deposit)
    print(f"лог агента: {os.path.basename(a.agent_log)}, проходов {npass}, "
          f"взят диапазон строк [{lo}, {hi})")
    raw_mb = mt5_baskets(a.agent_log, a.symbol, a.mt5_profit, deposit=a.deposit)
    # У корзины, ещё живой на конце прохода, close_time = None: пары у неё нет
    # по построению, и в знаменателе доли ей не место. Считаем её отдельно и
    # ГОВОРИМ вслух, потому что «висяк» - самостоятельный предмет разбора.
    mb, still = {}, {}
    for s in ("BUY", "SELL"):
        rows = raw_mb.get(s, [])
        still[s] = [b for b in rows if not b.get("close_time")]
        mb[s] = [dict(b, close_time=_parse_time(b["close_time"]))
                 for b in rows if b.get("close_time")]
    pb = py_baskets(a.py_trace)
    if still["BUY"] or still["SELL"]:
        print(f"у тестера НЕ ЗАКРЫТО на конце прохода: "
              f"BUY {len(still['BUY'])}, SELL {len(still['SELL'])} "
              f"(в сведение не идут)")
    n_m = sum(len(mb.get(s, [])) for s in ("BUY", "SELL"))
    n_p = sum(len(pb.get(s, [])) for s in ("BUY", "SELL"))
    print(f"корзин: тестер {n_m} (BUY {len(mb.get('BUY', []))}, "
          f"SELL {len(mb.get('SELL', []))}), "
          f"питон {n_p} (BUY {len(pb.get('BUY', []))}, SELL {len(pb.get('SELL', []))})")
    if not n_m or not n_p:
        raise SystemExit("одна из сторон пуста - сравнивать нечего")

    print("\nсведение по времени закрытия (пар, одна к одной):")
    tols = sorted({0, 2, 5, 120, a.tol_sec})
    for tol in tols:
        tot = sum(len(pair(mb.get(s, []), pb.get(s, []), tol)[0]) for s in ("BUY", "SELL"))
        mark = "  <- основной" if tol == a.tol_sec else ""
        print(f"   допуск {tol:>4} с : {tot} пар{mark}")

    exact = near = 0
    diffs, first_bad = [], []
    lone_t = lone_p = 0
    for side in ("BUY", "SELL"):
        pairs, lt, lp = pair(mb.get(side, []), pb.get(side, []), a.tol_sec)
        lone_t += lt
        lone_p += lp
        for t, p in pairs:
            m_in = float(t.get("first_price") or 0.0)
            p_in = p["orders"][0]["open"] if p["orders"] else 0.0
            d = (p_in - m_in) / a.point
            diffs.append(abs(d))
            if abs(d) < 0.5:
                exact += 1
            elif abs(d) <= 1.5:
                near += 1
            else:
                first_bad.append((t["close_time"], side, m_in, p_in, d))
    n_pairs = len(diffs)
    print(f"\nпар при допуске {a.tol_sec} с: {n_pairs}")
    print(f"у тестера БЕЗ пары: {lone_t}   у питона БЕЗ пары: {lone_p}")
    print(f"ЦЕНЫ ВХОДА СОВПАЛИ ТОЧНО: {exact} из {n_pairs} "
          f"({100.0 * exact / n_pairs:.1f}%)")
    print(f"   в пределах одного пункта: {near} ({100.0 * near / n_pairs:.1f}%)")
    print(f"   дальше пункта:            {n_pairs - exact - near} "
          f"({100.0 * (n_pairs - exact - near) / n_pairs:.1f}%)")
    if diffs:
        diffs.sort()
        print(f"   |Δвход| пункты: медиана {diffs[len(diffs) // 2]:.0f}, "
              f"p95 {diffs[int(0.95 * len(diffs))]:.0f}, макс {diffs[-1]:.0f}")

    if first_bad and a.show:
        first_bad.sort(key=lambda x: x[0])
        print(f"\nпервые {min(a.show, len(first_bad))} расхождений дальше пункта:")
        print(f"   {'закрытие':<20}{'ст':>5}{'тестер':>11}{'питон':>11}{'Δ, п':>8}")
        for tm, side, m_in, p_in, d in first_bad[:a.show]:
            print(f"   {str(tm):<20}{side:>5}{m_in:>11.2f}{p_in:>11.2f}{d:>8.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
