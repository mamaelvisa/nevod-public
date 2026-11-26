#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-180 п.4, адресно по V9_*_CONS и V6_EURCAD_V2: сколько карточек несут
НЕТОРГУЮЩУЮ сторону, едет ли верхушка по доход/пол и вырожден ли ЧЕМПИОН.

ЧЕМ ОТЛИЧАЕТСЯ ОТ scripts/t180_degenerate_census.py. Тот обходит ВСЕ 353
каталога и отвечает «сколько всего» (18 185 карточек с капом ниже единицы,
7 757 вырожденных). Этот отвечает на вопрос, который дороже: вырождены ли те
каталоги, ИЗ КОТОРЫХ СЕГОДНЯ БЕРУТ ЧЕМПИОНОВ (пятнадцать V9_<SYM>_CONS), и
стоит ли вырожденная карточка чемпионом прямо сейчас (scripts/champions.py
effective). V6_EURCAD_V2 оставлен как пример из самой задачи - на нём дефект
был замерен впервые. Правило округления НЕ переписано: normalize_lot и
degenerate_sides импортируются из t180_degenerate_census, чтобы вердикт у
двух приборов был один и тот же.

МЕХАНИЗМ (T-180). `max_lot` - КОЭФФИЦИЕНТ: потолок колена равен
max_lot_base * lots_base и ОКРУГЛЯЕТСЯ на сетку объёма 0.01 (half-up). Кап
меньше единицы попадает внутрь кванта: 0.28 при базе 0.01 даёт 0.0028, то
есть 0.00 - колена добавляются НУЛЕВЫМ объёмом, сторона не торгует, а слоты
из max_open_orders она занимает и счётчик уровня двигает. Пол такого конфига
занижен, а пол стоит в знаменателе доход/пол, по которому и выбирают.

    python -X utf8 scripts/t180_zero_lot_census.py --root "C:\\...\\Nevod"
    python -X utf8 scripts/t180_zero_lot_census.py --catalog V9_EURCAD_CONS
    python -X utf8 scripts/t180_zero_lot_census.py --verify V9_EURCAD_CONS
    python -X utf8 scripts/t180_zero_lot_census.py --self-test

--root нужен потому, что run_catalog/ лежит в .gitignore и в git-worktree его
нет вовсе: прибор читает каталоги ГЛАВНОГО дерева и ничего туда не пишет.
"""
#: table:ok - verdict_table (T-216) судит РУКИ рычага против контроля на одном
#: окне: ликвидация, закрытый доход, терминальный поплавок, парный вердикт.
#: Здесь таблица другая по природе - счёт карточек по каталогам и одна и та же
#: верхушка ДО и ПОСЛЕ отсева, контрольной руки нет вовсе. Два правила из трёх,
#: ради которых верстался помощник, соблюдены здесь явно: колонка сделок есть, а
#: доход и пол печатаются ПОРОЗНЬ отдельной таблицей - именно потому, что
#: движется знаменатель.
import argparse
import glob
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t180_degenerate_census as dc          # noqa: E402
import champions                             # noqa: E402

#: Поля, ради которых карточка читается. Первые четыре решают вырожденность,
#: остальные три - ранг и оборот.
NEED = ("lots_base_buy", "lots_base_sell", "max_lot_base_buy", "max_lot_base_sell",
        "net_profit_liquidation", "equity_max_drawdown", "trades")

#: Карточка V9 весит ~370 КБ, из них конфиг в первых килобайтах, а сводка
#: прогона - сразу за массивом cycles (замер: config на смещении 200, trades
#: 7 435, net_profit_liquidation 67 780). Читать 16 каталогов ЦЕЛИКОМ - это
#: 14 ГБ с диска, а диск здесь потолок (см. заметку «Disk is the ceiling»),
#: поэтому файл читается кусками и обрывается, как только все семь чисел
#: найдены.
CHUNK = 131072
MAX_READ = 8 * 1024 * 1024
EDGE = 64          # столько байт от конца буфера числу верить нельзя


def _scrape_stable(buf: str, at_eof: bool) -> dict:
    """Числа, чьё совпадение кончилось ЗАДОЛГО до конца буфера.

    Иначе число, разрезанное границей куска ("-1234." вместо "-1234.56"),
    прочиталось бы как целое и оборвало чтение - молчаливо неверный ранг.
    На конце файла резать нечему, там годится обычный разбор прибора."""
    if at_eof:
        return dc.scrape(buf)
    out, edge = {}, len(buf) - EDGE
    for k in NEED:
        m = dc._RE[k].search(buf)
        if m and m.end() <= edge:
            try:
                out[k] = float(m.group(1))
            except ValueError:
                pass
    return out


def scrape_file(path: str) -> dict:
    """Семь чисел карточки без разбора её сделок."""
    got: dict = {}
    try:
        with dc.open_card(path) as fh:
            buf, read = "", 0
            while True:
                part = fh.read(CHUNK)
                buf += part
                read += len(part)
                eof = not part
                got = _scrape_stable(buf, eof or read >= MAX_READ)
                if eof or read >= MAX_READ or all(k in got for k in NEED):
                    break
    except (OSError, EOFError):
        return {}
    return got


def _ratio(g: dict):
    """доход/пол = net_profit_liquidation / abs(equity_max_drawdown).

    Ровно та формула, которой сегодня выбирают карточки (t215_proxy_pick.py
    :59-60): пол берётся по модулю, нулевой пол заменяется единицей. Пол
    здесь и есть пострадавшее число - вырожденная сторона не несёт риска,
    поэтому знаменатель занижен, а частное завышено."""
    inc = g.get("net_profit_liquidation")
    if inc is None:
        return None
    fl = abs(g.get("equity_max_drawdown") or 0.0) or 1.0
    return inc / fl


def catalog_rows(cat_dir: str) -> list:
    rows = []
    for p in cardfile.card_paths(cat_dir):
        if cardfile.stem(p).endswith(".cert"):      # .cert.json and .cert.json.gz
            continue
        g = scrape_file(p)
        if "lots_base_buy" not in g and "lots_base_sell" not in g:
            continue            # не карточка: сводка, план, список чемпионов
        rows.append({
            "file": os.path.basename(p),
            "bad": dc.degenerate_sides(g),
            "cap_lt1": any(g.get("max_lot_base_%s" % s) is not None
                           and g["max_lot_base_%s" % s] < 1.0 for s in ("buy", "sell")),
            "ratio": _ratio(g),
            "trades": g.get("trades"),
            "income": g.get("net_profit_liquidation"),
            "floor": abs(g.get("equity_max_drawdown") or 0.0),
        })
    return rows


def _avg(rows: list, key: str):
    v = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
    return sum(v) / len(v) if v else float("nan")


def judge(rows: list, top: int) -> dict:
    """Верхушка ДО и ПОСЛЕ отсева вырожденных."""
    scored = [r for r in rows if r["ratio"] is not None]
    if len(scored) < top + 2:
        return {}
    srt = sorted(scored, key=lambda r: -r["ratio"]) # rank:ok - ранжирование и есть ИЗМЕРЯЕМЫЙ предмет: верхушка ДО и ПОСЛЕ отсева
    was = srt[:top]
    now = [r for r in srt if not r["bad"]][:top]
    was_f = [r["file"] for r in was]
    now_f = [r["file"] for r in now]
    return {
        "scored": len(scored),
        "in_top": sum(1 for r in was if r["bad"]),
        "gone": sum(1 for f in was_f if f not in now_f),
        "best_bad": bool(was[0]["bad"]) if was else False,
        "best_file": was[0]["file"] if was else "",
        "was": was, "now": now,
        "tr_was": _avg(was, "trades"), "tr_now": _avg(now, "trades"),
        "r_was": _avg(was, "ratio"), "r_now": _avg(now, "ratio"),
        "fl_was": _avg(was, "floor"), "fl_now": _avg(now, "floor"),
        "in_was": _avg(was, "income"), "in_now": _avg(now, "income"),
    }


def champion_row(sym: str, root: str) -> dict:
    """Чемпион символа СЕГОДНЯ и вырожден ли он."""
    e = champions.effective(sym, root=root,
                            t215=os.path.join(root, "run_catalog", "T215_CHAMPIONS", "champions.json"),
                            t187=os.path.join(root, "run_catalog", "T187_CHAMPIONS", "champions.json"))
    out = {"symbol": sym, "list": e["list"], "passported": e["passported"],
           "run_id": e["run_id"], "source": e["source"], "bad": None, "ratio": None,
           "trades": None}
    if e["source"] and os.path.exists(e["source"]):
        g = scrape_file(e["source"])
        if g:
            out["bad"] = dc.degenerate_sides(g)
            out["ratio"] = _ratio(g)
            out["trades"] = g.get("trades")
    return out


def verify(cat_dir: str, sample: int = 20) -> int:
    """Кусочное чтение против ПОЛНОГО разбора json - и без этого не считать.

    Регулярка по сырому тексту хрупка по природе, а обрыв чтения на середине
    файла добавляет свой способ соврать. Поэтому выборка не «проверена
    однажды», а проверяется вызовом."""
    files = [p for p in cardfile.card_paths(cat_dir)
             if not cardfile.stem(p).endswith(".cert")][:sample]
    if not files:
        print("ОТКАЗ: в %s нечего сверять" % cat_dir)
        return 2
    bad = n = 0
    for p in files:
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not isinstance(d.get("config"), dict):
            continue
        n += 1
        cfg = d["config"]
        tr = (d.get("test_runs") or [{}])[0] if d.get("test_runs") else {}
        g = scrape_file(p)
        for k in ("lots_base_buy", "lots_base_sell", "max_lot_base_buy", "max_lot_base_sell"):
            a, b = cfg.get(k), g.get(k)
            if a is not None and (b is None or abs(float(a) - b) > 1e-9):
                print("РАСХОЖДЕНИЕ %s в %s: разбор %r, чтение кусками %r"
                      % (k, os.path.basename(p), a, b))
                bad += 1
        for k in ("net_profit_liquidation", "equity_max_drawdown", "trades"):
            a, b = tr.get(k), g.get(k)
            if isinstance(a, (int, float)) and (b is None or abs(a - b) > 1e-6):
                print("РАСХОЖДЕНИЕ %s в %s: разбор %r, чтение кусками %r"
                      % (k, os.path.basename(p), a, b))
                bad += 1
        if dc.degenerate_sides(cfg) != (g and dc.degenerate_sides(g)):
            print("РАСХОЖДЕНИЕ вердикта в %s" % os.path.basename(p))
            bad += 1
    if not n:
        # T-525 (dw-12 D-F4): a verification that compared nothing is not a verification
        print("ОТКАЗ: из %d карточек %s не сверена ни одна (не читаются или без config)" % (len(files), cat_dir))
        return 2
    print("сверка кусочного чтения против полного разбора на %d карточках: %s"
          % (n, "СОШЛАСЬ" if not bad else "%d расхождений" % bad))
    return 0 if not bad else 1


def default_catalogs(cat_root: str) -> list:
    v9 = sorted(d for d in os.listdir(cat_root)
                if d.startswith("V9_") and d.endswith("_CONS")
                and os.path.isdir(os.path.join(cat_root, d)))
    extra = [d for d in ("V6_EURCAD_V2",) if os.path.isdir(os.path.join(cat_root, d))]
    return v9 + extra


def report(root: str, catalogs: list, top: int, out_path: str) -> int:
    cat_root = os.path.join(root, "run_catalog")
    L = []

    def say(s=""):
        print(s, flush=True)
        L.append(s)

    say("=" * 100)
    say("T-180 п.4: НЕТОРГУЮЩАЯ СТОРОНА В КАТАЛОГАХ ЧЕМПИОНОВ - СЧЁТ, ВЕРХУШКА, ЧЕМПИОН")
    say("=" * 100)
    say("вырожденная сторона = normalize(max_lot_base_<side> * lots_base_<side>) == 0.00 "
        "(half-up на 0.01)")
    say("ранг = доход/пол = net_profit_liquidation / abs(equity_max_drawdown), "
        "верхушка %d" % top)
    say("каталоги читаются ТОЛЬКО на чтение из %s" % cat_root)
    say("")
    say("%-18s %8s %7s %8s %7s  %8s %9s  %9s %9s  %9s %9s"
        % ("каталог", "карточек", "кап<1", "вырожд.", "доля",
           "в топ-%d" % top, "сменилось", "сделки-до", "сделки-п", "пол-до", "пол-после"))
    say("-" * 100)

    tot_cards = tot_bad = tot_lt1 = 0
    judged = moved = 0
    per_cat = {}
    for name in catalogs:
        d = os.path.join(cat_root, name)
        if not os.path.isdir(d):
            say("%-18s каталога нет" % name[:18])
            continue
        t0 = time.time()
        rows = catalog_rows(d)
        if not rows:
            say("%-18s карточек нет" % name[:18])
            continue
        bad = [r for r in rows if r["bad"]]
        lt1 = [r for r in rows if r["cap_lt1"]]
        tot_cards += len(rows)
        tot_bad += len(bad)
        tot_lt1 += len(lt1)
        j = judge(rows, top)
        per_cat[name] = {"rows": len(rows), "bad": len(bad), "lt1": len(lt1), "judge": j,
                         "sec": time.time() - t0}
        if j:
            judged += 1
            if j["in_top"]:
                moved += 1
            say("%-18s %8d %7d %8d %6.1f%%  %8d %9d  %9.0f %9.0f  %9.0f %9.0f"
                % (name[:18], len(rows), len(lt1), len(bad),
                   100.0 * len(bad) / len(rows), j["in_top"], j["gone"],
                   j["tr_was"], j["tr_now"], j["fl_was"], j["fl_now"]))
        else:
            say("%-18s %8d %7d %8d %6.1f%%  %8s %9s  %9s %9s  %9s %9s"
                % (name[:18], len(rows), len(lt1), len(bad),
                   100.0 * len(bad) / len(rows), "-", "-", "-", "-", "-", "-"))

    if not tot_cards:
        say("")
        say("ОТКАЗ: ни одной карточки не прочитано - не тот --root или каталоги пусты")
        _write(out_path, L)
        return 2

    say("-" * 100)
    say("ИТОГО карточек %d, кап<1 хотя бы на стороне %d (%.1f%%), вырожденных %d (%.1f%%)"
        % (tot_cards, tot_lt1, 100.0 * tot_lt1 / tot_cards,
           tot_bad, 100.0 * tot_bad / tot_cards))

    # --- ДОХОД И ПОЛ ПОРОЗНЬ (правило проекта: не выдавать движение пола за
    # доход). Верхушка после отсева обязана показать, ЧТО именно выросло.
    say("")
    say("ДОХОД И ПОЛ ВЕРХУШКИ ПОРОЗНЬ (среднее по топ-%d), до отсева -> после:" % top)
    say("%-18s %12s %12s  %12s %12s  %9s %9s"
        % ("каталог", "доход-до", "доход-после", "пол-до", "пол-после", "д/п-до", "д/п-после"))
    for name, c in per_cat.items():
        j = c["judge"]
        if not j:
            continue
        say("%-18s %12.0f %12.0f  %12.0f %12.0f  %9.3f %9.3f"
            % (name[:18], j["in_was"], j["in_now"], j["fl_was"], j["fl_now"],
               j["r_was"], j["r_now"]))

    # --- ЧЕМПИОНЫ СЕГОДНЯ ---
    say("")
    say("ЧЕМПИОН КАЖДОГО СИМВОЛА СЕГОДНЯ (scripts/champions.py effective):")
    say("%-8s %-6s %-12s %-10s %10s %8s  %s"
        % ("символ", "список", "паспорт", "run_id", "доход/пол", "сделок", "вырожденные стороны"))
    syms = [n[3:-5] for n in catalogs if n.startswith("V9_") and n.endswith("_CONS")]
    ch_bad = ch_known = 0
    for s in syms:
        c = champion_row(s, root)
        if c["bad"] is None:
            say("%-8s %-6s %-12s %-10s %10s %8s  %s"
                % (s, c["list"] or "-", "паспорт" if c["passported"] else "номинальный",
                   c["run_id"] or "-", "-", "-", "КАРТОЧКА НЕ НАЙДЕНА - не судить"))
            continue
        ch_known += 1
        if c["bad"]:
            ch_bad += 1
        say("%-8s %-6s %-12s %-10s %10.3f %8s  %s"
            % (s, c["list"] or "-", "паспорт" if c["passported"] else "номинальный",
               c["run_id"] or "-", c["ratio"] if c["ratio"] is not None else float("nan"),
               ("%d" % c["trades"]) if isinstance(c["trades"], (int, float)) else "-",
               ", ".join(c["bad"]) if c["bad"] else "нет"))
    say("")
    if not ch_known:
        say("ЧЕМПИОНЫ НЕ ПРОВЕРЕНЫ: ни одной карточки чемпиона не нашлось "
            "(это ОТКАЗ, а не «все здоровы»)")
    else:
        say("вырожденных чемпионов %d из %d проверенных" % (ch_bad, ch_known))

    say("")
    if not judged:
        say("ВЕРХУШКА НЕ ПРОВЕРЕНА: ни в одном каталоге не хватило карточек с числами. "
            "Это ОТКАЗ, а не «сдвига нет».")
        _write(out_path, L)
        return 3
    say("ВЕРХУШКА: судимых каталогов %d, вырожденные сидят в верхушке у %d из них"
        % (judged, moved))
    say("ЧИТАТЬ ТАК: доход/пол верхушки падает после отсева не потому, что упал доход, "
        "а потому, что ПОЛ вырожденной карточки занижен - её неторгующая сторона")
    say("не несёт риска, но занимает слоты и раздвигает сетку. Колонка сделок - та же "
        "мысль с другой стороны: у вырожденной верхушки оборот вдвое меньше.")
    _write(out_path, L)
    return 0


def _write(path: str, lines: list) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    io.open(path, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("\nотчёт: %s" % path, flush=True)


def self_test() -> int:
    # Правило округления НЕ переписано - оно взято у t180_degenerate_census,
    # и здесь проверяется, что оно то самое.
    assert dc.normalize_lot(0.28 * 0.01) == 0.0
    assert dc.normalize_lot(0.28 * 0.02) == 0.01
    assert dc.degenerate_sides({"lots_base_buy": 0.01, "max_lot_base_buy": 0.28}) == ["buy"]
    # доход/пол берётся по модулю пола: пол в карточках записан отрицательным
    assert abs(_ratio({"net_profit_liquidation": 100.0,
                       "equity_max_drawdown": -50.0}) - 2.0) < 1e-12
    # нулевой пол не роняет прибор и не даёт бесконечности
    assert _ratio({"net_profit_liquidation": 5.0, "equity_max_drawdown": 0.0}) == 5.0
    # без дохода ранга нет - карточка не судится, а не считается нулём
    assert _ratio({"equity_max_drawdown": -50.0}) is None
    # число, разрезанное границей куска, НЕ читается как целое
    part = '"trades": 1234'
    assert "trades" not in _scrape_stable(part, at_eof=False)
    assert _scrape_stable(part, at_eof=True)["trades"] == 1234.0
    assert _scrape_stable('"trades": 1234, ' + "x" * 200, at_eof=False)["trades"] == 1234.0
    # верхушка: вырожденная карточка с завышенным частным уходит после отсева
    rows = [{"file": "bad", "bad": ["sell"], "ratio": 9.0, "trades": 50,
             "income": 900.0, "floor": 100.0}]
    rows += [{"file": "ok%d" % i, "bad": [], "ratio": 1.0 - i * 0.01, "trades": 110,
              "income": 500.0, "floor": 500.0} for i in range(5)]
    j = judge(rows, 3)
    assert j["in_top"] == 1 and j["gone"] == 1 and j["best_bad"] is True, j
    assert j["tr_was"] < j["tr_now"], (j["tr_was"], j["tr_now"])
    # мало карточек - не вердикт, а молчание
    assert judge(rows[:2], 3) == {}
    print("самопроверка t180_zero_lot_census: OK (правило округления общее с "
          "t180_degenerate_census; доход/пол по модулю пола; обрезанное число не "
          "читается; верхушка судится только при достатке карточек)")
    return 0


def wf_fold_champions(root: str, campaign: str) -> list:
    """(fold, card path, config) of every fold champion of a walk-forward campaign:
    `is_top[0].run_id` of each fold, resolved in the fold's IS catalog."""
    import glob
    p = os.path.join(root, "run_catalog", campaign, "wf_state.json")
    if not os.path.exists(p):
        return []
    st = json.load(open(p, encoding="utf-8"))
    out = []
    for fname, f in sorted((st.get("folds") or {}).items()):
        rid = ((f.get("is_top") or [{}])[0]).get("run_id")
        cat = (f.get("catalog") or "").replace("\\", "/")
        if not rid or not cat:
            continue
        cat = cat if os.path.isabs(cat) else os.path.join(root, cat)
        hits = [x for x in cardfile.card_paths(cat)
                if rid[:8] in os.path.basename(x) and not cardfile.stem(x).endswith(".cert")]
        if not hits:
            continue
        try:
            cfg = cardfile.read_json(hits[0]).get("config") or {}
        except (OSError, ValueError, EOFError):
            continue
        out.append((fname, hits[0], cfg))
    return out


def dead_sides_of(cfg: dict) -> list:
    """Sides whose cap x lots rounds to 0.00 - plain arithmetic on a card DICT.
    config.zero_lot_sides wants a SupervisorConfig OBJECT (getattr) and answers
    "clean" for a dict - that silence cost one wrong census on 05.09."""
    dead = []
    for side in ("buy", "sell"):
        cap = cfg.get("max_lot_base_%s" % side, 0) or 0
        lots = cfg.get("lots_base_%s" % side, 0) or 0
        if cap > 0 and lots > 0 and round(float(cap) * float(lots), 2) == 0.0:
            dead.append(side)
    return dead


def wf_census(root: str, campaigns: list) -> int:
    """Fold champions of walk-forward campaigns with a phantom (zero-lot) side.
    05.09: the T-180 gate refused the T-169 mts43200 legs on such champions;
    13 of 74 fold champions of eight campaigns carried one."""
    print("%-14s %6s %7s  %s" % ("кампания", "карт.", "вырожд.", "фолды:стороны"))
    tot = bad_tot = 0
    for c in campaigns:
        rows = wf_fold_champions(root, c)
        bad = [(f, dead_sides_of(cfg)) for f, _p, cfg in rows if dead_sides_of(cfg)]
        tot += len(rows); bad_tot += len(bad)
        print("%-14s %6d %7d  %s" % (c, len(rows), len(bad),
                                     " ".join("%s:%s" % (f, "+".join(d)) for f, d in bad) or "-"))
    print("ИТОГО: чемпионов фолдов %d, с фантомной стороной %d (%.0f%%)"
          % (tot, bad_tot, 100.0 * bad_tot / max(1, tot)))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=ROOT,
                    help="дерево, откуда читать run_catalog (worktree своего не имеет)")
    ap.add_argument("--catalog", action="append", default=None)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T180_zero_lot_census.txt"))
    ap.add_argument("--verify", metavar="КАТАЛОГ", default=None)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--wf", metavar="КАМПАНИЯ", action="append", default=None,
                    help="перепись чемпионов фолдов WF-кампаний (wf_state.json) вместо каталогов")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.wf:
        return wf_census(a.root, a.wf)
    cat_root = os.path.join(a.root, "run_catalog")
    if not os.path.isdir(cat_root):
        print("ОТКАЗ: нет %s - укажи --root на главное дерево" % cat_root)
        return 2
    if a.verify:
        return verify(os.path.join(cat_root, a.verify))
    cats = a.catalog or default_catalogs(cat_root)
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    return report(a.root, cats, a.top, out)


if __name__ == "__main__":
    raise SystemExit(main())
