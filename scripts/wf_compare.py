# -*- coding: utf-8 -*-
"""Сравнение двух walk-forward прогонов одной ноги, фолд к фолду.

Зачем инструмент, а не разовый разбор: после фикса пространства поиска
(коммит 1626018, mult_stop <= max_open_orders) КАЖДЫЙ прошлый результат
надо перемерять, и вопрос "а сильно ли изменилось" будет задаваться ещё
много раз - по трём ногам Т3, по обеим ногам Т13, дальше по новым.

ЧЕСТНОСТЬ СРАВНЕНИЯ. Оба прогона читаются ОДНИМ правилом отбора строки
фолда, иначе разница окажется разницей правил, а не прогонов. По
умолчанию берётся строка с лучшим oos_net_liq - это ОПТИМИСТИЧНО (выбор
по OOS - подглядывание в будущее), но одинаково оптимистично для обеих
сторон, поэтому дельта осмысленна, а абсолют - нет. --rule first берёт
НАСТОЯЩЕГО чемпиона по IS (по run_id из is_top[0]), это deploy-честно;
расхождение двух правил само по себе говорит, насколько выбор чемпиона
неустойчив.

Ни одно из правил не является "тихим". Чемпион по IS - такая же случайная
вытяжка из поиска, как и лучший из тройки, поэтому шум отбора лежит на
обоих, и ни одно правило не заменяет контрольного прогона.

Окна фолдов сверяются: если геометрия разошлась, сравнивать нельзя, и
скрипт отказывается, а не выдаёт красивую таблицу ни о чём.

  python -X utf8 scripts/wf_compare.py run_catalog/T3_USDCAD run_catalog/T26R_USDCAD
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def _load(path: str) -> dict:
    p = os.path.join(path, "wf_state.json")
    for cand in (p, p + ".bak"):
        if not os.path.exists(cand):
            continue
        raw = open(cand, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            print(f"ВНИМАНИЕ: {cand} пуст (обрыв записи) - пробую дальше", file=sys.stderr)
            continue
        return json.loads(raw.decode("utf-8"))
    raise SystemExit(f"нет годного wf_state.json в {path}")


def _spread(rows_a: list, rows_b: list) -> float | None:
    """Разброс OOS между равнодостойными чемпионами ВНУТРИ прогона.

    Топ-3 фолда - три конфига, которые IS признал одинаково хорошими.
    Насколько они расходятся на OOS, зависит только от того, какой из равных
    вытянули, и ни от какого изменения кода. Это пол чувствительности любого
    сравнения "лучший из трёх". Берём среднее по обоим прогонам, чтобы шум
    не приписывался одной стороне.
    """
    out = []
    for rows in (rows_a, rows_b):
        vals = [r.get("oos_net_liq") for r in (rows or [])
                if not r.get("error") and r.get("oos_net_liq") is not None]
        if len(vals) >= 2:
            out.append(max(vals) - min(vals))
    return sum(out) / len(out) if out else None


def effective_budget(run_dir: str) -> tuple[int, int] | None:
    """(посчитано, всего) проб на фолд - РЕАЛЬНЫЙ бюджет поиска.

    Заявленные n_trials врут: часть проб отсеивается валидацией и проверкой
    маржи ещё до запуска. До 07.08.2026 из 150 заявленных считались 28, и
    это никем не измерялось - ровно поэтому налог отсева прожил незамеченным
    столько, сколько существовал. Число проб в отчёте выглядело здоровым;
    нездоровым было число ПОСЧИТАННЫХ, и его никто не печатал.

    С тех пор выяснилось, что интенсивность поиска - не бесплатная добавка,
    а действующая переменная: при 150 пробах USDCAD дал -2241, при 35 тех же
    самых (вложенное подмножество) +2039. Поэтому эффективный бюджет обязан
    стоять рядом с любым сравнением, иначе сравниваются две разные вещи.
    """
    import glob as _g
    import re as _re
    done = total = 0
    for cat in sorted(_g.glob(os.path.join(run_dir, "fold*_IS"))):
        for p in _g.glob(os.path.join(cat, "**", "*.json"), recursive=True):
            base = os.path.basename(p)
            if base.startswith("_") or base == "wf_state.json":
                continue
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if '"run_id"' not in txt:
                continue
            total += 1
            if _re.search(r'"pruned_reason"', txt):
                continue
            if "net_profit" in txt:
                done += 1
    return (done, total) if total else None


def _pick(fold: dict, rule: str) -> dict | None:
    """Одна строка фолда по выбранному правилу.

    rule=first - НАСТОЯЩИЙ чемпион по IS, найденный по run_id из is_top[0],
    а не первый элемент списка. Порядок oos_rows сегодня совпадает с is_top
    (проверено на всех 10 фолдах T3_USDCAD), но walk_forward пропускает
    строку, если карточка прогона не нашлась - и тогда позиция 0 тихо
    становится вторым по рангу конфигом. Сравнение, называющее себя
    deploy-честным, не имеет права стоять на таком совпадении.
    """
    rows = [r for r in (fold.get("oos_rows") or []) if not r.get("error")]
    if not rows:
        return None
    if rule == "first":
        champ = (fold.get("is_top") or [{}])[0].get("run_id")
        if champ:
            hit = next((r for r in rows if r.get("run_id") == champ), None)
            if hit is not None:
                return hit
            return None        # у чемпиона нет годной OOS-ноги - это не deploy-честная точка
        return rows[0]
    return max(rows, key=lambda r: r.get("oos_net_liq") if r.get("oos_net_liq") is not None else -9e18)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline")
    ap.add_argument("candidate")
    ap.add_argument("--rule", choices=("best", "first"), default="best",
                    help="как выбрать строку фолда: best = максимум oos_net_liq "
                         "(оптимистично, но одинаково для обоих), first = порядок топ-N по IS")
    a = ap.parse_args()

    A, B = _load(a.baseline), _load(a.candidate)
    fa, fb = A.get("folds") or {}, B.get("folds") or {}
    common = sorted(set(fa) & set(fb), key=lambda k: int(k.replace("fold", "")))
    if not common:
        raise SystemExit("общих фолдов нет - прогоны несравнимы")

    mismatched = [k for k in common if (fa[k].get("oos") or []) != (fb[k].get("oos") or [])]
    if mismatched:
        raise SystemExit(f"геометрия фолдов разошлась ({', '.join(mismatched[:3])}) - "
                         f"сравнивать нельзя, это разные нарезки времени")

    only_a = sorted(set(fa) - set(fb))
    only_b = sorted(set(fb) - set(fa))
    if only_a or only_b:
        print(f"ВНИМАНИЕ: не у всех фолдов есть пара - только в эталоне: {only_a or '-'}, "
              f"только в кандидате: {only_b or '-'}; сравниваю {len(common)} общих\n")

    # ЭФФЕКТИВНЫЙ БЮДЖЕТ рядом с числами, а не в чужом логе: интенсивность
    # поиска - действующая переменная, а не деталь запуска (Т26).
    eb_a, eb_b = effective_budget(a.baseline), effective_budget(a.candidate)
    if eb_a and eb_b:
        print(f"эффективный бюджет (посчитано/всего проб): эталон {eb_a[0]}/{eb_a[1]}, "
              f"кандидат {eb_b[0]}/{eb_b[1]}")
        hi, lo = max(eb_a[0], eb_b[0]), min(eb_a[0], eb_b[0])
        if lo and hi / lo >= 1.5:
            print(f"   ВНИМАНИЕ: бюджеты различаются в {hi/lo:.1f} раза - это САМА ПО СЕБЕ")
            print( "   переменная, а не фон. Меньше проб систематически даёт лучший OOS")
            print( "   (Т26: 35 проб против тех же 150 - сумма +2039 против -2241).")

    print(f"правило отбора строки: {a.rule}")
    print(f"{'фолд':<8} {'OOS-окно':<24} {'эталон':>10} {'кандидат':>10} {'дельта':>10} "
          f"{'шум':>8} {'висяк-э':>9} {'висяк-к':>9}")
    sa = sb = 0.0
    wa = wb = None
    rows_done = 0
    spreads = []
    hang_a: list = []
    per_fold_delta: list = []
    hang_b: list = []
    for k in common:
        ra, rb = _pick(fa[k], a.rule), _pick(fb[k], a.rule)
        win = "..".join(fa[k].get("oos") or [])
        if ra is None or rb is None:
            print(f"{k:<8} {win:<24} {'-' if ra is None else '':>10} "
                  f"{'-' if rb is None else '':>10} {'нет данных':>10}")
            continue
        va = ra.get("oos_net_liq") or 0.0
        vb = rb.get("oos_net_liq") or 0.0
        sa += va
        sb += vb
        wa = va if wa is None else min(wa, va)
        wb = vb if wb is None else min(wb, vb)
        rows_done += 1
        sp = _spread(fa[k].get("oos_rows"), fb[k].get("oos_rows"))
        if sp is not None:
            spreads.append(sp)
        # цена висяка = net - net_liq: сколько съела незакрытая сетка
        ha = (ra.get("oos_net") or 0.0) - va
        hb = (rb.get("oos_net") or 0.0) - vb
        hang_a.append(ha)
        per_fold_delta.append(vb - va)
        hang_b.append(hb)
        print(f"{k:<8} {win:<24} {va:>10.1f} {vb:>10.1f} {vb - va:>+10.1f} "
              f"{('±%.0f' % sp) if sp is not None else '':>8} "
              f"{ha:>9.0f} {hb:>9.0f}")

    if not rows_done:
        raise SystemExit("ни одного сравнимого фолда с результатами")

    print()
    pct = f"   ({(sb - sa) / abs(sa) * 100:+.1f}%)" if sa else ""
    print(f"{'СУММА net_liq':<33} {sa:>10.1f} {sb:>10.1f} {sb - sa:>+10.1f}{pct}")
    print(f"{'ХУДШИЙ ФОЛД':<33} {wa:>10.1f} {wb:>10.1f} {wb - wa:>+10.1f}")
    print(f"\nсравнено фолдов: {rows_done} из {len(common)}")

    # ПАРНЫЙ ТЕСТ. Сравнение идёт по ОДНИМ И ТЕМ ЖЕ фолдам, поэтому судить
    # надо разности, а не сумму против общего разброса: половина шума -
    # "какой фолд попался" - в разности сокращается. Знаковый тест не знает
    # ничего о величинах и потому честен даже когда один фолд перевешивает
    # все остальные (у Т26 fold3 давал +2679 из +4280).
    if rows_done >= 5:
        import math
        d = [x for x in per_fold_delta if abs(x) > 1e-9]
        up = sum(1 for x in d if x > 0)
        dn = sum(1 for x in d if x < 0)
        ties = rows_done - len(d)
        if d:
            n = len(d)
            k = min(up, dn)
            p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
            mean_d = sum(d) / n
            sd_d = (sum((x - mean_d) ** 2 for x in d) / n) ** 0.5
            se_d = sd_d / math.sqrt(n) if n > 1 else 0.0
            t = mean_d / se_d if se_d else 0.0
            print(f"\nПАРНЫЙ ТЕСТ по {n} различающимся фолдам"
                  + (f" ({ties} совпали в точности)" if ties else "") + ":")
            print(f"   кандидат лучше в {up}, хуже в {dn}; знаковый тест p = {p:.3f}")
            print(f"   средняя разность {mean_d:+.0f} +/- {se_d:.0f}  ->  t = {t:.2f}")
            if p < 0.05 or abs(t) >= 2:
                print("   НАПРАВЛЕНИЕ УСТОЙЧИВО: это не один удачный фолд")
            elif up >= 3 * max(dn, 1):
                print("   направление согласовано по фолдам, но выборки мало для "
                      "формальной значимости - смотреть вместе с механизмом")

    # ШУМ ОТБОРА ЧЕМПИОНА. Три строки фолда - это три конфига, признанные
    # равно достойными на IS. Разброс их OOS внутри ОДНОГО прогона не связан
    # ни с каким изменением кода: это чистая цена того, какой из равных
    # выбрали. Если он сопоставим с дельтой между прогонами, дельта не
    # свидетельство. На T3_USDCAD медиана этого разброса 582 при средней
    # прибыли фолда ~500 - то есть правило "лучший из трёх" шумит сильнее,
    # чем большинство эффектов, которые им пытаются померить.
    if spreads:
        spreads.sort()
        med = spreads[len(spreads) // 2]
        per_fold = abs(sb - sa) / rows_done
        print(f"\nШУМ ОТБОРА: медианный разброс топ-3 внутри одного прогона ±{med:.0f} "
              f"на фолд; наблюдаемая дельта {per_fold:.0f} на фолд")
        if per_fold < med:
            print("ВЕРДИКТ: дельта МЕНЬШЕ собственного шума отбора - это НЕ доказательство "
                  "различия. Лечится только КОНТРОЛЬНЫМ прогоном на том же пространстве "
                  "(scripts/t26_control_run.ps1): он показывает, сколько дают одни лишь "
                  "разные траектории поиска.")
            print("           --rule first тут НЕ помощник: он deploy-ЧЕСТНЕЕ, но не тише. "
                  "Чемпион по IS - такая же случайная вытяжка из поиска, и этот же шум "
                  "лежит и на нём.")
        else:
            print("дельта превышает шум отбора, но одиночный прогон всё равно не даёт "
                  "доверительного интервала - см. контрольный прогон")
    # ЦЕНА ВИСЯКА (net - net_liq). Механизм, а не метрика: показывает, ЧЕМ
    # именно отличаются прогоны, когда суммы утонули в шуме отбора. Гипотеза
    # 07.08: расширенный поиск виснет не ЧАЩЕ, а ТЯЖЕЛЕЕ - находит конфиги,
    # которые едут на больших сетках, лучше по IS и хуже в честном хвосте.
    if hang_a and hang_b:
        def _m(v):
            v = sorted(v)
            return v[len(v) // 2], sum(v) / len(v), 100 * sum(1 for x in v if x > 100) / len(v)
        ma, aa, fa_ = _m(hang_a)
        mb, ab, fb_ = _m(hang_b)
        print(f"\nЦЕНА ВИСЯКА (net - net_liq): эталон медиана {ma:.0f} "
              f"среднее {aa:.0f} доля>100 {fa_:.0f}%")
        print(f"{'':22}кандидат медиана {mb:.0f} среднее {ab:.0f} доля>100 {fb_:.0f}%")
        if aa and ab / aa > 1.5 and fb_ <= fa_ + 10:
            print("КАРТИНА: виснет НЕ ЧАЩЕ, а ТЯЖЕЛЕЕ - разница в хвосте, не в частоте")

    # IS ПРОТИВ OOS ПО ОТДЕЛЬНОСТИ. Сводная "эффективность переноса"
    # (OOS_recf / IS_recf) для этого вопроса обманчива: более широкий поиск
    # поднимает ЗНАМЕНАТЕЛЬ, поэтому отношение падает даже когда вне выборки
    # ничего не изменилось. Разложение убирает механическую часть - растущий
    # IS при падающем OOS есть подпись переподгонки, а растущий IS при
    # неизменном OOS означает всего лишь, что поиск стал лучше искать.
    def _recf(folds: dict) -> tuple:
        i, o = [], []
        for _k, v in folds.items():
            pairs = {r["run_id"]: r for r in (v.get("oos_rows") or []) if r.get("error") is None}
            for t in (v.get("is_top") or []):
                r = pairs.get(t.get("run_id"))
                if r is None or not t.get("is_recf") or r.get("oos_recf") is None:
                    continue
                i.append(t["is_recf"])
                o.append(r["oos_recf"])
        if not i:
            return None, None
        i.sort()
        o.sort()
        return i[len(i) // 2], o[len(o) // 2]

    ia, oa = _recf({k: fa[k] for k in common})
    ib, ob = _recf({k: fb[k] for k in common})
    if ia and ib and oa and ob:
        print(f"\nRECF по отдельности (медианы): IS {ia:.3f} -> {ib:.3f} (x{ib/ia:.2f}), "
              f"OOS {oa:.3f} -> {ob:.3f} (x{ob/oa:.2f})")
        if ib > ia and ob < oa:
            print("ПОДПИСЬ ПЕРЕПОДГОНКИ: на обучающем окне лучше, вне выборки хуже - "
                  "и это НЕ артефакт знаменателя, обе величины движутся сами")
        elif ib > ia:
            print("поиск стал лучше искать (IS выше), а OOS не пострадал - "
                  "падение сводной 'эффективности' тут было бы механическим")

    print("напоминание: смотреть ОБА числа - сумма может вырасти вместе с углублением "
          "худшего фолда, и это не улучшение, а перенос риска в хвост")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
