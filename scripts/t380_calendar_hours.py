# -*- coding: utf-8 -*-
"""T-380, ВЕТКА «КАЛЕНДАРЬ ПО ЧАСАМ»: всё, что считается из одного поля open_time.

ЗАКАЗ ОПЕРАТОРА 20.09 дословно: "или окажется таковой у тикера, или окажется
событиями после заседания ФРС, ролловера, новогодних праздников, новости и
слухи и т.д. Давай эту тему выскребем до дна". Эта ветка берёт БЕСПЛАТНУЮ
половину: час рождения, день недели, ролловер, среду с тройным свопом, конец
месяца и квартала, праздники и тонкую ликвидность. Ни одного задания ферме,
ни одного запуска движка - только чтение карточек и арифметика.

КОНСТРУКЦИЯ ОБЪЯВЛЕНА ДО СЧЁТА И НЕ МЕНЯЕТСЯ ПОСЛЕ ТОГО, КАК ОТВЕТ УВИДЕН.

1. ФАТАЛЬНАЯ КОРЗИНА (выбрано ОДНО из трёх разрешённых определений):
   корзина, ПРОЖИВШАЯ СВЫШЕ 720 ЧАСОВ. Выбор назван вслух и обоснован: блок
   стоп-аута есть лишь у 28 975 карточек и смертей в нём 45 (T-366) - парного
   подбора из такой популяции не построить; "не закрыта на конец окна" есть
   ЧАСТНЫЙ СЛУЧАЙ этого определения при пункте 2 ниже.

2. ЦЕНЗУРА ОКНА ЗАКРЫТА СТРУКТУРНО, А НЕ ОГОВОРКОЙ. Корзина, рождённая
   позже чем за 720 ч до конца окна, ФИЗИЧЕСКИ не может прожить 720 ч, и её
   нельзя класть в контроль: иначе признак "рождён в конце окна" станет
   признаком "не фатальна", а конец окна у половины корпуса - это май-июнь,
   то есть календарный артефакт прямо в предмете измерения. Поэтому в
   популяцию (и фатальных, И контрольных) входят ТОЛЬКО корзины с
   open_time <= конец окна - 720 ч. При таком отборе незакрытая корзина
   автоматически прожила >= 720 ч и считается фатальной без домысла.

3. ПАРНЫЙ ПОДБОР: каждой фатальной подбирается контроль ТОЙ ЖЕ глубины
   (levels), ТОГО ЖЕ символа, ТОЙ ЖЕ стороны И ИЗ ТОЙ ЖЕ КАРТОЧКИ. Карточка
   добавлена к трём обязательным ключам сознательно: T-366 показал, что
   смерти сгруппированы по кампаниям (xau_news_pause 11, side_lot 8,
   xau_seasonal 6), и сравнение через карточки сравнило бы кампании. Внутри
   карточки совпадают ещё и конфиг, и лента, и окно. Контроль выбирается
   посеянным ГСЧ среди годных, 1:1, без возврата.

4. СЧЁТ ПАР, А НЕ ДОЛЯ КОРЗИН. Для двоичного признака считаются РАЗЛАДНЫЕ
   пары: b - признак у фатальной и нет у контроля, c - наоборот. Согласные
   пары не несут информации и в счёт не входят (Макнемар).

5. НУЛЬ ПЕРЕСТАНОВОЧНЫЙ И КЛАСТЕРНЫЙ. Монета 50/50 на пару неверна не только
   для признаков-сумм: пары внутри одной карточки берутся из одной ленты и
   одного конфига, и независимыми не являются. Поэтому ярлык "фатальная /
   контроль" переставляется ЦЕЛОЙ КАРТОЧКОЙ (один знак на карточку), а не
   парой. Наивный нуль печатается рядом - разница между ними и есть цена
   зависимости.

6. МНОЖЕСТВЕННОСТЬ НАЗВАНА И ПОПРАВЛЕНА. Семейство "час рождения" - это 24
   гипотезы, "день недели" - 7; внутри семейства берётся МАКСИМУМ |z| и
   сравнивается с распределением МАКСИМУМА той же перестановки (max-T), что
   и есть точная поправка внутри семейства. Между семействами и одиночными
   гипотезами - поправка Холма по 9 головам. Лучшая из двадцати за находку
   не выдаётся.

7. ПЕРЕНОСИМОСТЬ В ОБЕ СТОРОНЫ РАЗРЕЗА. Символы делятся на две половины
   (через один по алфавиту), и признак, переживший счёт, печатается на
   ОБЕИХ - разрез по символам, а не по датам, потому что разрез по датам
   разрезал бы сам предмет (август, декабрь).

Запуск:
    python -X utf8 scripts/t380_calendar_hours.py --self-test
    python -X utf8 scripts/t380_calendar_hours.py --per-dir 4 --perm 400   # мини
    python -X utf8 scripts/t380_calendar_hours.py --per-dir 60 --perm 4000
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import random
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CAT = os.path.join(ROOT, "run_catalog")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T380_calendar_hours.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T380_calendar_hours.txt")

#: определение фатальности - объявлено ДО счёта (см. шапку, п. 1)
FATAL_HOURS = 720.0
#: тот же порог служит отступом от конца окна (п. 2)
CENSOR_HOURS = 720.0
SEED = 20380


def stable_hash(s):
    """Устойчивый хэш строки. Встроенный генератор солится НА КАЖДЫЙ ПРОЦЕСС,
    и на нём отбор карточек и выбор контроля не воспроизводились между
    запусками: два мини-прогона с одними флагами дали разные b/c (49/81 и
    53/76). Поймано 20.09 сравнением двух мини, а не чтением кода."""
    return zlib.crc32(str(s).encode("utf-8")) & 0x7FFFFFFF


# ---------------------------------------------------------------------------
# чтение карточек
# ---------------------------------------------------------------------------

def card_run(card):
    """Блок прогона и список корзин: карточка бывает двух форм."""
    if not isinstance(card, dict):
        return None, None
    pay = card.get("payload")
    if isinstance(pay, dict) and isinstance(pay.get("cycles"), list) and pay["cycles"]:
        return pay, pay["cycles"]
    tr = card.get("test_runs")
    if (isinstance(tr, list) and tr and isinstance(tr[0], dict)
            and isinstance(tr[0].get("cycles"), list) and tr[0]["cycles"]):
        return tr[0], tr[0]["cycles"]
    return None, None


def card_window(run, card):
    """(начало, конец) окна прогона - или None, если карточка его не несёт."""
    if not isinstance(run, dict):
        return None
    p = run.get("period")
    if isinstance(p, (list, tuple)) and len(p) == 2 and p[0] and p[1]:
        return (str(p[0]), str(p[1]))
    a, b = run.get("date_from"), run.get("date_to")
    if a and b:
        return (str(a), str(b))
    w = card.get("window") if isinstance(card, dict) else None
    if isinstance(w, (list, tuple)) and len(w) == 2 and w[0] and w[1]:
        return (str(w[0]), str(w[1]))
    return None


def parse_ts(s):
    """'2025-01-02T10:00:00.033000000' -> datetime. Наносекунды отбрасываются."""
    if not s:
        return None
    s = str(s).strip().replace(" ", "T")
    if "." in s:
        head, frac = s.split(".", 1)
        frac = "".join(ch for ch in frac if ch.isdigit())[:6]
        s = head + ("." + frac if frac else "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# признаки - ВСЕ из одного поля open_time
# ---------------------------------------------------------------------------

def days_in_month(y, m):
    return (dt.date(y + (m == 12), (m % 12) + 1, 1) - dt.date(y, m, 1)).days


def features(t):
    """Двоичные признаки момента рождения. Список закрыт до счёта."""
    dim = days_in_month(t.year, t.month)
    tail = dim - t.day            # 0 - последний календарный день месяца
    f = {
        # ролловер: сервер переносит позиции в полночь, берём час до и после
        "rollover_pm1h": t.hour in (23, 0),
        # среда: у всех 59 символов swap_rollover3days == 3, перенос тройной
        "wednesday": t.weekday() == 2,
        "eom_last3d": tail <= 2,
        "eoq_last3d": (tail <= 2 and t.month in (3, 6, 9, 12)),
        "dec_last_week": (t.month == 12 and t.day >= 24),
        "jan_first_week": (t.month == 1 and t.day <= 7),
        "august": t.month == 8,
    }
    for h in range(24):
        f["hour_%02d" % h] = (t.hour == h)
    for d in range(7):
        f["wd_%d" % d] = (t.weekday() == d)
    return f


SINGLES = ["rollover_pm1h", "wednesday", "eom_last3d", "eoq_last3d",
           "dec_last_week", "jan_first_week", "august"]
FAM_HOUR = ["hour_%02d" % h for h in range(24)]
FAM_WD = ["wd_%d" % d for d in range(7)]
ALL_FEATS = SINGLES + FAM_HOUR + FAM_WD

RU = {
    "rollover_pm1h": "ролловер +-1 ч (часы 23 и 00)",
    "wednesday": "среда (тройной своп)",
    "eom_last3d": "последние 3 дня месяца",
    "eoq_last3d": "последние 3 дня квартала",
    "dec_last_week": "последняя неделя декабря (24-31)",
    "jan_first_week": "первая неделя января (1-7)",
    "august": "август",
}


# ---------------------------------------------------------------------------
# популяция и пары
# ---------------------------------------------------------------------------

#: ТРИ ПОДБОРА СРАЗУ, И ТРЕТИЙ ОТВЕЧАЕТ НА ВОПРОС "не прокси ли это простого".
#: base - обязательный ключ задачи (карточка, символ, сторона, глубина);
#: wd   - плюс ДЕНЬ НЕДЕЛИ: на нём судится ЧАС, и если часовой эффект был лишь
#:        пятницей, он тут исчезнет;
#: hr   - плюс ЧАС: на нём судится ДЕНЬ НЕДЕЛИ, и наоборот.
#: Стоит это одного прохода по клеткам карточки, то есть ничего.
PAIRSETS = ("base", "wd", "hr")


def pairs_of_card(cycles, win_end, rng, card_key, symbol):
    """Пары (фатальная, контроль) ОДНОЙ карточки, тремя подборами. И учёт.

    Учёт нужен целиком: сколько корзин было, сколько годных по цензуре,
    сколько фатальных и сколько фатальных НЕ получили пары.
    """
    cut = win_end - dt.timedelta(hours=CENSOR_HOURS)
    elig = []
    n_cyc = n_elig = n_fatal = n_late = 0
    for c in cycles:
        if not isinstance(c, dict):
            continue
        n_cyc += 1
        t = parse_ts(c.get("open_time"))
        if t is None:
            continue
        if t > cut:
            n_late += 1
            continue
        n_elig += 1
        lt = c.get("lifetime_hours")
        closed = c.get("closed")
        if closed is False or c.get("close_time") in (None, ""):
            fatal = True                      # не закрыта, а годной она стала
        else:                                 # только при open_time <= cut
            fatal = (lt is not None and float(lt) > FATAL_HOURS)
        if fatal:
            n_fatal += 1
        elig.append((int(c.get("direction") or 0), int(c.get("levels") or 0),
                     t, fatal))
    out = {k: [] for k in PAIRSETS}
    unpaired = 0
    by_depth = {}
    for setname in PAIRSETS:
        cells = {}
        for side, lev, t, fatal in elig:
            if setname == "wd":
                key = (side, lev, t.weekday())
            elif setname == "hr":
                key = (side, lev, t.hour)
            else:
                key = (side, lev)
            cells.setdefault(key, ([], []))[0 if fatal else 1].append(t)
        for key in sorted(cells):
            fat, ctl = cells[key]
            if not fat:
                continue
            side, lev = key[0], key[1]
            if setname == "base":
                d = by_depth.setdefault(lev, [0, 0])
                d[0] += len(fat)
            if not ctl:
                if setname == "base":
                    unpaired += len(fat)
                continue
            rng.shuffle(ctl)
            k = min(len(fat), len(ctl))
            if setname == "base":
                unpaired += len(fat) - k
                by_depth[lev][1] += k
            fat_sorted = sorted(fat)
            for i in range(k):
                out[setname].append({"card": card_key, "symbol": symbol,
                                     "side": side, "levels": lev,
                                     "f": fat_sorted[i], "c": ctl[i]})
    return out, {"cycles": n_cyc, "late": n_late, "eligible": n_elig,
                 "fatal": n_fatal, "pairs": len(out["base"]),
                 "unpaired": unpaired, "by_depth": by_depth}


def collect(per_dir=60, limit_cards=0, budget_s=0.0, quiet=False):
    """Обход каталога с КВОТОЙ НА ПАПКУ и посеянным отбором внутри папки.

    Квота, а не случайная выборка по всему списку: 123 768 карточек из 255 812
    стоят на одном окне 2025-01-01..2025-06-01, и пропорциональная выборка
    отдала бы половину корпуса одному окну, в котором нет ни августа, ни
    декабря. Квота уравнивает кампании, а не карточки, и это НАЗВАНО.
    """
    from python_bridge.catalog import cardfile
    t0 = time.time()
    by_dir = {}
    for dp, _dn, fns in os.walk(CAT):
        got = [f for f in fns if f.endswith(".json") or f.endswith(".json.gz")]
        if got:
            by_dir[dp] = sorted(got)
    chosen = []
    for dp in sorted(by_dir):
        fns = by_dir[dp]
        rng = random.Random(SEED ^ stable_hash(os.path.basename(dp)))
        idx = list(range(len(fns)))
        rng.shuffle(idx)
        for i in idx[:per_dir] if per_dir else idx:
            chosen.append(os.path.join(dp, fns[i]))
    chosen.sort()
    stat = {"dirs": len(by_dir), "files_total": sum(len(v) for v in by_dir.values()),
            "selected": len(chosen), "read": 0, "broken": 0, "no_cycles": 0,
            "no_window": 0, "with_pairs": 0, "cycles": 0, "late": 0,
            "eligible": 0, "fatal": 0, "unpaired": 0}
    prs = {k: [] for k in PAIRSETS}
    windows = {}
    depth = {}
    for n, path in enumerate(chosen):
        if limit_cards and stat["read"] >= limit_cards:
            break
        if budget_s and (time.time() - t0) > budget_s:
            stat["budget_hit"] = True
            break
        try:
            card = cardfile.read_json(path)
        except Exception:
            stat["broken"] += 1
            continue
        stat["read"] += 1
        run, cyc = card_run(card)
        if not cyc:
            stat["no_cycles"] += 1
            continue
        win = card_window(run, card)
        we = parse_ts(win[1]) if win else None
        if we is None:
            stat["no_window"] += 1
            continue
        sym = (card.get("symbol") or (run.get("symbol") if isinstance(run, dict) else None) or "?")
        key = os.path.relpath(path, CAT).replace("\\", "/")
        rng = random.Random(SEED ^ stable_hash(key))
        ps, acc = pairs_of_card(cyc, we, rng, key, sym)
        for k in ("cycles", "late", "eligible", "fatal", "unpaired"):
            stat[k] += acc[k]
        for lev, (nf, np_) in acc["by_depth"].items():
            d = depth.setdefault(lev, [0, 0])
            d[0] += nf
            d[1] += np_
        if ps["base"]:
            stat["with_pairs"] += 1
            for k in PAIRSETS:
                prs[k].extend(ps[k])
            windows[(win[0][:10], win[1][:10])] = windows.get((win[0][:10], win[1][:10]), 0) + 1
        if not quiet and stat["read"] % 2000 == 0:
            print("[t380] прочитано %d из %d, пар %d, время %.0f с"
                  % (stat["read"], len(chosen), len(prs["base"]), time.time() - t0),
                  flush=True)
    stat["seconds"] = round(time.time() - t0, 1)
    stat["windows"] = sorted(((n, "%s..%s" % w) for w, n in windows.items()), reverse=True)
    stat["by_depth"] = {int(k): v for k, v in sorted(depth.items())}
    return prs, stat


def save_pairs(path, psets, stat):
    """Снятые пары на диск: чтение корпуса стоит полчаса, счёт - секунды."""
    obj = {"stat": stat,
           "psets": {k: [[p["card"], p["symbol"], p["side"], p["levels"],
                          p["f"].isoformat(), p["c"].isoformat()]
                         for p in v] for k, v in psets.items()}}
    io.open(path, "w", encoding="utf-8").write(
        json.dumps(obj, ensure_ascii=False, default=str))


def load_pairs(path):
    obj = json.loads(io.open(path, encoding="utf-8").read())
    ps = {k: [{"card": r[0], "symbol": r[1], "side": r[2], "levels": r[3],
               "f": dt.datetime.fromisoformat(r[4]),
               "c": dt.datetime.fromisoformat(r[5])} for r in v]
          for k, v in obj["psets"].items()}
    st = obj["stat"]
    st["by_depth"] = {int(k): v for k, v in (st.get("by_depth") or {}).items()}
    st["windows"] = [tuple(w) for w in (st.get("windows") or [])]
    return ps, st


# ---------------------------------------------------------------------------
# парный счёт и перестановочный нуль
# ---------------------------------------------------------------------------

def featvec(t):
    """Тот же список признаков, но числом: (час, день недели, битовая маска).

    Словарь на каждую корзину съедал бы корпус целиком; содержимое обязано
    совпадать с features() - это приколочено самопроверкой, а не обещанием.
    """
    dim = days_in_month(t.year, t.month)
    tail = dim - t.day
    m = 0
    if t.hour in (23, 0):
        m |= 1
    if t.weekday() == 2:
        m |= 2
    if tail <= 2:
        m |= 4
        if t.month in (3, 6, 9, 12):
            m |= 8
    if t.month == 12 and t.day >= 24:
        m |= 16
    if t.month == 1 and t.day <= 7:
        m |= 32
    if t.month == 8:
        m |= 64
    return t.hour, t.weekday(), m


#: УРОВНИ КЛАСТЕРА. Добавлены ПОСЛЕ мини-прогона и в СТРОГУЮ сторону, что
#: названо вслух: карточка оказалась слишком мелкой единицей зависимости -
#: 2500 карточек одной кампании стоят на ОДНОЙ ленте и на почти одном
#: конфиге, и одна и та же корзина попадает в сотни из них. Поэтому нуль
#: считается на трёх уровнях сразу: карточка, кампания (папка каталога) и
#: СИМВОЛ. Последний - самый честный и самый жестокий: символов два десятка.
def cluster_key(pair, level):
    if level == "card":
        return pair["card"]
    if level == "campaign":
        return pair["card"].split("/")[0]
    return pair["symbol"]


def discordance(prs, feats=ALL_FEATS, level="card"):
    """Для каждого признака: вклад КАЖДОГО КЛАСТЕРА d = (b - c) внутри него.

    Возвращает {признак: {кластер: d}} и суммарные b, c.
    """
    idx = {f: i for i, f in enumerate(feats)}
    per_card = {f: {} for f in feats}
    bc = {f: [0, 0] for f in feats}
    sing_rows = [idx.get(f) for f in SINGLES]
    hour_rows = [idx.get("hour_%02d" % h) for h in range(24)]
    wd_rows = [idx.get("wd_%d" % d) for d in range(7)]
    cache = {}
    for p in prs:
        card = cluster_key(p, level)
        for key in ("f", "c"):
            t = p[key]
            if t not in cache:
                cache[t] = featvec(t)
        hf, wf, mf = cache[p["f"]]
        hc, wc, mc = cache[p["c"]]
        diff = mf ^ mc
        if diff:
            for bit in range(7):
                if not (diff >> bit) & 1:
                    continue
                r = sing_rows[bit]
                if r is None:
                    continue
                f = feats[r]
                a = bool((mf >> bit) & 1)
                per_card[f][card] = per_card[f].get(card, 0) + (1 if a else -1)
                bc[f][0 if a else 1] += 1
        if hf != hc:
            for r, sgn in ((hour_rows[hf], 1), (hour_rows[hc], -1)):
                if r is None:
                    continue
                f = feats[r]
                per_card[f][card] = per_card[f].get(card, 0) + sgn
                bc[f][0 if sgn > 0 else 1] += 1
        if wf != wc:
            for r, sgn in ((wd_rows[wf], 1), (wd_rows[wc], -1)):
                if r is None:
                    continue
                f = feats[r]
                per_card[f][card] = per_card[f].get(card, 0) + sgn
                bc[f][0 if sgn > 0 else 1] += 1
    return per_card, bc


def perm_single(dmap, B, rng):
    """Двусторонний p для ОДНОГО признака: знак переставляется карточкой."""
    ds = [v for v in dmap.values() if v]
    S = sum(ds)
    if not ds:
        return S, 1.0, 1.0
    hit = 0
    for _ in range(B):
        s = 0
        for d in ds:
            s += d if rng.getrandbits(1) else -d
        if abs(s) >= abs(S):
            hit += 1
    p_cluster = (1 + hit) / (1.0 + B)
    # наивный нуль (монета на ПАРУ, зависимость не учтена) - для сравнения
    n = sum(abs(d) for d in ds)
    b = (n + S) // 2
    p_naive = binom_two_sided(int(b), int(n))
    return S, p_cluster, p_naive


def perm_all(per_card, B, seed, feats=ALL_FEATS, chunk=256):
    """ОДНА перестановочная машина на все признаки сразу, на numpy.

    Знак ставится КАРТОЧКЕ (кластер), и один и тот же расклад знаков идёт на
    все признаки: так внутри семейства сохраняется зависимость (корзина
    рождена ровно в один час), а max-T получает свой честный нуль.
    """
    import numpy as np
    cards = sorted({c for f in feats for c in per_card[f]})
    ci = {c: i for i, c in enumerate(cards)}
    nf, nc = len(feats), len(cards)
    if nc == 0:
        return None
    D = np.zeros((nf, nc), dtype=np.float32)
    for i, f in enumerate(feats):
        for c, v in per_card[f].items():
            if v:
                D[i, ci[c]] = v
    S = D.sum(axis=1)
    V = (D * D).sum(axis=1)
    rs = np.random.RandomState(seed & 0x7FFFFFFF)
    hits = np.zeros(nf, dtype=np.int64)
    fam_rows = {"hour": [feats.index(f) for f in FAM_HOUR if f in feats],
                "weekday": [feats.index(f) for f in FAM_WD if f in feats]}
    fam_obs, fam_hit = {}, {}
    for name, rows in fam_rows.items():
        rr = [r for r in rows if V[r] > 0]
        fam_rows[name] = rr
        fam_obs[name] = float(np.max(np.abs(S[rr] / np.sqrt(V[rr])))) if rr else 0.0
        fam_hit[name] = 0
    done = 0
    while done < B:
        b = min(chunk, B - done)
        E = (rs.randint(0, 2, size=(nc, b)).astype(np.float32) * 2.0 - 1.0)
        P = D @ E                                   # (nf x b)
        hits += (np.abs(P) >= np.abs(S)[:, None] - 1e-9).sum(axis=1)
        for name, rr in fam_rows.items():
            if not rr:
                continue
            Z = np.abs(P[rr]) / np.sqrt(V[rr])[:, None]
            fam_hit[name] += int((Z.max(axis=0) >= fam_obs[name] - 1e-9).sum())
        done += b
    out = {"cards": nc,
           "p": {feats[i]: (1 + int(hits[i])) / (1.0 + B) for i in range(nf)},
           "S": {feats[i]: float(S[i]) for i in range(nf)},
           "z": {feats[i]: (float(S[i] / math.sqrt(V[i])) if V[i] > 0 else 0.0)
                 for i in range(nf)},
           "family": {}}
    for name, rr in fam_rows.items():
        if not rr:
            out["family"][name] = None
            continue
        zz = {feats[r]: out["z"][feats[r]] for r in rr}
        # rank:ok - максимум |z| берётся как СТАТИСТИКА max-T, а не как отбор
        # признака вперёд: её нуль считается максимумом той же перестановки,
        # то есть поправка на выбор уже сидит внутри числа
        top = max(zz, key=lambda k: abs(zz[k]))
        out["family"][name] = {"stat": round(fam_obs[name], 3),
                               "p": (1 + fam_hit[name]) / (1.0 + B),
                               "top": top, "top_z": round(zz[top], 3),
                               "z": {k: round(v, 3) for k, v in zz.items()},
                               "cards": nc}
    return out


def binom_two_sided(b, n):
    """Наивный двусторонний биномиальный p, В ЛОГАРИФМАХ.

    Считался напрямую через math.comb и лёг на полном корпусе: C(20000, k)
    не помещается во float, и прогон умер ПОСЛЕ 29 минут чтения. Ошибка
    стоила дорого ровно потому, что вылезла на масштабе, которого мини не
    видел, - поэтому у неё теперь есть своя проверка на n = 40000.
    Величина эта заведомо НЕВЕРНА как нуль (пары зависимы) и печатается
    только затем, чтобы видеть цену зависимости.
    """
    if n <= 0:
        return 1.0
    k = min(b, n - b)
    lg = math.lgamma
    terms = [lg(n + 1) - lg(i + 1) - lg(n - i + 1) for i in range(k + 1)]
    m = max(terms)
    s = m + math.log(sum(math.exp(x - m) for x in terms))
    logp = math.log(2.0) + s - n * math.log(2.0)
    if logp >= 0.0:
        return 1.0
    return math.exp(logp) if logp > -700.0 else 0.0


def holm(pvals):
    """Поправка Холма: возвращает {имя: p_adj}."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out = {}
    run = 0.0
    for i, (k, p) in enumerate(items):
        adj = min(1.0, (m - i) * p)
        run = max(run, adj)
        out[k] = round(run, 4)
    return out


# ---------------------------------------------------------------------------
# отчёт
# ---------------------------------------------------------------------------

def independent_cells(prs, f):
    """Сколько РАЗНЫХ (символ, год) стоят за разладными парами признака.

    Пар может быть тысяча, а событий, их породивших, - шесть. Это число и
    есть честный счёт независимых наблюдений для конкретного признака.
    """
    cells = set()
    for p in prs:
        ff = features(p["f"])[f]
        fc = features(p["c"])[f]
        if ff == fc:
            continue
        t = p["f"] if ff else p["c"]
        cells.add((p["symbol"], t.year))
    return len(cells)


def prevalence(prs, f):
    """Насколько признак вообще РАСПРОСТРАНЁН - и у фатальных, и у контролей.

    Без этого числа доля b/(b+c) обманывает: признак может побеждать в 71%
    разладных пар и при этом покрывать полтора процента фатальных корзин, то
    есть не покупать ничего. Покрытие - это то, ради чего правило строится.
    """
    n = len(prs)
    if not n:
        return {"n": 0, "fatal": None, "ctrl": None, "lift": None}
    nf = nc = 0
    for p in prs:
        if features(p["f"])[f]:
            nf += 1
        if features(p["c"])[f]:
            nc += 1
    return {"n": n, "fatal": round(nf / n, 4), "ctrl": round(nc / n, 4),
            "lift": (round(nf / nc, 2) if nc else None),
            "n_fatal": nf, "n_ctrl": nc}


def per_symbol_signs(prs, f):
    """Знаковый счёт ПО СИМВОЛАМ - тот же вопрос на уровне независимости.

    Перестановка на уровне символа уже считает S = sum(b - c) по символам,
    но одно большое слагаемое может тащить сумму. Счёт символов, у которых
    b > c, этого не умеет: он видит ШИРИНУ явления, а не его массу. Это
    ровно правило "публикуй правило, а не список" - список символов тут не
    печатается, печатается счёт.
    """
    per = {}
    for p in prs:
        a = features(p["f"])[f]
        c = features(p["c"])[f]
        if a == c:
            continue
        d = per.setdefault(p["symbol"], [0, 0])
        d[0 if a else 1] += 1
    up = sum(1 for v in per.values() if v[0] > v[1])
    dn = sum(1 for v in per.values() if v[0] < v[1])
    tie = len(per) - up - dn
    return {"symbols": len(per), "up": up, "down": dn, "tie": tie,
            "p": binom_two_sided(min(up, dn), up + dn)}


def analyse(prs, B=4000, seed=SEED, level="card"):
    per_card, bc = discordance(prs, level=level)
    pa = perm_all(per_card, B, seed)
    res = {"singles": {}, "families": {}}
    praw = {}
    if pa is None:
        res["holm"] = {}
        return res
    for f in SINGLES:
        b, c = bc[f]
        n = b + c
        res["singles"][f] = {
            "b": b, "c": c, "S": pa["S"][f],
            "share": round(b / n, 3) if n else None,
            "cards": len([1 for v in per_card[f].values() if v]),
            "p_cluster": round(pa["p"][f], 4),
            "p_naive": round(binom_two_sided(b, n), 8)}
        praw[f] = pa["p"][f]
    for name in ("hour", "weekday"):
        r = pa["family"].get(name)
        res["families"][name] = r
        if r:
            praw["family_" + name] = r["p"]
            r["bc"] = {f: bc[f] for f in r["z"]}
    res["holm"] = holm(praw)
    res["perm_cards"] = pa["cards"]
    res["level"] = level
    return res


def split_halves(prs, by="symbol"):
    """Разрез корпуса надвое. ДВА разреза, и оба нужны:

    * по СИМВОЛУ - переносится ли признак на ЧУЖИЕ пары валют;
    * по ЧЁТНОСТИ КАМПАНИИ - повторяется ли он на других конфигах ТЕХ ЖЕ
      символов. Разрез по ДАТАМ сознательно не делается: он разрезал бы сам
      предмет измерения (август, декабрь).
    """
    if by == "symbol":
        keys = sorted({p["symbol"] for p in prs})
        a = set(keys[0::2])
        sel = lambda p: p["symbol"] in a
    else:
        keys = sorted({p["card"].split("/")[0] for p in prs})
        a = set(keys[0::2])
        sel = lambda p: p["card"].split("/")[0] in a
    return ([p for p in prs if sel(p)], [p for p in prs if not sel(p)],
            sorted(a), [k for k in keys if k not in a])


def hour_agreement(ha, hb):
    """Согласие ЧАСОВОГО профиля между половинами разреза: rho Спирмена по 24.

    Это и есть предпроверка ранжирования для семейства часов: если профиль
    не переносится с половины на половину, верхний час - шум, и пользоваться
    им вперёд нельзя, ни его верхом, ни его средним.
    """
    za = (ha.get("families", {}).get("hour") or {}).get("z")
    zb = (hb.get("families", {}).get("hour") or {}).get("z")
    if not za or not zb:
        return None
    keys = sorted(set(za) & set(zb))
    if len(keys) < 5:
        return None
    xa = [za[k] for k in keys]
    xb = [zb[k] for k in keys]

    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for pos, i in enumerate(order):
            r[i] = pos + 1.0
        return r
    ra, rb = rank(xa), rank(xb)
    n = len(keys)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((ra[i] - ma) * (rb[i] - mb) for i in range(n))
    den = math.sqrt(sum((ra[i] - ma) ** 2 for i in range(n))
                    * sum((rb[i] - mb) ** 2 for i in range(n)))
    rho = num / den if den else 0.0
    # rank:ok - берём верхний час только ДЛЯ ПЕЧАТИ рядом с rho, решение о
    # пользе признака принимает rho, а не верх списка
    top_a = max(za, key=lambda k: abs(za[k]))
    top_b = max(zb, key=lambda k: abs(zb[k]))
    return {"rho": round(rho, 3), "n": n, "top_a": top_a, "top_b": top_b,
            "top_a_in_b": round(zb.get(top_a, 0.0), 2),
            "top_b_in_a": round(za.get(top_b, 0.0), 2)}


def render(stat, levels, prs, splits, ctrl=None):
    """Отчёт. Порядок разделов: покрытие -> счёт -> нуль -> перенос -> границы."""
    res = levels["card"]
    L = []
    A = L.append
    A("T-380, ВЕТКА КАЛЕНДАРЯ ПО ЧАСАМ: ЧТО В МОМЕНТЕ РОЖДЕНИЯ ДЕЛАЕТ КОРЗИНУ ФАТАЛЬНОЙ")
    A("")
    A("ОПРЕДЕЛЕНИЯ ОБЪЯВЛЕНЫ ДО СЧЁТА И НЕ МЕНЯЛИСЬ:")
    A("  ФАТАЛЬНАЯ = корзина, прожившая свыше %d ч (одно из трёх разрешённых" % int(FATAL_HOURS))
    A("  определений; выбрано это, потому что смертей по стоп-ауту во всём архиве 45,")
    A("  и парного подбора из них не построить - T-366).")
    A("  В популяцию входят только корзины с open_time <= конец окна - %d ч:" % int(CENSOR_HOURS))
    A("  иначе 'рождена в конце окна' стало бы признаком 'не фатальна'.")
    A("  ПАРА = та же карточка, тот же символ, та же сторона, та же глубина.")
    A("")
    A("ПОКРЫТИЕ (а не заявление):")
    A("  файлов в каталоге %d, папок %d, квота на папку дала %d,"
      % (stat["files_total"], stat["dirs"], stat["selected"]))
    A("  ПРОЧИТАНО %d карточек за %.0f с; без корзин %d, без окна %d, не разобралось %d."
      % (stat["read"], stat["seconds"], stat["no_cycles"], stat["no_window"], stat["broken"]))
    A("  корзин в прочитанном %d; отсечено цензурой конца окна %d; годных %d."
      % (stat["cycles"], stat["late"], stat["eligible"]))
    A("  ФАТАЛЬНЫХ %d (%.2f%% годных); пар построено %d; фатальных без пары %d (%.0f%%)."
      % (stat["fatal"], 100.0 * stat["fatal"] / max(1, stat["eligible"]),
         stat["pairs_built"], stat["unpaired"],
         100.0 * stat["unpaired"] / max(1, stat["fatal"])))
    A("  карточек с парами %d, кампаний %d, символов %d."
      % (stat["with_pairs"], stat["campaigns"], stat["symbols"]))
    A("")
    A("ПОЧЕМУ ФАТАЛЬНЫХ БЕЗ ПАРЫ ТАК МНОГО - ЭТО ГРАНИЦА КОРПУСА, А НЕ ОТБОР:")
    A("  у глубокой корзины в той же карточке часто НЕТ нефатальной той же глубины.")
    A("  глубина: фатальных / из них спарено")
    dep = stat.get("by_depth") or {}
    for lev in sorted(dep)[:16]:
        nf, np_ = dep[lev]
        A("    колен %-3d  %7d / %-7d  (%.0f%%)" % (lev, nf, np_, 100.0 * np_ / max(1, nf)))
    A("")
    A("НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ МЕНЬШЕ, ЧЕМ ПАР, И НУЛЬ СЧИТАЕТСЯ НА ТРЁХ УРОВНЯХ.")
    A("  пар %d, карточек %d, кампаний %d, символов %d; ЛЕНТА НА СИМВОЛ ОДНА,"
      % (stat["pairs_built"], stat["with_pairs"], stat["campaigns"], stat["symbols"]))
    A("  окна кампаний перекрываются, и календарь у всех них общий: декабрей в")
    A("  корпусе четыре, августов четыре. Это ГРАНИЦА КОРПУСА, её не лечит ни")
    A("  один прогон - сколько независимых лет есть, столько и есть.")
    A("  Карточка - слишком мелкая единица: тысячи карточек одной кампании стоят")
    A("  на ОДНОЙ ленте, и одна корзина попадает в сотни из них. Поэтому главный")
    A("  ответ даёт столбец СИМВОЛ - самый строгий и самый честный.")
    A("")
    A("ОДИНОЧНЫЕ ГИПОТЕЗЫ. b - признак у фатальной, c - у контроля; доля b/(b+c);")
    A("дальше p при трёх уровнях кластера и наивная монета на пару (она НЕВЕРНА,")
    A("печатается, чтобы видеть цену зависимости); Холм - по 9 головам, на уровне СИМВОЛ.")
    A("  %-30s %6s %6s %6s %6s %8s %8s %8s %9s %8s"
      % ("признак", "b", "c", "доля", "ячеек", "p_карт", "p_камп", "p_симв", "p_наив", "Холм"))
    for f in SINGLES:
        r = res["singles"][f]
        cells = independent_cells(prs, f)
        A("  %-30s %6d %6d %6s %6d %8.4f %8.4f %8.4f %9.2e %8.4f"
          % (RU[f], r["b"], r["c"],
             ("%.3f" % r["share"]) if r["share"] is not None else "n/a", cells,
             r["p_cluster"], levels["campaign"]["singles"][f]["p_cluster"],
             levels["symbol"]["singles"][f]["p_cluster"], r["p_naive"],
             levels["symbol"]["holm"].get(f, 1.0)))
    A("  'ячеек' - сколько РАЗНЫХ пар (символ, год) стоят за разладными парами:")
    A("  вот столько событий, а не тысяч корзин, на самом деле держат строку.")
    A("")
    A("ПОКРЫТИЕ - ГЛАВНОЕ ЧИСЛО ДЛЯ ПОЛЬЗЫ, А НЕ ДЛЯ ЗНАЧИМОСТИ.")
    A("Доля признака среди ФАТАЛЬНЫХ и среди КОНТРОЛЕЙ (те же %d пар):" % len(prs))
    A("  %-30s %10s %10s %8s" % ("признак", "у фаталь", "у контр", "во ск.раз"))
    for f in SINGLES:
        pv = prevalence(prs, f)
        A("  %-30s %9.2f%% %9.2f%% %8s"
          % (RU[f], 100.0 * (pv["fatal"] or 0), 100.0 * (pv["ctrl"] or 0),
             ("x%.2f" % pv["lift"]) if pv["lift"] else "n/a"))
    A("  Правило на редком признаке не спасает депозит: даже безошибочный запрет")
    A("  касается лишь той доли фатальных корзин, что стоит в столбце 'у фатальных'.")
    A("")
    A("ШИРИНА ЯВЛЕНИЯ: у скольких СИМВОЛОВ знак тот же. Масса суммы может")
    A("держаться на одном символе, счёт символов этого не умеет.")
    A("  %-30s %8s %8s %8s %9s" % ("признак", "симв", "b>c", "b<c", "p знак"))
    for f in SINGLES:
        s = per_symbol_signs(prs, f)
        A("  %-30s %8d %8d %8d %9.4f"
          % (RU[f], s["symbols"], s["up"], s["down"], s["p"]))
    A("")
    for name, title in (("hour", "ЧАС РОЖДЕНИЯ (24 гипотезы, max-T внутри семейства)"),
                        ("weekday", "ДЕНЬ НЕДЕЛИ (7 гипотез, max-T внутри семейства)")):
        r = res["families"].get(name)
        A(title + ":")
        if not r:
            A("  разладных пар нет - семейство не измеримо.")
            A("")
            continue
        rs = levels["symbol"]["families"].get(name) or {}
        rc = levels["campaign"]["families"].get(name) or {}
        A("  max |z| = %.3f; p(max-T): карточка %.4f, кампания %.4f, СИМВОЛ %.4f; Холм %.4f"
          % (r["stat"], r["p"], rc.get("p", 1.0), rs.get("p", 1.0),
             levels["symbol"]["holm"].get("family_" + name, 1.0)))
        A("  сильнейший член семейства: %s, z = %.3f, b/c = %d/%d"
          % (r["top"], r["top_z"], r["bc"][r["top"]][0], r["bc"][r["top"]][1]))
        items = sorted(r["z"].items(), key=lambda kv: -abs(kv[1]))[:6]
        A("  шесть крайних по |z| (ДЛЯ ГЛАЗА, не для вывода - см. перенос ниже):")
        for k, v in items:
            A("     %-10s z=%+6.2f  b/c = %d/%d" % (k, v, r["bc"][k][0], r["bc"][k][1]))
        A("")
    A("РАЗВЯЗКА ЧАСА И ДНЯ НЕДЕЛИ (не прокси ли один другого). Тот же подбор плюс")
    A("ещё один ключ: час судится на парах ОДНОГО дня недели, день недели - на парах")
    A("ОДНОГО часа. p на уровне кластера СИМВОЛ.")
    cc = ctrl or {}
    for tag, key, fam in (("ЧАС при равном дне недели", "hour_given_wd", "hour"),
                          ("ДЕНЬ НЕДЕЛИ при равном часе", "wd_given_hour", "weekday")):
        r = (cc.get(key) or {}).get("families", {}).get(fam) if cc.get(key) else None
        base = res["families"].get(fam) or {}
        if not r:
            A("  %-30s не измеримо" % tag)
            continue
        A("  %-30s max|z| %5.2f -> %5.2f; p(симв) %.4f -> %.4f; верх %s -> %s"
          % (tag, base.get("stat", 0.0), r["stat"],
             (levels["symbol"]["families"].get(fam) or {}).get("p", 1.0), r["p"],
             base.get("top", "-"), r["top"]))
    A("  пар в подборах: базовый %d, с днём недели %d, с часом %d."
      % (stat["pairs_built"], stat.get("pairs_wd", 0), stat.get("pairs_hr", 0)))
    A("")
    A("ПЕРЕНОС ЧАСОВОГО ПРОФИЛЯ - ПРЕДПРОВЕРКА ДО ЛЮБОГО ИСПОЛЬЗОВАНИЯ ЧАСА:")
    A("  час рождения - самый частый источник ложных находок, поэтому он судится")
    A("  не своим p, а тем, повторяется ли ПРОФИЛЬ 24 часов на чужой половине.")
    for tag, sp in splits.items():
        ag = sp.get("hour_agree")
        if not ag:
            A("  %-22s профиль не измерим (мало разладных пар)" % tag)
            continue
        A("  %-22s rho(24 часа) = %+0.3f; верх A = %s (в B z=%+0.2f); верх B = %s (в A z=%+0.2f)"
          % (tag, ag["rho"], ag["top_a"], ag["top_a_in_b"], ag["top_b"], ag["top_b_in_a"]))
    A("  порог из конституции: пользоваться ранжированием можно при rho > 0.4.")
    A("")
    A("ПЕРЕНОСИМОСТЬ ОДИНОЧНЫХ ПРИЗНАКОВ В ОБЕ СТОРОНЫ ОБОИХ РАЗРЕЗОВ")
    A("(доля b/(b+c) и число разладных пар в скобках):")
    A("  %-30s %13s %13s %13s %13s"
      % ("признак", "символы A", "символы B", "кампании A", "кампании B"))
    for f in SINGLES:
        cols = []
        for tag in ("по символам", "по кампаниям"):
            for side in ("A", "B"):
                r = splits[tag][side]["singles"].get(f)
                cols.append(("%.3f (%d)" % (r["share"], r["b"] + r["c"]))
                            if r and r["share"] is not None else "нет пар")
        A("  %-30s %13s %13s %13s %13s" % (RU[f], cols[0], cols[1], cols[2], cols[3]))
    A("  символы A: " + ", ".join(splits["по символам"]["keys_a"]))
    A("  символы B: " + ", ".join(splits["по символам"]["keys_b"]))
    A("")
    A("ОКНА, ДАВШИЕ ПАРЫ (первые 12 по числу карточек):")
    for n, w in stat["windows"][:12]:
        A("  %6d  %s" % (n, w))
    return chr(10).join(L)


# ---------------------------------------------------------------------------
# самопроверка: она обязана ЛОВИТЬ подсунутую поломку
# ---------------------------------------------------------------------------

def _synth(n_cards=40, n_per=120, hour_effect=0.0, seed=7, late_bias=True):
    """Синтетический корпус карточек: корзины с известным механизмом.

    hour_effect - доля фатальных, принудительно рождённых в час 03.
    late_bias - класть ли поздние (нецензурируемые) корзины: они нужны, чтобы
    проверить, что цензура конца окна вообще что-то делает.
    """
    rng = random.Random(seed)
    start = dt.datetime(2023, 1, 1)
    end = start + dt.timedelta(days=400)
    cards = []
    for ci in range(n_cards):
        cyc = []
        for _ in range(n_per):
            t = start + dt.timedelta(minutes=rng.randrange(0, 400 * 24 * 60))
            fatal = rng.random() < 0.10
            if fatal and rng.random() < hour_effect:
                t = t.replace(hour=3)
            lt = (800.0 + rng.random() * 400) if fatal else (rng.random() * 300)
            cyc.append({"direction": 1 if rng.getrandbits(1) else -1,
                        "levels": rng.randrange(1, 6),
                        "open_time": t.strftime("%Y-%m-%dT%H:%M:%S.000000000"),
                        "close_time": (t + dt.timedelta(hours=lt)).strftime("%Y-%m-%dT%H:%M:%S"),
                        "closed": True, "lifetime_hours": lt, "profit": 0.0})
        if late_bias:
            for _ in range(n_per // 2):
                t = end - dt.timedelta(hours=rng.random() * CENSOR_HOURS)
                cyc.append({"direction": 1, "levels": 3,
                            "open_time": t.strftime("%Y-%m-%dT%H:%M:%S.000000000"),
                            "close_time": end.strftime("%Y-%m-%dT%H:%M:%S"),
                            "closed": True, "lifetime_hours": 5.0, "profit": 0.0})
        cards.append({"symbol": "SYM%d" % (ci % 4),
                      "key": "card%03d" % ci, "cycles": cyc, "end": end})
    return cards


def _pairs_from_synth(cards, censor=True, which="base"):
    prs = []
    for c in cards:
        rng = random.Random(stable_hash(c["key"]))
        we = c["end"] if censor else c["end"] + dt.timedelta(hours=CENSOR_HOURS)
        ps, _acc = pairs_of_card(c["cycles"], we, rng, c["key"], c["symbol"])
        prs.extend(ps[which])
    return prs


def self_test() -> int:
    ok = True

    def say(name, good, extra=""):
        nonlocal ok
        print("  [%s] %s %s" % ("ok" if good else "ПРОВАЛ", name, extra))
        if not good:
            ok = False

    print("[t380] самопроверка")

    # 1. разбор времени и признаки
    t = parse_ts("2025-01-01T23:30:00.123456789")
    say("разбор времени с наносекундами", t == dt.datetime(2025, 1, 1, 23, 30, 0, 123456))
    f = features(dt.datetime(2024, 12, 31, 0, 5))
    say("31 декабря 00:05 - ролловер, конец месяца, конец квартала, декабрь",
        f["rollover_pm1h"] and f["eom_last3d"] and f["eoq_last3d"] and f["dec_last_week"])
    f2 = features(dt.datetime(2025, 2, 12, 12, 0))
    say("12 февраля 2025 12:00 - среда и НЕ конец месяца",
        f2["wednesday"] and not f2["eom_last3d"] and not f2["rollover_pm1h"])
    say("29 февраля високосного - последний день месяца",
        features(dt.datetime(2024, 2, 29, 9, 0))["eom_last3d"])

    # 1b. featvec обязан совпадать с features() на всём календаре, иначе
    #     быстрый путь тихо считает ДРУГИЕ признаки. Проверяется перебором
    #     четырёх лет по три часа, а не двумя примерами.
    bad = []
    tt = dt.datetime(2022, 6, 1, 0, 0)
    stop = dt.datetime(2026, 8, 1)
    while tt < stop:
        f = features(tt)
        h, w, m = featvec(tt)
        want = (tt.hour, tt.weekday(),
                sum((1 << i) for i, k in enumerate(SINGLES) if f[k]))
        if (h, w, m) != want:
            bad.append(tt)
            if len(bad) > 3:
                break
        tt += dt.timedelta(hours=3)
    say("быстрый featvec == медленный features на 4 годах", not bad, str(bad[:3]))

    # 2. ПОДСУНУТАЯ ПОЛОМКА N1: снять цензуру конца окна.
    #    В корпусе есть поздние короткие корзины; без цензуры они попадут в
    #    контроль и родят ложный "эффект" часа/конца окна. Прибор обязан
    #    показать РАЗНИЦУ: с цензурой поздних корзин в парах нет.
    cards = _synth(hour_effect=0.0)
    good = _pairs_from_synth(cards, censor=True)
    broken = _pairs_from_synth(cards, censor=False)
    cut = cards[0]["end"] - dt.timedelta(hours=CENSOR_HOURS)
    late_in_good = sum(1 for p in good if p["c"] > cut or p["f"] > cut)
    late_in_broken = sum(1 for p in broken if p["c"] > cut or p["f"] > cut)
    say("цензура окна: с нею поздних корзин в парах 0", late_in_good == 0,
        "(без цензуры их %d)" % late_in_broken)
    say("подсунутая поломка (цензура снята) ЛОВИТСЯ", late_in_broken > 0)

    # 3. НУЛЬ ПРОВЕРЯЕТСЯ КАЛИБРОВКОЙ, А НЕ ОДНИМ БРОСКОМ. Один нулевой корпус
    #    имеет полное право дать p = 0.013 - это и есть 1.3% хвост, и ловить
    #    им поломку нельзя (проверено 20.09: такая проверка покраснела на
    #    честном приборе). Считаем ДОЛЮ ложных тревог на 12 нулевых корпусах:
    #    исправный нуль даёт около 5%, сломанный - почти всегда.
    pv = []
    for s in range(12):
        cc = _synth(hour_effect=0.0, seed=200 + s)
        pv.append(analyse(_pairs_from_synth(cc, censor=True),
                          B=300, seed=900 + s)["families"]["hour"]["p"])
    fp = sum(1 for x in pv if x <= 0.05) / float(len(pv))
    say("ложных тревог часа на нулевых корпусах не больше трети", fp <= 0.34,
        "доля %.2f из 12, медиана p %.2f" % (fp, sorted(pv)[6]))

    # 4. МЕХАНИЗМ: если час 03 подсунут, прибор обязан его найти
    cards2 = _synth(hour_effect=0.60, seed=9)
    prs2 = _pairs_from_synth(cards2, censor=True)
    r1 = analyse(prs2, B=600, seed=11)
    say("подсунутый час 03 найден", r1["families"]["hour"]["p"] <= 0.01
        and r1["families"]["hour"]["top"] == "hour_03",
        "p=%.4f top=%s" % (r1["families"]["hour"]["p"], r1["families"]["hour"]["top"]))

    # 5. КЛАСТЕРНЫЙ НУЛЬ НЕ РАВЕН МОНЕТЕ. Подсовываем эффект, живущий ЦЕЛИКОМ
    #    в двух карточках: наивная монета объявит его находкой, кластерная
    #    перестановка обязана быть заметно скромнее.
    clus = []
    base = dt.datetime(2024, 3, 6, 12, 0)
    for ci in range(2):
        for i in range(150):
            clus.append({"card": "c%d" % ci, "symbol": "S", "side": 1, "levels": 3,
                         "f": base, "c": base + dt.timedelta(days=1)})
    dmap, bc = discordance(clus, ALL_FEATS)
    S, pc, pn = perm_single(dmap["wednesday"], 600, random.Random(3))
    say("кластерный нуль строже наивного на сгущённом эффекте", pc > 20 * pn,
        "p_класт=%.3f p_наив=%.2e" % (pc, pn))

    # 5b. Быстрая машина (numpy) обязана давать ТО ЖЕ, что медленная. Это
    #     ловит подсунутую поломку в матрице: если знак карточки перестанет
    #     быть общим на все признаки, p разъедутся.
    pa = perm_all(dmap, 4000, 5)
    _S2, pc2, _ = perm_single(dmap["wednesday"], 4000, random.Random(5))
    say("numpy-перестановка == построчной по p", abs(pa["p"]["wednesday"] - pc2) < 0.05,
        "numpy=%.3f строчная=%.3f" % (pa["p"]["wednesday"], pc2))

    # 6. Холм действительно поправляет
    h = holm({"a": 0.01, "b": 0.02, "c": 0.5})
    say("поправка Холма", h["a"] == 0.03 and h["b"] == 0.04 and h["c"] == 0.5, str(h))

    # 7. Пары строятся только внутри клетки (символ/сторона/глубина/карточка)
    cyc = [{"direction": 1, "levels": 3, "open_time": "2023-01-01T00:00:00",
            "close_time": "2023-03-01T00:00:00", "closed": True, "lifetime_hours": 1400.0},
           {"direction": -1, "levels": 3, "open_time": "2023-01-02T00:00:00",
            "close_time": "2023-01-03T00:00:00", "closed": True, "lifetime_hours": 24.0}]
    ps, acc = pairs_of_card(cyc, dt.datetime(2024, 1, 1), random.Random(1), "k", "S")
    say("контроль с ДРУГОЙ стороны не берётся в пару",
        ps["base"] == [] and acc["unpaired"] == 1)

    # 8. Незакрытая годная корзина считается фатальной без домысла
    cyc2 = [{"direction": 1, "levels": 2, "open_time": "2023-01-01T00:00:00",
             "close_time": None, "closed": False, "lifetime_hours": None},
            {"direction": 1, "levels": 2, "open_time": "2023-01-05T00:00:00",
             "close_time": "2023-01-06T00:00:00", "closed": True, "lifetime_hours": 24.0}]
    ps2, acc2 = pairs_of_card(cyc2, dt.datetime(2024, 1, 1), random.Random(1), "k", "S")
    say("незакрытая корзина - фатальная, пара построена",
        acc2["fatal"] == 1 and len(ps2["base"]) == 1)

    # 9. Подбор с ДОПОЛНИТЕЛЬНЫМ ключом обязан быть СТРОЖЕ, а не таким же:
    #    если ключ не применяется, наборы совпадут и развязка часа и дня
    #    недели окажется пустышкой, которая выглядит как проверка.
    cc = _synth(hour_effect=0.0, seed=17)
    nb = len(_pairs_from_synth(cc, which="base"))
    nw = len(_pairs_from_synth(cc, which="wd"))
    nh = len(_pairs_from_synth(cc, which="hr"))
    say("подбор с днём недели и с часом СТРОЖЕ базового", nw < nb and nh < nw,
        "база %d, +день %d, +час %d" % (nb, nw, nh))
    wd_ok = all(p["f"].weekday() == p["c"].weekday()
                for p in _pairs_from_synth(cc, which="wd"))
    hr_ok = all(p["f"].hour == p["c"].hour
                for p in _pairs_from_synth(cc, which="hr"))
    say("в наборе +день недели совпадает У КАЖДОЙ пары", wd_ok)
    say("в наборе +час совпадает час У КАЖДОЙ пары", hr_ok)

    # 9b. ПОДСУНУТАЯ ПОЛОМКА МАСШТАБА: наивный p через math.comb падал на
    #     n = 20000 (OverflowError) уже ПОСЛЕ 29 минут чтения. Проверка
    #     стоит миллисекунду и держит именно этот масштаб.
    known = abs(binom_two_sided(3, 10) - 0.34375) < 1e-12
    big = binom_two_sided(12000, 40000)
    say("наивный биномиальный p: точен на малом и НЕ ПАДАЕТ на n=40000",
        known and 0.0 <= big <= 1.0, "C(10) %.5f, n=40000 -> %.3g"
        % (binom_two_sided(3, 10), big))

    # 9c. ОТБОР ОБЯЗАН БЫТЬ ВОСПРОИЗВОДИМ МЕЖДУ ПРОЦЕССАМИ. Встроенный
    #     генератор хэша солится на каждый запуск - два мини с одними флагами
    #     дали разные b/c (49/81 и 53/76). Здесь приколочено конкретное
    #     число, а не слово 'детерминизм'.
    say("устойчивый хэш даёт одно и то же число всегда",
        stable_hash("V6_EURCAD_V2") == 639967971 and stable_hash("") == 0,
        "V6_EURCAD_V2 -> %d" % stable_hash("V6_EURCAD_V2"))

    # 10. Покрытие считается тем же списком признаков, что и счёт
    pv = prevalence([{"card": "k", "symbol": "S", "side": 1, "levels": 1,
                      "f": dt.datetime(2023, 12, 27, 0, 0),
                      "c": dt.datetime(2023, 7, 11, 12, 0)}], "dec_last_week")
    say("покрытие: 100% у фатальных, 0% у контролей",
        pv["fatal"] == 1.0 and pv["ctrl"] == 0.0)

    print("[t380] самопроверка: %s" % ("ВСЁ ЗЕЛЕНО" if ok else "ЕСТЬ ПРОВАЛЫ"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--per-dir", type=int, default=10)
    ap.add_argument("--limit-cards", type=int, default=0)
    ap.add_argument("--budget-s", type=float, default=0.0)
    ap.add_argument("--perm", type=int, default=4000)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--cache", default="",
                    help="файл со снятыми парами: есть - читаем его, нет - "
                         "пишем. Чтение корпуса стоит полчаса, арифметика "
                         "секунды, и падать второму не должно стоить первого")
    a = ap.parse_args()
    if getattr(a, "self_test"):
        return self_test()

    psets = stat = None
    if a.cache and os.path.exists(a.cache):
        psets, stat = load_pairs(a.cache)
        print("[t380] пары взяты из кэша %s: базовых %d"
              % (a.cache, len(psets["base"])), flush=True)
    if psets is None:
        psets, stat = collect(per_dir=a.per_dir, limit_cards=a.limit_cards,
                              budget_s=a.budget_s, quiet=a.quiet)
        if a.cache:
            save_pairs(a.cache, psets, stat)
            print("[t380] пары сохранены в %s" % a.cache, flush=True)
    prs = psets["base"]
    stat["pairs_built"] = len(prs)
    stat["pairs_wd"] = len(psets["wd"])
    stat["pairs_hr"] = len(psets["hr"])
    stat["symbols"] = len({p["symbol"] for p in prs})
    stat["campaigns"] = len({p["card"].split("/")[0] for p in prs})
    if not prs:
        print("[t380] пар нет - считать нечего")
        return 1
    levels = {lv: analyse(prs, B=a.perm, level=lv)
              for lv in ("card", "campaign", "symbol")}
    # РАЗВЯЗКА ЧАСА И ДНЯ НЕДЕЛИ: час судится на парах, совпадающих по дню
    # недели, день недели - на парах, совпадающих по часу
    ctrl = {"hour_given_wd": analyse(psets["wd"], B=a.perm, level="symbol")
            if psets["wd"] else None,
            "wd_given_hour": analyse(psets["hr"], B=a.perm, level="symbol")
            if psets["hr"] else None}
    splits = {}
    for tag, by in (("по символам", "symbol"), ("по кампаниям", "campaign")):
        ha, hb, ka, kb = split_halves(prs, by=by)
        ra = analyse(ha, B=600, level="symbol") if ha else {"singles": {}, "families": {}}
        rb = analyse(hb, B=600, level="symbol") if hb else {"singles": {}, "families": {}}
        splits[tag] = {"A": ra, "B": rb, "keys_a": ka, "keys_b": kb,
                       "hour_agree": hour_agreement(ra, rb)}
    txt = render(stat, levels, prs, splits, ctrl)
    io.open(OUT_TXT, "w", encoding="utf-8").write(txt + chr(10))
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
        {"stat": {k: v for k, v in stat.items() if k != "windows"},
         "windows": stat["windows"][:40],
         "levels": levels, "confound": ctrl,
         "splits": {k: {"A": v["A"], "B": v["B"], "keys_a": v["keys_a"],
                        "keys_b": v["keys_b"], "hour_agree": v["hour_agree"]}
                    for k, v in splits.items()}},
        ensure_ascii=False, default=str, indent=1))
    print(txt)
    print(chr(10) + "[t380] записано: %s и %s" % (OUT_TXT, OUT_JSON))
    return 0


if __name__ == "__main__":
    sys.exit(main())
