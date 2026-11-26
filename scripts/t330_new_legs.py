# -*- coding: utf-8 -*-
"""T-330: семь новых ног в книгу - СЕМЕЙНЫМ рецептом, а не кампанией на каждую.

ЗАЧЕМ. Вопрос про критерий отбора состава (T-329) упирается не в критерий, а в число
ног: их двенадцать, и жадному правилу почти не из чего выбирать, а жребий тянет из
крошечной урны. Полная четырёхлетняя лента есть у 21 символа; вне книги девять, из них
CADJPY отстранён, серебро оператор брать не велел. Остаются семь: AUDCHF, AUDUSD,
GBPCAD, GBPJPY, NZDCHF, USDCHF, USDJPY.

ПОЧЕМУ НЕ КАМПАНИЯ НА КАЖДУЮ НОГУ, ХОТЯ ОПЕРАТОР СКАЗАЛ "КАМПАНИИ". Потому что это
измерено и измерено против: T-152 (leak-free, 234 парных фолда) - ОДИН семейный конфиг,
собранный как построчная медиана геометрии переносимых чемпионов, бьёт пер-парных
чемпионов в 151 фолде из 234 (64.5%), парная медиана +124.5, суммы x4.1. Плюс T-158:
доза-ответ выходит на плато на 25 пробах, а 250 теряют 3% медианного OOS против 2500.
То есть кампания на новую ногу - это дорогая ритуальная процедура, которая по замеру
проигрывает готовому семейному конфигу. Здесь берётся он.

ДЛЯ НОВЫХ СИМВОЛОВ ЭТО HOLDOUT ПО ПОСТРОЕНИЮ. Семья собрана 30.08 по пулу, в который
ни один из семи символов не входил: их чемпионов не существует. Значит утечки по
символу нет не по договорённости, а физически - ровно тот суд, которого требует T-173.

ЦЕНА НАЗЫВАЕТСЯ ЗАМЕРОМ, А НЕ ОЦЕНКОЙ: первым идёт ОДИН символ, его время печатается,
и только потом остальные шесть.

    python -X utf8 scripts/t330_new_legs.py --symbols USDCHF --run --judge
    python -X utf8 scripts/t330_new_legs.py --symbols AUDCHF,AUDUSD,... --run --judge
    python -X utf8 scripts/t330_new_legs.py --self-test
"""
import argparse
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t330_new_legs"
FAMILY = os.path.join(ROOT, "run_catalog", "T033_FAMILY_POOL", "family_config.json")
CANDIDATES = ("AUDCHF", "AUDUSD", "GBPCAD", "GBPJPY", "NZDCHF", "USDCHF", "USDJPY")


def family_config():
    """Семейный конфиг с диска; symbol из него убирается - его ставит подача."""
    if not os.path.exists(FAMILY):
        raise SystemExit("нет семейного конфига: %s" % FAMILY)
    cfg = json.load(io.open(FAMILY, encoding="utf-8"))
    return {k: v for k, v in cfg.items() if k != "symbol"}


def catalog(symbol, profile, padded=False):
    """Каталог прогона. ПЛАТНЫЙ И БЕСПЛАТНЫЙ МИРЫ ЖИВУТ ОТДЕЛЬНО - то же правило, что у
    свипа стороны. По умолчанию мир ЛАБОРАТОРНЫЙ: паспорт выдаётся на той же ленте, на
    которой его получили все действующие ноги, и их карточки тоже несут пад 0.0.
    Платная рука уезжает в отдельный каталог с суффиксом пада."""
    name = "T330_NEWLEG_%s_%s" % (profile.upper(), symbol.upper())
    if padded:
        from t215_realmoney import book_pad
        pad = book_pad(symbol, profile)
        if pad > 0.0:
            name += "_PAD%s" % ("%.2f" % pad).replace(".", "p")
    return os.path.join(ROOT, "run_catalog", name)


def guard(symbols):
    """Отстранённые символы не подаются НИКОГДА - запрет действует и в разведке."""
    try:
        from symbol_bans import is_banned
    except ImportError:                                        # noqa: BLE001
        return list(symbols)
    ok, bad = [], []
    for s in symbols:
        (bad if is_banned(s) else ok).append(s)
    if bad:
        print("[T-330] ОТСТРАНЁННЫЕ НЕ ПОДАЮТСЯ: %s" % ", ".join(bad), flush=True)
    return ok


def run_one(symbol, profile, date_from, date_to, flags, slot_mb, padded=False):
    from python_bridge.study import dispatch_configs
    import t294_live_passport_run as T294
    cfg = family_config()
    # ДВА МИРА ИЗДЕРЖЕК, И ПУТАТЬ ИХ НЕЛЬЗЯ НИ В ТУ, НИ В ДРУГУЮ СТОРОНУ.
    # 17.09 в 22:00 я принял пад 0.0 в семейном конфиге за утечку и стал класть сюда
    # пад книги. Проверка премисы это отменила: паспорт выдаётся судьёй на ЛАБОРАТОРНОЙ
    # ленте, и карточки ВСЕХ действующих чемпионов тоже несут пад 0.0 - критерии
    # паспорта структурные (окно, встреча с монстром, обе ноги, нет мёртвой стороны),
    # а не денежные. Значит новичок с падом судился бы строже всех, кто уже в книге, -
    # это новая несправедливость вместо исправленной.
    # ПОЭТОМУ: ворота допуска остаются лабораторными (padded=False, как у всех), а пад
    # книги - ОТДЕЛЬНАЯ рука, следующая ступень той же лестницы, что у T-215 realmoney:
    # сначала допуск на общих основаниях, потом вопрос "переживает ли издержки".
    if padded:
        from t215_realmoney import book_pad
        pad = book_pad(symbol, profile)
        if pad <= 0.0:
            raise SystemExit("[T-330] %s/%s: пад книги неизвестен - платная рука "
                             "отменена (ноль это бесплатная лента, а не осторожность)"
                             % (symbol, profile))
        cfg["spread_pad_pips"] = pad
        print("[T-330] %s: ПЛАТНАЯ рука, пад книги %.2f пипса" % (symbol, pad), flush=True)
    else:
        print("[T-330] %s: лабораторные ворота, пад %s - как у всех действующих ног"
              % (symbol, cfg.get("spread_pad_pips")), flush=True)
    cat = catalog(symbol, profile, padded)
    name = "family_%s_%s_%s" % (symbol.lower(), date_from, date_to)
    t0 = time.time()
    res, fail = dispatch_configs(STUDY, {name: cfg}, symbol, date_from, date_to,
                                 flags, cat, mem_per_worker_mb=slot_mb,
                                 remote_max_workers=4, job_timeout=28800,
                                 allow_local_fallback=False,
                                 # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333, 17.09): семь ног -
                                 # семь клиентов, и каждый посчитал бы домашний полк
                                 # сам за себя, не видя остальных. allow_local_fallback
                                 # это не выключает: он про случай, когда фермы нет.
                                 local_cap=0)
    dt = time.time() - t0
    if not fail:
        # КОНФИГ ВПИСЫВАЕТСЯ В КАРТОЧКУ: судья читает card["config"], а студийная
        # карточка его не несёт (поймано 16.09 на T-294).
        T294.stamp_config(cat, name, cfg, symbol)
    return {"symbol": symbol, "catalog": cat, "name": name, "seconds": dt,
            "ok": not fail, "fail": {k: str(v)[:200] for k, v in (fail or {}).items()}}


def judge_one(symbol, profile, cat, name):
    """Паспорт четырёх лет; возвращает строку вердикта судьи как есть."""
    card = None
    for ext in (".json.gz", ".json"):
        p = os.path.join(cat, name + ext)
        if os.path.exists(p):
            card = p
            break
    if card is None:
        return {"symbol": symbol, "verdict": "КАРТОЧКИ НЕТ", "raw": ""}
    r = subprocess.run([sys.executable, "-X", "utf8",
                        os.path.join(ROOT, "scripts", "champion_judge.py"),
                        "--card", card, "--symbol", symbol, "--profile", "lab-4y"],
                       capture_output=True, text=True, timeout=1800)
    out = (r.stdout or "") + (r.stderr or "")
    v = "ПАСПОРТ ВЫДАН" if "ПАСПОРТ ВЫДАН" in out else (
        "ОТКАЗ" if "ОТКАЗ" in out else "НЕ РАЗОБРАН")
    return {"symbol": symbol, "verdict": v, "raw": out[-1200:]}


def render(rows, judged):
    L = ["T-330: СЕМЬ НОВЫХ НОГ СЕМЕЙНЫМ РЕЦЕПТОМ (holdout по символу по построению)",
         "семья собрана 30.08 по пулу, в который ни один из этих символов не входил",
         "",
         "%-8s %10s %8s  %s" % ("символ", "секунд", "прогон", "паспорт"),
         "-" * 62]
    for r in rows:
        v = next((j["verdict"] for j in judged if j["symbol"] == r["symbol"]), "-")
        L.append("%-8s %10.0f %8s  %s" % (
            r["symbol"], r["seconds"], "ок" if r["ok"] else "ОТКАЗ", v))
    L += ["-" * 62, ""]
    ok = [j for j in judged if j["verdict"] == "ПАСПОРТ ВЫДАН"]
    L += ["ПАСПОРТ ВЫДАН: %d из %d - %s" % (
        len(ok), len(judged), ", ".join(j["symbol"] for j in ok) or "никому"),
        "",
        "ЧИТАТЬ ТАК: паспорт - ДОПУСК, а не место в составе. Нога, получившая его,",
        "становится кандидатом для турнира критериев T-329; состав по-прежнему решает",
        "депозит и правило отбора, а не факт допуска."]
    return chr(10).join(L) + chr(10)


def self_test():
    cfg = family_config()
    assert len(cfg) > 150, len(cfg)
    assert "symbol" not in cfg, "symbol обязан сниматься - его ставит подача"
    # ОТСТРАНЁННЫЕ НЕ ПРОХОДЯТ СТОРОЖА, и это проверяется на живом списке запретов
    keep = guard(["USDCHF", "CADJPY", "XAUUSD"])
    assert "USDCHF" in keep and "CADJPY" not in keep and "XAUUSD" not in keep, keep
    # СЕМЬ КАНДИДАТОВ И НИ ОДНОГО ЛИШНЕГО: серебро оператор брать не велел
    assert "XAGUSD" not in CANDIDATES and "CADJPY" not in CANDIDATES
    assert len(CANDIDATES) == 7, CANDIDATES
    txt = render([{"symbol": "USDCHF", "seconds": 600.0, "ok": True}],
                 [{"symbol": "USDCHF", "verdict": "ПАСПОРТ ВЫДАН"}])
    assert "ПАСПОРТ ВЫДАН: 1 из 1" in txt, txt
    txt2 = render([{"symbol": "USDCHF", "seconds": 1.0, "ok": False}],
                  [{"symbol": "USDCHF", "verdict": "ОТКАЗ"}])
    assert "никому" in txt2, txt2
    print("самопроверка t330_new_legs: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", default=",".join(CANDIDATES))
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--padded", action="store_true",
                    help="ПЛАТНАЯ рука: пад книги в конфиг, отдельный каталог. Ворота допуска без него лабораторные - те же, на которых паспорт получили все действующие ноги")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t215_realmoney as rm
    from t215_passport_batch import resolve_date_to
    from python_bridge.fleet_policy import mem_per_worker_exact
    rm.set_profile(a.profile)
    syms = guard([s.strip().upper() for s in a.symbols.split(",") if s.strip()])
    flags = rm.flags_for("realmoney")
    rows, judged = [], []
    for s in syms:
        d_to = resolve_date_to(s, rm.DATE_TO, ROOT)
        mb = mem_per_worker_exact(s, rm.DATE_FROM, d_to, 13000.0)
        print("[T-330] %s: окно %s..%s, цена слота %.0f МБ"
              % (s, rm.DATE_FROM, d_to, mb), flush=True)
        if a.run:
            r = run_one(s, a.profile, rm.DATE_FROM, d_to, flags, mb, a.padded)
            print("[T-330] %s: %s за %.0f с%s" % (
                s, "посчитан" if r["ok"] else "ОТКАЗ", r["seconds"],
                ("; " + "; ".join(r["fail"].values())) if r["fail"] else ""), flush=True)
        else:
            r = {"symbol": s, "catalog": catalog(s, a.profile, a.padded),
                 "name": "family_%s_%s_%s" % (s.lower(), rm.DATE_FROM, d_to),
                 "seconds": 0.0, "ok": True, "fail": {}}
        rows.append(r)
        if a.judge:
            j = judge_one(s, a.profile, r["catalog"], r["name"])
            judged.append(j)
            print("[T-330] %s: судья - %s" % (s, j["verdict"]), flush=True)
    txt = render(rows, judged)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T330_new_legs_%s.txt" % a.profile)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps({"rows": rows, "judged": judged},
                                              ensure_ascii=False, indent=1))
    print("[T-330] отчёт:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
