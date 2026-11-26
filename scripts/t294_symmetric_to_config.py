# -*- coding: utf-8 -*-
"""Настройки живого бота -> лабораторный конфиг, с ЗАМЫКАНИЕМ, чтобы судить именно их.

ЗАЧЕМ (T-294, 14.09.2026). Сторож живости назвал два бота торгующими БЕЗ ПАСПОРТА:
live_demo (EURUSD, магия 771001) и live_alfa (EURUSDrfd, 771002). Паспорт им не потерян -
его не было никогда: их settings СИММЕТРИЧНЫ (одно значение на обе стороны), а все
паспортные чемпионы АСИММЕТРИЧНЫ (take_proffit_base_pips_buy 33 против sell 15), поэтому
поиск совпадающей карточки не находит ничего и найти не может.

Паспорт выдаётся судьёй ПО ПРОГОНУ (scripts/champion_judge.py), а прогон требует
SupervisorConfig. Значит нужен обратный переход: 15 симметричных настроек бота -> конфиг
из 190 полей. Прямой переход в проекте один и менять его нельзя -
SupervisorConfig.static_engine_settings(side), - поэтому обратный обязан ЗАМЫКАТЬСЯ на
нём: построенный конфиг обязан давать РОВНО EngineSettings бота, все 85 полей, обе
стороны. Без этой проверки аттестуется похожее, а не то, чем торгует бот.

КАРТА ИМЁН СНЯТА С САМОГО ПРЕОБРАЗОВАНИЯ, А НЕ УГАДАНА: каждое поле конфига менялось на
заведомую величину и смотрелось, какое поле EngineSettings сдвинулось. Так нашлось
соответствие, которого не даёт никакое сходство имён: multi_lots_level1 живёт в конфиге
как mult_start_base_buy.

    python -X utf8 scripts/t294_symmetric_to_config.py --bot live_demo.json --symbol EURUSD
    python -X utf8 scripts/t294_symmetric_to_config.py --bot live_alfa.json --symbol EURUSD --json out.json
    python -X utf8 scripts/t294_symmetric_to_config.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
LIVE_DIR = os.path.join("C:" + os.sep, "MT5Live")

#: настройка бота -> поле конфига, шаблон по стороне. Снято с преобразования (см. заголовок)
PER_SIDE = {
    "grid_step": "grid_step_base_pips_%s",
    "lots": "lots_base_%s",
    "max_lot": "max_lot_base_%s",
    "max_open_orders": "max_open_orders_base_%s",
    "mult_stop": "mult_stop_base_%s",
    "multi_lots_factor": "multi_lots_factor_base_%s",
    "multi_lots_level1": "mult_start_base_%s",          # имя НЕ совпадает - поймано замером
    "multi_lots_level2": "multi_lots_level2_start_base_%s",
    "take_proffit": "take_proffit_base_pips_%s",
    "take_proffit_level1": "take_proffit_level1_base_%s",
    "take_proffit_level3": "take_proffit_level3_base_%s",
    "take_proffit_level3_fix_pips": "take_proffit_level3_fix_pips_base_%s",
    # ДОБАВЛЕНО 16.09 РАДИ ТРЕТЬЕГО БЕСПАСПОРТНОГО (FAM_ALFA_AUDNZD). Адреса сняты
    # ТЕМ ЖЕ перебором, что и остальная карта: каждое поле конфига двигалось на
    # заведомую величину, смотрелось, какое поле EngineSettings сдвинулось. И снова
    # одно имя НЕ СОВПАДАЕТ: grid_value живёт в конфиге как grid_add_pips.
    "grid_value": "grid_add_pips_base_%s",             # имя НЕ совпадает - выведено
    "grid_level2": "grid_level2_start_base_%s",
    "grid_level2_add_pips": "grid_level2_add_pips_base_%s",
    "multi_lots_level2_corr": "multi_lots_level2_corr_base_%s",
}
#: настройки без стороны - в конфиге они такие же плоские
FLAT = ("max_spread", "max_spread_stop_trading_timing", "vol_candle_max_size")


def kwargs_for(settings, symbol, sell=None):
    """Аргументы SupervisorConfig, дающие эти настройки.

    Один словарь - обе стороны одинаковы (симметричный бот). Два словаря
    (settings=buy, sell=sell) - каждая сторона из своего: так устроены семейные
    боты, и третий беспаспортный оказался именно таким (16.09).
    """
    kw = {"symbol": symbol}
    per = {"buy": settings, "sell": sell if sell is not None else settings}
    for k, tpl in PER_SIDE.items():
        for side in ("buy", "sell"):
            src = per[side]
            if k in src:
                kw[tpl % side] = src[k]
    for k in FLAT:
        # ПЛОСКОЕ ПОЛЕ У СТОРОН ОБЯЗАНО СОВПАДАТЬ: в конфиге ему негде разойтись,
        # и молча взять одну сторону значило бы аттестовать не то, чем торгует бот.
        vals = [per[s][k] for s in ("buy", "sell") if k in per[s]]
        if not vals:
            continue
        if len(set(map(repr, vals))) > 1:
            raise SystemExit("[t294] %s у сторон разное (%s), а в конфиге поле одно - "
                             "такой бот обратным переходом не аттестуется" % (k, vals))
        kw[k] = vals[0]
    return kw


def closes(settings, symbol, sell=None):
    """(сошлось ли, расхождения по сторонам). ЭТО И ЕСТЬ ДОПУСК прибора к работе.

    У бота со сторонами каждая сторона судится СВОИМ словарём: иначе замыкание
    сошлось бы на симметричной половине и промолчало про вторую.
    """
    import dataclasses
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.settings import EngineSettings
    sc = SupervisorConfig(**kwargs_for(settings, symbol, sell))
    per = {"buy": settings, "sell": sell if sell is not None else settings}
    bad = {}
    for side in ("buy", "sell"):
        want = dataclasses.asdict(EngineSettings(**per[side]))
        got = dataclasses.asdict(sc.static_engine_settings(side, None))
        d = dict((k, (got.get(k), want[k])) for k in want if got.get(k) != want[k])
        if d:
            bad[side] = d
    return (not bad), bad


def read_bot(name, live_dir=LIVE_DIR):
    """{name, magic, symbol, settings, sell} из конфига живого бота.

    СТОРОНЫ ПОРОЗНЬ - ТОЖЕ СЛУЧАЙ ДЛЯ ЭТОГО ПРИБОРА (исправлено 16.09). Раньше
    здесь стоял отказ со словами "он не симметричный, обратный переход ему не
    нужен": предполагалось, что асимметричный бот пришёл из карточки и несёт блок
    card. Допущение опровергнуто живым случаем - FAM_ALFA_AUDNZD асимметричен, блока
    card у него нет, и ни одна из 6 615 карточек AUDNZD с конфигом не совпала с его
    геометрией (лучшее совпадение - 3 поля из 6 у 1 378 карточек). Паспорт ему
    нельзя НАЙТИ, его можно только заработать прогоном, а для прогона нужен этот
    самый обратный переход.
    """
    p = name if os.path.isabs(name) else os.path.join(live_dir, name)
    d = json.load(io.open(p, encoding="utf-8-sig"))
    out = {"name": os.path.basename(p), "magic": d.get("magic"),
           "symbol": (d.get("symbol") or "").replace("rfd", ""),
           "settings": d.get("settings") or {}, "sell": None}
    if d.get("settings_buy") or d.get("settings_sell"):
        out["settings"] = d.get("settings_buy") or {}
        out["sell"] = d.get("settings_sell") or {}
    return out


def render(rows):
    L = ["ОБРАТНЫЙ ПЕРЕХОД НАСТРОЙКИ -> КОНФИГ (T-294)",
         "Замыкание: конфиг обязан давать РОВНО EngineSettings бота, 85 полей, обе стороны.",
         "Без него аттестуется похожее, а не то, чем торгует бот.",
         ""]
    hdr = "%-22s %-8s %-9s %-10s %s" % ("бот", "магия", "символ", "полей", "замыкание")
    L += [hdr, "-" * len(hdr)]
    for r in rows:
        L.append("%-22s %-8s %-9s %-10d %s"
                 % (r["name"], r["magic"], r["symbol"], len(r["settings"]),
                    "СОШЛОСЬ" if r["ok"] else "НЕ СОШЛОСЬ: %s" % r["bad"]))
    L += ["-" * len(hdr), ""]
    L.append("ДАЛЬШЕ: конфиг идёт в четырёхлетний прогон, прогон - судье")
    L.append("(scripts/champion_judge.py), и его вердикт И ЕСТЬ паспорт.")
    return NL.join(L) + NL


def self_test():
    import dataclasses
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.settings import EngineSettings
    s = {"grid_step": 20, "lots": 0.01, "max_lot": 0.0, "max_open_orders": 10,
         "max_spread": 30, "max_spread_stop_trading_timing": 30, "mult_stop": 0,
         "multi_lots_factor": 1.5, "multi_lots_level1": 3, "multi_lots_level2": 0,
         "take_proffit": 30, "take_proffit_level1": 0, "take_proffit_level3": 8,
         "take_proffit_level3_fix_pips": 3, "vol_candle_max_size": 0}
    # ГЛАВНОЕ: замыкание на настройках, которыми ТОРГУЮТ ОБА живых бота
    ok, bad = closes(s, "EURUSD")
    assert ok, bad
    # КАРТА НЕ УГАДАНА: поле с несовпадающим именем обязано быть в ней
    assert PER_SIDE["multi_lots_level1"] == "mult_start_base_%s"
    # ОБЕ СТОРОНЫ ОДИНАКОВЫ - это и значит симметричный конфиг
    sc = SupervisorConfig(**kwargs_for(s, "EURUSD"))
    b = dataclasses.asdict(sc.static_engine_settings("buy", None))
    v = dataclasses.asdict(sc.static_engine_settings("sell", None))
    assert b == v, [k for k in b if b[k] != v[k]]
    # ИЗМЕНЕНИЕ НАСТРОЙКИ ДОЕЗЖАЕТ (иначе замыкание сошлось бы на чём угодно)
    s2 = dict(s, take_proffit=41)
    sc2 = SupervisorConfig(**kwargs_for(s2, "EURUSD"))
    assert dataclasses.asdict(sc2.static_engine_settings("buy", None))["take_proffit"] == 41
    ok2, _ = closes(s2, "EURUSD")
    assert ok2
    # ЛОЖНОЕ ЗАМЫКАНИЕ ОБНАРУЖИВАЕТСЯ: настройка ВНЕ карты не доедет, и проверка это
    # видит. Без такого случая замыкание сходилось бы просто потому, что сравнивает
    # построенное само с собой - поле берётся настоящее (их 49 непокрытых), но не наше
    ok3, bad3 = closes(dict(s, close_basket_at_level=5), "EURUSD")
    assert not ok3 and "buy" in bad3, (ok3, bad3)
    assert "close_basket_at_level" in bad3["buy"], bad3
    # СТОРОНЫ ПОРОЗНЬ: каждая обязана замкнуться на СВОЁМ словаре, и разница
    # обязана доехать до конфига. Без этого случая прибор снова отказал бы третьему
    # беспаспортному, как отказал 16.09 до правки.
    sb = dict(s, take_proffit=16, grid_step=23)
    ss = dict(s, take_proffit=19, grid_step=27)
    ok4, bad4 = closes(sb, "AUDNZD", ss)
    assert ok4, bad4
    sc4 = SupervisorConfig(**kwargs_for(sb, "AUDNZD", ss))
    eb = dataclasses.asdict(sc4.static_engine_settings("buy", None))
    es = dataclasses.asdict(sc4.static_engine_settings("sell", None))
    assert (eb["take_proffit"], es["take_proffit"]) == (16, 19), (eb, es)
    assert (eb["grid_step"], es["grid_step"]) == (23, 27), (eb, es)
    # ПЛОСКОЕ ПОЛЕ, РАЗОШЕДШЕЕСЯ У СТОРОН, обязано ронять прибор, а не выбирать одну
    try:
        kwargs_for(dict(s, max_spread=30), "AUDNZD", dict(s, max_spread=44))
        raise AssertionError("разное плоское поле обязано ронять обратный переход")
    except SystemExit:
        pass
    # АДРЕСА, ВЫВЕДЕННЫЕ ПЕРЕБОРОМ 16.09, обязаны остаться в карте
    assert PER_SIDE["grid_value"] == "grid_add_pips_base_%s"
    txt = render([{"name": "x.json", "magic": 1, "symbol": "EURUSD",
                   "settings": s, "ok": True, "bad": {}}])
    assert "СОШЛОСЬ" in txt and "судье" in txt, txt
    print("самопроверка t294_symmetric_to_config: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bot", default="live_demo.json", help="конфиг живого бота")
    ap.add_argument("--symbol", default="", help="символ для конфига (по умолчанию из бота)")
    ap.add_argument("--json", default="", help="куда положить kwargs конфига")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    b = read_bot(a.bot)
    sym = a.symbol or b["symbol"]
    ok, bad = closes(b["settings"], sym, b.get("sell"))
    b.update({"ok": ok, "bad": bad, "symbol": sym})
    print(render([b]), end="")
    if not ok:
        return 1
    if a.json:
        io.open(a.json, "w", encoding="utf-8", newline=NL).write(
            json.dumps(kwargs_for(b["settings"], sym, b.get("sell")),
                       ensure_ascii=False, indent=1))
        print("конфиг:", a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
