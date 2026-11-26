# -*- coding: utf-8 -*-
"""ONE capacity policy for both machines (T17, user directive 2026-08-06:
"закрепи кодом старт воркеров на этой машине и ферме... мониторь и там и
там, постоянно вылезает факап с очередью/недогрузом/перегрузом/памятью/
местом на диске").

Why a shared module and not two sets of constants: the dispatcher decides
how many workers to start, the monitor decides whether the fleet is
under- or over-loaded. If those two carry their own numbers they argue -
the monitor cries UNDERLOAD about slots the dispatcher had already ruled
out for lack of RAM, and a human burns an evening on a non-incident. So
both import `target_workers()` here, and "underload" is DEFINED as
running < target, nothing else.

Everything is a pure function over a HostSample: no side effects, no
process launching, no ssh. Collection lives in scripts/fleet.py.
"""
from __future__ import annotations

import os

from dataclasses import dataclass, field

# --- policy constants ------------------------------------------------------
# RAM the OS, the monitor, MT5 terminals and the odd interactive session
# must keep. Local box: 80 GB total. Farm: 46 GB usable.
LOCAL_RESERVE_GB = 10.0
FARM_RESERVE_GB = 6.0

# Cores left unclaimed so the box stays answerable (ssh, monitor, alerts).
# The farm incident of 2026-08-04 was NOT a CPU shortage but an I/O one -
# still, a box pinned to its last core cannot even run the diagnosis.
CORE_HEADROOM = 1

# A worker refuses to start if the volume holding the tick cache is below
# this - a full /data has already broken the git backup and the cache sync
# for hours (2026-07-25), and a torn parquet from an ENOSPC write cost a
# healthy vintage (2026-08-03).
DISK_FLOOR_GB = 15.0

# I/O stall pressure above this means the volume, not the CPU, is the
# constraint - adding workers there makes throughput WORSE (2026-08-04:
# load 110 on a 120-core box purely from D-state tasks, sshd unable to
# finish a banner exchange for 11 minutes while ping and iLO stayed fine).
IO_FULL_PCT_CEILING = 20.0

# Swap in active use means the box is already past its memory budget.
SWAP_USED_ALARM_GB = 2.0

# ПОТОЛОК СЛОТОВ ФЕРМЫ - ОДИН НА ВЕСЬ ПРОЕКТ (T-124, 21.08.2026).
#
# Обоснование числа 48 и лестница, которой оно снято (XAUUSD 2022-06..2026-07,
# ступени 8/16/32/48, цена слота 2642 МБ на каждой), живут у
# `dispatch.RemoteSpec.max_workers`. Здесь оно берётся ОТСЮДА, а не пишется
# заново: 17.08 три места подняли 24 -> 48 (RemoteSpec, task_types,
# batch_runner), а вот этот словарь остался на 24 - и именно он кормит
# `host_ceiling()`, то есть ЛЕДЖЕР ДОПУСКА, единственного, кто реально режет
# запуск. Ровно тот класс, про который написано ниже: число некуда деть,
# кроме как в литерал, и литералы расходятся.
#: T-201 (02.09.2026): 48 -> 72. ЧТО ИМЕННО ИЗМЕНИЛОСЬ В ОБОСНОВАНИИ.
#: Число 48 снято лестницей на ЗОЛОТЕ, где слот стоит 2642 МБ: при такой цене
#: предел по памяти около 59, и 48 была последней ступенью с запасом. Но
#: потолок - это «граница, за которую политика не пускает даже при свободных
#: памяти и ядрах», то есть АППАРАТНАЯ величина, а цена слота - величина
#: РАБОТЫ, и её место в адаптивном допуске (memory_worker_cap читает объём
#: машины сам). Пока потолок был выставлен по самой дорогой работе, он резал
#: самую дешёвую: замер 02.09 на живой FX-очереди - 47 воркеров держат 40.5 ГБ,
#: то есть 883 МБ на воркера, ВТРОЕ дешевле золота; ферма при этом простаивала
#: на 51 процент (66 процессов на 120 ядрах, iowait 0.1, своп 0).
#:
#: ПОЧЕМУ 72, А НЕ 96 ПО ЯДРАМ. Допуск считает память ОЦЕНЩИКОМ, а тот измерен
#: заниженным вдвое на длинных окнах (T-196: est/peak 0.60 на 24.5M тиков).
#: 72 слота держат золото в 190 ГБ по его же цене - то есть даже на самой
#: дорогой работе потолок упрётся в память РАНЬШЕ, чем в себя, и решать будет
#: допуск, как и задумано. Запас на ошибку оценщика заложен именно этим: при
#: FX (883 МБ) 72 слота стоят 64 ГБ, вдвое ниже доступного.
#: T-201 (03.09.2026): 72 -> 104, и ЗАМОК СНЯТ ЗАМЕРОМ, а не смелостью.
#: 72 держалось одним доводом - "запас на ошибку оценщика памяти" (T-196, где
#: est/peak уходил в 0.60 на длинных окнах). T-196 закрыта 03.09: оценщик
#: переведён на аффинную модель пика по тикам, и ВНЕ ВЫБОРКИ на 58 512
#: удалённых испытаний доля ЗАНИЖЕНИЙ упала 26.4 -> 9.9 процента, среднее
#: оценка/факт 1.59 -> 1.26. Довод ослаб измеренно - потолок поднят.
#: ПОЧЕМУ 104, А НЕ 119 ПО ЯДРАМ. 104 - это предел ПО ПАМЯТИ при живом замере
#: (113 ГБ свободно минус 6 резерва, 3 ГБ на воркера), и он не константа:
#: target_workers пересчитывает его каждый опрос, так что по мере заполнения
#: машина ограничивает себя сама. Потолок теперь стоит ВЫШЕ этого предела и
#: перестал быть тем, что решает, - решает допуск, как и задумано.
#: ЧТО ЭТО ЛЕЧИТ: потолок считает ПРОЦЕССЫ, а машина меряется ЯДРАМИ, и при
#: измеренных 1.03 ядра на процесс 72 слота физически не могли занять больше
#: 60 процентов из 120 ядер - ограничение по построению, а не по нагрузке.
FARM_SLOT_CEILING = 104

#: ЦЕНА ОДНОГО КАМИКАДЗЕ-ПРОГОНА, измерена 03.09.2026 на живой ферме: 13
#: процессов держали 17.8 ГБ (1401 МБ на процесс) и давали 6.0 ядра (46
#: процента ядра на процесс, семь из тринадцати в состоянии сна - у прогона
#: галопирующий срез с фазами подготовки, а не сплошной счёт). Числа живут
#: ЗДЕСЬ, потому что до 03.09 они жили литералом "--cap-runs N" в каждой
#: цепочке: капы 12/18/10/60 разошлись за одну ночь, три нити считали чужие
#: прогоны своими и вставали при живой ферме (наблюдение оператора: 6-9 ядер
#: при полной очереди). Тот же класс, что абзацем выше про 24 -> 48.
#: ПЕРЕСДАНО 03.09 НА ПОЛНОЙ ФЕРМЕ, и первый замер был снят с фазы разгона.
#: Тогда: 13 процессов, 1401 МБ, 0.46 ядра, семь из тринадцати спали. Сейчас,
#: при 59 живых прогонах: ВСЕ 59 в состоянии R, суммарно 5901 процента CPU -
#: ровно 1.00 ядра на прогон, а не 0.55. Спящие семеро были подготовкой среза,
#: а не режимом работы; мерить цену слота на разгоне - то же самое, что мерить
#: расход машины на прогреве.
#: ПАМЯТЬ ОСТАВЛЕНА 1400, ХОТЯ RSS ПОКАЗЫВАЕТ 1752. RSS на процесс складывать
#: нельзя: 59 камикадзе и 30 воркеров дают в сумме 137 ГБ RSS при 188 ГБ всей
#: машины и 98 ГБ свободных - разница и есть общие страницы, посчитанные
#: каждым процессом заново. Маржинальная цена слота ниже RSS и требует своего
#: замера (лестницей на пустой ферме); поднимать константу по сумме RSS
#: значило бы повторить ту же ошибку, только в другую сторону.
#: ПЕРЕСДАНО 03.09 ВЕЧЕРОМ, 1400 -> 2552, и это третья цена подряд, снятая с
#: РАЗГОНА вместо установившегося режима (первые две - доля ядра 0.55 и
#: оценщик памяти T-196). Замер 13 процессов в начале прогона дал 1401 МБ;
#: на 59 живых утром вышло 1752 по RSS; на 48 зрелых вечером - 2552 по PSS.
#: Прогон РАСТЁТ по ходу жизни: галопирующий срез подтягивает всё больше тиков.
#: МЕРИТЬ НАДО PSS, А НЕ RSS, и это не педантизм: сумма RSS по 48 камикадзе
#: дала 185 ГБ на машине со 189 ГБ всего - общие страницы посчитаны каждым
#: процессом заново, и по такой сумме нельзя ставить кап. PSS делит общие
#: страницы честно, и его сумма СХОДИТСЯ с машиной: 119 ГБ камикадзе плюс 31
#: воркеров равно 150 при занятых 148. Это и есть проверка, которой не было у
#: RSS-замера утром - тогда я сознательно НЕ стал поднимать константу по
#: сумме RSS, и правильно сделал: цифра была бы другой и тоже неверной.
#: ЦЕНА ЗАНИЖЕНИЯ ИЗМЕРЕНА В ТОТ ЖЕ ДЕНЬ: при цене 1400 кап пускал вдвое
#: больше, чем машина держит, и свободная память сползла со 104 ГБ до 39 за
#: смену, а своп дошёл до 1.5 ГБ при ненулевом давлении. Самоограничение
#: сработало (кап сам упал до 23), но ПОСЛЕ того, как память была съедена.
KMK_SLOT_MB = 2552.0
KMK_CORE_SHARE = 1.00
#: ПОПУТНЫЙ ЗАМЕР ТОГО ЖЕ ВЕЧЕРА, записан здесь как улика, а не как правка:
#: нога batch_runner стоит 1014 МБ по PSS (32 процесса, 31 ГБ), тогда как
#: FARM_SLOT_GB считает 2642 - завышение в 2.6 раза. Это опять цена, снятая с
#: ЗОЛОТА и применённая к FX. Не меняю здесь по двум причинам: константа
#: общая для всех потребителей фермы, и правка в эту сторону ПУСКАЕТ БОЛЬШЕ, а
#: память сейчас в дефиците. Отдельным заходом на пустой ферме.

#: Жёсткий потолок камикадзе. АРИФМЕТИКА ПЕРЕСЧИТАНА ВЕЧЕРОМ 03.09 по честной
#: цене слота, и прежняя оценка в этом же комментарии оказалась вдвое мягче:
#: писалось "60 прогонов это порядка 100 ГБ RSS, половина машины" - по PSS это
#: 60 x 2552 МБ = 153 ГБ, то есть 81 процент машины, а не половина. Ровно тот
#: класс, за который проект уже платил: число, скопированное в обоснование и
#: протухшее там вместе с константой, на которой стояло.
#: ПОЧЕМУ 60 ВСЁ ЖЕ ОСТАВЛЕНО. Режет не он: kamikaze_cap считает ДОБАВКУ по
#: свободной памяти, и по мере заполнения она сама сходит к нулю - при 10 ГБ
#: свободных кап становится "уже запущенное плюс один". То есть потолок здесь
#: верхняя граница, а решает динамика, и она проверена живьём в тот же вечер:
#: память просела до 39 ГБ, кап сам упал до 23, новые прогоны не стартовали,
#: память вернулась к 46-52 ГБ. Опускать 60 ниже значит резать пиковую
#: пропускную способность ради страховки, которая уже есть.
#: ЧТО ОСТАЁТСЯ ВЕРНЫМ ИЗ ПРЕЖНЕГО ДОВОДА: наращивать камикадзе дальше нельзя
#: не потому, что они дёшевы, а потому что они дороги (1.00 ядра и 2552 МБ на
#: прогон). Полную загрузку фермы даёт работа ДРУГОГО типа - ноги через
#: batch_runner, которые по PSS стоят 1014 МБ, вдвое с половиной дешевле.
KMK_HARD_CAP = 60

# --- ДОБОР ФОНОВОЙ РАБОТЫ (T-229 п.3, 06.09.2026) ---------------------------
# Порог, при котором сторож фермы берёт следующую команду из реестра
# logs/backfill.json (scripts/backfill.py) и поднимает её через detach_run.
#
# ПОЧЕМУ ЧИСЛА ЖИВУТ ЗДЕСЬ, а не в мониторе: ровно та же причина, по которой
# сюда переехали кап камикадзе и потолок слотов - литерал в приборе и литерал
# в пусковике расходятся за одну ночь (замер 02-03.09: капы 12/18/10/60 в
# четырёх цепочках). Монитор их ИМПОРТИРУЕТ.
#
# ШЕСТЬ СЛОТОВ, А НЕ ОДИН: одиночный свободный слот - это нормальная рябь
# между заданиями, а шесть при 104 потолке означают, что подавать некому.
# ДЕСЯТЬ МИНУТ, А НЕ ОДНА: пересборка сайдкаров на смене фолда и пауза между
# волнами кампании законно длятся минуты (см. UNDERLOAD_GRACE_SEC ниже, где
# то же самое стоило 86 ложных тревог за сутки).
BACKFILL_FREE_SLOTS = 6
BACKFILL_IDLE_SEC = 600.0
# Ниже этого добор НЕ идёт, сколько бы слотов ни пустовало: свободные слоты
# при исчерпанной памяти - это не приглашение, а симптом (T-212: 26 воркеров
# в 188 ГБ дали 8 ГБ свопа и НОЛЬ результатов за 40 минут).
BACKFILL_MEM_FLOOR_GB = 24.0


def slot_mb_for_ticks(ticks: float | None) -> float:
    """Price of ONE farm slot for a window of `ticks` ticks, in MB (T-212).

    KMK_SLOT_MB and the batch_runner leg were measured on gold windows up
    to 24.5M ticks (peak 1546 MB there). Four-year FX windows are 100-115M
    ticks and the same worker peaks at 8600-9135 MB (cards of 05.09:
    EURGBP 100.1M -> 8596, USDCAD 100.6M -> 8786, GBPCHF 115.2M -> 9135;
    /proc: RSS 9.4-10.2 GB, RssAnon 6.1-6.8 GB). Declaring 3000 for such a
    worker admitted 26 of them into 188 GB - 8 GB of swap, 15 percent
    iowait, zero results in 40 minutes. The line was 400 + 85 MB per
    million ticks, deliberately on the conservative side of every measured
    point, and never below the gold-calibrated constant. Unknown window ->
    the four-year FX price.

    REFIT 07.09.2026 (T-222), 85 -> 76 MB per million ticks. Three derived
    full-length arrays stopped being private per worker - `days` and
    `minutes` are computed from the tape's own int64 view, `bar_range_pips`
    is an mmap sidecar shared by every worker on the box - and the slope is
    the only place that can carry the saving, since all three are exactly
    8 bytes per tick.

    Measured, EURUSD 2025-01-01..2025-06-22, 14 984 349 ticks, one worker
    under scripts/mem_probe.py (Windows private bytes, sampled 4x a second):

      interleaved driver   peak 1396.6 -> 1265.5 MB    97.73 -> 88.55 B/tick
                           engine plateau 1283.6 -> 938.6 MB  (-23.0 B/tick)
      single-side driver   peak  948.5 ->  916.3 MB    66.37 -> 64.12 B/tick
                           engine plateau 824.7 -> 704.2 MB   (-8.0 B/tick)

    The slope follows the PEAK, not the plateau, because the historical
    points above are peaks: -8.7 MB per million ticks measured, and 85 - 9
    = 76 keeps the line above every one of them re-priced by that saving
    (8.9M: 943 vs 708; 24.5M: 2262 vs 1333; 100.1M: 8008 vs 7725; 115.2M:
    9155 vs 8133). The plateau fell three times further (23 B/tick, the
    full 3 x 8), so this is the cautious half of a measurement that could
    have justified 61 - deliberately, because under-pricing a slot is what
    put 8 GB of swap on the farm in the first place. The peak itself has
    MOVED: it now lives in the post-engine report pass (stop-out detection
    + equity streaming + hourly curves), not in the engine, so the next
    honest cut of this line is that pass, not the tape.
    """
    if ticks is None:
        ticks = 100e6                      # unknown window: price it as four-year FX
    return max(KMK_SLOT_MB, 400.0 + 76.0 * max(0.0, float(ticks)) / 1e6)


def covering_parquet(symbol: str, date_from: str, date_to: str,
                     cache_dir: str | None = None, root: str | None = None):
    """Path of the SMALLEST cached parquet covering [date_from, date_to].

    Split out of `window_ticks` by T-238: the disk ledger needs the PATH (to
    ask whether its sidecars already stand), and the server that asks runs on
    the farm, where the cache is /data/tick_cache and not <repo>/tick_cache.
    So the directory is a parameter here and the repo-relative default stays
    where it always was.
    """
    import glob
    import re as _re
    if cache_dir is None:
        root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cache_dir = os.path.join(root, "tick_cache")
    best = None
    for path in glob.glob(os.path.join(cache_dir, "%s_*.parquet" % symbol)):
        m = _re.match(r"^%s_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_" % _re.escape(symbol),
                      os.path.basename(path))
        if not m or m.group(1) > date_from[:10] or m.group(2) < date_to[:10]:
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if best is None or size < best[1]:
            best = (path, size)               # the smallest covering window
    return None if best is None else best[0]


def window_ticks(symbol: str, date_from: str, date_to: str, root: str | None = None,
                 cache_dir: str | None = None):
    """Tick count of the parquet covering [date_from, date_to], from parquet
    metadata (no read of the data). None when nothing covers it.
    Windows live as tick_cache/<SYM>_<from>_<to>_<hash>.parquet."""
    best = covering_parquet(symbol, date_from, date_to, cache_dir=cache_dir, root=root)
    if best is None:
        return None
    try:
        import pyarrow.parquet as pq
        return int(pq.ParquetFile(best).metadata.num_rows)
    except Exception:  # noqa: BLE001
        return None


def _epoch(v) -> float:
    """Секунды эпохи из того, что лежит в статистике группы строк parquet."""
    if v is None:
        return 0.0
    if hasattr(v, "timestamp"):                    # pandas.Timestamp / datetime
        return float(v.timestamp())
    if isinstance(v, str):
        import datetime as _dt
        s = v.replace("Z", "").replace("T", " ")[:19]
        return _dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=_dt.timezone.utc).timestamp()
    v = float(v)
    return v / 1e9 if v > 1e15 else (v / 1e6 if v > 1e12 else v)


def window_ticks_exact(symbol: str, date_from: str, date_to: str,
                       root: str | None = None, cache_dir: str | None = None):
    """Тиков В САМОМ ОКНЕ [date_from, date_to), по статистике групп строк.

    ЗАЧЕМ ОТДЕЛЬНАЯ ФУНКЦИЯ, А НЕ ПОПРАВКА К window_ticks (16.09, T-293).
    window_ticks отвечает на ДРУГОЙ вопрос: сколько тиков в ПОКРЫВАЮЩЕМ файле.
    Для разовой подачи одного длинного окна это одно и то же, а для марафона -
    нет: он режет одну четырёхлетнюю ленту на 12-месячные окна с дневным шагом,
    покрывающий файл у всех окон ОДИН, и цена слота вышла бы четырёхлетней у
    каждого. Это ровно тот отказ, что пинается в конституции: прибор отвечает на
    вопрос, которого не задавали. Старый вызов оставлен как есть - у него свои
    вызывающие (леджер диска, разовые подачи).

    ЦЕНА ОТВЕТА - НОЛЬ ЧТЕНИЯ ДАННЫХ: берутся только min/max времени и число
    строк каждой группы (у четырёхлетней ленты их 178 по миллиону строк). Группа
    целиком внутри окна входит целиком; пограничная - долей по ВРЕМЕНИ, то есть
    ошибка не больше доли одной группы на каждом конце. None означает "сказать
    нечем" (нет покрывающего файла или в нём нет статистики) - и тогда вызывающий
    обязан взять свой потолок, а не подставлять ноль.
    """
    best = covering_parquet(symbol, date_from, date_to, cache_dir=cache_dir, root=root)
    if best is None:
        return None
    try:
        import datetime as _dt
        import pyarrow.parquet as pq

        def _bound(s):
            return _dt.datetime.strptime(str(s)[:10], "%Y-%m-%d").replace(
                tzinfo=_dt.timezone.utc).timestamp()

        lo, hi = _bound(date_from), _bound(date_to)
        pf = pq.ParquetFile(best)
        names = list(pf.schema_arrow.names)
        idx = names.index("time") if "time" in names else 0
        total = 0.0
        for i in range(pf.metadata.num_row_groups):
            rg = pf.metadata.row_group(i)
            col = rg.column(idx)
            st = col.statistics
            if st is None or not st.has_min_max:
                return None
            mn, mx = _epoch(st.min), _epoch(st.max)
            if mx < lo or mn >= hi:
                continue
            if mn >= lo and mx < hi:
                total += rg.num_rows
                continue
            span = max(1.0, mx - mn)
            a, b = max(mn, lo), min(mx, hi)
            total += rg.num_rows * max(0.0, b - a) / span
        return int(total)
    except Exception:                                          # noqa: BLE001
        return None


def mem_per_worker_exact(symbol: str, date_from: str, date_to: str,
                         fallback_mb: float) -> float:
    """Цена слота по тикам САМОГО окна; константа - ЗАПАСНОЙ ОТВЕТ, не кап.

    ПОЧЕМУ ИМЕННО НЕ КАП (важно, 16.09). Первая версия этой функции брала
    min(константа, замер) - и тем самым резала ВНИЗ цену дорогого окна. Это
    направление уже стоило ферме дня: 16.09 четырёхлетнее задание умерло
    четыре раза подряд именно потому, что предел пришёл снизу (T-327). Замер
    может быть и ВЫШЕ ступеньки - четырёхлетний GBPJPY просит 14 375 МБ при
    ступеньке 13 000, - и тогда прав замер.
    Константа остаётся ровно для случая "тиков не сосчитать": нет покрывающей
    ленты в локальном кэше или в ней нет статистики.
    """
    t = window_ticks_exact(symbol, date_from, date_to)
    if not t:
        return float(fallback_mb)
    return float(slot_mb_for_ticks(t))


def mem_per_worker_for(symbol: str, date_from: str, date_to: str) -> float:
    """What a driver declares per worker for THIS window (T-212 п.2):
    the policy price for the window's tick count, or the four-year FX
    price when the local cache cannot say."""
    return slot_mb_for_ticks(window_ticks(symbol, date_from, date_to))


def kamikaze_cap(mem_avail_gb: float | None, cores: int,
                 reserve_gb: float | None = None, running: int = 0,
                 slot_mb: float | None = None) -> int:
    """Сколько камикадзе-прогонов ферма тянет СЕЙЧАС - по измеренной цене.

    Считается, а не пишется в вызове: литерал в каждой цепочке - это
    гарантированное расхождение (проверено 02-03.09). Возвращает хотя бы 2,
    иначе цепочка встаёт навсегда там, где могла бы идти медленно.

    `running` - СКОЛЬКО УЖЕ ИДЁТ, и без него формула вычитала их память ДВАЖДЫ.
    Свободная память УЖЕ не содержит того, что заняли живые прогоны; значит
    "сколько влезет в свободную" - это ДОБАВКА, а не общий потолок. Пока цена
    слота стояла заниженной (1400 МБ), ошибка была терпимой и выглядела
    "самоограничением": кап сходился к неподвижной точке примерно на половине
    памяти. С честной ценой 2552 та же ошибка стала осушать ферму - замер
    03.09 19:00: 47 живых прогонов при 52 ГБ свободных, старая формула давала
    кап 18, то есть велела бы сократить втрое РАБОТАЮЩУЮ ферму, у которой
    давление памяти ноль.
    Теперь потолок = уже занятое ПЛЮС то, что ещё влезает, и решают ядра с
    жёстким капом. Вызов без `running` сохраняет прежний смысл ("сколько
    поднять на ПУСТОЙ ферме") - именно так его зовёт монитор."""
    reserve = FARM_RESERVE_GB if reserve_gb is None else reserve_gb
    price = KMK_SLOT_MB if slot_mb is None else max(KMK_SLOT_MB, float(slot_mb))
    headroom = int(max(0.0, (mem_avail_gb or 0.0) - reserve) * 1024 / price)
    by_cores = int(max(0, cores - CORE_HEADROOM) / KMK_CORE_SHARE)
    return max(2, min(max(0, running) + headroom, by_cores, KMK_HARD_CAP))

# Абсолютный потолок воркеров на машину - НЕ расчёт, а верхняя граница,
# за которую политика не пускает даже при свободных памяти и ядрах.
#
# Жил литералом «8 if local else 24» и, как положено такому числу,
# размножился: 08.08.2026 нашёлся в scripts/fleet.py И в scripts/fleet_heal.py,
# куда я его сам скопировал часом раньше. Это ровно тот случай, ради
# которого сводили сайзинг в одно место (Т24): расходятся не по злому
# умыслу, а потому что число некуда деть, кроме как в литерал.
# "local": 4, not 8 (T-233 mini, 07.09.2026): a campaign fold ran 8 local
# workers beside its farm share and this box sat at 85% CPU - the operator's
# rule for THIS machine is 2-4 cores, heavy work sequential (it crashes the
# Claude sessions at full load, memory nevod-local-load-crashes). This is the
# TOTAL local budget the manager admits against; a ticket asks for half of it
# (walk_forward._local_width) so two campaigns run side by side.
HOST_CEILING = {"local": 4, "farm": FARM_SLOT_CEILING}
HOST_CEILING_DEFAULT = 4        # незнакомая машина - консервативно


# ЦЕНА ОДНОГО СЛОТА ФЕРМЫ - ИЗМЕРЕННАЯ КОНСТАНТА, А НЕ ФУНКЦИЯ ОКНА
# (T-124, 21.08.2026).
#
# `worker_gb_for_window` ниже описывает ПОЛНЫЙ след воркера (peak RSS) и
# годится для локальной машины, где воркер и есть весь расход. На ферме она
# не годится, и контракт это прямо говорит: `batch_runner.memory_worker_cap`
# требует ЧАСТНУЮ оценку («per_worker_mb here must then be the PRIVATE
# estimate»), потому что блок тиков лежит в памяти ОДИН на всех, а в RSS
# каждого соседа считается заново. Кампанийный путь слал туда полную оценку
# по окну - и блок оплачивался N раз.
#
# ЧТО ЭТО СТОИЛО, числами того же вечера: тикет NZDCAD нёс приор 10125 МБ,
# а замеренный пик воркера этого же прогона - медиана 2334 МБ. Завышение
# 4.3x. Ферма при 188 ГБ получала 4 слота из 48 на 120 ядрах, load 3.7.
#
# ОТКУДА 2650. Лестница 17.08 на самом тяжёлом окне кэша: частная память
# слота 2642 МБ и НЕ МЕНЯЕТСЯ ни на 8, ни на 16, ни на 32, ни на 48
# воркерах (по системе 2646..2685). То есть цена слота ПЛОСКАЯ - она не
# растёт с окном, потому что растёт как раз общий блок. 48 x 2.65 = 127 ГБ
# из 188, своп ноль - ровно то, что лестница и показала.
#
# ПОЧЕМУ ЭТО НЕ СПОСОБ ОБОЙТИ ЛИМИТ. Живой контур остаётся границей:
# `batch_runner.update_mem_estimate` поднимает оценку по факту пика и при
# авторитетном приоре её уже не опускает, а MEM_FRACTION 0.80 держит пятую
# часть памяти под ОС и страничный кэш тиков.
FARM_PRIVATE_SLOT_GB = 2.65


def farm_slot_gb() -> float:
    """Цена одного слота фермы, ГБ - для ЛЕДЖЕРА и для приора batch_runner.

    Отдельная функция, а не голая константа, чтобы у вызывающих был один
    адрес: следующая калибровка меняет одно место, а не пять.
    """
    return FARM_PRIVATE_SLOT_GB

# АДРЕС ФЕРМЫ - ОДИН, и он гигабитный (T-106, 17.08.2026).
#
# У FARMNODE два провода, и они РАЗНОЙ скорости, чего прежние записи не знали:
#   eno0 = 192.0.2.40   100 Мбит/с   (согласовано; см. ниже, почему)
#   eno3 = 192.0.2.40  1000 Мбит/с
# Сквозной замер, в /dev/shm, чтобы из него ушёл вращающийся диск: 10.3 МБ/с
# против 63.6 на живом переносе 12 ГБ. Разница ШЕСТИКРАТНАЯ, и она платится
# на каждой синхронизации кэша - обязательном шаге перед любым прогоном.
#
# Адрес жил литералом в полутора десятках файлов и, как положено такому
# числу, разошёлся: dispatch, study, ssh_jobs, task_types, sync_cache и
# сторож ходили по гигабиту, а `scripts/farm_check.py` и `scripts/fleet.py`
# (и прозаическая строка STATE.md, которой верил человек) - по медленному.
# Из-за этой строки перевоз золота 17.08 поехал не туда и стоил 17 минут
# вместо трёх. Тот же класс, что HOST_CEILING выше, и лечится так же.
#
# ПОЧЕМУ 100 НА eno0 - НЕ НАСТРОЙКА, А ЖЕЛЕЗО. `ethtool eno0`: обе стороны
# рекламируют 1000baseT/Full, автосогласование включено, ошибок, CRC и
# обрывов несущей НОЛЬ - и всё равно 100. Так выглядит двухпарный или
# повреждённый провод: стомегабиту хватает двух пар, гигабиту нужны четыре,
# обучение на 1000 не проходит и связь падает на 100 без единой ошибки.
# Меняется КАБЕЛЕМ, а не кодом; до тех пор работа идёт по eno3.
FARM_HOST = "worker@192.0.2.40"          # eno3, гигабит - канонический адрес
FARM_HOST_SLOW = "worker@192.0.2.40"     # eno0, 100 Мбит - НЕ использовать для работы
FARM_REPO = "/home/worker/setka"
FARM_CACHE_DIR = "/data/tick_cache"


def host_ceiling(name: str) -> int:
    """Верхняя граница числа воркеров для машины с этим именем."""
    return HOST_CEILING.get(name, HOST_CEILING_DEFAULT)


@dataclass
class HostSample:
    """A point-in-time reading of one machine. Fields that could not be
    measured stay None - a metric that failed to collect must never be
    read as a healthy zero (that mistake cost two false "process died"
    alarms this session)."""
    name: str
    cores: int
    load1: float | None = None
    mem_total_gb: float | None = None
    mem_avail_gb: float | None = None
    swap_used_gb: float | None = None
    io_full_pct: float | None = None            # /proc/pressure/io, Linux only
    disks: dict = field(default_factory=dict)   # path -> free_gb
    workers: int = 0                            # backtest workers running now
    # ДРАЙВЕРЫ СЧИТАЮТСЯ ОТДЕЛЬНО (12.08.2026). walk_forward стоял в списке
    # воркеров, а драйвер большую часть жизни СПИТ в очереди. Девять спящих
    # драйверов давали "воркеров 10/7" на машине, где было занято 3 ядра из
    # 16 - монитор объявлял перегруз ровно тогда, когда машина простаивала.
    # Ёмкость считается по воркерам; драйверы показываются, чтобы человек
    # видел, сколько работ ЖДЁТ, и не читал ожидание как загрузку.
    drivers: int = 0
    # ИЗМЕРЕННОЕ потребление живого воркера, ГБ. Без него ёмкость
    # считается по умолчанию (4 ГБ), и монитор кричит UNDERLOAD про
    # слоты, которые политика уже отвергла: окно CADJPY на 132M тиков
    # стоит ~8.2 ГБ, шлюз даёт 4 слота, монитор рисует 12 (07.08.2026).
    worker_rss_gb: float | None = None
    # Окно, которое сейчас грузят воркеры ("SYMBOL:from:to"), взятое из их
    # командной строки. Именно по нему считается память - RSS занижает,
    # потому что тики отображены в память.
    active_window: str | None = None
    # ЧТО ГОВОРИТ САМ РАННЕР, а не что мы о нём предполагаем. batch_runner
    # придерживает слоты по обратной связи от памяти и печатает решение в
    # progress.log: "adaptive allowance: N (active A, queued Q)". Пока эти
    # числа неизвестны (None) поведение прежнее - никакой регрессии на
    # хостах и в тестах, где раннера нет.
    runner_alive: bool = False
    runner_allowance: int | None = None
    runner_active: int | None = None
    runner_queued: int | None = None
    # Раннер ЗАВЕРШИЛСЯ (последняя строка его лога - "WATCH mode finished"):
    # пакет раздан целиком, и это авторитетное «работы нет», даже когда
    # процесс уже мёртв. 20:12 09.08.2026: хвост фолда золота доигрывался
    # локально, ферма честно пустовала - и тревожила недогрузом.
    runner_finished: bool = False
    reachable: bool = True
    error: str | None = None

    @property
    def runner_says(self) -> tuple[int | None, int | None]:
        """(квота, сколько заданий ещё ждёт) - только от ЖИВОГО раннера.

        Мёртвый раннер оставляет последнюю строку законченной кампании, и
        она правила бы следующей. Проверяем жизнь процессом, а не сроком
        давности файла: состояние честнее таймера.
        """
        if self.runner_finished:
            return self.runner_allowance, 0
        if not self.runner_alive:
            return None, None
        return self.runner_allowance, self.runner_queued
    # Is swap usage evidence of memory pressure on THIS platform? On Linux
    # yes. On Windows NO: the pagefile carries a few GB as a matter of
    # course even with 67 of 80 GB free, so the naive rule fired MEM_
    # PRESSURE on an idle box the first time it ran (2026-08-06). Windows
    # pressure shows up as available memory falling, which is checked
    # separately and works on both.
    swap_is_pressure: bool = True
    # tick-cache health: total size and crash debris left by killed writes.
    # Named by the user as one of the five things to watch (queue / memory /
    # workers / cache / disk). Orphan .tmp files are the cache's own way of
    # showing that something died mid-write.
    cache_gb: float | None = None
    cache_tmp: int = 0

    @property
    def cache_disk_free_gb(self) -> float | None:
        """Свободное место на САМОМ ТЕСНОМ из томов, которые нужны воркеру.

        Не «том с тик-кэшем», как тут было написано: `tick_cache` может быть
        джанкшеном на другой диск (локально это D:\\Nevod_tick_cache при
        репозитории на C:), и воркеру нужны ОБА - кэш он читает, а карточки,
        журналы и временные файлы пишет рядом с репозиторием. Сборщик кладёт
        сюда оба тома, а минимум означает «сколько осталось до того, как
        что-нибудь упрётся». Смотреть только на кэш - это как раз тот случай,
        когда уборка на 69 ГБ выглядела безрезультатной (06.08).
        """
        if not self.disks:
            return None
        return min(self.disks.values())


# --- per-worker memory, MEASURED not guessed --------------------------------
# A worker's footprint is not a constant: it scales with the TICK WINDOW it
# streams. Handing the policy a hand-typed number is how the farm got wedged
# on 2026-08-06 - five runs were budgeted at "2-4 GB" from a six-month
# window and then launched on a 3.4-year one, where they took 5-7 GB each.
# Add three 15 GB plateau workers and 46 GB of RAM was oversubscribed to
# ~75 GB: swap, then an I/O storm, then a box at 6% CPU that looks idle
# while being completely stuck.
#
# Calibration, gold + python engine. The first fit was built from RSS read
# TWO MINUTES after launch, while the processes were still growing, and it
# wedged the farm a second time: three runs sized at 9.7 GB each actually
# took 12.0, 13.9 and 14.9 GB, and 43 GB of free memory became 3.
# Snapshots taken early UNDERSTATE, and understating is the direction that
# hurts. Steady-state observations:
#     70M ticks  (6 months)   ->  2-4 GB
#    271M ticks  (3.4 years)  -> 12-15 GB   <- measured at 3.5+ minutes
#    302M ticks  (4 years)    ->  9-12 GB
# The 271M runs exceed the 302M ones because they carried a CALENDAR MASK:
# restricting trading to sessions stretches an epoch across more calendar
# time, so its recorded curve is longer. The estimator does not model that
# separately - it is folded into a deliberately generous slope.
#
# Bias is asymmetric ON PURPOSE: overestimating leaves cores idle,
# underestimating puts a 120-core box at 6% CPU and zero free memory, where
# it looks free and is completely stuck.
# Сколько недогруз должен продержаться, прежде чем он станет новостью.
#
# Было 300 с, и это НЕ СОВПАДАЛО с тем, что код о себе пишет: комментарий в
# assess() прямо говорит «мгновенный провал между стадиями - не инцидент,
# 15 минут - да». Число говорило пять минут, текст пятнадцать.
#
# Цена расхождения измерена 08.08.2026 на прогоне золота: 86 срабатываний
# UNDERLOAD за сутки, ВСЕ с формулировкой «держится 6 мин» - то есть ровно
# перелёт через пятиминутный порог на здоровой смене фаз фолда. Тревога,
# срабатывающая по пустякам, перестаёт читаться, и в этом шуме тонет
# настоящий затык - тот самый класс, из-за которого грация вообще появилась.
#
# 15 минут перекрывают разгон пула (60-90 с), паузу между волнами кампании
# (1-3 мин) и смену фолда с пересборкой сайдкаров (до 10 мин), а настоящий
# затык длится часами и виден всё равно быстро.
UNDERLOAD_GRACE_SEC = 900.0

# Перегруз ждём вдвое меньше: он кончается свопом, а своп - это потеря часов
# счёта, а не косметика.
OVERLOAD_GRACE_SEC = 120.0

# ОДНА МОДЕЛЬ ПАМЯТИ НА ВЕСЬ ПРОЕКТ (12.08.2026). Здесь жили 1.0 ГБ + 55
# МБ/Мтик, а в optimize_supervisor_config_fast - 300 МБ + 80 МБ/Мтик, и обе
# описывали ОДНОГО И ТОГО ЖЕ воркера. Кто чем пользовался: этой моделью -
# леджер допуска и шлюз, той - живой пул. На окне золота в 133M тиков они
# расходились в полтора раза (8.3 против 11.0 ГБ), то есть ровно на цену
# одного-двух слотов.
#
# Кто прав - проверено по 4093 РЕАЛЬНЫМ замерам peak_memory_mb из журналов
# кампаний (mem_calibration): здешняя модель НЕДООЦЕНИВАЛА расход в 7.9%
# случаев, модель пула - в 0.7%. Недооценка это своп, а своп на ферме - это
# часы простоя и дважды заклиненный ssh; поэтому побеждает осторожная.
#
# ЧЕГО ЭТА МОДЕЛЬ НЕ УМЕЕТ, и это надо знать: расход НЕ определяется одним
# числом тиков. Худший замер выборки - 8318 МБ на окне в 13M тиков (золото,
# глубокая сетка держит цикл целиком), где обе формулы обещают 1.3-1.7 ГБ.
# То есть формула это ПРИОР для первого допуска, а не граница. Границу
# держат живые контуры, которые меряют факт: AdaptiveScheduler по
# доступной памяти и batch_runner по резерву на рост.
WORKER_BASE_GB = 300.0 / 1024.0      # == SUPERVISOR_WORKER_MEM_BASE_MB
WORKER_GB_PER_MTICK = 80.0 / 1024.0  # == SUPERVISOR_WORKER_MEM_PER_MILLION_TICKS_MB
ADX_LAYER_MULTIPLIER = 2.5           # interleaved runs WITH the H1/ADX gate


# Disk cost of using a window for the FIRST time: the engine materializes
# mmap sidecars (times + bid + ask, three 8-byte arrays per tick). Measured
# 2026-08-06: opening a 271M-tick gold slice grew /data by ~9 GB and took
# free space from 26 to 18 GB. A run therefore costs DISK as well as RAM,
# and the gate has to say so before the volume, not the estimate, finds out.
SIDECAR_BYTES_PER_TICK = 24

#: file suffixes the derived layer writes beside the parquet (tick_cache
#: ._SIDECARS, kept here so the FARM-side ledger does not have to import the
#: whole tick_cache module - and so a rename breaks in one place, loudly)
SIDECAR_SUFFIXES = (".times.npy", ".bid.npy", ".ask.npy")

#: FREE SPACE THE POOL NEVER SPENDS (T-238, 06.09.2026 21:53). The farm's
#: /data is 158 GB with 118 GB of tape on it; thirteen four-year robo windows
#: were admitted at once, each pinning ~3.6 GB of sidecars, and the volume hit
#: 100 percent - four hands failed. The admission saw memory only.
#: WHY 20 AND NOT DISK_FLOOR_GB (15). The floor above is a WORKER's refusal to
#: start - a last line, checked when the damage is already close. This is a
#: BUDGET the server plans against, and it must also absorb what the ledger
#: cannot see: a neighbour's parquet landing mid-admission, a campaign's
#: results, the janitor's own temp files. 20 GB is a bit over one four-year FX
#: window class (2.3-3.6 GB of sidecars) times five, i.e. room for a wave the
#: ledger did not price, and it is 13 percent of the volume - cheap.
FARM_DISK_RESERVE_GB = 20.0


def sidecar_gb_for_window(ticks: int | None) -> float:
    """Disk the derived layer will take if this window has none yet."""
    return 0.0 if not ticks else ticks * SIDECAR_BYTES_PER_TICK / 2**30


def sidecar_mb_for_window(ticks: int | None) -> float:
    """Same in MB - the unit the pool's ledger and NS.meta speak (T-238).

    An UNKNOWN window is priced as four-year FX (100M ticks -> 2288 MB), for
    the same reason `slot_mb_for_ticks` does it: an unknown window must never
    be cheaper than a known one, or declaring nothing becomes the way past
    the budget. `ticks=0` is a real answer ("no ticks") and stays free.
    """
    if ticks is None:
        ticks = 100e6
    return max(0.0, float(ticks)) * SIDECAR_BYTES_PER_TICK / (1024.0 * 1024.0)


def sidecars_present_mb(symbol: str, date_from: str, date_to: str,
                        cache_dir: str | None = None,
                        root: str | None = None) -> float:
    """MB of this window's sidecars ALREADY on disk (0.0 when none are).

    THE WHOLE POINT OF ASKING (T-238): free space already contains what is
    already written. A window whose sidecars stand costs the ledger NOTHING
    to admit again - counting it would reserve the same gigabytes twice and
    idle the farm on a disk that is not actually short.
    """
    path = covering_parquet(symbol, date_from, date_to, cache_dir=cache_dir, root=root)
    if not path:
        return 0.0
    total = 0
    for suffix in SIDECAR_SUFFIXES:
        try:
            total += os.path.getsize(path + suffix)
        except OSError:
            return 0.0            # a PARTIAL set is not a paid-for window
    return total / (1024.0 * 1024.0)


def disk_mb_for(symbol: str, date_from: str, date_to: str,
                cache_dir: str | None = None, root: str | None = None,
                include_parquet: bool = False) -> float:
    """What a driver DECLARES as the disk price of its window, MB (T-238).

    Sidecars only by default: the client knows its own tick count (parquet
    metadata, no read of the data) but it does NOT know whether the farm
    already carries the parquet - `sync_cache` may have shipped it hours ago
    or may be about to. Over-declaring a parquet that is already there would
    hold the queue for space nobody is going to take. The server re-asks the
    only source that can answer - the farm's own cache - before it commits.
    """
    ticks = window_ticks(symbol, date_from, date_to, root=root, cache_dir=cache_dir)
    mb = sidecar_mb_for_window(ticks)
    if include_parquet:
        path = covering_parquet(symbol, date_from, date_to,
                                cache_dir=cache_dir, root=root)
        try:
            mb += os.path.getsize(path) / (1024.0 * 1024.0) if path else 0.0
        except OSError:
            pass
    return mb


def worker_gb_for_window(ticks: int | None, adx_layer: bool = False) -> float:
    """RAM budget for one worker over a window of `ticks` ticks.

    Returns a conservative default when the tick count is unknown - an
    unknown window must never be cheaper than a known one, or the estimate
    becomes a way to sneak past the limit.
    """
    if not ticks or ticks <= 0:
        return 12.0 * (ADX_LAYER_MULTIPLIER if adx_layer else 1.0)
    gb = WORKER_BASE_GB + (ticks / 1e6) * WORKER_GB_PER_MTICK
    return gb * (ADX_LAYER_MULTIPLIER if adx_layer else 1.0)


@dataclass
class Capacity:
    target: int          # how many this host should run IN TOTAL
    limited_by: str
    detail: str
    running: int = 0     # how many it is running right now

    @property
    def available(self) -> int:
        """Slots a NEW campaign may take.

        The distinction cost a real overload the day the policy shipped
        (2026-08-06): a caller read `target` as "how many to start", asked
        for 4 more on an 8-core box that was already running 6, and the
        monitor reported load 14. `target` is a ceiling on the total;
        anything launching work wants THIS.
        """
        return max(0, self.target - self.running)


def local_slots(per_worker_gb: float = 3.0, cap: int = 8) -> int:
    """Сколько процессов можно поднять ЗДЕСЬ - один ответ на весь проект.

    Раньше каждый скрипт печатал своё число: walk_forward держал 12,
    resweep_compare - тоже 12, и на 8-ядерной машине это давало 13 процессов
    и 0.7 ГБ свободной памяти из 80 (07.08.2026). Числа расходились не по
    злому умыслу, а потому что их некуда было деть, кроме как в литерал.

    Возвращает консервативные 4, если политику не удалось опросить: расчёт
    не должен падать из-за того, что монитор переехал.
    """
    try:
        import psutil
        vm = psutil.virtual_memory()
        s = HostSample(name="local",
                       cores=psutil.cpu_count(logical=False) or 1,
                       mem_total_gb=vm.total / 2**30,
                       mem_avail_gb=vm.available / 2**30,
                       swap_is_pressure=False)
        # .available, НЕ .target (см. Capacity): target отвечает на вопрос
        # монитора "сколько ДОЛЖНО работать" и включает уже запущенных;
        # запускающему нужен ответ "сколько ещё МОЖНО". Разница стоила ферме
        # полного свопа 08.08.
        cap_obj = target_workers(s, per_worker_gb, cap=cap)
        return max(1, cap_obj.available or cap_obj.target)
    except Exception as e:  # noqa: BLE001
        # Направление верное - 4 консервативнее любого расчёта. Но молчать
        # нельзя: если psutil однажды сломается, ВСЕ вызывающие получат 4
        # навсегда, а выглядеть это будет как «политика так решила». Ровно
        # так сайзинг по окну молча не работал месяц (08.08.2026).
        import sys as _sys
        print(f"[fleet_policy] ВНИМАНИЕ: локальную ёмкость не опросить "
              f"({type(e).__name__}: {str(e)[:60]}) - беру запасные 4 слота",
              file=_sys.stderr, flush=True)
        return 4


def target_workers(s: HostSample, per_worker_gb: float,
                   cap: int = 64, reserve_gb: float | None = None) -> Capacity:
    """How many workers this host SHOULD be running right now.

    Named `limited_by` matters as much as the number: when the monitor
    reports "farm at 2/2 workers, limited_by=io" that is a diagnosis, not
    a statistic - it says adding hardware RAM would change nothing.
    """
    if not s.reachable:
        return Capacity(0, "unreachable", s.error or "host not reachable",
                        running=s.workers)
    if reserve_gb is None:
        reserve_gb = LOCAL_RESERVE_GB if s.name == "local" else FARM_RESERVE_GB

    limits: list[tuple[int, str, str]] = []

    if s.mem_avail_gb is not None:
        by_mem = int(max(0.0, s.mem_avail_gb - reserve_gb) // per_worker_gb)
        # workers already running hold their memory: available RAM is what
        # is left AFTER them, so their count is part of the budget
        limits.append((by_mem + s.workers, "mem",
                       f"{s.mem_avail_gb:.0f} ГБ свободно - {reserve_gb:.0f} резерв, "
                       f"{per_worker_gb:.1f} ГБ на воркер"))

    limits.append((max(0, s.cores - CORE_HEADROOM), "cores",
                   f"{s.cores} ядер - {CORE_HEADROOM} запас"))

    free = s.cache_disk_free_gb
    if free is not None and free < DISK_FLOOR_GB:
        limits.append((0, "disk",
                       f"свободно {free:.0f} ГБ < пол {DISK_FLOOR_GB:.0f} ГБ"))

    if s.io_full_pct is not None and s.io_full_pct > IO_FULL_PCT_CEILING:
        # do not go to zero: killing every worker over a transient spike
        # trades one problem for an idle farm. Hold what runs, add nothing.
        limits.append((min(s.workers, 1) or 1, "io",
                       f"стойло ввода-вывода {s.io_full_pct:.0f}% > "
                       f"{IO_FULL_PCT_CEILING:.0f}%"))

    # same distinction as in assess(): residual swap with memory free is
    # history, not a reason to stop filling the box
    if (s.swap_is_pressure and s.swap_used_gb is not None
            and s.swap_used_gb > SWAP_USED_ALARM_GB
            and s.mem_avail_gb is not None and s.mem_total_gb
            and s.mem_avail_gb < s.mem_total_gb * 0.25):
        limits.append((max(1, s.workers - 1), "swap",
                       f"своп занят {s.swap_used_gb:.1f} ГБ при "
                       f"{s.mem_avail_gb:.0f} ГБ свободной"))

    limits.append((cap, "cap", f"потолок {cap}"))
    n, why, detail = min(limits, key=lambda x: x[0])
    return Capacity(max(0, n), why, detail, running=s.workers)


# --- anomaly detection -----------------------------------------------------

@dataclass
class Anomaly:
    code: str
    host: str
    severity: str      # "info" | "warn" | "alarm" - only "alarm" wakes a human
    detail: str


def is_underloaded(s: HostSample, cap: Capacity, queue_depth: int) -> bool:
    """ЕДИНСТВЕННОЕ определение недогруза - без учёта того, сколько он длится.

    Существует потому, что правило было списано в двух местах: assess() решал,
    сообщать ли, а цикл монитора СВОИМ ЖЕ условием заводил секундомер «сколько
    держится». Копия в мониторе не знала ни про квоту раннера, ни про остаток
    заданий, поэтому заводила отсчёт на состоянии, которое assess() потом
    отказывался считать аномалией.

    Ровно то расхождение, ради устранения которого заведён этот модуль,
    только на сей раз разошлись не монитор с диспетчером, а монитор сам с
    собой. Обе стороны обязаны звать эту функцию.
    """
    if not s.reachable or queue_depth <= 0:
        return False
    allowance, left = s.runner_says
    if left is not None and left <= 0:      # раздавать нечего - не недогруз
        return False
    ceiling = cap.target if allowance is None else min(cap.target, allowance)
    return s.workers < ceiling


def assess(s: HostSample, cap: Capacity, queue_depth: int,
           idle_since_sec: float | None = None,
           overload_since_sec: float | None = None) -> list[Anomaly]:
    """Name what is wrong with this host, with the evidence attached.

    queue_depth: jobs waiting to run. Zero means an idle host is CORRECT,
    not underloaded - the single most common false alarm in this lab's
    history was reading "farm idle" as a failure while there was simply
    nothing queued.
    """
    out: list[Anomaly] = []
    h = s.name

    if not s.reachable:
        return [Anomaly("HOST_UNREACHABLE", h, "alarm", s.error or "нет связи")]

    free = s.cache_disk_free_gb
    if free is not None:
        if free < DISK_FLOOR_GB:
            out.append(Anomaly("DISK_LOW", h, "alarm",
                               f"свободно {free:.0f} ГБ (пол {DISK_FLOOR_GB:.0f}); "
                               f"воркеры не стартуют"))
        elif free < DISK_FLOOR_GB * 2:
            out.append(Anomaly("DISK_LOW", h, "warn",
                               f"свободно {free:.0f} ГБ - до пола "
                               f"{free - DISK_FLOOR_GB:.0f} ГБ"))

    # Swap IN USE is not the same as swap being USED UP. Linux does not
    # page anything back until something asks for it, so a spike that has
    # long passed leaves gigabytes sitting in swap while memory is wide
    # open - the farm sat at 3.5 GB of swap with 37 of 47 GB free and this
    # rule kept crying MEM_PRESSURE (2026-08-06). Swap only counts as
    # pressure when free memory is ALSO tight; otherwise it is history.
    swap_tight = (s.mem_avail_gb is not None and s.mem_total_gb
                  and s.mem_avail_gb < s.mem_total_gb * 0.25)
    if (s.swap_is_pressure and s.swap_used_gb is not None
            and s.swap_used_gb > SWAP_USED_ALARM_GB and swap_tight):
        out.append(Anomaly("MEM_PRESSURE", h, "alarm",
                           f"своп занят {s.swap_used_gb:.1f} ГБ при "
                           f"{s.mem_avail_gb:.0f} ГБ свободной памяти"))
    elif (s.swap_is_pressure and s.swap_used_gb is not None
            and s.swap_used_gb > SWAP_USED_ALARM_GB):
        out.append(Anomaly("SWAP_RESIDUE", h, "info",
                           f"в свопе {s.swap_used_gb:.1f} ГБ с прошлого "
                           f"всплеска, память свободна ({s.mem_avail_gb:.0f} "
                           f"из {s.mem_total_gb:.0f} ГБ) - не тревога"))

    # platform-independent pressure: what is left after the reserve is no
    # longer enough for even one worker
    if s.mem_avail_gb is not None:
        reserve = LOCAL_RESERVE_GB if h == "local" else FARM_RESERVE_GB
        if s.mem_avail_gb < reserve:
            out.append(Anomaly("MEM_PRESSURE", h, "alarm",
                               f"свободно {s.mem_avail_gb:.1f} ГБ - ниже "
                               f"резерва {reserve:.0f} ГБ"))

    if s.io_full_pct is not None and s.io_full_pct > IO_FULL_PCT_CEILING:
        out.append(Anomaly("IO_SATURATION", h, "alarm",
                           f"стойло ввода-вывода {s.io_full_pct:.0f}% - узкое "
                           f"место диск, не CPU; добавлять воркеров вредно"))

    # ТА ЖЕ ГРАЦИЯ, ЧТО У UNDERLOAD, НО КОРОЧЕ (2026-08-07, Т27). На Windows
    # load считается как cpu_percent x cpu_count по МГНОВЕННОМУ снимку, так
    # что всплеск ввода-вывода на разгоне пула читается как перегруз: 16:23:56
    # "загрузка 12 при 8 ядрах" -> 16:25:58 снято, и никакого перегруза не
    # было. Порог вдвое короче, чем у недогруза: настоящий перегруз кончается
    # свопом, и позволить себе ждать пять минут тут нельзя.
    #
    # overload_since_sec=None означает "вызывающий не ведёт историю" (разовый
    # fleet.py status) - там глушить нечем, снимок обязан показать как есть.
    if s.load1 is not None and s.cores and s.load1 > s.cores * 1.5:
        held = overload_since_sec
        if held is None or held >= OVERLOAD_GRACE_SEC:
            since = f", держится {held/60:.0f} мин" if held else ""
            out.append(Anomaly("OVERLOAD", h, "warn",
                               f"загрузка {s.load1:.0f} при {s.cores} ядрах{since}"))

    # CACHE DEBRIS: a .tmp that outlived its writer means a process died
    # mid-write. Harmless individually, but it is the cheapest early sign
    # that something is being killed repeatedly - and the files accumulate
    # on the same volume the DISK_LOW rule watches.
    if s.cache_tmp >= 5:
        out.append(Anomaly("CACHE_DEBRIS", h, "warn",
                           f"осиротевших .tmp в кэше: {s.cache_tmp} - "
                           f"кто-то падает на записи (cache_gc --tmp --apply)"))

    # ГРАЦИОННЫЙ ПЕРИОД (2026-08-07). Формально недогруз начинается в тот же
    # миг, что и кампания: воркеры поднимаются секунд 60-90, а между волнами
    # ферма честно пустеет на минуту-другую. Тревога на каждый такой провал
    # приучает не читать монитор - за ночь 07.08 UNDERLOAD снимался сам семь
    # раз подряд. Комментарий в scripts/fleet.py уже говорил "мгновенный
    # провал между стадиями - не инцидент, 15 минут - да", но само сообщение
    # всё равно выпускалось с первого опроса; теперь код делает то, во что
    # верит.
    #
    # idle_since_sec=None означает "вызывающий не ведёт историю" (разовый
    # fleet.py status) - там глушить нечем и нельзя: единственный снимок
    # обязан показать недогруз как есть.
    # ЕСТЬ ЛИ ВООБЩЕ РАБОТА. queue_depth считает КАМПАНИИ в менеджерской
    # очереди, а не задания: одна кампания висит в "running" всю свою жизнь,
    # поэтому queue_depth > 0 держится постоянно - даже когда её пакету
    # давно нечего раздавать. 08.08.2026 монитор кричал «в очереди 1,
    # воркеров 4 из 5», а раннер в тот же момент писал у себя
    # "allowance: 5 (active 0, queued 0)": работы ноль, недогруза нет.
    #
    # Грация это лечила таймером - то есть маскировала, ошибаясь ровно
    # столько же, только реже. Спрашиваем у того, кто раздаёт задания.
    _allowance, _left = s.runner_says
    work_left = _left is None or _left > 0
    ceiling = cap.target if _allowance is None else min(cap.target, _allowance)
    if is_underloaded(s, cap, queue_depth):
        idle = idle_since_sec
        if idle is None or idle >= UNDERLOAD_GRACE_SEC:
            # Эскалация ОТНОСИТЕЛЬНО грации, а не числом. Здесь стояло 900 -
            # ровно утроенная тогдашняя грация в 300 с. Когда 08.08.2026
            # грацию подняли до 900, порог не поехал за ней, и ЛЮБОЙ недогруз
            # сверх грации стал сразу тревогой вместо предупреждения: две
            # константы, обязанные двигаться вместе, разъехались. Тот же
            # класс, что утренние потолки воркеров в трёх местах.
            sev = "alarm" if (idle or 0) > UNDERLOAD_GRACE_SEC * 3 else "warn"
            held = f", держится {idle/60:.0f} мин" if idle else ""
            src = (f"упор в {cap.limited_by}: {cap.detail}" if _allowance is None
                   else f"квота раннера {_allowance}, ждёт заданий {_left}")
            out.append(Anomaly("UNDERLOAD", h, sev,
                               f"в очереди {queue_depth}, воркеров {s.workers} из "
                               f"{ceiling} ({src}){held}"))

    if queue_depth > 0 and work_left and s.workers == 0 and cap.target == 0:
        out.append(Anomaly("QUEUE_STALL", h, "alarm",
                           f"очередь {queue_depth}, но ёмкость 0 - "
                           f"упор в {cap.limited_by}: {cap.detail}"))

    return out
