#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-194: плато против лезвия - отсудить ранги 2-5 каждой V9-семьи.

ЗАЧЕМ. Мы судили только чемпионов - 30 конфигов из 113 тысяч; ранги 2-5
ни разу не видели OOS. Если сосед чемпиона переносится так же - оптимум
ПЛАТО и отбор надёжен; если проваливается - ЛЕЗВИЕ, чемпион удача
перебора. Попутно (T-191 п.3): внутри ячейки "один символ, одна функция"
ранговая связь max_month_share с OOS-счётом - честная проверка предиктора
концентрации, которую межсемейный зонд дать не мог (конфаундился семьёй).

МЕХАНИКА. Ранги берутся из champions.json (t187_objective_champions
--top-k пишет top-10 на семью тем же отсевом T-180 и СОБСТВЕННОЙ функцией
каталога). Каждый ранг судится штатным судьёй в СВОЙ каталог
T159_V2_JUDGE/<семья>__r<K> (--out-name: без него ноги ранга СТЁРЛИ БЫ
ноги чемпиона - строки runs.json фильтруются по чемпиону при загрузке).
Ноги считает ферма (--remote, T-194 открыл судье дорогу через общий
диспетчер) - 60 судов локально стоили бы ~40 часов, на ферме - около
двух. V6-контраст (8 каталогов income_per_floor) - хвост задачи, здесь
только V9: функция рецепта после T-189. T-198: `--parallel K` гонит K
судов разом через scripts/judge_pool.py; два ранга ОДНОЙ семьи никогда не
идут парой - у них общий каталог scratch/t159_<SYMBOL>, и планировщик
разводит их сам. Вывод каждого суда - в свой лог logs/judgments/.

Вердикт (--report): по каждой семье парный счёт против СЕМЬИ по рангам
1..5 на чистом OOS (ранг 1 - действующий суд семьи), медиана разницы и
сделки; сводка "плато или лезвие" числом: как падает счёт от ранга 1 к 5.
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import judge_pool                                          # noqa: E402

CHAMPS = os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json")
JUDGE_ROOT = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE")
RANKS = (2, 3, 4, 5)


def plan_rows():
    rows = json.load(io.open(CHAMPS, encoding="utf-8"))
    out = []
    for r in rows:
        if r.get("objective") != "consistent_income":
            continue
        fam = r.get("family") or r.get("catalog")
        top = r.get("top") or []
        for t in top:
            if t.get("rank") in RANKS:
                out.append({"family": fam, "rank": t["rank"],
                            "run_id": t["run_id"],
                            "catalog": os.path.basename(
                                t.get("catalog_of_best") or r["catalog"]),
                            "max_month_share": t.get("max_month_share")})
    return out


def rank_dir(family: str, rank: int) -> str:
    return "%s__r%d" % (family, rank)


def is_done(family: str, rank: int, run_id: str) -> bool:
    d = os.path.join(JUDGE_ROOT, rank_dir(family, rank))
    state = os.path.join(d, "runs.json")
    meta = os.path.join(d, "champion.json")
    if not (os.path.exists(state) and os.path.exists(meta)):
        return False
    try:
        m = json.load(io.open(meta, encoding="utf-8"))
        rows = json.load(io.open(state, encoding="utf-8"))
    except (OSError, ValueError):
        return False
    ok = [r for r in rows if not r.get("error")
          and r.get("net_profit_liquidation") is not None]
    return str(m.get("champion", ""))[:8] == run_id[:8] and len(ok) >= 8


def family_symbol(family: str, catalog: str) -> str:
    """Символ семьи - ключ рабочего каталога судьи scratch/t159_<SYMBOL>.

    Спрашивается у карточки каталога (источник, обязанный ответить), имя
    семьи - только запасной разбор: V9_EURUSD_CONS -> EURUSD.
    """
    parts = family.split("_")
    guess = parts[1] if len(parts) > 1 else family
    return judge_pool.symbol_of_catalog(catalog, guess)


def build_jobs(todo, local_workers: int, use_remote: bool):
    """План судов рангов: argv тот же, что гоняли до T-198 при K=1."""
    jobs = []
    for t in todo:
        fam, rk, rid = t["family"], t["rank"], t["run_id"]
        cmd = [sys.executable, "-X", "utf8",
               os.path.join(ROOT, "scripts", "t159_v2_judge.py"),
               "--v2-judge", os.path.join("run_catalog", t["catalog"]),
               "--champion", rid[:8],
               "--out-name", rank_dir(fam, rk),
               "--local-workers", str(local_workers)]
        if use_remote:
            cmd.append("--remote")
        jobs.append(judge_pool.Job(
            family_symbol(fam, t["catalog"]), "%s_r%d" % (fam, rk), cmd,
            title="%s ранг %d (%s, карточка в %s)"
                  % (fam, rk, rid[:8], t["catalog"])))
    return jobs


def run(local_workers: int, use_remote: bool, parallel: int = 1,
        only=(), dry_run: bool = False) -> int:
    todo = plan_rows()
    print("судов к прогону: %d (семей %d, ранги %s)"
          % (len(todo), len({t['family'] for t in todo}), list(RANKS)),
          flush=True)
    left = []
    for t in todo:
        if is_done(t["family"], t["rank"], t["run_id"]):
            if not only:
                print("== %s r%d: уже отсужен (%s), пропуск"
                      % (t["family"], t["rank"], t["run_id"][:8]), flush=True)
            continue
        left.append(t)
    jobs = judge_pool.select_jobs(build_jobs(left, local_workers, use_remote),
                                  only)
    if dry_run:
        return judge_pool.print_plan(jobs)
    if not jobs:
        # пустой отбор - это ОТКАЗ, а не «всё уже отсужено»
        return judge_pool.print_plan(jobs) if only else 0
    # T-198: параллель ТОЛЬКО по разным символам - два ранга одной семьи
    # делят scratch/t159_<SYMBOL>, планировщик их разводит сам.
    print("к счёту %d, символов %d, параллель %d, --local-workers %d%s"
          % (len(jobs), len({j.symbol for j in jobs}), max(1, parallel),
             local_workers,
             ", ноги на ферме" if use_remote else ", ноги локально"),
          flush=True)
    res = judge_pool.run_pool(jobs, parallel=parallel, runner="t194",
                              cwd=ROOT, tail_match=("СЕМЬЯ", "ОТКАЗ"),
                              tail_limit=2)
    return judge_pool.summary(res)


def _fam_block(judge_mod, name: str):
    """Блок 'чистый OOS'/'СЕМЬЯ' суда, лежащего в T159_V2_JUDGE/<name>."""
    keep = judge_mod.OUT_NAME
    judge_mod.OUT_NAME = name
    try:
        blocks = judge_mod.judge(os.path.join("run_catalog", name),
                                 quiet=True)
    except (OSError, ValueError, KeyError) as e:
        return {"error": str(e)[:80]}
    finally:
        judge_mod.OUT_NAME = keep
    try:
        # КОНТРАКТ ПРОВЕРЕН ЖИВЫМ ИСТОЧНИКОМ (02.09): judge отдаёт
        # {'symbol','catalog','blocks'}, а блоки - ВНУТРИ 'blocks'. Первая
        # редакция читала верхний уровень, и отчёт молча вышел пустым на
        # всех 60 судах - молчание прибора, не вердикт.
        return blocks["blocks"]["чистый OOS"]["СЕМЬЯ"]
    except (KeyError, TypeError) as e:
        return {"error": "нет блока чистого OOS/СЕМЬЯ: %s" % (e,)}


def _spearman(xs, ys):
    """Ранговая корреляция без scipy; None при < 3 точках или константе."""
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    xs2 = ranks([p[0] for p in pairs]); ys2 = ranks([p[1] for p in pairs])
    n = len(pairs)
    mx = sum(xs2) / n; my = sum(ys2) / n
    num = sum((a - mx) * (b - my) for a, b in zip(xs2, ys2))
    dx = sum((a - mx) ** 2 for a in xs2) ** 0.5
    dy = sum((b - my) ** 2 for b in ys2) ** 0.5
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def report() -> int:
    import t159_v2_judge as jmod
    todo = plan_rows()
    fams = sorted({t["family"] for t in todo})
    mm_by = {(t["family"], t["rank"]): t.get("max_month_share")
             for t in todo}
    print("ПЛАТО ПРОТИВ ЛЕЗВИЯ (T-194): парный счёт против СЕМЬИ по рангам")
    print("=" * 76)
    print("%-18s %s" % ("семья", "  ".join("r%d: +окна/n (мед)" % r
                                           for r in (1, 2, 3, 4, 5))))
    drop = []
    sp = []
    for fam in fams:
        cells = []
        plus_by_rank = []
        mm_ranks = []
        for rk in (1, 2, 3, 4, 5):
            name = fam if rk == 1 else rank_dir(fam, rk)
            b = _fam_block(jmod, name)
            if "error" in b:
                cells.append("r%d: -" % rk)
                plus_by_rank.append(None)
            else:
                cells.append("r%d: %d/%d (%+.0f)"
                             % (rk, b["plus"], b["n"], b["med"]))
                plus_by_rank.append(b["plus"] / b["n"] if b["n"] else None)
            mm_ranks.append(mm_by.get((fam, rk)))
        print("%-18s %s" % (fam, "  ".join(cells)))
        if plus_by_rank[0] is not None:
            tail = [p for p in plus_by_rank[1:] if p is not None]
            if tail:
                drop.append(plus_by_rank[0] - sum(tail) / len(tail))
        r = _spearman(mm_ranks, plus_by_rank)
        if r is not None:
            sp.append((fam, r))
    # Пустой отчёт - это ОТКАЗ, а не «плато»: без этой проверки таблица из
    # прочерков читалась бы как результат (02.09, первая редакция).
    if not drop and not sp:
        print()
        print("ОТКАЗ: ни одна клетка не дала блока - судьи не прочитаны. "
              "Это молчание прибора, не вердикт.")
        return 2
    if drop:
        drop.sort()
        med = drop[len(drop) // 2]
        print()
        print("ПАДЕНИЕ ДОЛИ ПЛЮСОВЫХ ОКОН ранг 1 -> среднее рангов 2-5:")
        print("  медиана по семьям %+.2f (минус = чемпион ЛУЧШЕ соседей, "
              "плюс = соседи лучше)" % med)
        print("  семей с падением > 0.15 (лезвие): %d из %d"
              % (sum(1 for d in drop if d > 0.15), len(drop)))
    if sp:
        neg = sum(1 for _, r in sp if r < 0)
        print()
        print("КОНЦЕНТРАЦИЯ ДОХОДА ВНУТРИ ЯЧЕЕК (T-191 п.3): Spearman")
        print("  max_month_share против доли плюсовых окон: отрицательная "
              "связь у %d семей из %d" % (neg, len(sp)))
        for fam, r in sorted(sp, key=lambda t: t[1])[:5]:
            print("    %-18s rho %+.2f" % (fam, r))
    return 0


def self_test() -> int:
    # спирмен: монотонная связь, знак и вырожденность
    assert abs(_spearman([1, 2, 3], [10, 20, 30]) - 1.0) < 1e-9
    assert abs(_spearman([1, 2, 3], [30, 20, 10]) + 1.0) < 1e-9
    assert _spearman([1, 1, 1], [1, 2, 3]) is None
    assert _spearman([1, 2], [1, 2]) is None
    assert _spearman([1, None, 3], [1, 2, None]) is None
    # имя каталога ранга и признак завершённости
    assert rank_dir("V9_EURUSD_CONS", 3) == "V9_EURUSD_CONS__r3"
    assert not is_done("V9_NO_SUCH_FAM", 2, "deadbeef")
    # T-198: план судов. argv при K=1 обязан быть тем же, что до параллели;
    # символ (ключ scratch-каталога) - из имени семьи, если каталога нет.
    todo = [{"family": "V9_NO_SUCH_FAM", "rank": 2, "run_id": "abcdef1234",
             "catalog": "NO_SUCH_CATALOG"}]
    j = build_jobs(todo, 2, True)[0]
    assert j.symbol == "NO", j.symbol      # V9_NO_SUCH_FAM -> второй кусок
    assert j.name == "V9_NO_SUCH_FAM_r2"
    assert j.cmd[-5:] == ["--out-name", "V9_NO_SUCH_FAM__r2",
                          "--local-workers", "2", "--remote"]
    assert "--remote" not in build_jobs(todo, 2, False)[0].cmd
    print("самопроверка t194_rank_judgments: OK (спирмен со связками и "
          "знаком, вырожденные None, каталог ранга, недосуд не завершён, "
          "argv суда ранга и символ-ключ параллели)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="store_true", help="прогнать суды рангов")
    ap.add_argument("--report", action="store_true", help="сводная таблица")
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--no-remote", action="store_true",
                    help="ноги локально (по умолчанию ферма)")
    judge_pool.add_parallel_flag(ap)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report:
        return report()
    if a.run:
        return run(a.local_workers, not a.no_remote, a.parallel,
                   a.only, a.dry_run)
    ap.error("нужен --run, --report или --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
