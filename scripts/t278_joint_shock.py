# -*- coding: utf-8 -*-
"""T-278: НАСТОЯЩИЙ общий счёт - одна маржа на всю корзину, и он же под шоком.

ЗАЧЕМ. Вывод 11.09 «общий счёт выигрывает, отдача 4.60» получен СВЕДЕНИЕМ независимых ног:
их часовые кривые складывались на одну балансовую кривую (`t268_mutual_aid.simulate_joint`).
Это арифметика по уже посчитанным ногам, а не общий счёт. Настоящий общий счёт в движке
есть - `engine/portfolio.py::run_portfolio` - и он делает то, чего в сведении не бывает:

* ворота свободной маржи новой заявки вычитают маржу ВСЕЙ корзины и проводятся ВСЕГДА
  (portfolio.py:607, :623), тогда как в одиночном пути `enable_free_margin_check` по
  умолчанию ВЫКЛЮЧЕН (tick_core.py:422). То есть на общем счёте нога может НЕ ОТКРЫТЬ
  колено из-за чужой просадки - в сведении такого не случается никогда;
* стоп-аут это не пометка, а ликвидация: combined-список ордеров всех ног сортируется по
  времени, идёт индексный свип (каждый второй, старейший первым), остаток закрывается как
  end_of_test, пендинги отменяются (portfolio.py:652-680), после чего тест ТЕРМИНИРУЕТСЯ
  (:804). Жизнь после пробоя не досимулируется сознательно;
* гварды EA считаются против ОБЩЕГО баланса (portfolio.py:740).

ЧЕГО ЭТОТ ПУТЬ НЕ ДАЁТ, и это надо знать до прогона, а не после:
* межножного гейтирования первого ордера нет (MaxPairBlock no-op, portfolio.py:119);
* задержка исполнения обязана быть нулевой (portfolio.py:235) - общий счёт и реалистичное
  исполнение в этом движке несовместимы;
* плечо у всех ног обязано быть одинаковым (:238), иначе ValueError;
* быстрого порта нет: это медленный тиковый эталон, векторизованного двойника у портфеля
  не существует (basket_builder.py:32-37);
* очереди на ферме нет: batch_runner раздаёт одна карточка = одна нога, портфельный прогон
  запускается только руками.

ЦЕНА, И ПОЧЕМУ МИНИ ОБЯЗАТЕЛЕН. Ни один многоножный прогон в истории проекта не дошёл до
конца: единственная попытка (logs/t39_exact_joint.log) шла 59.8 часа и была снята, карточки
после неё нет. Память портфельного пути НЕ ЗАМЕРЕНА - есть только арифметика порядка 4-6 ГБ
на четыре ноги. Кроссы стоят 7.6x против USD-профитных, то есть состав корзины влияет на
цену прогона сильнее длины окна. Поэтому здесь сначала МИНИ: две ноги, один месяц, замер
времени и памяти, и только потом длинное.

ШОК. Вносится ЛЕНТОЙ, без правки движка: `basket_builder` зовёт ровно ту функцию, которую
патчит `scripts/crisis_replay.py` (basket_builder.py:190), а мемоизация по символу делает
шокированную ленту и ногой, и конверсионным фидом - корреляция получается сама.

    python -X utf8 scripts/t278_joint_shock.py --plan
    python -X utf8 scripts/t278_joint_shock.py --mini
    python -X utf8 scripts/t278_joint_shock.py --run --months 7
    python -X utf8 scripts/t278_joint_shock.py --self-test
"""
import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: окно худшего кризиса ленты: 2022-06..2023-01 несёт худшие часы пяти ног из двенадцати
CRISIS_FROM, CRISIS_TO = "2022-06-01", "2023-01-01"
DEPOSIT = 28557.0          # совместный пол корзины на центовом профиле (T-268)
STOP_OUT = 50.0
LEVERAGE = 500             # обязан быть ОДИНАКОВ у всех ног (portfolio.py:238)


def champion_configs(symbols, profile: str = "cent") -> dict:
    """{symbol: SupervisorConfig} с падом профиля В КОНФИГЕ (урок 11.09)."""
    from python_bridge.catalog import cardfile
    from python_bridge.config import SupervisorConfig
    from t215_realmoney import champion_of
    import t215_realmoney as rm
    rm.set_profile(profile)
    fields = SupervisorConfig.__dataclass_fields__
    out = {}
    for sym in symbols:
        eff = champion_of(sym)
        if not eff or not eff.get("source"):
            continue
        cfg = dict(cardfile.read_json(cardfile.resolve(eff["source"]))["config"])
        pad = 0.0
        for r in rm.pad_table([sym.upper()]):
            if r.get("skip"):
                raise SystemExit("[T-278] %s: %s" % (sym, r["skip"]))
            pad = float(r.get("pad") or 0.0)
            break
        cfg["spread_pad_pips"] = pad
        kw = {k: v for k, v in cfg.items() if k in fields}
        kw["symbol"] = sym
        out[sym] = SupervisorConfig(**kw)
    return out


def legs_for(symbols, date_from: str, date_to: str, profile: str = "cent"):
    from python_bridge.basket_builder import build_legs_from_configs
    return build_legs_from_configs(
        champion_configs(symbols, profile),
        dt.datetime.fromisoformat(date_from), dt.datetime.fromisoformat(date_to),
        leverage=LEVERAGE, enable_costs=True, collect_float_curve=True,
        require_cache=True)


def digest(symbols, results, deposit: float) -> dict:
    """Сводка прогона: кто выжил, что заработано, где ликвидация.

    ВАЖНО ПРО СЧЁТ: на общем счёте прибыль корзины это СУММА реализованного всех ног -
    отдельного «дохода ноги» тут нет, потому что ворота маржи одной ноги зависели от
    просадки другой. Поэтому доход считается только по корзине."""
    per = []
    total = 0.0
    stopped = False
    # ПОРЯДОК СТОРОН БЕРЁТСЯ У ДВИЖКА, А НЕ У ПАМЯТИ. portfolio.py:828 отдаёт
    # (short_engine, long_engine) - СНАЧАЛА ПРОДАЖИ. Здесь распаковывалось как
    # (long, short), то есть имена были перепутаны. Числа от этого не врали - обе
    # стороны складываются в одну сумму, - и именно поэтому ошибка прожила бы до
    # первой поноговой строки по сторонам (класс "совпавшее число прячет
    # перепутанный вход", CLAUDE.md). Поймано 17.09 сверкой с докстрингом движка.
    for sym, (short_cycles, long_cycles) in zip(symbols, results):
        pl = 0.0
        reasons = {}
        by_reason = {}
        for side in (long_cycles, short_cycles):
            for c in side:
                v = float(getattr(c, "profit", 0.0) or 0.0)
                pl += v
                r = str(getattr(c, "close_reason", "") or "")
                reasons[r] = reasons.get(r, 0) + 1
                by_reason[r] = by_reason.get(r, 0.0) + v
        if reasons.get("stop_out"):
            stopped = True
        per.append({"symbol": sym, "profit": pl,
                    "cycles": len(long_cycles) + len(short_cycles),
                    "cycles_buy": len(long_cycles), "cycles_sell": len(short_cycles),
                    # ДЕНЬГИ ПО ПРИЧИНЕ ЗАКРЫТИЯ, А НЕ ТОЛЬКО СЧЁТ ПРИЧИН. 17.09 мини
                    # дал -1599 против +1208 у сведения, и весь разрыв сидел в ОДНОМ
                    # цикле с пустой причиной - висящей на конце окна корзине, которой
                    # у сведения нет вовсе. Без денег по причинам это было бы догадкой.
                    "reasons": reasons, "money_by_reason":
                        {k: round(v, 2) for k, v in sorted(by_reason.items())}})
        total += pl
    # ДЕНЬГИ ЗАКРЫТЫХ КОРЗИН ОТДЕЛЬНО ОТ НЕЗАКРЫТЫХ. 17.09: на месячном окне ОДНА
    # незакрытая на конце корзина EURCAD дала -2966 при +1122 от 115 закрытых, и
    # именно она, а не модель, создавала разрыв со сведением (+1208). Сведение
    # незакрытую корзину не видит вовсе, поэтому сравнивать надо ЗАКРЫТОЕ с
    # ЗАКРЫТЫМ, а незакрытое называть отдельной строкой - это и есть урок
    # "net_profit это не те деньги" в своей портфельной форме.
    closed = sum(v for r in per for k, v in (r.get("money_by_reason") or {}).items() if k)
    open_tail = total - closed
    return {"deposit": deposit, "profit": total, "stopped_out": stopped,
            "profit_closed": round(closed, 2), "profit_open_tail": round(open_tail, 2),
            "final_balance": deposit + total, "legs": per}


def summation_side(symbols, date_from: str, date_to: str, deposit: float,
                   profile: str) -> dict:
    """ТЕ ЖЕ ВЕЛИЧИНЫ, СЧИТАННЫЕ СВЕДЕНИЕМ НЕЗАВИСИМЫХ НОГ (t268.simulate_joint).

    Пункт 2 приёмки T-278 требует назвать ЧИСЛОМ, расходится ли настоящий общий счёт
    со сведением - и это не формальность: ВСЕ выводы про состав корзины (T-286, T-329)
    посчитаны сведением. Если расхождение велико, они считаются заново.

    Окно режется по тем же датам, что подавались в портфельный прогон, и по ЧАСОВОЙ
    кривой - иначе сравнивались бы разные куски ленты.
    """
    import datetime as _dt
    import t268_mutual_aid as m
    lo = int(_dt.datetime.fromisoformat(date_from).replace(
        tzinfo=_dt.timezone.utc).timestamp())
    hi = int(_dt.datetime.fromisoformat(date_to).replace(
        tzinfo=_dt.timezone.utc).timestamp())
    full = m.load_legs(profile=profile)
    legs = {}
    for sym in symbols:
        leg = full.get(sym.upper())
        if not leg:
            continue
        # ФОРМА ВЗЯТА У ЗАГРУЗЧИКА, А НЕ ПО ПАМЯТИ: t268.load_legs отдаёт часы как
        # (epoch, floating, margin), а циклы как (epoch, profit) - КОРТЕЖИ. Соседний
        # загрузчик t319.load_rich отдаёт словари с ключом "close", и перепутать их
        # легко: обе структуры зовутся "ноги". Поймано пробой 17.09 - первая же
        # попытка резать словарями упала на распаковке.
        hrs = [h for h in (leg.get("hours") or []) if lo <= h[0] < hi]
        cyc = [c for c in (leg.get("cycles") or []) if lo <= c[0] < hi]
        if hrs:
            legs[sym.upper()] = {"hours": hrs, "cycles": cyc,
                                 "plank": leg.get("plank")}
    if not legs:
        return {}
    r = m.simulate_joint(legs, capital=deposit, stop_out_pct=STOP_OUT)
    # КЛЮЧИ ВЗЯТЫ У ПРИБОРА, А НЕ ПО ПАМЯТИ (проба 17.09): simulate_joint отдаёт
    # final/capital/worst_level/alive/dead/dead_at и НЕ отдаёт "profit" вовсе, а
    # "alive" - это ЧИСЛО живых ног, а не флаг. Прибыль считается разностью.
    dead = list(r.get("dead") or [])
    out = {"legs": sorted(legs),
           "profit": float(r.get("final") or 0.0) - float(r.get("capital") or 0.0),
           "worst_level": r.get("worst_level"),
           "alive_legs": r.get("alive"), "n_legs": len(legs),
           "dead": dead, "dead_at": r.get("dead_at")}
    return out


def render(d: dict, window: str, tag: str) -> str:
    L = ["НАСТОЯЩИЙ ОБЩИЙ СЧЁТ (T-278, %s), окно %s" % (tag, window),
         "одна маржа на корзину; ворота свободной маржи проводятся ВСЕГДА",
         "",
         "%-8s %11s %8s %s" % ("нога", "прибыль", "циклов", "причины закрытия")]
    for r in d["legs"]:
        top = sorted((r["reasons"] or {}).items(), key=lambda x: -x[1])[:3]
        mb = r.get("money_by_reason") or {}
        L.append("%-8s %11.0f %8d %s" % (
            r["symbol"], r["profit"], r["cycles"],
            ", ".join("%s x%d (%+.0f)" % (k or "НЕ ЗАКРЫТА", v, mb.get(k, 0.0))
                      for k, v in top)))
    mm = d.get("min_margin_level_percent")
    L += ["",
          "депозит %.0f, прибыль корзины %.0f, баланс на конец %.0f" % (
              d["deposit"], d["profit"], d["final_balance"]),
          "из них ЗАКРЫТЫМИ корзинами %.0f, незакрытыми на конце окна %.0f" % (
              d.get("profit_closed", 0.0), d.get("profit_open_tail", 0.0)),
          "ХУДШИЙ УРОВЕНЬ МАРЖИ ОБЩЕГО СЧЁТА: %s" % (
              "%.1f%% (стоп-аут при %.0f%%)" % (mm, STOP_OUT) if mm is not None
              else "движок не отдал"),
          "СТОП-АУТ: %s%s" % ("ДА - тест терминирован ликвидацией" if d["stopped_out"]
                              else "нет",
                              (", время %s" % d["stopped_out_at"])
                              if d.get("stopped_out_at") else ""),
          "",
          ]
    sm = d.get("summation") or {}
    if sm:
        L += ["СВЕДЕНИЕ ПРОТИВ ОБЩЕГО СЧЁТА (пункт 2 приёмки T-278), одно окно и один депозит:",
              "%-22s %14s %14s" % ("величина", "общий счёт", "сведение"),
              "%-22s %14.0f %14s" % (
                  "прибыль корзины", d["profit"],
                  ("%.0f" % sm["profit"]) if sm.get("profit") is not None else "-"),
              "%-22s %14.0f %14s   <- СРАВНИВАТЬ НАДО ЭТУ СТРОКУ" % (
                  "  в т.ч. закрытыми", d.get("profit_closed", 0.0),
                  ("%.0f" % sm["profit"]) if sm.get("profit") is not None else "-"),
              "%-22s %14s %14s" % (
                  "худший уровень маржи",
                  ("%.1f%%" % d["min_margin_level_percent"])
                  if d.get("min_margin_level_percent") is not None else "-",
                  ("%.1f%%" % sm["worst_level"])
                  if sm.get("worst_level") is not None else "-"),
              "%-22s %14s %14s" % (
                  "ликвидация",
                  "ДА, всё разом" if d["stopped_out"] else "нет",
                  ("умерло %d из %d" % (len(sm.get("dead") or []), sm.get("n_legs") or 0))
                  if sm.get("dead") else "нет"),
              "",
              "РАЗНИЦА МОДЕЛЕЙ, КОТОРУЮ ЭТА СТРОКА И ПОКАЗЫВАЕТ: на общем счёте стоп-аут",
              "закрывает ВСЁ разом, а в сведении ноги умирают ПООДИНОЧКЕ и остальные",
              "продолжают торговать. Это не разные числа одной величины, это разные",
              "правила выживания, и сравнивать их надо зная об этом.",
              "",
              "ЧТО ЭТО РЕШАЕТ: сведением посчитаны ВСЕ выводы про состав корзины",
              "(T-286, T-329). Если колонки расходятся заметно - эти выводы считаются",
              "заново, и это не оговорка, а пересчёт.",
              ""]
    L += [
          "ЧИТАТЬ ТАК: это НЕ сведение независимых ног. Здесь нога могла не открыть колено",
          "из-за чужой просадки (ворота свободной маржи вычитают маржу всей корзины), и",
          "стоп-аут закрывает ВСЁ разом. Поэтому «дохода ноги» тут нет как самостоятельной",
          "величины - есть вклад ноги в общий счёт."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    class C(object):
        def __init__(self, p, r):
            self.profit, self.close_reason = p, r
    res = [([C(10.0, "tp"), C(-4.0, "stop_out")], [C(2.0, "tp")]),
           ([C(5.0, "tp")], [])]
    d = digest(["EURCAD", "AUDCAD"], res, 1000.0)
    assert abs(d["profit"] - 13.0) < 1e-9, d
    assert d["stopped_out"] is True, d
    assert abs(d["final_balance"] - 1013.0) < 1e-9
    assert d["legs"][0]["cycles"] == 3 and d["legs"][1]["cycles"] == 1
    assert d["legs"][0]["reasons"]["tp"] == 2
    # ВЫЖИВШАЯ корзина не помечается стоп-аутом
    ok = digest(["EURCAD"], [([C(1.0, "tp")], [])], 100.0)
    assert ok["stopped_out"] is False, ok
    txt = render(d, "2022-06..2023-01", "мини")
    assert "СТОП-АУТ: ДА" in txt and "EURCAD" in txt
    assert "НЕ сведение независимых ног" in txt
    # ПЛЕЧО ОДНО НА ВСЕХ - иначе движок откажет (portfolio.py:238)
    assert LEVERAGE == 500
    # ПОРЯДОК НОГ: движок отдаёт результаты в СОРТИРОВАННОМ порядке символов, поэтому
    # сводка обязана брать имена у ног. Проверяется на подделке ног с .symbol.
    class L(object):
        def __init__(self, sym):
            self.symbol = sym
    fake_legs = [L("AUDCAD"), L("EURCAD")]
    order = [getattr(l, "symbol", None) or s
             for l, s in zip(fake_legs, sorted(["EURCAD", "AUDCAD"]))]
    assert order == ["AUDCAD", "EURCAD"], order
    d2 = digest(order, [([C(7.0, "tp")], []), ([C(-3.0, "tp")], [])], 100.0)
    assert d2["legs"][0]["symbol"] == "AUDCAD" and abs(d2["legs"][0]["profit"] - 7.0) < 1e-9
    print("самопроверка t278_joint_shock: OK")
    return 0


def decompose(joint_path: str, solo_paths: list) -> dict:
    """РАЗБОР РАЗРЫВА МЕЖДУ ОБЩИМ СЧЁТОМ И НЕЗАВИСИМЫМИ НОГАМИ НА ДВА СЛАГАЕМЫХ.

    ЗАЧЕМ. Годовой прогон 17.09 дал настоящий общий счёт 8 114 против сведения
    независимых ног 8 940 - разрыв 9.2% не в пользу общего счёта. Но объяснений было
    ДВА, и ни одно не было проверено:

      * ОБЩАЯ МАРЖА - ноги делят один счёт, ворота свободной маржи вычитают маржу всей
        корзины, стоп-аут закрывает всё разом;
      * КРАЙ ОКНА - карточка сведения вырезана из ЧЕТЫРЁХЛЕТНЕГО прогона, где корзины
        висели с прошлого месяца, а портфельный прогон стартует с пустого счёта.

    РАЗВОДИТ ИХ ОДИНОЧКА: та же нога, тот же движок, то же окно и тот же депозит, но
    ОДНА на счёте. Тогда

      одиночка + одиночка  против  сведения по карточкам   = цена КРАЯ ОКНА,
      общий счёт           против  суммы одиночек          = цена ОБЩЕЙ МАРЖИ.

    Складывать их обратно не нужно и нельзя: это два разных сравнения, и каждое
    отвечает на свой вопрос.
    """
    import json as _json
    j = _json.load(io.open(joint_path, encoding="utf-8"))
    solos = [_json.load(io.open(p, encoding="utf-8")) for p in solo_paths]
    by = {}
    for s in solos:
        for leg in (s.get("legs") or []):
            by[leg["symbol"]] = {"profit": float(leg.get("profit") or 0.0),
                                 "cycles": int(leg.get("cycles") or 0),
                                 "level": s.get("min_margin_level_percent"),
                                 "stopped": bool(s.get("stopped_out"))}
    rows = []
    for leg in (j.get("legs") or []):
        sym = leg["symbol"]
        solo = by.get(sym) or {}
        rows.append({"symbol": sym,
                     "joint": float(leg.get("profit") or 0.0),
                     "joint_cycles": int(leg.get("cycles") or 0),
                     "solo": solo.get("profit"),
                     "solo_cycles": solo.get("cycles"),
                     "solo_level": solo.get("level")})
    solo_sum = sum(r["solo"] for r in rows if r["solo"] is not None)
    return {"deposit": j.get("deposit"), "joint": float(j.get("profit") or 0.0),
            "joint_closed": j.get("profit_closed"),
            "joint_tail": j.get("profit_open_tail"),
            "summation": (j.get("summation") or {}).get("profit"),
            "solo_sum": solo_sum, "legs": rows,
            "joint_level": j.get("min_margin_level_percent"),
            "margin_cost": float(j.get("profit") or 0.0) - solo_sum,
            "edge_cost": solo_sum - float((j.get("summation") or {}).get("profit") or 0.0)}


def render_decompose(d: dict) -> str:
    """table:ok - ПАРНОЕ сравнение одних и тех же ног в трёх режимах счёта на ОДНОМ
    окне; столбец циклов стоит у обеих рук, а доход не делится на пол, потому что пол
    у общего счёта один на корзину и раскладывать его по ногам нечестно."""
    L = ["РАЗРЫВ ОБЩЕГО СЧЁТА СО СВЕДЕНИЕМ РАЗЛОЖЕН НА ДВА СЛАГАЕМЫХ",
         "депозит %.0f, окно годовое; одиночка - та же нога тем же движком, но ОДНА"
         % float(d.get("deposit") or 0),
         "",
         "%-8s %12s %9s %12s %9s %12s" % (
             "нога", "общий счёт", "циклов", "одиночка", "циклов", "разница"),
         "-" * 68]
    for r in d["legs"]:
        if r["solo"] is None:
            L.append("%-8s %12.0f %9d %12s %9s %12s" % (
                r["symbol"], r["joint"], r["joint_cycles"], "нет", "-", "-"))
            continue
        L.append("%-8s %12.0f %9d %12.0f %9d %12.0f" % (
            r["symbol"], r["joint"], r["joint_cycles"], r["solo"],
            r["solo_cycles"], r["joint"] - r["solo"]))
    L += ["-" * 68, "",
          "ТРИ СПОСОБА СЧЁТА НА ОДНОМ И ТОМ ЖЕ ОКНЕ:",
          "  настоящий общий счёт      %12.0f" % d["joint"],
          "  сумма ОДИНОЧЕК            %12.0f" % d["solo_sum"],
          "  сведение по карточкам     %12s" % (
              "%.0f" % d["summation"] if d.get("summation") is not None else "нет"),
          "",
          "ЦЕНА ОБЩЕЙ МАРЖИ (общий счёт минус сумма одиночек): %+.0f" % d["margin_cost"],
          "ЦЕНА КРАЯ ОКНА (сумма одиночек минус сведение):     %+.0f" % d["edge_cost"],
          "",
          "ЧИТАТЬ ТАК: первое слагаемое - настоящее свойство общего счёта, и оно",
          "переносится на живую торговлю. Второе - свойство ПРИБОРА сведения: карточка",
          "вырезана из четырёхлетнего прогона, где корзины висели с прошлого месяца.",
          "Если второе велико, все выводы про состав корзины, посчитанные сведением,",
          "надо пересчитывать, и это не оговорка, а работа."]
    return chr(10).join(L) + chr(10)


def run(symbols, date_from: str, date_to: str, deposit: float, tag: str,
        profile: str = "cent", out_json: str = "") -> dict:
    import time
    from python_bridge.engine.portfolio import run_portfolio
    t0 = time.time()
    print("[T-278] сборка ног: %s, окно %s..%s, профиль %s" % (
        ",".join(symbols), date_from, date_to, profile), flush=True)
    legs = legs_for(symbols, date_from, date_to, profile)
    # ИМЕНА БЕРУТСЯ У НОГ, А НЕ У МОЕГО СПИСКА (поймано сверкой 12.09).
    # build_legs_from_configs идёт по sorted(configs) (basket_builder.py:195), поэтому
    # zip(мой порядок, результаты движка) переставил числа местами: EURCAD показывал
    # прибыль AUDCAD и наоборот. Сумма от этого не менялась - именно поэтому ошибка и
    # прожила бы долго, если бы не сверка построчно с одиночными прогонами.
    order = [getattr(l, "symbol", None) or s for l, s in zip(legs, sorted(symbols))]
    t1 = time.time()
    print("[T-278] ноги собраны за %.0f с (порядок движка: %s), запускаю общий счёт "
          "(депозит %.0f)" % (t1 - t0, ",".join(order), deposit), flush=True)
    res = run_portfolio(legs, deposit=deposit, stop_out_level_percent=STOP_OUT)
    t2 = time.time()
    d = digest(order, res, deposit)
    # ХУДШИЙ УРОВЕНЬ МАРЖИ НАСТОЯЩЕГО ОБЩЕГО СЧЁТА (пункт 2 приёмки T-278). Величина
    # уже считалась движком и клалась на КАЖДЫЙ движок ноги (portfolio.py:823), а
    # драйвер её не читал - то есть главное число общего счёта существовало и не
    # печаталось. Идиома та же, что в addon_grids.py:366: минимум по всем движкам.
    mm = []
    for lg in legs:
        for eng in (getattr(lg, "short_engine", None), getattr(lg, "long_engine", None)):
            v = getattr(eng, "min_margin_level_percent", None)
            if v is not None:
                mm.append(float(v))
    d["min_margin_level_percent"] = round(min(mm), 1) if mm else None
    d["stopped_out_at"] = next(
        (str(getattr(e, "stopped_out_at", None)) for lg in legs
         for e in (getattr(lg, "short_engine", None), getattr(lg, "long_engine", None))
         if getattr(e, "stopped_out_at", None) is not None), None)
    # ЛИКВИДАЦИЯ ЧИТАЕТСЯ У ДВИЖКА, А НЕ ПО ПРИЧИНАМ ЗАКРЫТИЯ. 17.09 прогоны с
    # депозитом 2000 и 700 ликвидировались (движок нёс stopped_out_at), но ни один
    # цикл не имел причины "stop_out" - терминация закрывает корзины как end_of_test,
    # и отчёт печатал "СТОП-АУТ: нет" про счёт, которого больше нет. Хуже неверного
    # числа только неверное ДА/НЕТ про выживание.
    if d["stopped_out_at"] and not d["stopped_out"]:
        d["stopped_out"] = True
        d["stopped_out_source"] = "engine.stopped_out_at (причины закрытия молчали)"
    d["seconds_build"] = round(t1 - t0, 1)
    d["seconds_run"] = round(t2 - t1, 1)
    try:
        import resource
        d["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 0)
    except Exception:                                          # noqa: BLE001
        try:
            import psutil
            d["peak_rss_mb"] = round(psutil.Process().memory_info().rss / 1048576.0, 0)
        except Exception:                                      # noqa: BLE001
            d["peak_rss_mb"] = None
    try:
        d["summation"] = summation_side(order, date_from, date_to, deposit, profile)
    except Exception as exc:                                   # noqa: BLE001
        print("[T-278] сведение не посчитано (%s: %s)" % (type(exc).__name__,
                                                          str(exc)[:110]), flush=True)
        d["summation"] = {}
    print(render(d, "%s..%s" % (date_from, date_to), tag), end="")
    print("[T-278] сборка %.0f с, прогон %.0f с, пик памяти %s МБ" % (
        d["seconds_build"], d["seconds_run"], d["peak_rss_mb"]), flush=True)
    if out_json:
        io.open(out_json, "w", encoding="utf-8", newline=chr(10)).write(
            json.dumps(d, ensure_ascii=False, indent=1, default=str))
        print("[T-278] сводка:", out_json, flush=True)
    return d


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", default="", help="по умолчанию все ноги профиля")
    ap.add_argument("--profile", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--from", dest="date_from", default=CRISIS_FROM)
    ap.add_argument("--months", type=int, default=7)
    ap.add_argument("--deposit", type=float, default=DEPOSIT)
    ap.add_argument("--mini", action="store_true", help="две ноги, один месяц - замер цены")
    ap.add_argument("--solo", default="", help="ОДНА нога тем же движком: изолирует эффект общей маржи")
    ap.add_argument("--decompose", default="", help="разбор разрыва: путь к JSON общего счёта")
    ap.add_argument("--solo-json", default="", help="через запятую: JSON одиночек для разбора")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from t268_mutual_aid import load_legs
    syms = [x.strip().upper() for x in a.symbols.split(",") if x.strip()] or \
        sorted(load_legs(profile=a.profile))
    d_from = a.date_from
    d_to = (dt.date.fromisoformat(d_from) +
            dt.timedelta(days=int(round(a.months * 30.44)))).isoformat()
    if a.plan:
        print("ног %d: %s" % (len(syms), ", ".join(syms)))
        print("окно %s..%s (%d мес), депозит %.0f, плечо %d, стоп-аут %.0f%%" % (
            d_from, d_to, a.months, a.deposit, LEVERAGE, STOP_OUT))
        print("ЦЕНА НЕ ИЗМЕРЕНА: единственная попытка многоножного прогона в истории шла")
        print("59.8 часа и была снята. Кроссы стоят 7.6x против USD-профитных.")
        print("Поэтому сначала --mini: две ноги, один месяц.")
        return 0
    if a.decompose:
        paths = [x.strip() for x in a.solo_json.split(",") if x.strip()]
        d = decompose(a.decompose, paths)
        txt = render_decompose(d)
        print(txt, end="")
        if a.out:
            io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
            json.dump(d, io.open(os.path.splitext(a.out)[0] + ".json", "w",
                                 encoding="utf-8"), ensure_ascii=False, indent=1)
            print("отчёт:", a.out)
        return 0
    if a.solo:
        # ЧИСТАЯ СВЕРКА: та же нога, тот же движок, то же окно - но ОДНА на счёте.
        # Разница с многоножным прогоном тогда есть ровно эффект общей маржи, а не
        # эффект границы окна (карточка сведения вырезана из четырёхлетнего прогона,
        # где корзины висели с прошлого месяца).
        # ОКНО ОДИНОЧКИ - ТО ЖЕ, ЧТО У СОВМЕСТНОГО ПРОГОНА (--months), а не прибитый
        # месяц: сверять годовой общий счёт с месячной одиночкой нельзя, вычиталось бы
        # окно, а не общая маржа. До 17.09 здесь стояло 31 день при любом --months, и
        # ключ годился только для замера цены.
        sym = a.solo.upper()
        d = run([sym], d_from, d_to, a.deposit, "одиночка", a.profile,
                a.out or os.path.join(ROOT, "docs", "reports",
                                      "T278_solo_%s.json" % sym.lower()))
        return 0 if d else 1
    if a.mini:
        mini = [s for s in ("EURCAD", "AUDCAD") if s in syms] or syms[:2]
        to = (dt.date.fromisoformat(d_from) + dt.timedelta(days=31)).isoformat()
        d = run(mini, d_from, to, a.deposit, "мини", a.profile,
                a.out or os.path.join(ROOT, "docs", "reports", "T278_joint_mini.json"))
        return 0 if d else 1
    if a.run:
        d = run(syms, d_from, d_to, a.deposit, "полный", a.profile,
                a.out or os.path.join(ROOT, "docs", "reports", "T278_joint_crisis.json"))
        return 0 if d else 1
    ap.error("нужен --plan, --mini, --run или --self-test")


if __name__ == "__main__":
    sys.exit(main())
