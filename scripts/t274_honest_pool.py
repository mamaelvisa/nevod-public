# -*- coding: utf-8 -*-
"""ЧЕСТНЫЙ КОМПАРАТОР: переизбрать чемпиона по ОТБОРОЧНОЙ половине, тем же бюджетом.

ЗАЧЕМ (17.09.2026, куплено измерением T-274.6). Лечение слабой стороны судилось
против чемпиона паспортной кампании и проиграло 5 из 5. Но чемпион выбран кампанией
на ПОЛНОМ окне, значит его число in-sample на ОБЕИХ половинах: ранг чемпиона среди
своих же кандидатов поднимается со второй половины у 4 ног из 5 (AUDCAD 4 -> 2,
EURCHF 8 -> 6, EURGBP 13 -> 8, GBPCHF 8 -> 1, NZDUSD 7 -> 8). Значит проигрыш
лечения ему не доказывает негодности лечения, и вердикт был ОТМЕНЁН, а не перевёрнут.

ЧТО ДЕЛАЕТ ЭТОТ ПРИБОР. Прогоняет ВЕСЬ пул паспортной кампании (100 конфигов на ногу)
на ТОЙ ЖЕ ленте, в том же окне и с тем же падом книги, что и свип. После этого чемпиона
можно переизбрать ЧЕСТНО - по одной отборочной половине, тем же бюджетом поиска, каким
пользовалась настоящая кампания, - и судить лечение против него на чужой половине.

ВОПРОС, НА КОТОРЫЙ ЭТО ОТВЕЧАЕТ, НАЗВАН ТОЧНО: лучше ли ЛЕЧИТЬ одну сторону, чем
ПЕРЕОПТИМИЗИРОВАТЬ весь конфиг на той же половине. Это не вопрос "лучше ли лечение
паспортного чемпиона" - на тот вопрос честно ответить нельзя вовсе, потому что
паспортный чемпион видел судимую половину и переизбрать его задним числом невозможно.

МЕТРИКА ОТБОРА - доход/пол на отборочной половине, одна и та же для обеих рук: и
champion_A выбирается по ней, и лечение из двадцати четырёх вариантов свипа. Разный
критерий сделал бы сравнение бессмысленным.

И ЭТО НЕ ПРОИЗВОЛ, А КРИТЕРИЙ КАМПАНИИ ДОСЛОВНО. В run_catalog/T215_CHAMPIONS/
champions.json он записан так: "passport lab-4y + income/floor (liquidation),
certified by champion_judge". Отсюда ДВА следствия, и второе важнее первого:
метрика та же самая, а выбор ограничен ПРОШЕДШИМИ ПАСПОРТНЫЕ ВОРОТА. Ворота -
узкое место, а не формальность: в пуле NZDUSD их проходит 1 конфиг из 48
(no_dead_side валит 47), у AUDCAD 11 из 31, у EURCHF 4 из 8. Переизбор без ворот
дал бы компаратору выбор, которого у настоящей кампании не было, и разрыв читался
бы как загрязнение, будучи разницей в размере choice set.

ЧЕГО ЭТО НЕ ДАЁТ. Пул кампании варьирует все поля конфига, свип - только девять полей
слабой стороны. Если champion_A обвалится на чужой половине, победа лечения над ним
скажет лишь, что поиск по всем полям на одной половине хуже поиска на полном окне, а
это утверждение тривиальное. Поэтому решающей числовой парой объявлена НЕ "лечение
против champion_A", а "champion_A против чемпиона": она и есть загрязнение в деньгах.

    python -X utf8 scripts/t274_honest_pool.py --mini            # судимый мини-прогон
    python -X utf8 scripts/t274_honest_pool.py --run             # весь пул, пять ног
    python -X utf8 scripts/t274_honest_pool.py --judge
"""
import argparse
import glob
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import t274_side_doctor as sd                                  # noqa: E402

#: ноги опыта: символ и СЛАБАЯ сторона, названная врачом стороны
LEGS = (("AUDCAD", "sell"), ("EURCHF", "sell"), ("EURGBP", "buy"),
        ("GBPCHF", "sell"), ("NZDUSD", "buy"))


def pool_dir(symbol: str, profile: str = "robo") -> str:
    """Каталог паспортной кампании этой ноги - тот, где лежит карточка чемпиона."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    rm.set_profile(profile)
    return os.path.dirname(str(cardfile.resolve(rm.champion_of(symbol)["source"])))


def champion_key(symbol: str, profile: str = "robo") -> str:
    """Имя задания, под которым в пуле лежит САМ чемпион."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    rm.set_profile(profile)
    src = os.path.basename(str(cardfile.resolve(rm.champion_of(symbol)["source"])))
    return "pool_" + src.split(".")[0].split("_")[-1]


def pool_configs(symbol: str, profile: str = "robo", limit: int = 0) -> dict:
    """{имя задания: конфиг} из карточек кампании, С ПАДОМ КНИГИ ВНУТРИ.

    Пад кладётся здесь, а не в подаче: свип кладёт его в базу ровно так же, и оба
    мира обязаны быть одним миром. Без этого компаратор судился бы на ленте без
    издержек - та самая ловушка, за которую заплачено 17.09 в 05:20.
    """
    from python_bridge.catalog import cardfile
    pad = sd.pad_of(symbol, profile)
    out = {}
    for p in sorted(glob.glob(os.path.join(pool_dir(symbol, profile), "*.json")) +
                    glob.glob(os.path.join(pool_dir(symbol, profile), "*.json.gz"))):
        name = os.path.basename(p).split(".")[0]
        if "experiment_manifest" in name:
            continue
        cfg = dict((cardfile.read_json(p) or {}).get("config") or {})
        if not cfg:
            continue
        cfg.pop("symbol", None)
        if pad > 0.0:
            cfg["spread_pad_pips"] = pad
        out["pool_" + name.split("_")[-1]] = cfg
    if limit:
        # МИНИ-ПРОГОН: чемпион ОБЯЗАН войти, иначе сверять будет не с чем.
        key = champion_key(symbol, profile)
        keys = [key] + [k for k in sorted(out) if k != key][:max(0, limit - 1)]
        out = {k: out[k] for k in keys if k in out}
    return out


def catalog_pool(symbol: str, side: str, profile: str = "robo") -> str:
    name = "T274_POOL_%s_%s" % (side.upper(), symbol.upper())
    pad = sd.pad_of(symbol, profile)
    if pad > 0.0:
        name += "_PAD%s" % ("%.2f" % pad).replace(".", "p")
        if (profile or "robo").lower() != "robo":
            name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def run_pool(symbol: str, side: str, profile: str = "robo",
             remote_max_workers: int = 10, limit: int = 0,
             slot_override: float = 0.0) -> tuple:
    """Подача пула ОДНИМ заданием на ферму. Повторный вызов доигрывает недостающее.

    slot_override - цена слота в мегабайтах вместо пола SLOT_FLOOR_MB. ЗАЧЕМ ОН ЕСТЬ
    (замер 17.09 21:45 на живой ферме): у воркера RSS 7.1-11.6 ГБ, но ЧАСТНОЙ памяти
    2.6-4.0 ГБ, а Pss 3.5-5.7 - лента лежит в страничном кэше и раздаётся всем воркерам
    символа, тогда как RSS приписывает эти страницы каждому как свои. Пол 12500,
    поставленный по RSS, режет полк примерно вдвое против возможного. Владелец разбора
    T-334; здесь ключ, а не новый пол: менять пол по одному замеру нельзя.
    """
    from python_bridge.study import dispatch_configs
    import t215_realmoney as rm
    rm.set_profile(profile)
    jobs = pool_configs(symbol, profile, limit)
    print("[T-274] пул %s/%s: заданий %d, пад книги %.2f пипса, чемпион %s"
          % (symbol, side, len(jobs), sd.pad_of(symbol, profile),
             champion_key(symbol, profile)), flush=True)
    # МАНИФЕСТ ОПЫТА (T-320). У свипа манифест объявляет девять полей слабой стороны;
    # здесь объявлять нечего - конфиги пула отличаются от чемпиона ЧЕМ УГОДНО, их
    # выбирала кампания, а не этот драйвер. Поэтому манифест утверждает ровно то, что
    # делает драйвер СОБСТВЕННОРУЧНО: он кладёт в конфиг ОДНО поле, spread_pad_pips,
    # и больше не трогает ничего. Утверждение проверяемое, и проверяется оно до подачи:
    # если завтра кто-нибудь допишет сюда "заодно поправим тейк", манифест покраснеет.
    try:
        from experiment_manifest import check_or_die
        from python_bridge.catalog import cardfile
        import t215_realmoney as _rm
        champ = dict(cardfile.read_json(cardfile.resolve(
            _rm.champion_of(symbol)["source"]))["config"])
        champ.pop("symbol", None)
        arm = dict(champ)
        if sd.pad_of(symbol, profile) > 0.0:
            arm["spread_pad_pips"] = sd.pad_of(symbol, profile)
        check_or_die(dict(champ, symbol=symbol.upper()),
                     dict(arm, symbol=symbol.upper()), ["spread_pad_pips"],
                     mode="warn", task="T-274", legs=[symbol.upper()],
                     legs_measure="одна нога; пул кампании целиком, сто конфигов",
                     recipe={"profile": profile, "date_from": sd.DATE_FROM,
                             "date_to": sd.DATE_TO, "deposit": sd.DEPOSIT,
                             "jobs": len(jobs), "side": side,
                             "selection": "доход/пол на отборочной половине"},
                     catalog=catalog_pool(symbol, side, profile))
    except SystemExit:
        raise
    except Exception as exc:                                   # noqa: BLE001
        print("[T-274] манифест не построен (%s: %s) - подача продолжается"
              % (type(exc).__name__, str(exc)[:120]), flush=True)
    res, fail = dispatch_configs(
        "t274_honest_pool", jobs, symbol.upper(), sd.DATE_FROM, sd.DATE_TO,
        rm.flags_for("realmoney", sd.DEPOSIT), catalog_pool(symbol, side, profile),
        mem_per_worker_mb=(slot_override or sd.slot_mb(symbol)),
        remote_max_workers=remote_max_workers,
        local_per_worker_gb=3.0, job_timeout=21600, allow_local_fallback=False,
        # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН НАСОВСЕМ, И ЭТО НЕ ОСТОРОЖНОСТЬ, А ЗАМЕР 17.09 21:45.
        # Пять клиентов этого драйвера поднялись одновременно, и КАЖДЫЙ посчитал
        # местный полк сам за себя по свободной памяти - ни один не видел остальных
        # четырёх. На машине встало 16 воркеров на 37 ГБ при 80 ГБ всего, и годовой
        # прогон общего счёта, шедший рядом, получил 11 процессорных минут за 40 минут
        # календарных. allow_local_fallback тут не помогает: он про случай, когда
        # фермы НЕТ, а не про совместную работу с ней. Ферма и есть смысл этой подачи.
        local_cap=0)
    import t294_live_passport_run as _T294
    for nm, cfg in jobs.items():
        if nm in (fail or {}):
            continue
        try:
            _T294.stamp_config(catalog_pool(symbol, side, profile), nm, cfg,
                               symbol.upper())
        except Exception as exc:                               # noqa: BLE001
            print("[T-274] конфиг не вписан в %s (%s)" % (nm, str(exc)[:80]), flush=True)
    return res or {}, fail or {}


def judge_pool(symbol: str, side: str, profile: str = "robo") -> list:
    """Числа пула ПО ПОЛОВИНАМ окна - тем же резаком, что судит свип."""
    from python_bridge.catalog import cardfile
    cat = catalog_pool(symbol, side, profile)
    out = []
    for p in sorted(glob.glob(os.path.join(cat, "*.json")) +
                    glob.glob(os.path.join(cat, "*.json.gz"))):
        name = os.path.basename(p).split(".")[0]
        if "experiment_manifest" in name:
            continue
        d = cardfile.read_json(p)
        if not ((d.get("payload") or {}).get("cycles") or d.get("cycles")):
            continue
        h = sd.halves_of(d, side)
        if not h:
            continue
        cfg = (d.get("config") or {})
        out.append({"name": name, "a": h["a"], "b": h["b"], "mid": h["mid"],
                    "passport": passport_of(d, symbol, name),
                    "lot": (sd.norm_lot(cfg.get("lots_base_buy")),
                            sd.norm_lot(cfg.get("lots_base_sell")))})
    return out


def passport_of(card: dict, symbol: str, name: str) -> bool:
    """ПРОШЛА ЛИ КАРТОЧКА ПАСПОРТНЫЕ ВОРОТА - тот же судья, что и у кампании.

    ЗАЧЕМ ЭТО ЗДЕСЬ, А НЕ "ПРОСТО ЛУЧШИЙ ПО ДОХОД/ПОЛ" (17.09, поймано до полного
    прогона). Критерий кампании записан в run_catalog/T215_CHAMPIONS/champions.json
    дословно: "passport lab-4y + income/floor (liquidation), certified by
    champion_judge". То есть ранжирование по доход/пол шло НЕ по всему пулу, а только
    среди прошедших ворота, и ворота эти - узкое место, а не формальность: в пуле
    NZDUSD их проходит 1 конфиг из 48 (no_dead_side валит 47), у AUDCAD 11 из 31, у
    EURCHF 4 из 8. Честный переизбор без ворот дал бы компаратору выбор, которого у
    настоящей кампании не было, и разрыв читался бы как загрязнение, будучи на деле
    разницей в размере choice set.

    ЧТО ЭТО ЗАИМСТВУЕТ У СУДИМОЙ ПОЛОВИНЫ И ПОЧЕМУ ЭТО ЗАКОННО: ворота считаются по
    ПОЛНОМУ окну (окно, встреча с монстром, обе ноги торгуют каждый год, нет корзины
    длиннее предела), то есть знают и вторую половину. Но они одинаковы для чемпиона и
    для честно переизбранного, они СТРУКТУРНЫЕ, а не денежные, и ровно их применяла
    кампания. Скрывать это нельзя, поэтому написано здесь.
    """
    import champion_judge as cj
    try:
        r = cj.judge_card(card, symbol.upper(), "lab-4y", card_ref=name)
        return bool(r.get("passed"))
    except Exception as exc:                                   # noqa: BLE001
        print("[T-274] паспорт %s не посчитан (%s)" % (name, str(exc)[:70]), flush=True)
        return False


def mini_verdict(symbol: str, side: str, profile: str = "robo") -> dict:
    """СУД НАД МИНИ-ПРОГОНОМ: число, которое могло появиться ТОЛЬКО если путь верен.

    Чемпион лежит внутри своего же пула, значит его перепрогон здесь обязан совпасть
    с базовой карточкой свипа - тот же конфиг, то же окно, тот же пад, тот же движок.
    Совпадение доход/пол по обеим половинам до третьего знака и есть приёмка; расхождение
    означает, что пад, окно или флаги разошлись, и ловится ДО пятисот прогонов.
    """
    key = champion_key(symbol, profile)
    mine = next((r for r in judge_pool(symbol, side, profile) if r["name"] == key), None)
    base = next((r for r in sd.judge_half(symbol, side, profile=profile) if r["base"]), None)
    if not mine or not base:
        return {"symbol": symbol, "ok": False,
                "why": "нет карточки чемпиона в пуле" if not mine else "нет базы свипа"}
    da = abs(mine["a"]["ipf"] - base["a"]["ipf"])
    db = abs(mine["b"]["ipf"] - base["b"]["ipf"])
    return {"symbol": symbol, "key": key, "ok": bool(da < 5e-3 and db < 5e-3),
            "pool_a": mine["a"]["ipf"], "sweep_a": base["a"]["ipf"],
            "pool_b": mine["b"]["ipf"], "sweep_b": base["b"]["ipf"],
            "da": da, "db": db,
            "trades_pool": mine["a"]["trades"] + mine["b"]["trades"],
            "trades_sweep": base["a"]["trades"] + base["b"]["trades"]}


def sweep_passport(symbol: str, side: str, name: str, profile: str = "robo") -> bool:
    """Прошла ли карточка СВИПА паспортные ворота. Кэшируется: судья читает карточку
    целиком, а ног пять по двадцать пять."""
    key = (symbol, side, profile)
    cache = _SWEEP_PASS.get(key)
    if cache is None:
        from python_bridge.catalog import cardfile
        cat = sd.catalog_sweep(symbol, side, profile)
        cache = {}
        for p in sorted(glob.glob(os.path.join(cat, "*.json")) +
                        glob.glob(os.path.join(cat, "*.json.gz"))):
            nm = os.path.basename(p).split(".")[0]
            if "experiment_manifest" in nm:
                continue
            d = cardfile.read_json(p)
            if not ((d.get("payload") or {}).get("cycles")):
                continue
            cache[nm] = passport_of(d, symbol, nm)
        _SWEEP_PASS[key] = cache
    return bool(cache.get(name))


_SWEEP_PASS = {}


def honest(symbol: str, side: str, profile: str = "robo") -> dict:
    """ТРИ РУКИ НА ОДНОЙ СУДИМОЙ ПОЛОВИНЕ: чемпион, champion_A, лечение.

    champion_A - лучший по доход/пол на ОТБОРОЧНОЙ половине из ста конфигов пула;
    лечение - лучший по той же метрике на той же половине из двадцати четырёх вариантов
    свипа. Оба судятся на ЧУЖОЙ половине. Считается в обе стороны: отбор на первой с
    судом на второй и наоборот - загрязнение чемпиона симметрично, поэтому сравнение
    двух направлений от него не зависит.

    rank:ok - ранжирование здесь и есть ИЗМЕРЯЕМЫЙ предмет, а не способ выбрать
    рабочий конфиг: прибор меряет, чего стоит отбор верхнего по половине. Предпроверка
    ранга при этом считается и печатается рядом (pool_rho), чтобы читатель видел, на
    каком сигнале построен отбор, которому выставлен счёт.
    """
    import rank_signal
    pool = judge_pool(symbol, side, profile)
    ck = champion_key(symbol, profile)
    champ = next((r for r in pool if r["name"] == ck), None)
    rivals = [r for r in pool if r["name"] != ck]
    sweep = sd.judge_half(symbol, side, profile=profile)
    cure = [r for r in sweep if not r["base"] and not sd.is_median_arm(r["name"])]
    # ВОРОТА СТОЯТ У ОБЕИХ РУК, А НЕ ТОЛЬКО У КОМПАРАТОРА (17.09, поймано на себе же
    # через час после того, как ворота были поставлены компаратору). Кандидаты лечения
    # проходят паспорт РЕДКО и очень по-разному: NZDUSD 0 из 24, AUDCAD 6 из 25,
    # GBPCHF 6 из 25, при этом EURCHF 20 и EURGBP 21. Валит чаще всего no_dead_side -
    # переоптимизация слабой стороны легко оставляет корзину висеть дольше предела.
    # Судить лечение без ворот значило бы позволить ему выбирать из конфигов, которые
    # в книгу не попали бы никогда, - ровно та фора, которую я отнял у компаратора.
    gated_cure = [r for r in cure if sweep_passport(symbol, side, r["name"], profile)]
    sbase = next((r for r in sweep if r["base"]), None)
    if not champ or len(rivals) < 8 or not sbase or len(cure) < 4:
        return {"symbol": symbol, "side": side, "n_pool": len(pool),
                "n_cure": len(cure), "ready": False}
    # ВЫБОР ЧЕСТНОГО КОМПАРАТОРА ОГРАНИЧЕН ПРОШЕДШИМИ ВОРОТА - как у кампании.
    # ВОРОТА ЛИБО У ОБЕИХ РУК, ЛИБО НИ У ОДНОЙ (поправка 18.09, поймано до выводов).
    # Порог применимости у рук разный: у пула сто кандидатов, у свипа двадцать четыре, и
    # легко выходит случай, когда ворота применимы к компаратору и НЕ применимы к
    # лечению. Тогда одна рука выбирает из допустимых, а другая из всех подряд - то есть
    # сравнение снова становится нечестным, только перекос уходит в другую сторону.
    # Поэтому решение общее: если хоть одной руке ворот не хватает, обе идут без них, и
    # об этом печатается.
    gated = [r for r in rivals if r.get("passport")]
    both_ok = len(gated) >= 3 and len(gated_cure) >= 3
    if both_ok:
        rivals, cure = gated, gated_cure
    else:
        print("[T-274] %s: ворота прошли %d из %d у пула и %d из %d у лечения - обе руки "
              "берутся БЕЗ ворот, чтобы сравнение осталось симметричным"
              % (symbol, len(gated), len(rivals), len(gated_cure), len(cure)), flush=True)
    same = [r for r in rivals if r["lot"] == champ["lot"]]
    # ПРЕДПРОВЕРКА МЕРИТ ТО РАНЖИРОВАНИЕ, КОТОРОЕ ВЫПОЛНЯЕТСЯ, а не соседнее. Отбор
    # идёт среди ПРОШЕДШИХ ВОРОТА, значит и rho считается по ним же: rho по всему пулу
    # отвечал бы на вопрос "переносится ли порядок ста конфигов", который здесь никто
    # не задаёт. Рядом печатается rho по всему пулу - как справка, не как мера отбора.
    sig = rank_signal.signal([r["a"]["ipf"] for r in rivals],
                             [r["b"]["ipf"] for r in rivals], symbol)
    sig_all = rank_signal.signal([r["a"]["ipf"] for r in pool],
                                 [r["b"]["ipf"] for r in pool], symbol + " (весь пул)")
    out = {"symbol": symbol, "side": side, "ready": True, "n_pool": len(pool),
           "n_gated": len(gated), "n_gated_cure": len(gated_cure),
           "ворота применены": bool(both_ok),
           "champ_passport": bool(champ.get("passport")),
           "n_same_lot": len(same), "n_cure": len(cure),
           "pool_rho": sig.get("rho"), "pool_ratio": sig.get("ratio"),
           "pool_verdict": sig["verdict"], "all_rho": sig_all.get("rho"),
           "all_verdict": sig_all["verdict"], "lot": list(champ["lot"]),
           "sweep_base_a": sbase["a"]["ipf"], "sweep_base_b": sbase["b"]["ipf"],
           "champ_a": champ["a"]["ipf"], "champ_b": champ["b"]["ipf"]}
    for src, dst, tag in (("a", "b", "forward"), ("b", "a", "back")):
        hon = max(rivals, key=lambda r: r[src]["ipf"])
        hon_same = max(same, key=lambda r: r[src]["ipf"]) if same else hon
        cur = max(cure, key=lambda r: r[src]["ipf"])
        # ЖРЕБИЙ КАК ТРЕТЬЯ РУКА, И СТОИТ ОН НУЛЯ. Медиана ВСЕГО пула на судимой
        # половине - это то, что получил бы человек, ткнувший пальцем в список из ста
        # конфигов кампании. Если отобранный на отборочной половине не бьёт её, отбор
        # не стоит ничего, и тогда спор "лечение против компаратора" идёт о том, какой
        # из двух способов ткнуть пальцем красивее. Ранг честно избранного на СУДИМОЙ
        # половине говорит то же самое, но в местах списка, а не в деньгах.
        vals = sorted((r[dst]["ipf"] for r in rivals), reverse=True)
        med = vals[len(vals) // 2]
        rank_dst = 1 + vals.index(hon[dst]["ipf"])
        lim = 0.01 * max(1e-9, abs(hon[dst]["ipf"]))
        d = cur[dst]["ipf"] - hon[dst]["ipf"]
        out[tag] = {
            "honest": hon["name"], "honest_src": hon[src]["ipf"],
            "honest_dst": hon[dst]["ipf"], "honest_lot": list(hon["lot"]),
            "honest_same": hon_same["name"], "honest_same_dst": hon_same[dst]["ipf"],
            "median_dst": med, "honest_rank_dst": rank_dst, "n_rivals": len(vals),
            "beats_lot": bool(hon[dst]["ipf"] > med),
            "cure": cur["name"], "cure_dst": cur[dst]["ipf"],
            "champ_dst": champ[dst]["ipf"],
            "trades_honest": hon[dst]["trades"], "trades_cure": cur[dst]["trades"],
            # ЗАГРЯЗНЕНИЕ В ДЕНЬГАХ: сколько чемпион выигрывает у честно переизбранного
            # на ТОЙ ЖЕ судимой половине. Это решающая пара, а не победа лечения.
            "contamination": champ[dst]["ipf"] - hon[dst]["ipf"],
            "verdict": ("выиграло" if d > lim else
                        "проиграло" if d < -lim else "вничью")}
    return out


def render(rows: list) -> str:
    """table:ok - счёт ПАРНЫЙ: каждая рука против ТОГО ЖЕ честного компаратора на ТОЙ
    ЖЕ судимой половине одной ноги, обе стороны разреза в одной таблице; столбец сделок
    стоит у обеих рук; доход/пол разложен на числитель и знаменатель в поноговых
    строках ниже таблицы."""
    ok = [r for r in rows if r.get("ready")]
    L = ["ЛЕЧЕНИЕ ПРОТИВ ЧЕСТНО ПЕРЕИЗБРАННОГО КОМПАРАТОРА",
         "champion_A - лучший по доход/пол на ОТБОРОЧНОЙ половине из %d конфигов пула;"
         % (ok[0]["n_pool"] if ok else 0),
         "лечение - лучший по той же метрике на той же половине из вариантов свипа;",
         "обе руки судятся на ЧУЖОЙ половине, в обе стороны разреза",
         "",
         "%-8s %5s %7s %9s %9s %8s %8s  %s" % (
             "нога", "пул", "rho", "champ_A", "лечение", "сделок", "у леч.",
             "вердикт"),
         "-" * 82]
    for r in ok:
        f = r["forward"]
        L.append("%-8s %5d %+7.3f %9.3f %9.3f %8d %8d  %s" % (
            r["symbol"], r["n_pool"], r.get("pool_rho") or 0.0,
            f["honest_dst"], f["cure_dst"], f["trades_honest"], f["trades_cure"],
            f["verdict"]))
    L += ["-" * 82, "", "ТО ЖЕ НАЗАД (отбор на второй половине, суд на первой)",
          "%-8s %9s %9s %8s %8s  %s" % (
              "нога", "champ_A", "лечение", "сделок", "у леч.", "вердикт"),
          "-" * 58]
    for r in ok:
        b = r["back"]
        L.append("%-8s %9.3f %9.3f %8d %8d  %s" % (
            r["symbol"], b["honest_dst"], b["cure_dst"], b["trades_honest"],
            b["trades_cure"], b["verdict"]))
    L += ["-" * 58, "",
          "ЗАГРЯЗНЕНИЕ КОМПАРАТОРА В ДЕНЬГАХ: насколько паспортный чемпион, видевший",
          "полное окно, обходит честно переизбранного на ТОЙ ЖЕ судимой половине",
          "",
          "%-8s %11s %11s %11s %11s" % (
              "нога", "чемпион B", "champ_A B", "разрыв", "он же назад"),
          "-" * 58]
    for r in ok:
        L.append("%-8s %11.3f %11.3f %11.3f %11.3f" % (
            r["symbol"], r["champ_b"], r["forward"]["honest_dst"],
            r["forward"]["contamination"], r["back"]["contamination"]))
    L += ["-" * 58, "",
          "СТОИЛ ЛИ ОТБОР ЧЕГО-НИБУДЬ: честно избранный против ЖРЕБИЯ - медианы всего",
          "пула на той же судимой половине; ранг - его место среди ста на ней же",
          "",
          "%-8s %11s %11s %11s %11s" % (
              "нога", "champ_A B", "жребий B", "ранг на B", "назад: ранг"),
          "-" * 58]
    for r in ok:
        L.append("%-8s %11.3f %11.3f %11s %11s" % (
            r["symbol"], r["forward"]["honest_dst"], r["forward"]["median_dst"],
            "%d из %d" % (r["forward"]["honest_rank_dst"], r["forward"]["n_rivals"]),
            "%d из %d" % (r["back"]["honest_rank_dst"], r["back"]["n_rivals"])))
    lot_fw = sum(1 for r in ok if r["forward"]["beats_lot"])
    lot_bk = sum(1 for r in ok if r["back"]["beats_lot"])
    L += ["-" * 58, "",
          "ОТБОР БЬЁТ ЖРЕБИЙ: вперёд %d из %d, назад %d из %d"
          % (lot_fw, len(ok), lot_bk, len(ok)), ""]
    fw = sum(1 for r in ok if r["forward"]["verdict"] == "выиграло")
    bk = sum(1 for r in ok if r["back"]["verdict"] == "выиграло")
    dirty = sum(1 for r in ok if r["forward"]["contamination"] > 0)
    L += ["-" * 58, "",
          "ЛЕЧЕНИЕ ПРОТИВ ЧЕСТНОГО КОМПАРАТОРА: вперёд %d из %d, назад %d из %d"
          % (fw, len(ok), bk, len(ok)),
          "ЧЕМПИОН ОБХОДИТ ЧЕСТНО ПЕРЕИЗБРАННОГО: %d ног из %d" % (dirty, len(ok)),
          "",
          "ЧИТАТЬ ТАК. Решающая пара - НЕ победа лечения, а разрыв чемпиона с",
          "champion_A: он и есть цена того, что чемпион видел судимую половину.",
          "Победа лечения над champion_A, взятая отдельно, говорит лишь, что поиск",
          "по всем полям на одной половине хуже поиска на полном окне."]
    return chr(10).join(L) + chr(10)


def render_mini(rows: list) -> str:
    """table:ok - приёмка мини-прогона: сверка ОДНОГО конфига с самим собой в другом
    каталоге, а не сравнение двух рук опыта; сделки в таблице стоят обеими колонками."""
    L = ["МИНИ-ПРОГОН СУДИТСЯ ТАК: чемпион лежит ВНУТРИ своего пула, значит его",
         "перепрогон обязан совпасть с базовой карточкой свипа - тот же конфиг, окно,",
         "пад и движок. Совпадение и есть число, которое не могло бы появиться,",
         "будь путь неверен.",
         "",
         "%-8s %10s %10s %10s %10s %8s %8s  %s" % (
             "нога", "пул A", "свип A", "пул B", "свип B", "сделок", "у свипа",
             "приёмка"),
         "-" * 86]
    for r in rows:
        if not r.get("ok") and "pool_a" not in r:
            L.append("%-8s %s" % (r["symbol"], r.get("why", "нет данных")))
            continue
        L.append("%-8s %10.3f %10.3f %10.3f %10.3f %8d %8d  %s" % (
            r["symbol"], r["pool_a"], r["sweep_a"], r["pool_b"], r["sweep_b"],
            r["trades_pool"], r["trades_sweep"], "СОШЛОСЬ" if r["ok"] else "РАЗОШЛОСЬ"))
    bad = [r for r in rows if not r.get("ok")]
    L += ["-" * 86, "",
          "ПРИЁМКА: %d из %d" % (len(rows) - len(bad), len(rows))]
    if bad:
        L.append("РАСХОЖДЕНИЕ ЗНАЧИТ: пад, окно или флаги разошлись со свипом - "
                 "полный пул подавать НЕЛЬЗЯ, пока не найдена причина.")
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    # ИМЯ ЗАДАНИЯ СТРОИТСЯ ИЗ ХВОСТА ИМЕНИ КАРТОЧКИ И ОСТАЁТСЯ УНИКАЛЬНЫМ
    assert "pool_013e2aee" == "pool_" + "AUDCAD_NA_NA_NA_BS_013e2aee".split("_")[-1]

    # СУД НАД ТРЕМЯ РУКАМИ НА СИНТЕТИКЕ: лечение обязано выиграть у слабого компаратора
    def _h(a, tr=10):
        return {"income": a, "floor": 1.0, "trades": tr, "ipf": a, "weak_income": 0.0}

    # ВОРОТА В СИНТЕТИКЕ ТОЖЕ ЕСТЬ: pool_8 - лучший на первой половине, но паспорта у
    # него НЕТ, и честный компаратор обязан взять следующего за ним из прошедших.
    pool = ([{"name": "pool_ch", "a": _h(1.0), "b": _h(3.0), "lot": (0.01, 0.01),
              "passport": True}]
            + [{"name": "pool_%d" % i, "a": _h(2.0 + i * 0.1),
                "b": _h(1.0 - i * 0.05), "lot": (0.01, 0.01),
                "passport": i != 8}
               for i in range(9)])
    sweep = ([{"name": "x_base", "a": _h(1.0), "b": _h(3.0), "base": True, "lot": 0.01}]
             + [{"name": "cand%d" % i, "a": _h(1.5 + i * 0.1), "b": _h(2.0),
                 "base": False, "lot": 0.01} for i in range(5)])
    g = globals()
    old = (g["judge_pool"], g["champion_key"], sd.judge_half, g["sweep_passport"])
    g["judge_pool"] = lambda *a, **k: pool
    g["champion_key"] = lambda *a, **k: "pool_ch"
    sd.judge_half = lambda *a, **k: sweep
    # ВОРОТА У РУКИ ЛЕЧЕНИЯ ТОЖЕ СИНТЕТИЧЕСКИЕ: cand4 - лучший на первой половине, но
    # паспорта у него нет, и симметричная рука обязана взять следующего за ним.
    g["sweep_passport"] = lambda _s, _d, name, _p="robo": name != "cand4"
    try:
        r = honest("TEST", "sell")
        assert r["ready"], r
        # ВОРОТА СРАБОТАЛИ: лучший на первой половине это pool_8 (a = 2.8), но паспорта
        # у него нет, поэтому компаратором становится pool_7 (a = 2.7, на второй 0.65)
        assert r["n_gated"] == 8 and r["n_gated_cure"] == 4, (r["n_gated"], r["n_gated_cure"])
        assert r["ворота применены"], r
        # ЛЕЧЕНИЕ ТОЖЕ ВЗЯЛО СЛЕДУЮЩЕГО ЗА ЛУЧШИМ: cand4 без паспорта, значит cand3
        assert r["forward"]["cure"] == "cand3", r["forward"]
        assert r["forward"]["honest"] == "pool_7", r["forward"]
        assert abs(r["forward"]["honest_dst"] - 0.65) < 1e-9, r["forward"]
        # лечение на второй половине даёт 2.0 - выиграло
        assert r["forward"]["verdict"] == "выиграло", r["forward"]
        # ЗАГРЯЗНЕНИЕ: чемпион на второй половине 3.0 против 0.65 у честного
        assert abs(r["forward"]["contamination"] - 2.35) < 1e-9, r["forward"]
        # ПРЕДПРОВЕРКА РАНГА ОБЯЗАНА УВИДЕТЬ АНТИСИГНАЛ
        assert (r["pool_rho"] or 0) < 0, r["pool_rho"]
        # ЖРЕБИЙ БЬЁТ ОТБОР НА ЭТОМ НАБОРЕ ПО ПОСТРОЕНИЮ: отобранный по первой
        # половине оказывается ПОСЛЕДНИМ на второй, а медиана пула выше него
        # медиана и ранг считаются по ТОМУ ЖЕ набору, что и отбор, - по прошедшим ворота
        assert abs(r["forward"]["median_dst"] - 0.8) < 1e-9, r["forward"]
        assert r["forward"]["honest_rank_dst"] == 8, r["forward"]
        assert not r["forward"]["beats_lot"], r["forward"]
        txt = render([r])
        assert "ЛЕЧЕНИЕ ПРОТИВ ЧЕСТНОГО КОМПАРАТОРА: вперёд 1 из 1" in txt, txt
        assert "ЧЕМПИОН ОБХОДИТ ЧЕСТНО ПЕРЕИЗБРАННОГО: 1 ног из 1" in txt, txt
        # МИНИ-СУД: сверка чемпиона с самим собой сходится, а сдвинутая - нет
        v = mini_verdict("TEST", "sell")
        assert v["ok"], v
        sweep[0]["b"] = _h(3.4)
        assert not mini_verdict("TEST", "sell")["ok"], "сдвиг 0.4 обязан краснеть"
        assert "РАЗОШЛОСЬ" in render_mini([mini_verdict("TEST", "sell")])
    finally:
        (g["judge_pool"], g["champion_key"], sd.judge_half, g["sweep_passport"]) = old
    print("самопроверка t274_honest_pool: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="store_true", help="подать пул на ферму")
    ap.add_argument("--mini", action="store_true", help="мини-прогон: чемпион плюс два")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--judge-mini", action="store_true")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--slot-mb", type=float, default=0.0,
                    help="цена слота вместо пола 12500 (замер T-334: частной памяти 2.6-4.0 ГБ)")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = [(s, d) for s, d in LEGS
            if not a.symbols or s in a.symbols.upper().split(",")]
    if a.run or a.mini:
        for s, side in legs:
            run_pool(s, side, a.profile, a.workers, limit=3 if a.mini else 0,
                     slot_override=a.slot_mb)
    if a.judge_mini:
        rows = [mini_verdict(s, side, a.profile) for s, side in legs]
        txt = render_mini(rows)
    elif a.judge:
        rows = [honest(s, side, a.profile) for s, side in legs]
        txt = render(rows)
    else:
        return 0
    print(txt, end="")
    if a.out:
        io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        json.dump(rows, io.open(os.path.splitext(a.out)[0] + ".json", "w",
                                encoding="utf-8"), ensure_ascii=False, indent=1)
        print("отчёт:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
