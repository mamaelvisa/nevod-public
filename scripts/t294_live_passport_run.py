# -*- coding: utf-8 -*-
"""T-294: довести живой бот от настроек до ВЕРДИКТА СУДЬИ, без ручных шагов.

ЗАЧЕМ. Паспорт живому конфигу нельзя найти - его можно только заработать прогоном.
16.09 это перестало быть догадкой: у третьего беспаспортного (FAM_ALFA_AUDNZD,
магия 771021) геометрия не совпала НИ С ОДНОЙ из 6 615 карточек AUDNZD, несущих
конфиг; лучшее совпадение - 3 поля из 6 у 1 378 карточек. Значит цепочка одна:
настройки бота -> лабораторный конфиг (обратный переход с замыканием) -> прогон на
ленте -> карточка -> scripts/champion_judge.py.

ПОЧЕМУ ЭТО СКРИПТ, А НЕ ТРИ КОМАНДЫ РУКАМИ. Ровно потому, что руками это делалось
уже дважды и оба раза с разными флагами: без профиля прогон уезжает на плечо 1:500,
без пада - на нулевой спред. Тогда судят не то, чем торгует бот. Здесь профиль и
пад берутся ТОЙ ЖЕ дорогой, что у дневного марафона (t215_realmoney), и печатаются
рядом с вердиктом.

ЧЕГО ЭТОТ ПРИБОР НЕ ДЕЛАЕТ И НЕ БУДЕТ: он НЕ ТРОГАЕТ живой конфиг и НЕ трогает
autostart.json. Флаг enabled - решение оператора, а вердикт судьи это основание для
решения, а не само решение.

    python -X utf8 scripts/t294_live_passport_run.py --bot live_family_alfa_audnzd.json \
        --profile alfa --months 48
    python -X utf8 scripts/t294_live_passport_run.py --bot ... --months 1   # мини
    python -X utf8 scripts/t294_live_passport_run.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
STUDY = "t294_live"
DATE_FROM = "2022-06-01"
DEPOSIT = 90_000


def window(start: str, months: float) -> tuple:
    d0 = datetime.strptime(start, "%Y-%m-%d")
    d1 = d0 + timedelta(days=int(round(float(months) * 30.44)))
    return start, d1.strftime("%Y-%m-%d")


def lab_config(bot: str, symbol: str = "", profile: str = "alfa") -> tuple:
    """Настройки живого бота -> конфиг, готовый к прогону НА ЕГО КНИГЕ.

    Пад едет ПОЛЕМ КОНФИГА (spread_pad_pips), а не флагом: это поймано мини 11.09,
    и без него центовая карточка вышла бит в бит равной robo, то есть считалась с
    нулевым спредом.
    """
    import t294_symmetric_to_config as C
    import t260_daily_runner as R
    b = C.read_bot(bot)
    sym = (symbol or b["symbol"]).upper()
    ok, bad = C.closes(b["settings"], sym, b.get("sell"))
    if not ok:
        raise SystemExit("[T-294] обратный переход НЕ ЗАМКНУЛСЯ: %s. Судить нечего - "
                         "конфиг давал бы не те настройки, которыми торгует бот" % bad)
    cfg = C.kwargs_for(b["settings"], sym, b.get("sell"))
    cfg = {k: v for k, v in cfg.items() if k != "symbol"}
    R.PROFILE = profile
    cfg["spread_pad_pips"] = float(R.pad_for(sym))
    # СРЕЗ НА ДИСКЕ ЗДЕСЬ НУЖЕН, А В МАРАФОНЕ НЕТ - И ЭТО НЕ МЕЛОЧЬ. t260 добавляет
    # --no-slice-cache, потому что гоняет сотни ОДНОГО И ТОГО ЖЕ окна и платит за
    # срез диском без пользы. Здесь окно ОДНО и ЧЕТЫРЁХЛЕТНЕЕ: без среза лента живёт
    # в ОЗУ целиком, и 16.09 это дважды убило задание сигналом 9 - пул сам поднял
    # цену слота 26 400 -> 39 600 МБ и отметил давление памяти 50% при 172 ГБ
    # свободных, когда на ферме шло ОДНО задание. Поэтому флаги берём у t215 без
    # добавки марафона.
    import t215_realmoney as rm
    rm.set_profile(profile)
    return cfg, sym, b, rm.flags_for("realmoney", DEPOSIT)


def slot_mb(months: float, symbol: str = "", d_from: str = "", d_to: str = "") -> int:
    """Объявленная цена слота - ПО ЧИСЛУ ТИКОВ ОКНА, канонической функцией проекта.

    16.09 четырёхлетнее задание убил OOM, и первым делом я написал сюда свою
    линейку "550 МБ на месяц". Это ровно то, что запрещает T-293: цена слота берётся
    ИЗ ЗАМЕРА, а не из константы в вызове, и такая функция в проекте уже есть -
    fleet_policy.mem_per_worker_for, считающая по тикам окна. Своя линейка дала бы
    ещё одно расхождение с остальным флотом. Резерв на месяцы оставлен только для
    случая, когда локальный кэш не может назвать число тиков.
    """
    try:
        from python_bridge.fleet_policy import mem_per_worker_for
        if symbol and d_from and d_to:
            return int(max(6000, round(mem_per_worker_for(symbol, d_from, d_to))))
    except Exception:                                          # noqa: BLE001
        pass
    return int(max(6000, round(float(months) * 550.0)))


def card_name(tag: str, d_from: str, d_to: str, cfg: dict, symbol: str, flags: list) -> str:
    """Имя карточки = бот + окно + ОТПЕЧАТОК ВХОДА (T-504, rv-shared-3 H2).

    Ключ был `<файл бота>_<от>_<до>`: после перенастройки бота dispatch_configs
    пропускал существующую карточку, и судили старые деньги под новыми настройками.
    Отпечаток берёт конфиг с символом, окно и флаги воркера (депозит, профиль
    издержек внутри них), поэтому новые настройки - новое имя и новый прогон, а
    старая карточка остаётся на месте нетронутой."""
    from python_bridge.catalog.fingerprint import config_fingerprint
    fp = config_fingerprint(dict(cfg, symbol=symbol), (d_from, d_to),
                            worker_flags=list(flags), deposit=DEPOSIT)
    return "%s_%s_%s_%s" % (tag.lower(), d_from, d_to, fp[:10])


def run(bot: str, symbol: str, profile: str, months: float, start: str = DATE_FROM,
        parallel: int = 1, slot_override: int = 0) -> dict:
    from python_bridge.study import dispatch_configs
    cfg, sym, b, fl = lab_config(bot, symbol, profile)
    d_from, d_to = window(start, months)
    tag = os.path.splitext(os.path.basename(bot))[0].upper()
    cat = os.path.join(ROOT, "run_catalog", "T294_LIVE_%s_M%d" % (tag, int(months)))
    name = card_name(tag, d_from, d_to, cfg, sym, fl)
    print("[T-294] %s: магия %s, символ %s, профиль %s, пад %s, окно %s..%s"
          % (b["name"], b["magic"], sym, profile, cfg.get("spread_pad_pips"),
             d_from, d_to), flush=True)
    # МАНИФЕСТ ОПЫТА (T-320). Рычага здесь НЕТ по замыслу: судится конфиг живого бота
    # КАК ЕСТЬ, и манифест утверждает ровно это - руки совпадают побайтно, а рецепт
    # (профиль, пад, плечо, окно, депозит, отпечаток ядра) ложится рядом с карточками.
    # Утверждение не пустое: докстринг этого файла описывает ровно тот отказ, когда
    # прогон уезжал на чужое плечо и на нулевой спред, и заметить это было нечем.
    try:
        from experiment_manifest import check_or_die
        check_or_die(dict(cfg, symbol=sym), dict(cfg, symbol=sym), [],
                     mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
                     task="T-294", legs=[sym],
                     legs_measure="один живой бот, названный ключом --bot",
                     recipe={"profile": profile, "bot": b["name"], "magic": b["magic"],
                             "date_from": d_from, "date_to": d_to,
                             "spread_pad_pips": cfg.get("spread_pad_pips"),
                             "objective": "паспорт живого конфига как есть"},
                     catalog=cat)
    except SystemExit:
        raise
    except Exception as exc:                                   # noqa: BLE001
        print("[T-294] манифест не построен (%s) - подача продолжается"
              % str(exc)[:110], flush=True)
    res, fail = dispatch_configs(STUDY, {name: cfg}, sym, d_from, d_to, fl, cat,
                                 mem_per_worker_mb=(slot_override or
                                                    slot_mb(months, sym, d_from, d_to)),
                                 remote_max_workers=4, job_timeout=28800,
                                 allow_local_fallback=False,
                                 # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333): подача одного задания
                                 # не должна поднимать домашних воркеров.
                                 local_cap=0)
    if not fail:
        stamp_config(cat, name, cfg, sym)
    return {"catalog": cat, "name": name, "res": res, "fail": fail,
            "magic": b["magic"], "symbol": sym, "window": [d_from, d_to]}


def stamp_config(catalog: str, name: str, cfg: dict, symbol: str) -> str:
    """Вписать в карточку КОНФИГ, которым она посчитана.

    ЗАЧЕМ. Карточка исследования несёт payload с метриками, но блока config у неё
    нет, а судья читает именно его (champion_judge.py:312). Без него вердикт выходит
    ложным: на мини 16.09 судья сказал "symbol must be a string, got None" и "оси не
    измерены, лоты 0/0, кап None/None" - то есть отказал не конфигу, а СВОЕЙ слепоте.
    Вписывается РОВНО то, что ушло в прогон, плюс символ, который dispatch_configs
    снимает по дороге (его подставляет воркер).
    """
    p = card_path(catalog, name)
    if not p:
        return ""
    d = json.load(io.open(p, encoding="utf-8"))
    if d.get("config"):
        return p
    # T-504 (rv-shared-3 H2): вписать конфиг можно только в карточку, которая
    # ДОКАЗЫВАЕТ, что посчитана из этого входа. Карточка без отпечатка
    # (записана до T-504) - "неизвестно": конфиг не вписывается, иначе новые
    # настройки легли бы на старые деньги. dispatch_configs сверяет отпечаток
    # сам и карточку чужого входа отвергает, так что здесь остаётся одно:
    # отпечаток есть.
    if not d.get("input_fp"):
        print("[T-294] ОТКАЗ: у карточки %s нет отпечатка входа - неизвестно, чем "
              "она посчитана; конфиг НЕ вписан" % os.path.basename(p), flush=True)
        return ""
    d["config"] = dict(cfg, symbol=symbol)
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline=NL) as f:
        json.dump(d, f, ensure_ascii=False, default=str)
    os.replace(tmp, p)
    return p


def card_path(catalog: str, name: str):
    """Путь карточки, каким бы ни было расширение.

    cardfile.resolve на этом не сработал: воркер положил обычный .json, а resolve
    вернул путь БЕЗ расширения, и судья получил бы "файла нет" вместо вердикта
    (поймано мини 16.09). Поэтому перебираем явно, а не доверяем одному виду.
    """
    base = os.path.join(catalog, name)
    for p in (base, base + ".json", base + ".json.gz"):
        if os.path.exists(p):
            return p
    return None


def judge(catalog: str, name: str, profile: str = "lab-4y", symbol: str = "") -> int:
    """Вердикт судьи по полученной карточке. Печатается как есть - он И ЕСТЬ паспорт.

    СИМВОЛ НАЗЫВАЕТСЯ ЯВНО: судья строит SupervisorConfig(symbol=symbol, ...) из
    своего аргумента (champion_judge.py:346), а не из карточки, и без него валидатор
    краснеет словами "symbol must be a string, got None" - то есть отказывает не
    конфигу, а пустому аргументу (поймано мини 16.09).
    """
    card = card_path(catalog, name)
    if not card:
        print("[T-294] карточки нет - судить нечего: %s" % os.path.join(catalog, name),
              flush=True)
        return 1
    cmd = [sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "champion_judge.py"),
           "--card", card, "--profile", profile]
    if symbol:
        cmd += ["--symbol", symbol]
    print("[T-294] судья: %s" % " ".join(cmd[3:]), flush=True)
    return subprocess.call(cmd, cwd=ROOT)


def self_test() -> int:
    """Проверяется СБОРКА цепочки, а не прогон: прогон стоит фермы."""
    assert window("2022-06-01", 48) == ("2022-06-01", "2026-06-01"), window("2022-06-01", 48)
    # ЦЕНА СЛОТА - КАНОНИЧЕСКОЙ ФУНКЦИЕЙ ПО ТИКАМ, а не своей линейкой (T-293).
    # Резерв по месяцам работает только когда окно не названо.
    assert slot_mb(48) == 26400 and slot_mb(1) == 6000, (slot_mb(48), slot_mb(1))
    canon = slot_mb(48, "AUDNZD", "2022-06-01", "2026-06-01")
    assert canon != 26400 and canon >= 6000, canon
    assert window("2022-06-01", 1) == ("2022-06-01", "2022-07-01")
    import t294_symmetric_to_config as C
    # ОБРАТНЫЙ ПЕРЕХОД ОБЯЗАН ДЕРЖАТЬ СТОРОНЫ ПОРОЗНЬ - иначе судить будут не бота
    s = {"grid_step": 20, "lots": 0.01, "take_proffit": 30, "max_open_orders": 10}
    kw = C.kwargs_for(s, "AUDNZD", dict(s, take_proffit=19, grid_step=27))
    assert kw["take_proffit_base_pips_buy"] == 30 and kw["take_proffit_base_pips_sell"] == 19, kw
    assert kw["grid_step_base_pips_buy"] == 20 and kw["grid_step_base_pips_sell"] == 27, kw
    # НЕЗАМКНУВШИЙСЯ ПЕРЕХОД ОБЯЗАН РОНЯТЬ ЦЕПЬ, а не ехать дальше
    import types
    saved = C.closes
    try:
        C.closes = lambda *a, **k: (False, {"buy": {"take_proffit": (1, 2)}})
        try:
            lab_config("live_demo.json", "EURUSD", "robo")
            raise AssertionError("незамкнувшийся переход обязан ронять прибор")
        except SystemExit:
            pass
    finally:
        C.closes = saved
    assert isinstance(types, object)
    # ПОИСК КАРТОЧКИ ОБЯЗАН ВИДЕТЬ ОБА ВИДА: воркер кладёт .json, каталог хранит
    # .json.gz, и на этом мини 16.09 отдало судье "файла нет" вместо вердикта.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        assert card_path(d, "нет") is None
        io.open(os.path.join(d, "есть.json"), "w", encoding="utf-8").write("{}")
        assert card_path(d, "есть") == os.path.join(d, "есть.json")
    print("самопроверка t294_live_passport_run: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bot", default="live_family_alfa_audnzd.json")
    ap.add_argument("--symbol", default="")
    ap.add_argument("--profile", default="alfa", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=float, default=48.0)
    ap.add_argument("--start", default=DATE_FROM)
    ap.add_argument("--slot-mb", type=int, default=0,
                    help="объявить слот памяти РУКАМИ, когда каноническая цена не "
                         "сходится с жизнью: 16.09 четырёхлетнее задание трижды "
                         "убито сигналом 9 на 830-852 с при 174 ГБ свободных на "
                         "машине, то есть режет предел слота, а не машина; пул сам "
                         "поднял цену 10 744 -> 16 116 МБ")
    ap.add_argument("--judge-profile", default="lab-4y")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    out = run(a.bot, a.symbol, a.profile, a.months, a.start, slot_override=a.slot_mb)
    if out["fail"]:
        print("[T-294] ПРОВАЛ ПОДАЧИ: %s" % out["fail"], flush=True)
        return 2
    print("[T-294] карточка: %s" % os.path.join(out["catalog"], out["name"]), flush=True)
    if a.no_judge:
        return 0
    return judge(out["catalog"], out["name"], a.judge_profile, out["symbol"])


if __name__ == "__main__":
    raise SystemExit(main())
