# -*- coding: utf-8 -*-
"""T-260 п.3: МАРАФОН - бот перезапускается каждый день, а не раз в месяц.

ЗАМЫСЕЛ ОПЕРАТОРА (08.09.2026): «после получения максимального результата сдвигаемся
на 1 день и идём дальше». Здесь сделана первая половина - ЧЕСТНЫЙ ЗАПУСК с каждого дня
без всякого ремонта. Она нужна раньше ремонта по двум причинам: даёт настоящую цену
дневной кампании в часах фермы вместо оценки, и даёт базу, против которой любой ремонт
обязан судиться парно.

ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ ДНЕВНОЙ СЕТКИ ОКОН (scripts/t259_daily_grid.py). Та режет ОДИН
длинный прогон на годовые окна - это «тёплый» старт: на границе окна бот уже держит
корзины, унаследованные из прошлого. Здесь каждый старт - ХОЛОДНЫЙ: счёт пуст, корзин
нет, лестница строится с нуля. Разница между ними и есть цена наследства, и на
квартальных окнах она уже мерилась (T-253: тёплый богаче холодного). Дневная сетка
превращает ту пару точек в распределение.

ЦЕНА (замерено 08.09 по карточкам): годовой прогон стоит около 88 с движка плюс около
30 с накладных; 1 141 старт на ногу - это порядка 37 ядро-часов, то есть при 20 живых
воркерах примерно два часа стены на ногу.

    python -X utf8 scripts/t260_daily_runner.py --symbol AUDCAD --limit 3   # мини
    python -X utf8 scripts/t260_daily_runner.py --symbol AUDCAD             # марафон
    python -X utf8 scripts/t260_daily_runner.py --symbol AUDCAD --report
    python -X utf8 scripts/t260_daily_runner.py --self-test
"""
import argparse
import concurrent.futures as cf
import threading
import time
import datetime as dt
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t260_daily"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
MONTHS = 12
DEPOSIT = 90_000


#: профиль марафона. robo оставлен БЕЗ суффикса, чтобы уже посчитанные 14 765
#: карточек продолжали находиться по старому пути; торговые профили кладутся рядом.
PROFILE = "robo"
CAT_PREFIX = {"robo": "T260_DAILY", "cent": "T260_CENT", "alfa": "T260_ALFA"}

#: ПОРОГ ВОРОТ СПРЕДА, ПИПСЫ СОВЕТНИКА (T-303, 15.09.2026). None - брать как есть из
#: карточки чемпиона, то есть нынешние 50 пипсов (движок домножает на bit_mult 10, это
#: 500 пунктов). Ставится ради НЕДОСТАЮЩЕЙ РУКИ опыта: замер 29.07 сравнивал 50 против
#: 8 пипсов, авторские 5 не мерились ни разу. Проба 15.09 подтвердила, что подменённое
#: значение доезжает до движка (подставили 5 - движок видит 5), поэтому ключ честный, а
#: не декоративный.
MAX_SPREAD_PIPS = None

#: КОЛЕНО, С КОТОРОГО УБЫВАЮЩИЙ ТЕЙК ЗАМОРАЖИВАЕТСЯ (T-314, 15.09.2026). None - как в
#: карточке. Зачем: ярусная формула тейка (tiers.tp_pips) не имеет ограничения снизу, и
#: у четырёх сторон корпуса цель закрытия уходит НИЖЕ безубытка - у EURCAD sell с колена
#: 4 до -23 пипсов на пятнадцатом. Замер по 60 окнам: колена 1-3 дают +24 054, колена
#: 4-10 забирают -15 888, и знак меняется РОВНО там, где тейк становится отрицательным.
#:
#: КАК ЭТО ДЕЛАЕТСЯ БЕЗ ПРАВКИ ЯДРА, механизмом самого советника: второй ярус
#: (take_proffit_level2 + corr) перехватывает формулу с названного колена, и corr = 0
#: замораживает тейк на значении предыдущего колена. Для EURCAD sell при N = 4 это
#: +1 пипс на всех коленах от четвёртого. Ядро не трогается вовсе - меняется конфиг.
#:
#: ТОЛЬКО УБЫВАЮЩИЕ СТОРОНЫ. Сторона с ПОЛОЖИТЕЛЬНОЙ коррекцией (у EURCAD это buy, +2)
#: не трогается: заморозить её значило бы срезать растущий тейк и подменить предмет
#: замера. Руки обязаны отличаться ровно тем, что изучается.
TAKE_FLOOR_FROM = None


#: длина окна набора. 12 - историческое умолчание, и его каталоги остаются БЕЗ
#: суффикса, чтобы уже посчитанные 14 765 + 1 955 карточек продолжали находиться.
#: Любая другая длина получает суффикс: иначе 24-месячная карточка легла бы поверх
#: 12-месячной с тем же именем d<дата>.json - одна дата, разные окна, молча.
MONTHS_USED = 12
#: объявленная цена слота, МБ; 0 - взять по длине окна (см. dispatch)
SLOT_MB = 0
#: зазор между стартами подач и пол локальной памяти, ниже которого подачи ждут
LAUNCH_STAGGER_SEC = 1.5
LOCAL_RAM_FLOOR_GB = 10.0
_LAUNCH_LOCK = threading.Lock()

# ПРЕДОХРАНИТЕЛЬ НА ОТВАЛИВШУЮСЯ ФЕРМУ (13.09.2026, ночь). Прогон 19:43-23:05: ферма
# перестала отвечать в 19:55, и марафон ЧЕСТНО перемолол 616 заданий по 11 ногам,
# каждое по очереди под общим замком preflight (около 19 с на попытку) - три с половиной
# часа, ноль карточек, двенадцать одинаковых "0 из 56 посчитано". Драйвер обязан
# останавливаться сам: если подряд FARM_OUT_LIMIT подач упали ИМЕННО на ферме, дальше
# идти некуда, и место в журнале стоит дороже, чем упорство.
FARM_OUT_LIMIT = 6
#: по каким словам подача считается упавшей НА ФЕРМЕ, а не на своём содержании
FARM_TROUBLE = ("remote unavailable", "LostJobsError", "watch session died",
                "REMOTE CHANNEL DOWN", "ФЕРМА НЕ ОТВЕТИЛА")
_BREAKER_LOCK = threading.Lock()
_FARM_MISSES = [0]
_FARM_OUT = threading.Event()

# ПЕРЕКРЫТИЕ НОГ (T-289, 14.09.2026, вопрос оператора "вижу недогруз фермы, это штатно?").
# ЗАМЕР: нога это 56 окон при 25-27 воркерах, то есть 2.2 волны по 300 с - около 11 минут
# счёта. Сверх них платится хвост последней волны (загрузка спадает 27 -> 1), прогрев
# ленты следующей ноги (5.1 ГБ при 176 МБ/с) и разгон подач (56 окон по 1.5 с = 84 с).
# Живьём это видно так: после закрытия AUDNZD пул показал 12 активных при 0 в очереди,
# через пять минут 27 при 29. Около 2 минут пустоты на ногу, 15% времени фермы.
# ПОЧЕМУ НЕ ВЕЕРОМ ПО ВСЕМ НОГАМ: решение 08.09 считать ноги по очереди оплачено памятью -
# воркеры одной ноги делят страницы её ленты, а двенадцать лент в кеше это 61 ГБ. Две
# ленты - 10.2 ГБ при 64-135 ГБ свободных, и это влезает.
# ПОЧЕМУ СЕМАФОР, А НЕ ПРОСТО ДВА ПОТОКА: без него две ноги дали бы 2 x parallel подач,
# то есть 120 сессий ssh на клиенте (1.4 ГБ) и 120 sshd на ферме. Общая одновременность
# обязана остаться равной parallel, чьё бы окно ни подавалось.
LEG_OVERLAP = 2
_INFLIGHT = [None]          # [BoundedSemaphore] - ставится в main по --parallel


def inflight(parallel: int):
    """Семафор общей одновременности подач. Ставится один раз на процесс."""
    if _INFLIGHT[0] is None:
        _INFLIGHT[0] = threading.BoundedSemaphore(max(1, int(parallel)))
    return _INFLIGHT[0]


def farm_trouble(fail: dict) -> bool:
    """Вся подача упала из-за фермы (а не из-за данных или конфига)?"""
    if not fail:
        return False
    return all(any(mark in str(v) for mark in FARM_TROUBLE) for v in fail.values())


def note_farm_outcome(res: dict, fail: dict, limit: int = None) -> bool:
    """Учесть исход подачи. True - предохранитель ТОЛЬКО ЧТО сработал."""
    limit = FARM_OUT_LIMIT if limit is None else limit
    with _BREAKER_LOCK:
        if res:                       # хоть одна карточка - ферма жива, счёт обнуляем
            _FARM_MISSES[0] = 0
            return False
        if not farm_trouble(fail):
            return False
        _FARM_MISSES[0] += 1
        if _FARM_MISSES[0] >= limit and not _FARM_OUT.is_set():
            _FARM_OUT.set()
            return True
        return False


def farm_is_out() -> bool:
    return _FARM_OUT.is_set()


def breaker_reset() -> None:
    """Для тестов и для нового символа после ручной починки."""
    with _BREAKER_LOCK:
        _FARM_MISSES[0] = 0
        _FARM_OUT.clear()


def local_ram_ok(avail_gb: float, floor_gb: float = LOCAL_RAM_FLOOR_GB) -> bool:
    """Подачу можно начинать только при запасе памяти на машине оператора."""
    return float(avail_gb) >= float(floor_gb)


def _local_avail_gb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / 2.0 ** 30
    except Exception:                                     # noqa: BLE001 - нет замера - нет запрета
        return float("inf")


def catalog_dir(symbol: str, profile: str = None, months: int = None,
                max_spread=None, take_floor=None) -> str:
    pref = CAT_PREFIX.get(profile or PROFILE, "T260_DAILY")
    m = int(months or MONTHS_USED)
    tail = "" if m == 12 else "_M%d" % m
    # ПОРОГ ВОРОТ ТОЖЕ ОБЯЗАН БЫТЬ В ИМЕНИ, И ПО ТОЙ ЖЕ ПРИЧИНЕ, ЧТО ДЛИНА ОКНА:
    # карточка с узкими воротами легла бы ПОВЕРХ карточки с широкими под тем же именем
    # d<дата>.json - одна дата, разный опыт, молча. Основной корпус (порог из карточки)
    # суффикса не получает, чтобы уже посчитанное продолжало находиться.
    ms = MAX_SPREAD_PIPS if max_spread is None else max_spread
    if ms is not None:
        tail += "_MS%g" % float(ms)
    # И ПРИЖАТЫЙ ТЕЙК ТОЖЕ - по той же причине (T-314): карточка с замороженным ярусом
    # легла бы поверх карточки с убывающим под тем же именем.
    tf = TAKE_FLOOR_FROM if take_floor is None else take_floor
    if tf is not None:
        tail += "_TF%d" % int(tf)
    return os.path.join(ROOT, "run_catalog", "%s_%s%s" % (pref, symbol.upper(), tail))


def report_path(symbol: str) -> str:
    """The report file of the CURRENT profile/window/overrides. robo with 12 months and no
    override keeps the historical name T260_daily_<SYM>.txt; anything else carries the same
    tail as its catalog, so a cent report no longer overwrites the robo one (T-503)."""
    tail = "" if PROFILE == "robo" else "_" + PROFILE
    tail += os.path.basename(catalog_dir(symbol))[len("%s_%s" % (CAT_PREFIX.get(PROFILE, "T260_DAILY"),
                                                                  symbol.upper())):]
    return os.path.join(ROOT, "docs", "reports", "T260_daily_%s%s.txt" % (symbol.upper(), tail))


def card_name(start: str) -> str:
    return "d" + start.replace("-", "")


def starts_for(first: str = DATE_FROM, last: str = DATE_TO, months: int = MONTHS,
               step_days: int = 1) -> list:
    """Все старты, чьё окно целиком помещается в ленту."""
    a = dt.date.fromisoformat(first)
    end = dt.date.fromisoformat(last)
    span = dt.timedelta(days=int(round(months * 30.44)))
    out = []
    while a + span <= end:
        out.append(a.isoformat())
        a += dt.timedelta(days=step_days)
    return out


_PRICE_SEEN = {}


def slot_price(symbol: str, start: str, end: str, ceiling_mb: int) -> int:
    """Цена слота для ЭТОГО окна; ступенька - ЗАПАСНОЙ ответ (T-293, 16.09).

    Печатается ОДИН раз на связку символ-окно: иначе марафон из 1 141 окна залил бы
    лог, а молчащая правка цены - ровно тот случай, когда потом невозможно сказать,
    что именно считала ферма.
    """
    # ПРИНУДИТЕЛЬНАЯ ЦЕНА КЛЮЧОМ --slot-mb ОСТАЁТСЯ ПРИНУДИТЕЛЬНОЙ: без этого нельзя
    # прогнать руку "ДО" в опыте T-293, да и ручное вмешательство должно побеждать.
    if SLOT_MB:
        return int(SLOT_MB)
    try:
        from python_bridge.fleet_policy import mem_per_worker_exact, window_ticks_exact
        ticks = window_ticks_exact(symbol, start, end)
        mb = int(mem_per_worker_exact(symbol, start, end, float(ceiling_mb)))
    except Exception:                                          # noqa: BLE001
        return int(ceiling_mb)
    key = (symbol, str(start)[:7], str(end)[:7])
    if key not in _PRICE_SEEN:
        _PRICE_SEEN[key] = mb
        # СКАЗАТЬ, ОТКУДА ЧИСЛО. "Замер" и "запасной ответ" - разные основания, и
        # молчаливое смешение их в логе потом не даёт понять, что считала ферма.
        print("[марафон] цена слота %s %s..%s = %d МБ (%s; ступенька была бы %d)"
              % (symbol, start, end, mb,
                 ("замер окна: %.1f млн тиков" % (ticks / 1e6)) if ticks
                 else "ЗАПАСНОЙ ОТВЕТ: тиков не сосчитать",
                 ceiling_mb), flush=True)
    return mb


def window_end(start: str, months: int = None) -> str:
    """Конец окна. MONTHS читается В МОМЕНТ ВЫЗОВА, а не при определении функции.

    ЛОВУШКА, стоившая полутора часов фермы 12.09: здесь стояло months=MONTHS, и это
    значение связалось при импорте, то есть навсегда осталось 12. Флаг --months 24
    честно ставил globals()["MONTHS"] = 24 и честно строил 111 стартов, но окно каждого
    задания считалось этой функцией и выходило годовым. Карточки легли в каталог с
    суффиксом _M24 и были БИТ В БИТ равны 12-месячным; поймано мини-прогоном разбора
    (сделок 13 219 против 13 219 и пол ровно 1.00 - числа, которых не может быть, если
    окно действительно выросло вдвое)."""
    return (dt.date.fromisoformat(start)
            + dt.timedelta(days=int(round(int(months or MONTHS) * 30.44)))).isoformat()


def pending(symbol: str, starts: list) -> list:
    """Старты без карточки - единица возобновления после блэкаута."""
    cat = catalog_dir(symbol)
    out = []
    for s in starts:
        n = card_name(s)
        if any(os.path.exists(os.path.join(cat, n + ext)) for ext in (".json", ".json.gz")):
            continue
        out.append(s)
    return out


def champion_config(symbol: str) -> tuple:
    from python_bridge.catalog import cardfile
    from t215_realmoney import champion_of
    eff = champion_of(symbol)
    if not eff or not eff.get("source"):
        return None, None
    cfg = cardfile.read_json(cardfile.resolve(eff["source"]))["config"]
    out = {k: v for k, v in cfg.items() if k != "symbol"}
    # СПРЕД ЕДЕТ КОНФИГОМ, А НЕ ФЛАГОМ (поймано мини 11.09). Профиль меняет плечо и
    # флаги, но пад - это поле spread_pad_pips В КОНФИГЕ, и t215_realmoney ставит его
    # в arms_for(). Марафон конфиг брал как есть, то есть считал с НУЛЕВЫМ спредом на
    # любом профиле: центовая карточка вышла бит в бит равной robo. Теперь пад берётся
    # из той же таблицы, что и у t215, и профиль robo честно несёт свои 0.3 слиппеджа.
    out["spread_pad_pips"] = float(pad_for(symbol))
    # ВОРОТА СПРЕДА - ТОЖЕ ПОЛЕ КОНФИГА, а не флаг воркера: проба 15.09 показала, что
    # подставленное сюда значение доезжает до base_engine_settings без потерь.
    if MAX_SPREAD_PIPS is not None:
        out["max_spread"] = float(MAX_SPREAD_PIPS)
    if TAKE_FLOOR_FROM is not None:
        out.update(take_floor_overrides(out, int(TAKE_FLOOR_FROM)))
    return out, eff.get("run_id")


def take_floor_overrides(cfg: dict, level: int) -> dict:
    """Заморозить УБЫВАЮЩИЙ тейк с колена `level` вторым ярусом советника.

    Возвращает ТОЛЬКО переопределяемые поля, и только для сторон, у которых коррекция
    первого яруса отрицательна. Сторона с растущим тейком остаётся нетронутой: иначе
    руки будут отличаться не тем, что изучается (T-314).

    Ярус уже занят - НЕ ТРОГАЕМ и говорим об этом: у такой стороны формула другая, и
    молчаливая подмена сделала бы замер про что-то третье.
    """
    out = {}
    for side in ("buy", "sell"):
        corr1 = cfg.get("take_proffit_level1_corr_base_" + side)
        lvl1 = cfg.get("take_proffit_level1_base_" + side)
        lvl2 = cfg.get("take_proffit_level2_base_" + side)
        base = cfg.get("take_proffit_base_pips_" + side)
        cap = cfg.get("max_open_orders_base_" + side)
        if not lvl1 or corr1 is None or float(corr1) >= 0:
            continue
        # УБЫВАЮЩИЙ ЯРУС - ЕЩЁ НЕ ПРЕДМЕТ ЗАМЕРА (поймано 16.09 ДО запуска T-316).
        # Изучается тейк, уходящий В МИНУС, а у CADCHF sell ярус убывает с 35 до 21 и
        # отрицательным не становится ни разу. Заморозить и его значило бы дать рукам
        # ВТОРОЕ отличие помимо изучаемого - ровно то, от чего предостерегает правило
        # парного вердикта. Замораживаем только стороны, где тейк реально отрицателен
        # в пределах max_open_orders.
        if base is None or not cap:
            continue
        if not any(base + corr1 * (n + 1 - lvl1) < 0
                   for n in range(int(lvl1), int(cap) + 1)):
            print("[тейк] %s: ярус убывает, но в минус НЕ уходит - сторона не трогается"
                  % side, flush=True)
            continue
        if lvl2:
            print("[тейк] %s: второй ярус уже занят (%s) - сторона НЕ трогается"
                  % (side, lvl2), flush=True)
            continue
        # ЗАМОРОЗКА НА НУЛЕ - ЭТО НЕ БЕЗУБЫТОК, А "НЕ ЗАКРОЕТСЯ НИКОГДА" (замерено
        # 16.09 на CADCHF). Тейк 0 пипсов с издержками недостижим: корзина не
        # закрывается и висит. Числа: прижатие CADCHF buy с колена 5 дало тейк ровно 0
        # на всех глубоких коленах, и висяк вырос с 21 938 до 92 452 - вчетверо, а
        # доход упал со 100 073 до 31 809. При этом ПАРНЫЙ СЧЁТ был 117:46 В ПОЛЬЗУ
        # прижатия: 134 окна улучшились на +4 877 суммарно, а 29 ухудшились на -73 141.
        # Счёт без величины соврал бы ровно наоборот.
        frozen = float(base) + float(corr1) * (int(level) - lvl1)
        if frozen <= 0:
            print("[тейк] %s: заморозка на колене %d даёт тейк %g - НЕ ПОЛОЖИТЕЛЬНЫЙ. "
                  "Корзина с таким тейком не закрывается и виснет; бери колено на "
                  "единицу меньше." % (side, int(level), frozen), flush=True)
        out["take_proffit_level2_base_" + side] = int(level)
        out["take_proffit_level2_corr_base_" + side] = 0
    return out


def pad_for(symbol: str) -> float:
    """Пад профиля для символа - той же дорогой, что t215_realmoney.arms_for()."""
    import t215_realmoney as rm
    rm.set_profile(PROFILE)
    rows = rm.pad_table([symbol.upper()])
    for r in rows:
        if r.get("skip"):
            raise SystemExit("[марафон] %s: %s" % (symbol, r["skip"]))
        return float(r.get("pad") or 0.0)
    return 0.0


def flags() -> list:
    """Флаги ноги плюс клапан среза.

    Клапан идёт ФЛАГОМ, а не переменной среды: воркеров поднимает сервер очереди со
    своим окружением, и переменная до них не доезжает (проверено 09.09 - после пяти
    прогонов на ферме прибавилось 14 файлов). Флаг едет вместе с заданием и оседает в
    worker_flags карточки, то есть по карточке потом видно, материализовался срез или
    нет."""
    import t215_realmoney as rm
    # ПРОФИЛЬ НАЗЫВАЕТСЯ ЯВНО (09.09): по умолчанию модуль стоит на альфе, и первые
    # карточки марафона ушли с плечом 1:40, тогда как база T215_ROBO считалась на
    # 1:500 - холодные старты сравнивались бы с тёплыми в другом мире. Мини это и
    # поймал: флаг --account-leverage 40 в карточке.
    rm.set_profile(PROFILE)
    return rm.flags_for("realmoney", DEPOSIT) + ["--no-slice-cache"]


def run(symbol: str, starts: list, parallel: int = 8, remote_max_workers: int = 24,
        prewarm: bool = True) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    cfg, rid = champion_config(symbol)
    if not cfg:
        print("[марафон] у %s нет чемпиона" % symbol)
        return 2
    # СРЕЗ НЕ ОСТАВЛЯЕТ ФАЙЛА (08.09): первый запуск марафона за час положил на
    # ферму 470 срезов по 334 МБ и довёл /data до 100%. Материализация окупается на
    # десятке окон и смертельна на тысяче; клапан пробрасывается на ферму через
    # dispatch, а провенанс не теряется - контрольная сумма называет покрывающее окно.
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    cat = catalog_dir(symbol)
    os.makedirs(cat, exist_ok=True)
    todo = pending(symbol, starts)
    print("[марафон] %s: чемпион %s, стартов всего %d, к счёту %d, окно %d мес"
          % (symbol, rid, len(starts), len(todo), MONTHS), flush=True)
    if not todo:
        return 0
    if prewarm:
        try:
            from farm_prewarm import prewarm as _prewarm
            _prewarm(symbols=[symbol])
        except Exception as exc:                              # noqa: BLE001
            print("[прогрев] пропущен: %s: %s" % (type(exc).__name__, exc), flush=True)

    fl = flags()
    res_all, fail_all = {}, {}
    # РЕЗЕРВ ПАМЯТИ - ЗАМЕРЕННЫЙ, А НЕ МОДЕЛЬНЫЙ (09.09). Модель просит 10.2 ГБ на
    # воркера независимо от длины окна, а живой замер по smaps_rollup на этих самых
    # прогонах даёт пик 6.2-7.0 ГБ (docs/reports/T262_mem_profile_daily.txt). Из-за
    # этого ферма держала 14 воркеров там, где помещается двадцать: 42 ГБ занято при
    # 146 свободных. Пакетный драйвер прямо требует передавать цифру, снятую с ОДНОГО
    # настоящего задания этого окна, а не доверять модели кампанийной эпохи.
    # Запас к пику - около 15%.
    # 09.09 вечер, опыт: резерв ужат с 8000 до 6500 МБ. Основание - замер, а не
    # желание: фактический расход 20 воркеров 75 ГБ (3.75 на воркера) при пике
    # 6.2-7.0. Резерв обязан покрывать пик, но пики РАЗНЕСЕНЫ во времени, и
    # бронировать каждому по максимуму значит держать ядра пустыми. Страховка не
    # снята: пул не пускает новое задание, когда живой памяти меньше 6 ГБ.
    # ПРАВИЛО ОТКАТА: если появится своп или занятая память перевалит 150 ГБ -
    # вернуть 8000 и записать, что 6500 не держит.
    # 09.09, третий шаг: 4200 МБ (было 5500, до того 8000, изначально 10.2 ГБ по модели). Резерв идёт к СРЕДНЕМУ расходу (3.75 ГБ), а не к
    # пику, потому что появилась обратная связь: пул перестал пускать новых, когда
    # давление памяти (PSI) переваливает 5% - а давление приходит раньше, чем
    # кончается MemAvailable. Так это и делают там, где машину не держат пустой:
    # пускать по среднему, тормозить по живому сигналу. Третий шаг возможен потому,
    # что появился ПРЕДЕЛ НА ВОРКЕРА: своя группа cgroup с memory.high и memory.max
    # (python_bridge/remote/memcap.py) - беглец теперь падает один, а не тащит машину
    # в своп, и задание пересчитается следующим проходом.
    # 10.09, откат по инциденту: 6000 МБ. На 4200 ферма взяла 40 воркеров и ушла в
    # своп - предел на воркера беглеца ловит, а сорок нормальных на общем пике не
    # ловит никто, кроме группового потолка. Возвращаемся к цифре, на которой машина
    # была устойчива (30-32 воркера), и поднимаем планку только вместе с замером.
    # 10.09, 00:20, второй откат: 8000 МБ. На 6000 пул взял 28 воркеров, и слайс
    # упёрся в свой потолок: 141 ГБ при 130, давление 91%, воркеры вместо счёта
    # ползали в реклейме. Групповой потолок сработал как задумано - машина осталась
    # жива и ssh отвечал, - но полезной работы при таком давлении нет. 8000 это те
    # 20-21 воркер, на которых ферма считала ровно.
    # ЦЕНА СЛОТА БЕРЁТСЯ ИЗ ЗАМЕРА, А НЕ ИЗ КРУГЛОГО ЧИСЛА (12.09). Здесь стояло 6 000
    # МБ намертво, и это оказалось НИЖЕ медианного пика задания: по 144 карточкам p50
    # 6 108, p90 7 798, худший 11 768. Бюджет пула делился на заниженную цену, воркеров
    # впускалось больше, чем помещается, и ферма уходила в обмен (своп 3 533 МБ при
    # давлении 65.9%). На 24-месячном окне замер даёт 10 542 МБ - вдвое, как и положено
    # вдвое более длинной ленте.
    # 16.09 (T-293): СТУПЕНЬКА СТАЛА ПОТОЛКОМ, А ЦЕНА СЧИТАЕТСЯ ПО ТИКАМ САМОГО ОКНА.
    # Ступенька объявляла 6 000 МБ там, где замер даёт 2 552 (AUDCAD, 12 месяцев,
    # 25.7 млн тиков), и бюджет пула делился на завышенное число: 14.09 ферма шла
    # ВОСЕМЬЮ воркерами при 143 ГБ свободных и темпе 96 карточек в час против 480.
    # Считать обязан window_ticks_exact, а НЕ window_ticks: второй отвечает на другой
    # вопрос - сколько тиков в ПОКРЫВАЮЩЕМ файле, а он у всех окон марафона один и тот
    # же четырёхлетний, и цена вышла бы четырёхлетней у каждого окна.
    mem_cap = int(6000 if int(MONTHS) <= 12 else 13000)

    def _one(start: str) -> tuple:
        end = window_end(start)
        name = card_name(start)
        # ПРЕДОХРАНИТЕЛЬ ВЫШЕ ВСЕГО ОСТАЛЬНОГО: если ферма объявлена отвалившейся,
        # новая подача не делает НИ ОДНОГО ssh - иначе это те же три часа впустую.
        if farm_is_out():
            return {}, {name: "ферма отвалилась, подача не делалась (предохранитель)"}
        # СТАРТЫ ПО ОДНОМУ С ЗАЗОРОМ И ТОЛЬКО ПРИ ЗАПАСЕ ЛОКАЛЬНОЙ ПАМЯТИ (13.09 вечер):
        # шестьдесят подач залпом = шторм ssh на ферме (MaxStartups) и шестьдесят срезов
        # в памяти одного процесса; машина оператора легла, драйвер убит руками.
        with _LAUNCH_LOCK:
            waited = 0
            while not local_ram_ok(_local_avail_gb()):
                if waited == 0:
                    print("[марафон] %s: локальной памяти меньше %.0f ГБ - подачу держу, "
                          "машину оператора не кладём" % (name, LOCAL_RAM_FLOOR_GB), flush=True)
                waited += 1
                time.sleep(15.0)
            time.sleep(LAUNCH_STAGGER_SEC)
        sem = inflight(parallel)
        sem.acquire()          # общая одновременность на ВЕСЬ марафон, а не на ногу
        try:
            # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН НАСОВСЕМ (T-333, 18.09). local_cap=0 - НЕ то же
            # самое, что стоящий рядом allow_local_fallback=False: тот ключ про случай,
            # когда фермы НЕТ вовсе, а местный полк считается РАНЬШЕ ветки фоллбэка, по
            # свободной памяти, и каждый клиент считает его ЗА СЕБЯ. 17.09 пять подач,
            # стартовавших с разницей в три секунды, увидели одну и ту же пустую машину и
            # взяли по семь слотов: 16 воркеров на 37 ГБ, а шедший рядом годовой прогон
            # получил 11 процессорных минут за 40 календарных - был задушен вчетверо.
            # 18.09 то же повторилось на ОДНОЙ подаче (семь воркеров при потолке четыре),
            # и воркеров снимали руками. Здесь это опаснее, чем у соседей: марафон подаёт
            # тысячу с лишним окон и держит до parallel подач одновременно ИЗ ОДНОГО
            # процесса, то есть перебор умножается на число потоков. Марафон считает
            # ЛЕНТУ, а не машину, - местное исполнение ему не нужно ни для чего.
            res, fail = dispatch_configs(
                STUDY, {name: cfg}, symbol.upper(), start, end, fl, cat,
                mem_per_worker_mb=slot_price(symbol.upper(), start, end, mem_cap),
                remote_max_workers=remote_max_workers, local_per_worker_gb=3.0,
                job_timeout=10800, allow_local_fallback=False, local_cap=0)
            if note_farm_outcome(res or {}, fail or {}):
                print("[марафон] ПРЕДОХРАНИТЕЛЬ: %d подач подряд упали на ферме - "
                      "останавливаю марафон, дальше только вручную. Последняя причина: %s"
                      % (FARM_OUT_LIMIT, "; ".join(str(v)[:120] for v in (fail or {}).values())),
                      flush=True)
            return res or {}, fail or {}
        except Exception as exc:                              # noqa: BLE001
            print("[марафон] %s: подача упала: %s: %s" % (name, type(exc).__name__, exc), flush=True)
            fail = {name: str(exc)}
            if note_farm_outcome({}, fail):
                print("[марафон] ПРЕДОХРАНИТЕЛЬ: %d подач подряд упали на ферме - "
                      "останавливаю марафон" % FARM_OUT_LIMIT, flush=True)
            return {}, fail
        finally:
            sem.release()

    done = 0
    with cf.ThreadPoolExecutor(max_workers=max(1, int(parallel))) as ex:
        for res, fail in ex.map(_one, todo):
            res_all.update(res)
            fail_all.update(fail)
            done += 1
            if done % 25 == 0:
                print("[марафон] посчитано %d из %d, провалов %d" % (done, len(todo), len(fail_all)), flush=True)
    return study_exit(STUDY, res_all, fail_all)


def rows(symbol: str, profile: str = None) -> list:
    """[{start, income, floor, trades}] по посчитанным карточкам.

    ПРОФИЛЬ - ПАРАМЕТР ВСЕГО ПУТИ, А НЕ ПЕРВОЙ ФУНКЦИИ (урок 12.09). До правки эта
    функция брала каталог по модульному умолчанию, и вызывающий, проверивший наличие
    ЦЕНТОВЫХ карточек, получал данные из ROBO: отчёт назывался центовым, планки были
    центовые, а старты - робовские, 1 141 вместо 163. Числа при этом выглядели
    правдоподобно, и вердикт отбора был посчитан на смеси."""
    from python_bridge.catalog import cardfile
    out = []
    cat = catalog_dir(symbol, profile)
    for p in sorted(glob.glob(os.path.join(cat, "d*.json")) + glob.glob(os.path.join(cat, "d*.json.gz"))):
        try:
            d = cardfile.read_json(p)
        except Exception:                                     # noqa: BLE001
            continue
        pl = d.get("payload") or {}
        m = pl.get("metrics") or {}
        cyc = pl.get("cycles") or []
        hours = ((pl.get("hourly_curves") or {}).get("long") or {}).get("floating_min") or []
        hours_s = ((pl.get("hourly_curves") or {}).get("short") or {}).get("floating_min") or []
        # В кривой бывают ПРОПУСКИ (сторона, которая в этот час не торговала, даёт
        # None): складывать их нельзя, а выбрасывать час целиком - значит терять
        # просадку второй стороны. Считаем None нулём и говорим об этом вслух.
        pairs = [( (a or 0.0) + (b or 0.0) ) for a, b in zip(hours, hours_s)] if (hours or hours_s) else []
        floor = abs(min([0.0] + pairs)) if pairs else None
        out.append({"start": os.path.basename(p)[1:9],
                    "income": float(m.get("net_profit_liquidation") or m.get("net_profit") or 0.0),
                    "floor": floor, "trades": len(cyc)})
    return out


def pct(vals: list, q: float):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    return v[max(0, min(len(v) - 1, int(round(q * (len(v) - 1)))))]


def render(symbol: str, data: list, warm: dict = None) -> str:
    inc = [r["income"] for r in data]
    L = ["МАРАФОН ХОЛОДНЫХ СТАРТОВ (T-260 п.3): %s, окно %d мес, шаг старта 1 день" % (symbol, MONTHS),
         "посчитано стартов: %d" % len(data), ""]
    if not data:
        return "\n".join(L + ["карточек нет - считать нечего"]) + "\n"
    L += ["%-10s %12s %12s %12s %10s" % ("мера", "p10", "медиана", "худший", "убыт.%"),
          "%-10s %12.0f %12.0f %12.0f %9.0f%%" % (
              "холодный", pct(inc, 0.10), pct(inc, 0.5), min(inc),
              100.0 * sum(1 for x in inc if x < 0) / len(inc))]
    if warm:
        L.append("%-10s %12.0f %12.0f %12.0f %9.0f%%" % (
            "тёплый", warm.get("p10", 0), warm.get("median", 0), warm.get("worst", 0),
            100 * warm.get("neg_share", 0)))
        L += ["",
              "РАЗНИЦА и есть цена наследства: тёплый старт получает корзины прошлого,",
              "холодный начинает с пустого счёта. На квартальных окнах она уже мерилась",
              "(T-253), здесь это распределение, а не пара точек."]
    L += ["", "сделок в среднем на старт: %.0f" % (sum(r["trades"] for r in data) / len(data))]
    pr = paired(data, warm_rows(symbol)) if warm else {}
    if pr.get("n"):
        L += ["",
              "ПАРНО ПО ОКНАМ (холодный против тёплого на ТОЙ ЖЕ дате старта):",
              "  окон %d: холодный выиграл %d, проиграл %d, ничья %d" % (
                  pr["n"], pr["won"], pr["lost"], pr["tied"]),
              "  разница дохода: медиана %.0f, p10 %.0f, p90 %.0f" % (
                  pr["median_diff"], pr["p10_diff"], pr["p90_diff"])]
    return "\n".join(L) + "\n"


def warm_rows(symbol: str, months: int = None) -> dict:
    """{дата старта ГГГГММДД: доход тёплого окна} - срез длинного прогона на ту же дату."""
    try:
        from t252_window_shift import load_card
        from t259_daily_grid import build, windows
        import glob as _g
        m = months or MONTHS
        hits = (_g.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % symbol.upper(), "realmoney.json"))
                + _g.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % symbol.upper(), "realmoney.json.gz")))
        if not hits:
            return {}
        out = {}
        for r in windows(build(load_card(hits[0])), m, 1):
            out[dt.datetime.utcfromtimestamp(r["t"]).strftime("%Y%m%d")] = r["income"]
        return out
    except Exception:                                         # noqa: BLE001
        return {}


def paired(data: list, warm: dict) -> dict:
    """ПАРНЫЙ СЧЁТ ПО ОКНАМ - вердикт даёт он, а не сводные числа (правило T-216).

    Сравниваются только те старты, у которых есть ОБА значения: холодный прогон и
    срез длинного на ту же дату."""
    won = lost = tied = 0
    diffs = []
    for r in data:
        w = warm.get(r["start"])
        if w is None:
            continue
        d = r["income"] - w
        diffs.append(d)
        if abs(d) < 1e-9:
            tied += 1
        elif d > 0:
            won += 1
        else:
            lost += 1
    diffs.sort()
    return {"n": len(diffs), "won": won, "lost": lost, "tied": tied,
            "median_diff": diffs[len(diffs) // 2] if diffs else None,
            "p10_diff": pct(diffs, 0.10), "p90_diff": pct(diffs, 0.90)}


def warm_summary(symbol: str) -> dict:
    """Тёплая половина - срез длинного прогона, без единой секунды фермы."""
    try:
        from t252_window_shift import load_card
        from t259_daily_grid import build, windows, summarize
        hits = glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % symbol.upper(),
                                      "realmoney.json"))
        hits += [h + ".gz" for h in hits if os.path.exists(h + ".gz")]
        if not hits:
            return {}
        return summarize(windows(build(load_card(hits[0])), MONTHS, 1))
    except Exception:                                         # noqa: BLE001
        return {}


def self_test() -> int:
    # ГРАНИЦА, А НЕ ЧИСЛО: последний старт обязан помещаться в ленту целиком,
    # а следующий - нет. Счёт стартов зависит от длины окна и легко «подгоняется»
    s = starts_for("2022-06-01", "2023-06-30", 12, 1)
    assert s[0] == "2022-06-01"
    assert window_end(s[-1]) <= "2023-06-30", window_end(s[-1])
    nxt = (dt.date.fromisoformat(s[-1]) + dt.timedelta(days=1)).isoformat()
    assert window_end(nxt) > "2023-06-30", "лишний старт не помещается в ленту"
    assert window_end("2022-06-01") == "2023-06-01", window_end("2022-06-01")
    assert card_name("2023-05-04") == "d20230504"
    week = starts_for("2022-06-01", "2023-08-01", 12, 7)
    assert week[1] == "2022-06-08" and len(week) == len(set(week)), week[:2]
    assert pct([1.0, 2.0, 3.0], 0.5) == 2.0 and pct([], 0.5) is None
    data = [{"start": "20220601", "income": -5.0, "floor": 10.0, "trades": 3},
            {"start": "20220602", "income": 15.0, "floor": 4.0, "trades": 7}]
    txt = render("TEST", data, warm={"p10": 9.0, "median": 11.0, "worst": 1.0, "neg_share": 0.0})
    assert "холодный" in txt and "тёплый" in txt and "цена наследства" in txt
    assert "считать нечего" in render("TEST", [])
    print("самопроверка t260_daily_runner: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--symbols", default="", help="несколько ног подряд, через запятую: "
                                                 "одна отцепленная кампания вместо тринадцати")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--step-days", type=int, default=1)
    ap.add_argument("--months", type=int, default=MONTHS)
    ap.add_argument("--slot-mb", type=int, default=0,
                    help="объявленная цена слота, МБ (по умолчанию по длине окна)")
    ap.add_argument("--limit", type=int, default=0, help="взять только первые N стартов (мини)")
    ap.add_argument("--max-spread-pips", type=float, default=None,
                    help="T-303: подменить порог ворот спреда (пипсы советника; движок "
                         "домножает на 10). Карточки уедут в ОТДЕЛЬНЫЙ каталог с "
                         "суффиксом _MS<N>, основной корпус не трогается")
    ap.add_argument("--take-floor-from", type=int, default=None,
                    help="T-314: заморозить УБЫВАЮЩИЙ тейк с этого колена вторым ярусом "
                         "советника (corr 0). Ядро не трогается, меняется конфиг. "
                         "Карточки уедут в отдельный каталог с суффиксом _TF<N>")
    ap.add_argument("--parallel", type=int, default=8, help="сколько подач держать в полёте")
    ap.add_argument("--remote-max-workers", type=int, default=24)
    ap.add_argument("--no-prewarm", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    # длина окна живёт модульной константой (её читают render и window_end);
    # объявлять global нельзя - MONTHS уже прочитан выше как значение по умолчанию
    globals()["MONTHS"] = a.months
    globals()["SLOT_MB"] = a.slot_mb
    # THE GLOBALS BEFORE --report (T-503, 30.09): the report used to return before they
    # were set, so `--report --profile cent --months 24` read the robo 12-month catalog
    # under a header saying 24 months - the 12.09 class the rows() docstring describes.
    global PROFILE, MONTHS_USED, MAX_SPREAD_PIPS, TAKE_FLOOR_FROM
    PROFILE = a.profile
    MONTHS_USED = a.months
    MAX_SPREAD_PIPS = a.max_spread_pips
    TAKE_FLOOR_FROM = a.take_floor_from
    if a.report:
        data = rows(a.symbol, PROFILE)
        txt = render(a.symbol, data, warm_summary(a.symbol))
        print(txt, end="")
        out = report_path(a.symbol)
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        print("отчёт:", os.path.relpath(out, ROOT))
        return 0
    if TAKE_FLOOR_FROM is not None:
        print("[марафон] ТЕЙК ПРИЖАТ С КОЛЕНА %d вторым ярусом советника (corr 0) - "
              "ТОЛЬКО у сторон с убывающим ярусом. Ядро не тронуто, меняется конфиг; "
              "карточки уедут в каталог с суффиксом _TF%d."
              % (TAKE_FLOOR_FROM, TAKE_FLOOR_FROM), flush=True)
    if MAX_SPREAD_PIPS is not None:
        print("[марафон] ВОРОТА СПРЕДА ПОДМЕНЕНЫ: %g пипса (%g пунктов при bit_mult 10). "
              "Карточки уедут в каталог с суффиксом _MS%g, основной корпус не трогается."
              % (MAX_SPREAD_PIPS, MAX_SPREAD_PIPS * 10, MAX_SPREAD_PIPS), flush=True)
    st = starts_for(DATE_FROM, DATE_TO, a.months, a.step_days)
    if a.limit:
        st = st[:a.limit]
    legs = [x.strip().upper() for x in a.symbols.split(",") if x.strip()] or [a.symbol.upper()]
    # НОГИ С ПЕРЕКРЫТИЕМ НА ОДНУ, А НЕ ВЕЕРОМ И НЕ СТРОГО ПО ОЧЕРЕДИ (T-289, 14.09).
    # Веером нельзя - двенадцать лент в кеше фермы это 61 ГБ (решение 08.09 и его цена).
    # Строго по очереди платит 15% времени за хвост, прогрев и разгон - замер 14.09.
    # Перекрытие ровно на LEG_OVERLAP ног, общая одновременность подач держится
    # семафором inflight(parallel), поэтому клиент не открывает больше сессий, чем раньше.
    inflight(a.parallel)
    worst, codes = 0, {}

    def _leg(sym: str) -> tuple:
        if farm_is_out():
            print("[марафон] %s не начинаю: ферма отвалилась (предохранитель)" % sym, flush=True)
            return sym, 2
        code = run(sym, st, a.parallel, a.remote_max_workers, prewarm=not a.no_prewarm)
        print("[марафон] %s: код %d" % (sym, code), flush=True)
        # СЖИМАЕМ ПО ХОДУ, А НЕ В КОНЦЕ: карточка весит около двух мегабайт, 56 окон на
        # ногу это 123 МБ, двенадцать ног 1.5 ГБ при 30 свободных на C:. Сжатие даёт
        # шестикратно (замер 08.09), и держать пик на уровне ОДНОЙ ноги дешевле, чем
        # спорить с диском в четыре утра.
        try:
            import subprocess as _sp
            _sp.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "catalog_gzip.py"),
                     "--apply", "--only", os.path.basename(catalog_dir(sym))],
                    cwd=ROOT, timeout=3600)
        except Exception as exc:                                  # noqa: BLE001
            print("[марафон] сжатие каталога %s пропущено: %s" % (sym, exc), flush=True)
        return sym, code

    with cf.ThreadPoolExecutor(max_workers=max(1, int(LEG_OVERLAP))) as lex:
        for sym, code in lex.map(_leg, legs):
            codes[sym] = code
            worst = max(worst, code)
    if farm_is_out():
        skipped = [s for s in legs if codes.get(s) == 2]
        print("[марафон] ФЕРМА ОТВАЛИЛАСЬ - не посчитаны ноги: %s"
              % (",".join(skipped) or "нет"), flush=True)
        return max(worst, 2)
    return worst


if __name__ == "__main__":
    sys.exit(main())
