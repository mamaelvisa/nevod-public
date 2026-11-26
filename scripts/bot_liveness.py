# -*- coding: utf-8 -*-
"""Жив ли КАЖДЫЙ бот: по последней сделке и по своему процессу, а не по каналу.

ЗАЧЕМ, ЦЕНОЙ В ДЕСЯТЬ ТЫСЯЧ (T-277). 06.08.2026 живой бот XAUUSD умер от дефекта кода,
его корзина осталась без управления и была снесена стоп-аутом: реализовано -9 865.25.
Заметили это 13.09, через 38 суток. Всё это время терминал был жив, канал отвечал, а
сторож смотрел именно на канал. Второй бот (FAM_ALFA_AUDNZD) простоял 17 суток, тоже
незамеченным - и он даже не падал, его остановили штатно и забыли.

ЧТО ЗДЕСЬ СУДИТСЯ, и почему именно это:
* ПРОЦЕСС НА КАЖДЫЙ КОНФИГ. Пять конфигов из пятнадцати не запускались никогда - у них
  нет ни одной сделки в журнале. Сторож, считающий боты по терминалу, видел бы «канал
  жив» и молчал.
* ПОСЛЕДНЯЯ СДЕЛКА, а не пульс лога. Бот может писать heartbeat и не торговать: именно
  так выглядел замороженный XAUUSD последние часы перед смертью.
* ТОРГОВЫЕ ДНИ, а не календарные. Тревога в воскресенье на боте, у которого последняя
  сделка в пятницу, - ложная, а ложная тревога учит не верить сторожу. Отсюда порог
  считается в буднях: пятница -> воскресенье это ноль торговых дней.
* СНЯТЫЕ С ДЕЖУРСТВА не тревога. Метка вывода - файл retired.flag в каталоге состояния.
  ИМЕННО retired.flag, а НЕ stop.flag: последний ОДНОРАЗОВЫЙ, бот удаляет его, отработав
  (проверено 13.09 на золоте - поставил флаг, бот погасился и флаг убрал), и как метка
  вывода он поэтому не работает вовсе.
* ПОСАДКА (06.10) - не простой: бот с open_first_order=false на обеих сторонах доводит открытые циклы и новых не начинает (T-473, T-474). Когда последний закрыт и книга ПРОЧИТАНА,
  свежа и пуста, он молчит ожидаемо, и вердикт ПОСАДКА тихий (сторож его не озвучивает); бот с позициями на посадке судится как любой живой.
* МАГИЯ, ЗАНЯТАЯ ДВАЖДЫ, - отдельный вердикт, а не догадка. 13.09 нашлось: 771002 стоит
  и у live_alfa, и у live_demo_xau, из-за чего золото "унаследовало" чужую свежую сделку
  и выглядело живым. Сторож, который в таком случае гадает, хуже молчащего.

Связь конфига со сделками идёт по МАГИИ, а не по имени: имена в журнале (FAM_ALFA_EURCAD)
и имена файлов (live_family_alfa_eurcad.json) сходятся не всегда, а магия уникальна.

    python -X utf8 scripts/bot_liveness.py
    python -X utf8 scripts/bot_liveness.py --json
    python -X utf8 scripts/bot_liveness.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Прибор зовёт powershell, а его запускают из-под pythonw.exe (у виджета и у ассистента именно так):
# консольный потомок процесса БЕЗ консоли получает от Windows своё видимое окно. Замер 25.10:
# два окна powershell за девять минут от `bot_liveness.py --json`. Приём проекта (winquiet.py)
# закрывает это на весь процесс и ничего не делает, когда консоль есть.
import winquiet  # noqa: E402,F401

CONFIG_GLOB = r"<MT5_LIVE_HOME>\live_*.json"
FILLS_GLOB = os.path.join(ROOT, "data", "live_fills", "*", "fills.jsonl")
STATE_GLOB = os.path.join(os.path.dirname(CONFIG_GLOB), "bot_state_*")
#: столько ТОРГОВЫХ дней без сделки - и это тревога
SILENT_TRADING_DAYS = 3


def trading_days_between(a: dt.datetime, b: dt.datetime) -> int:
    """Будни между двумя моментами. Выходные не считаются простоем бота."""
    if b <= a:
        return 0
    days, cur = 0, a.date() + dt.timedelta(days=1)
    while cur <= b.date():
        if cur.weekday() < 5:
            days += 1
        cur += dt.timedelta(days=1)
    return days


def last_fills_by_magic(paths: list) -> dict:
    """{магия: (время последней сделки, символ, имя бота)} по журналам сделок."""
    out = {}
    for p in paths:
        try:
            fh = io.open(p, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                m = d.get("magic")
                ts = d.get("result_ts") or d.get("intent_ts")
                if m is None or ts is None:
                    continue
                try:
                    when = dt.datetime.fromtimestamp(float(ts))
                except (TypeError, ValueError, OSError):
                    continue
                cur = out.get(m)
                if cur is None or when > cur[0]:
                    out[m] = (when, d.get("symbol"), d.get("bot"))
    return out


#: {путь терминала: {(магия, символ): (позиций, отложенных)}} - спрашивается один раз за опрос
_BOOK_CACHE = {}


def _term_key(path) -> str:
    """Key of a terminal in the per-terminal books: the same exe written two ways is one terminal."""
    return os.path.normcase(os.path.abspath(str(path)))


def _terminal_running(path: str) -> list:
    """PID-ы процессов, чей образ - ровно этот терминал. Не смогли узнать - пусто,
    то есть "не запущен": лучше прочитать книгу из файла состояния, чем запустить
    чужой терминал (T-459)."""
    try:
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from python_bridge.live.terminal import terminal_pids
        return terminal_pids(path)
    except Exception:                                          # noqa: BLE001
        return []


def terminal_books(paths, _cache=_BOOK_CACHE, is_running=None) -> dict:
    """Открытые позиции у самих терминалов: {путь терминала: {(магия, символ): (позиций, отложенных)}}.

    КНИГА НА КАЖДЫЙ ТЕРМИНАЛ, А НЕ ОБЩАЯ (T-503 item 2, rv-drivers-1 r3). Общая книга была объединением только
    ОТВЕТИВШИХ терминалов: бот, чей СОБСТВЕННЫЙ терминал не запущен (то самое событие, что обычно и убивает бота),
    получал "терминал ответил, такой магии нет" = 0 позиций, и мёртвый бот с тремя открытыми позициями читался
    НЕ ЗАПУСКАЛСЯ вместо БРОШЕНА. В результате есть только ответившие терминалы; нет ключа - терминал молчал.

    ИСТОЧНИК ИСТИНЫ - ТЕРМИНАЛ, А НЕ ФАЙЛ СОСТОЯНИЯ (14.09, поймано дважды за вечер и
    в обе стороны). Снимок состояния врёт, когда бот мёртв: bot_state_robo_eurcad нёс
    пустую книгу при ДВУХ живых позициях магии 771010 в терминале - сторож объявил его
    мусором; а после того как оператор закрыл позиции руками, тот же снимок продолжал
    показывать их открытыми, и сторож держал тревогу по закрытой корзине. Файл остаётся
    ЗАПАСНЫМ источником: терминал может быть не запущен, и это не авария сторожа.

    Возвращается {} при любой неудаче - тогда вызывающий читает состояние."""
    key = tuple(sorted(set(paths)))
    if key in _cache:
        return _cache[key]
    out = {}
    try:
        import MetaTrader5 as mt5
    except Exception:
        _cache[key] = out
        return out
    is_running = is_running or _terminal_running
    for path in key:
        if not path or not os.path.exists(path):
            continue
        # НЕЗАПУЩЕННЫЙ ТЕРМИНАЛ НЕ ТРОГАЕМ (T-459, 24.09). mt5.initialize(path) по пути
        # незапущенного терминала его ЗАПУСКАЕТ - так после перезагрузки обход здоровья
        # дважды сам поднял <MT5_CENT_HOME>, реальный центовый счёт, и тот вошёл в счёт по
        # сохранённому паролю. Сторож ботов нарочно так не делает (live_watchdog.py,
        # link_sweep); здесь та же защита. Книга такого терминала берётся из файла
        # состояния - это и есть запасной источник, описанный выше.
        if not is_running(path):
            continue
        try:
            if not mt5.initialize(path):
                continue
            book = out.setdefault(_term_key(path), {})
            # КЛЮЧ - ПАРА МАГИЯ И СИМВОЛ (14.09). По одной магии книгу приписывать
            # нельзя: 771002 стоит и у live_alfa (EURUSDrfd), и у снятого золота
            # (XAUUSD), и восемь позиций Альфы немедленно приписались золоту. Позиции
            # в терминале про retired.flag не знают, поэтому различает их символ.
            for x in (mt5.positions_get() or []):
                a = book.setdefault((int(x.magic), str(x.symbol)), [0, 0])
                a[0] += 1
            for x in (mt5.orders_get() or []):
                a = book.setdefault((int(x.magic), str(x.symbol)), [0, 0])
                a[1] += 1
        except Exception:
            out.pop(_term_key(path), None)                     # a half-read book is not an answer
            continue
        finally:
            try:
                mt5.shutdown()
            except Exception:
                pass
    out = dict((t, dict((k, (v[0], v[1])) for k, v in b.items())) for t, b in out.items())
    _cache[key] = out
    return out


def _is_per_terminal(books) -> bool:
    return bool(books) and all(isinstance(k, str) for k in books)


def book_for(books, magic, symbol=None, absent=(0, 0)):
    """(позиций, отложенных) по паре магия-символ; по одной магии - только если она
    в книге ОДНА. Иначе вернуть None: гадать, чья позиция, сторож не будет.
    `absent` - ответ, когда книга есть, а магии в ней нет: (0, 0) только если это книга
    СВОЕГО терминала бота; про книгу чужих терминалов вызывающий передаёт None."""
    if not books or magic is None:
        return None
    if symbol:
        v = books.get((int(magic), str(symbol)))
        if v is not None:
            return v
    same = [k for k in books if k[0] == int(magic)]
    if symbol and same:
        return None                  # символ задан, но не сошёлся - это чужие позиции
    if len(same) == 1:
        return books[same[0]]
    if len(same) > 1:
        return None                  # одна магия на нескольких символах - не приписываем
    return absent                    # терминал ответил, такой магии в нём нет


def _own_book(books, magic, symbol, terminal):
    """The live answer for ONE bot from `books`: per-terminal books answer only through this bot's own terminal (did it
    not answer, or is the terminal unknown - None, and the snapshot decides); a flat book (one terminal's answer, the
    old shape the self-test uses) answers as before."""
    if not _is_per_terminal(books):
        return book_for(books, magic, symbol)
    if not terminal:
        merged = {}
        for b in books.values():
            for k, v in b.items():
                p = merged.get(k, (0, 0))
                merged[k] = (p[0] + v[0], p[1] + v[1])
        return book_for(merged, magic, symbol, absent=None)   # unknown terminal: absence proves nothing
    own = books.get(_term_key(terminal))
    if own is None:
        return None                                            # THIS bot's terminal did not answer
    if not own:
        return (0, 0) if magic is not None else None           # it answered and it is flat
    return book_for(own, magic, symbol)


def open_book(state_dir: str, now=None, books=None, magic=None, symbol=None, terminal=None) -> dict:
    """Открытые позиции бота из history.json его состояния: {поз, отложенных, часов}.

    ИСТОЧНИК ВЫБРАН ТАК: history.json несёт book.positions/book.pendings и dumped_at,
    то есть и саму экспозицию, и её свежесть. Возраст нужен обязательно - две позиции в
    свежем состоянии это работающая сетка, те же две в состоянии двухнедельной давности
    это брошенные деньги."""
    # ТЕРМИНАЛ ПЕРЕД ФАЙЛОМ: живая книга бьёт снимок, каким бы свежим он ни выглядел
    got = _own_book(books, magic, symbol, terminal)
    if got is not None:
        return {"positions": got[0], "pendings": got[1], "age_h": 0.0, "magic": magic,
                "source": "терминалу"}
    if not state_dir:
        return {}
    h = os.path.join(state_dir, "history.json")
    try:
        with io.open(h, encoding="utf-8") as fh:
            j = json.load(fh)
    except (OSError, ValueError):
        return {}
    b = j.get("book") or {}
    ts = j.get("dumped_at")
    age = None
    if ts:
        try:
            age = ((now or dt.datetime.now())
                   - dt.datetime.fromtimestamp(float(ts))).total_seconds() / 3600.0
        except (TypeError, ValueError, OSError):
            age = None
    return {"positions": len(b.get("positions") or []),
            "pendings": len(b.get("pendings") or []),
            "age_h": age, "magic": j.get("magic"), "source": "снимку"}


def orphan_states(cfgs: list, pattern: str = STATE_GLOB, now=None, books=None) -> list:
    """Каталоги состояния, на которые не указывает НИ ОДИН конфиг.

    ЗАЧЕМ ОТДЕЛЬНОЙ ПРОВЕРКОЙ (14.09). Сторож обходит КОНФИГИ, поэтому состояние без
    конфига для него не существует вовсе - а деньги в нём настоящие. Так и лежало:
    bot_state_alfa_eurcad с двумя позициями, не обновлявшееся 445 часов, при живом
    конфиге alfa_eurcad, который смотрит совсем в другой каталог (..._t239). Ни одна
    проверка по конфигам этого увидеть не могла в принципе."""
    known = set()
    for c in cfgs:
        sd = c.get("state_dir") or ""
        if sd:
            known.add(os.path.normcase(os.path.abspath(sd)))
    out = []
    for d in sorted(glob.glob(pattern)):
        if os.path.normcase(os.path.abspath(d)) in known:
            continue
        snap = open_book(d, now)                       # магия живёт в снимке
        bk = open_book(d, now, books, snap.get("magic")) if snap.get("magic") else snap
        bk.setdefault("magic", snap.get("magic"))
        out.append({"dir": d, "name": os.path.basename(d), "source": bk.get("source"),
                    "positions": bk.get("positions", 0),
                    "pendings": bk.get("pendings", 0),
                    "age_h": bk.get("age_h"), "magic": bk.get("magic")})
    return out


def is_retired(cfg: dict) -> bool:
    """Снят ли бот с дежурства. Метка - retired.flag в каталоге состояния."""
    st = cfg.get("state_dir") or ""
    return bool(st) and os.path.exists(os.path.join(st, "retired.flag"))


#: a book snapshot older than this proves nothing about what the bot holds now
LANDING_BOOK_MAX_AGE_H = 1.0


def on_landing(cfg: dict) -> bool:
    """Бот на ПОСАДКЕ: обе стороны с open_first_order=False. Он доводит открытые циклы и новых не начинает (мягкий вывод T-473, посадка T-474 по слову оператора 27.09)."""
    sb, ss = cfg.get("settings_buy") or {}, cfg.get("settings_sell") or {}
    return sb.get("open_first_order") is False and ss.get("open_first_order") is False


def book_proven_empty(bk: dict) -> bool:
    """Книга ПРОЧИТАНА (терминал или свежий снимок) и в ней ни позиций, ни отложенных. Нечитаемая или старая книга ничего не доказывает."""
    age = bk.get("age_h")
    return bk.get("positions") == 0 and not bk.get("pendings") and age is not None and age < LANDING_BOOK_MAX_AGE_H


def contested(cfgs: list) -> set:
    """Магии, на которые претендует БОЛЬШЕ ОДНОГО ДЕЙСТВУЮЩЕГО бота.

    СНЯТЫЙ НЕ ПРЕТЕНДУЕТ (14.09). Задвоение считалось по всем конфигам подряд, и
    выведенное золото продолжало отравлять живого демона Альфы: 771002 стоит у обоих,
    сторож отказывался привязывать сделки и держал тревогу, хотя выбирать было не из
    чего - второй носитель магии снят с дежурства ещё 13.09. Тревога, которую нельзя
    снять никаким действием, учит глушить сторожа, а это ровно то, чего он существует
    не допустить. Менять магию живому боту нельзя: она зашита в уже открытые ордера, и
    бот со сменённой магией перестанет видеть собственные позиции."""
    seen = {}
    for c in cfgs:
        if is_retired(c):
            continue
        seen.setdefault(c.get("magic"), []).append(c.get("name"))
    return {m for m, names in seen.items() if len(names) > 1}


#: список воскрешения после блэкаута: его читает scripts/live_recovery.ps1
AUTOSTART = r"<MT5_LIVE_HOME>\autostart.json"


def autostart_map(path: str = AUTOSTART) -> dict:
    """{имя файла конфига в нижнем регистре: воскрешать ли}. Пусто - файла нет."""
    try:
        with io.open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for b in data.get("bots") or []:
        cfg = str(b.get("config") or "")
        if not cfg:
            continue
        out[os.path.basename(cfg).lower()] = bool(b.get("enabled", True))
    return out


def unresurrectable(cfgs: list, running, autostart: dict) -> list:
    """Боты, которые ЖИВЫ СЕЙЧАС, но после блэкаута не поднимутся.

    ЗАЧЕМ (T-277, 15.09.2026). Сторож отвечал на вопрос "бот жив?" и на нём
    останавливался. Но живой бот, которого нет в списке воскрешения, жив ровно до
    ближайшего перебоя питания - и исчезнет молча, потому что тревога сработает лишь
    через три ТОРГОВЫХ дня молчания, когда корзина уже стоит без присмотра. Найдено
    замером: live_family_alfa_audnzd торговал в 06:01, а в autostart.json у него
    enabled=false; командная строка выдала происхождение - его подняли руками
    (прямые слэши и -u вместо формы, которую пишет live_recovery.ps1).

    ПУСТАЯ КАРТА - НЕ ПОВОД ТРЕВОЖИТЬ: файла списка может не быть на этой машине,
    и тогда сторож молчит, а не объявляет все боты обречёнными.
    """
    if not autostart:
        return []
    out = []
    for c in cfgs:
        name = c["name"]
        if name not in (running or ()):
            continue
        if is_retired(c):
            continue
        src = os.path.basename(str(c.get("path") or c.get("config") or name)).lower()
        if not src.endswith(".json"):
            src += ".json"
        if autostart.get(src, False) is False:
            out.append({"bot": name, "verdict": "НЕ ВОСКРЕСНЕТ",
                        "why": "торгует, но в autostart.json %s"
                               % ("enabled=false" if src in autostart
                                  else "его вовсе нет - поднят руками")})
    return sorted(out, key=lambda x: x["bot"])


def judge(cfg: dict, running: set, fills: dict, now: dt.datetime,
          limit: int = SILENT_TRADING_DAYS, ambiguous=(), books=None, paused_dirs=()) -> dict:
    """Вердикт по ОДНОМУ конфигу. Чистая функция - её и проверяем без машины."""
    name = cfg["name"]
    magic = cfg.get("magic")
    state = cfg.get("state_dir") or ""
    # ПЛАНОВАЯ ПАУЗА - НЕ БРОШЕННАЯ ЭКСПОЗИЦИЯ (28.09): бота остановил scripts/live_pause.py под правку кода,
    # и пока запись паузы жива, он поднимется её же возобновлением. Окно правки движка дало 41 тревогу ассистенту.
    if state and os.path.normcase(os.path.abspath(state)) in (paused_dirs or ()):
        return {"bot": name, "verdict": "ПАУЗА",
                "why": "плановая пауза scripts/live_pause.py - поднимется её возобновлением"}
    # БРОШЕННАЯ ЭКСПОЗИЦИЯ ВПЕРЕДИ ВСЕГО, И СНЯТИЯ ТОЖЕ (14.09). Мёртвый бот с
    # открытыми позициями - это не простой, а неуправляемые деньги; а retired.flag,
    # поставленный поверх открытой корзины, ГЛУШИТ тревогу ровно там, где она нужнее
    # всего. Поэтому позиции спрашиваются до вердикта о снятии, а не после.
    bk = open_book(state, now, books, magic, cfg.get("symbol"), cfg.get("terminal_path"))
    idle = name not in (running or ())
    if idle and bk.get("positions"):
        age = bk.get("age_h")
        return {"bot": name, "verdict": "БРОШЕНА",
                "why": "процесса нет, а по %s %d позиц. и %d отлож. - неуправляемая "
                       "экспозиция%s" % (bk.get("source", "снимку"), bk["positions"],
                                         bk.get("pendings", 0),
                                         "" if age is None or bk.get("source") == "терминалу"
                                         else " (снимок от %.0f ч назад)" % age),
                "positions": bk["positions"], "pendings": bk.get("pendings", 0)}
    if is_retired(cfg):
        return {"bot": name, "verdict": "СНЯТ", "why": "retired.flag - выведен осознанно"}
    if magic in (ambiguous or ()):
        return {"bot": name, "verdict": "МАГИЯ ДВАЖДЫ",
                "why": "магия %s стоит не у одного конфига - привязать сделки к боту "
                       "нельзя, и гадать сторож не будет" % magic}
    seen = fills.get(magic)
    # ПОСАДКА - НЕ МОЛЧАНИЕ (06.10). Оператор 27.09 посадил боты AUDCAD, EURUSD и AUDNZD (open_first_order=false на обеих сторонах): они доводят открытые циклы и новых не
    # начинают. Закрыв последний, такой бот честно молчит, а сторож объявлял МОЛЧИТ каждый обход (105 строк за неделю на одном боте, голос каждые шесть часов).
    # Условие строгое, чтобы не прикрыть настоящий простой: живой процесс, обе стороны запрещены, книга ПРОЧИТАНА, свежа и пуста. Бот с позициями судится как любой живой.
    if on_landing(cfg) and name in (running or ()) and book_proven_empty(bk):
        return {"bot": name, "verdict": "ПОСАДКА",
                "why": "новые циклы запрещены (open_first_order=false на обеих сторонах), позиций и отложенных нет - молчание ожидаемо; последняя сделка %s; "
                       "снять осознанно: retired.flag в каталоге состояния" % (seen[0].strftime("%d.%m %H:%M") if seen else "не было")}
    age_h = running.get(name) if isinstance(running, dict) else None
    # ТОЛЬКО ЧТО ПОДНЯТЫЙ БОТ НЕ МОЖЕТ БЫЛ УСПЕТЬ СТОРГОВАТЬ, И ЭТО НЕ МОЛЧАНИЕ.
    # 13.09: FAM_ALFA_AUDNZD подняли в 09:37, рынок закрыт (воскресенье), а сторож
    # объявил "молчит 11 торговых дней" - формально верно, по сути ложь. Ложная
    # тревога учит глушить сторожа, и в тот же день это уже случилось с терминалом.
    # ...НО БОТ, УЖЕ СТОРГОВАВШИЙ ПОСЛЕ ПОДЪЁМА, - НЕ "ПОДНЯТ" (T-484 п.1, триаж ассистента 28.09 10:50): строка
    # "сторговать ещё не мог; последняя сделка 28.09 09:39" девятнадцать часов противоречила сама себе. Сделка
    # позже старта процесса - это ответ на вопрос, и дальше бот судится как любой живой.
    traded_since_start = (age_h is not None and seen is not None
                          and seen[0] >= now - dt.timedelta(hours=age_h))
    if age_h is not None and age_h < 24.0 and not traded_since_start:
        return {"bot": name, "verdict": "ПОДНЯТ",
                "why": "процесс живёт %.1f ч - сторговать ещё не мог; "
                       "последняя сделка %s" % (age_h,
                       seen[0].strftime("%d.%m %H:%M") if seen else "не было")}
    if name not in running:
        if seen is None:
            return {"bot": name, "verdict": "НЕ ЗАПУСКАЛСЯ",
                    "why": "процесса нет и ни одной сделки в журнале"}
        d = trading_days_between(seen[0], now)
        return {"bot": name, "verdict": "УПАЛ",
                "why": "процесса нет; последняя сделка %s, торговых дней назад %d"
                       % (seen[0].strftime("%d.%m %H:%M"), d),
                "last": seen[0].isoformat(timespec="seconds"), "days": d}
    if seen is None:
        return {"bot": name, "verdict": "МОЛЧИТ",
                "why": "процесс жив, но сделок нет ни одной"}
    d = trading_days_between(seen[0], now)
    if d > limit:
        return {"bot": name, "verdict": "МОЛЧИТ",
                "why": "процесс жив, последняя сделка %s, торговых дней назад %d"
                       % (seen[0].strftime("%d.%m %H:%M"), d),
                "last": seen[0].isoformat(timespec="seconds"), "days": d}
    return {"bot": name, "verdict": "OK",
            "why": "последняя сделка %s, торговых дней назад %d"
                   % (seen[0].strftime("%d.%m %H:%M"), d),
            "last": seen[0].isoformat(timespec="seconds"), "days": d}


def running_configs() -> dict:
    """{имя конфига: возраст процесса в часах} - живой процесс БОТА, а не терминала."""
    out = {}
    try:
        import subprocess
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
              "ForEach-Object { ((New-TimeSpan -Start $_.CreationDate -End (Get-Date))"
              ".TotalHours).ToString('F2') + ' ' + $_.CommandLine }")
        txt = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=120,
                             encoding="utf-8", errors="replace").stdout or ""
    except Exception:                                          # noqa: BLE001
        return out
    for line in txt.splitlines():
        if "live_bot_demo" not in line:
            continue
        parts = line.replace("\\", "/").split()
        age = 1e9
        try:
            age = float(parts[0].replace(",", "."))
        except (IndexError, ValueError):
            pass
        for tok in parts:
            if tok.endswith(".json"):
                out[os.path.basename(tok)[:-5]] = age
    return out


def load_configs(pattern: str = CONFIG_GLOB) -> list:
    out = []
    for p in sorted(glob.glob(pattern)):
        try:
            d = json.loads(io.open(p, encoding="utf-8").read())
        except (OSError, ValueError):
            continue
        d["name"] = os.path.basename(p)[:-5]
        out.append(d)
    return out


def self_test() -> int:
    now = dt.datetime(2026, 9, 13, 12, 0)          # воскресенье
    fri = dt.datetime(2026, 9, 11, 17, 0)          # пятница
    # ВЫХОДНЫЕ НЕ ПРОСТОЙ: пятница -> воскресенье это ноль торговых дней
    assert trading_days_between(fri, now) == 0, trading_days_between(fri, now)
    # а неделя назад - уже пять
    # 04.09 пятница: считаются 07-11 (пн-пт), выходные по краям не в счёт
    assert trading_days_between(dt.datetime(2026, 9, 4, 17, 0), now) == 5
    # СВЕЖЕПОДНЯТЫЙ - НЕ ТРЕВОГА, даже если последняя сделка давняя
    fresh = judge({"name": "f", "magic": 2, "state_dir": ""}, {"f": 2.0},
                  {2: (dt.datetime(2026, 8, 27, 0, 31), "AUDNZD", "F")}, now)
    assert fresh["verdict"] == "ПОДНЯТ", fresh
    # плановая пауза (live_pause) - не БРОШЕНА, даже без процесса
    pz = judge({"name": "p", "magic": 3, "state_dir": r"<MT5_LIVE_HOME>\bot_state_p"}, set(), {}, now,
               paused_dirs={os.path.normcase(os.path.abspath(r"<MT5_LIVE_HOME>\bot_state_p"))})
    assert pz["verdict"] == "ПАУЗА", pz
    # ...а свежеподнятый, уже сторговавший после старта, судится как живой (T-484 п.1)
    traded = judge({"name": "f", "magic": 2, "state_dir": ""}, {"f": 2.0},
                   {2: (now - dt.timedelta(hours=1), "AUDNZD", "F")}, now)
    assert traded["verdict"] == "OK", traded
    cfgs = [{"name": "a", "magic": 1, "state_dir": ""},
            {"name": "b", "magic": 2, "state_dir": ""},
            {"name": "c", "magic": 3, "state_dir": ""},
            {"name": "d", "magic": 4, "state_dir": ""}]
    fills = {1: (fri, "EURUSD", "A"),
             2: (dt.datetime(2026, 8, 6, 2, 0), "XAUUSD", "B")}
    running = {"a": 500.0, "c": 500.0}
    v = {c["name"]: judge(c, running, fills, now) for c in cfgs}
    # ЖИВОЙ И ТОРГОВАВШИЙ В ПЯТНИЦУ - НЕ ТРЕВОГА В ВОСКРЕСЕНЬЕ
    assert v["a"]["verdict"] == "OK", v["a"]
    # НЕТ ПРОЦЕССА, НО СДЕЛКИ БЫЛИ - именно так умер XAUUSD
    assert v["b"]["verdict"] == "УПАЛ" and v["b"]["days"] > 20, v["b"]
    # ЖИВ, НО НИ ОДНОЙ СДЕЛКИ
    assert v["c"]["verdict"] == "МОЛЧИТ", v["c"]
    # НИ ПРОЦЕССА, НИ СДЕЛОК - пять таких конфигов и лежало
    assert v["d"]["verdict"] == "НЕ ЗАПУСКАЛСЯ", v["d"]
    # СНЯТЫЙ С ДЕЖУРСТВА НЕ ТРЕВОГА - и метка именно retired.flag
    import tempfile
    st = tempfile.mkdtemp()
    io.open(os.path.join(st, "retired.flag"), "w").close()
    off = judge({"name": "x", "magic": 9, "state_dir": st}, set(), {}, now)
    assert off["verdict"] == "СНЯТ", off
    # ОДНОРАЗОВЫЙ stop.flag меткой вывода НЕ считается: бот его сам удаляет
    st2 = tempfile.mkdtemp()
    io.open(os.path.join(st2, "stop.flag"), "w").close()
    assert judge({"name": "y", "magic": 8, "state_dir": st2}, set(), {}, now
                 )["verdict"] == "НЕ ЗАПУСКАЛСЯ"
    # МАГИЯ ДВАЖДЫ: сторож отказывается привязывать, а не выбирает наугад
    dup = judge({"name": "z", "magic": 1, "state_dir": ""}, {"z": 500.0}, fills, now,
                ambiguous={1})
    assert dup["verdict"] == "МАГИЯ ДВАЖДЫ", dup
    # СНЯТЫЙ НЕ СОЗДАЁТ ЗАДВОЕНИЯ (14.09): 771002 у живого live_alfa и у выведенного
    # золота - претендент один, и тревога по живому была неснимаемой
    live = {"name": "alfa", "magic": 771002, "state_dir": ""}
    gold = {"name": "xau", "magic": 771002, "state_dir": st}      # st несёт retired.flag
    assert contested([live, gold]) == set(), contested([live, gold])
    # ДВА ДЕЙСТВУЮЩИХ - задвоение остаётся, поблажки нет
    assert contested([live, dict(gold, state_dir="")]) == {771002}
    # и вердикт по живому обязан стать обычным, а не тревогой
    ok = judge(live, {"alfa": 500.0}, {771002: (now, "EURUSDrfd", "alfa")}, now,
               ambiguous=contested([live, gold]))
    assert ok["verdict"] == "OK", ok
    # БРОШЕННАЯ ЭКСПОЗИЦИЯ БЬЁТ ДАЖЕ СНЯТИЕ (14.09): retired.flag поверх открытой
    # корзины глушит тревогу ровно там, где она нужнее всего
    st3 = tempfile.mkdtemp()
    io.open(os.path.join(st3, "retired.flag"), "w").close()
    io.open(os.path.join(st3, "history.json"), "w", encoding="utf-8").write(
        json.dumps({"magic": 7, "dumped_at": 1.0,
                    "book": {"positions": [{"t": 1}, {"t": 2}], "pendings": []}}))
    ab = judge({"name": "q", "magic": 7, "state_dir": st3}, set(), {}, now)
    assert ab["verdict"] == "БРОШЕНА" and ab["positions"] == 2, ab
    # ПУСТАЯ КНИГА СНЯТОГО - по-прежнему просто снятие
    io.open(os.path.join(st3, "history.json"), "w", encoding="utf-8").write(
        json.dumps({"magic": 7, "dumped_at": 1.0, "book": {"positions": [], "pendings": []}}))
    assert judge({"name": "q", "magic": 7, "state_dir": st3}, set(), {}, now
                 )["verdict"] == "СНЯТ"
    # ЖИВОЙ БОТ С ПОЗИЦИЯМИ - это работа, а не тревога (и метки вывода на нём нет)
    os.remove(os.path.join(st3, "retired.flag"))
    io.open(os.path.join(st3, "history.json"), "w", encoding="utf-8").write(
        json.dumps({"magic": 7, "dumped_at": 1.0,
                    "book": {"positions": [{"t": 1}], "pendings": []}}))
    assert judge({"name": "q", "magic": 7, "state_dir": st3}, {"q": 500.0},
                 {7: (now, "X", "q")}, now)["verdict"] == "OK"
    # СОСТОЯНИЕ БЕЗ КОНФИГА НАХОДИТСЯ (иначе его не видит ни одна проверка)
    base = tempfile.mkdtemp()
    keep, lost = os.path.join(base, "bot_state_keep"), os.path.join(base, "bot_state_lost")
    os.makedirs(keep), os.makedirs(lost)
    io.open(os.path.join(lost, "history.json"), "w", encoding="utf-8").write(
        json.dumps({"magic": 771020, "dumped_at": 1.0,
                    "book": {"positions": [{"t": 1}, {"t": 2}], "pendings": []}}))
    orp = orphan_states([{"name": "k", "magic": 1, "state_dir": keep}],
                        os.path.join(base, "bot_state_*"))
    assert len(orp) == 1 and orp[0]["name"] == "bot_state_lost", orp
    assert orp[0]["positions"] == 2 and orp[0]["magic"] == 771020, orp
    # ТЕРМИНАЛ БЬЁТ СНИМОК, И В ОБЕ СТОРОНЫ (14.09, оба случая настоящие).
    # 1) снимок пуст, а в терминале позиции живы - так bot_state_robo_eurcad с двумя
    #    позициями магии 771010 был объявлен мусором;
    io.open(os.path.join(st3, "history.json"), "w", encoding="utf-8").write(
        json.dumps({"magic": 771010, "dumped_at": 1.0,
                    "book": {"positions": [], "pendings": []}}))
    live = judge({"name": "r", "magic": 771010, "state_dir": st3, "symbol": "EURCAD"},
                 set(), {}, now, books={(771010, "EURCAD"): (2, 0)})
    assert live["verdict"] == "БРОШЕНА" and live["positions"] == 2, live
    # 2) снимок полон, а оператор уже закрыл руками - тревога по закрытой корзине
    io.open(os.path.join(st3, "history.json"), "w", encoding="utf-8").write(
        json.dumps({"magic": 771010, "dumped_at": 1.0,
                    "book": {"positions": [{"t": 1}, {"t": 2}], "pendings": []}}))
    shut = judge({"name": "r", "magic": 771010, "state_dir": st3, "symbol": "EURCAD"},
                 set(), {}, now, books={(771011, "AUDNZD"): (1, 0)})
    assert shut["verdict"] != "БРОШЕНА", shut
    # 3) терминал не ответил вовсе - читается снимок, и это НЕ авария
    back = judge({"name": "r", "magic": 771010, "state_dir": st3, "symbol": "EURCAD"},
                 set(), {}, now, books={})
    assert back["verdict"] == "БРОШЕНА" and back["positions"] == 2, back
    # 4) ОДНА МАГИЯ НА ДВУХ СИМВОЛАХ: позиции не приписываются никому (14.09 - 771002
    #    стоит у live_alfa на EURUSDrfd и у снятого золота на XAUUSD, и восемь позиций
    #    Альфы немедленно приписались золоту)
    two = {(771002, "EURUSDrfd"): (8, 0), (771002, "XAUUSD"): (0, 0)}
    assert book_for(two, 771002, "EURUSDrfd") == (8, 0)
    assert book_for(two, 771002, "XAUUSD") == (0, 0)
    assert book_for(two, 771002, None) is None, "без символа приписывать нельзя"
    # символ задан, но в книге его нет - это чужие позиции, а не свои
    assert book_for({(771002, "EURUSDrfd"): (8, 0)}, 771002, "XAUUSD") is None
    # 5) спросить терминалы можно откуда угодно: пустой список - пустая книга
    assert terminal_books([]) == {}
    # 5b) НЕЗАПУЩЕННЫЙ ТЕРМИНАЛ НЕ ЗАПУСКАЕТСЯ (T-459): initialize не зовётся вовсе
    class _NoTouch:
        def initialize(self, *a, **k):
            raise AssertionError("незапущенный терминал тронут - это его запуск")
        def shutdown(self):
            pass
    _saved = sys.modules.get("MetaTrader5")
    sys.modules["MetaTrader5"] = _NoTouch()
    try:
        got = terminal_books([sys.executable], _cache={}, is_running=lambda p: [])
        assert got == {}, got
    finally:
        if _saved is None:
            sys.modules.pop("MetaTrader5", None)
        else:
            sys.modules["MetaTrader5"] = _saved
    # ЖИВОЙ, НО НЕ В СПИСКЕ ВОСКРЕШЕНИЯ - тревога (15.09): бот жив ровно до
    # ближайшего перебоя питания, и исчезнет молча.
    live = {"name": "live_family_alfa_audnzd", "magic": 1, "state_dir": ""}
    ok_bot = {"name": "live_family_robo_eurusd", "magic": 2, "state_dir": ""}
    amap = {"live_family_alfa_audnzd.json": False, "live_family_robo_eurusd.json": True}
    bad = unresurrectable([live, ok_bot], {"live_family_alfa_audnzd": 9.0,
                                           "live_family_robo_eurusd": 9.0}, amap)
    assert [b["bot"] for b in bad] == ["live_family_alfa_audnzd"], bad
    assert "enabled=false" in bad[0]["why"], bad
    # ПОДНЯТЫЙ РУКАМИ, КОТОРОГО В СПИСКЕ ВОВСЕ НЕТ - та же тревога, другая причина
    hand = unresurrectable([{"name": "live_family_hand", "magic": 3, "state_dir": ""}],
                           {"live_family_hand": 1.0}, amap)
    assert hand and "поднят руками" in hand[0]["why"], hand
    # НЕ ЖИВОЙ не тревожит: его судят другие вердикты
    assert unresurrectable([live], {}, amap) == []
    # ПУСТАЯ КАРТА - НЕ ПОВОД ТРЕВОЖИТЬ: файла может не быть на этой машине
    assert unresurrectable([live], {"live_family_alfa_audnzd": 9.0}, {}) == []
    # СНЯТЫЙ С ДЕЖУРСТВА не обязан воскресать
    import tempfile as _tf
    _st = _tf.mkdtemp()
    io.open(os.path.join(_st, "retired.flag"), "w").close()
    ret = {"name": "live_family_alfa_audnzd", "magic": 1, "state_dir": _st}
    assert unresurrectable([ret], {"live_family_alfa_audnzd": 9.0}, amap) == []
    # ПОСАДКА (06.10): боты, которым оператор запретил новые циклы, закрыв последний, молчат ожидаемо - но только при ПРОЧИТАННОЙ, свежей и пустой книге
    land_dir = tempfile.mkdtemp()

    def book(positions=0, pendings=0, age_h=0.1):
        io.open(os.path.join(land_dir, "history.json"), "w", encoding="utf-8").write(json.dumps(
            {"magic": 5, "dumped_at": (now - dt.timedelta(hours=age_h)).timestamp(),
             "book": {"positions": [{"t": i} for i in range(positions)], "pendings": [{"t": i} for i in range(pendings)]}}))

    off = {"open_first_order": False}
    land = {"name": "l", "magic": 5, "state_dir": land_dir, "settings_buy": off, "settings_sell": off}
    old_fill = {5: (dt.datetime(2026, 9, 1, 10, 0), "AUDCAD", "L")}
    book()
    assert judge(land, {"l": 500.0}, old_fill, now)["verdict"] == "ПОСАДКА"            # пустая свежая книга, живой, давняя сделка: не МОЛЧИТ
    assert judge(land, {"l": 500.0}, {}, now)["verdict"] == "ПОСАДКА"                  # и без единой сделки в журнале
    assert judge(dict(land, settings_sell={"open_first_order": True}), {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"   # одна сторона торгует: это не посадка
    assert judge(dict(land, settings_buy={}), {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"                            # флага нет вовсе: не посадка
    assert judge({"name": "l", "magic": 5, "state_dir": land_dir}, {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"       # конфиг без настроек: не посадка
    book(positions=1)
    assert judge(land, {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"             # доводит позицию: судится как живой
    book(pendings=1)
    assert judge(land, {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"             # отложенный ордер - тоже книга не пуста
    book(age_h=5.0)
    assert judge(land, {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"             # старый снимок ничего не доказывает
    assert judge(dict(land, state_dir=""), {"l": 500.0}, old_fill, now)["verdict"] == "МОЛЧИТ"   # книга не прочитана: не доказано
    book()
    assert judge(land, set(), old_fill, now)["verdict"] == "УПАЛ"                      # процесса нет: посадка живого процесса не касается
    io.open(os.path.join(land_dir, "retired.flag"), "w").close()
    assert judge(land, {"l": 500.0}, old_fill, now)["verdict"] == "СНЯТ"               # осознанное снятие бьёт посадку
    os.remove(os.path.join(land_dir, "retired.flag"))
    book()
    assert judge(land, {"l": 500.0}, old_fill, now, ambiguous={5})["verdict"] == "МАГИЯ ДВАЖДЫ"   # задвоенную магию посадка не прячет
    assert book_proven_empty({"positions": 0, "pendings": 0, "age_h": 0.5}) is True
    assert book_proven_empty({"positions": 0, "pendings": 0, "age_h": None}) is False            # снимок без времени дампа свежим не считается
    assert book_proven_empty({}) is False                                                          # книга не прочитана
    print("самопроверка bot_liveness: OK")
    return 0


def passport_rows() -> list:
    """События паспортов В ТОЙ ЖЕ СВОДКЕ, а не в отчёте, который надо открыть руками.

    ПОЧЕМУ ЭТО ПУНКТ ЖИВОСТИ (T-277). Конфиг без паспорта - это бот, торгующий числами,
    которых никто не судил; 12.09 таких было двое, прибор их называл, и никто не смотрел.
    Отдельный отчёт, который надо вспомнить открыть, равен отсутствию отчёта."""
    try:
        import live_passport_watch as lpw
    except Exception as exc:                       # прибора нет - это не авария сторожа
        return [{"bot": "паспорта", "verdict": "НЕ СПРОШЕНЫ", "why": str(exc)[:80]}]
    out = []
    for b in lpw.bots():
        try:
            r = lpw.judge_bot(b)
        except Exception as exc:
            out.append({"bot": b.get("name") or "?", "verdict": "ПАСПОРТ?",
                        "why": str(exc)[:80]})
            continue
        if not r.get("ok"):
            out.append({"bot": r.get("name") or "?", "verdict": "БЕЗ ПАСПОРТА",
                        "why": "%s: %s" % (r.get("verdict"), r.get("why") or "")})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--configs", default=CONFIG_GLOB)
    ap.add_argument("--days", type=int, default=SILENT_TRADING_DAYS)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    now = dt.datetime.now()
    cfgs = load_configs(a.configs)
    fills = last_fills_by_magic(sorted(glob.glob(FILLS_GLOB)))
    running = running_configs()
    ambiguous = contested(cfgs)
    # ТЕРМИНАЛЫ СПРАШИВАЮТСЯ ТОЛЬКО У КОНФИГОВ ИЗ МАНИФЕСТА АВТОЗАПУСКА (T-459): глоб
    # <MT5_LIVE_HOME>\live_*.json ловит и центовые конфиги реального счёта, которых в
    # манифесте нет и которые запускаются только по слову оператора (T-246).
    amap = autostart_map()
    books = terminal_books([c.get("terminal_path") for c in cfgs
                            if c.get("terminal_path")
                            and (c["name"] + ".json").lower() in amap])
    try:
        import live_pause
        paused = live_pause.paused_state_dirs()
    except Exception:                                          # noqa: BLE001 - no pause tool, no pause
        paused = set()
    rows = [judge(c, running, fills, now, a.days, ambiguous, books, paused) for c in cfgs]
    for o in orphan_states(cfgs, now=now, books=books):
        if o["positions"] or o["pendings"]:
            rows.append({"bot": o["name"], "verdict": "БРОШЕНА",
                         "why": "состояния нет ни в одном конфиге, а в нём %d позиц. и %d "
                                "отлож. (магия %s, источник %s)"
                                % (o["positions"], o["pendings"], o["magic"],
                                   o.get("source") or "снимок")})
        else:
            rows.append({"bot": o["name"], "verdict": "СИРОТА",
                         "why": "состояния нет ни в одном конфиге, позиций нет - мусор"})
    rows.extend(passport_rows())
    rows.extend(unresurrectable(cfgs, running, autostart_map()))
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    bad = [r for r in rows if r["verdict"] in ("УПАЛ", "МОЛЧИТ", "МАГИЯ ДВАЖДЫ",
                                               "БРОШЕНА", "БЕЗ ПАСПОРТА",
                                               "НЕ ВОСКРЕСНЕТ")]
    print("ЖИВОСТЬ БОТОВ (T-277): конфигов %d, живых процессов %d, тревог %d"
          % (len(rows), len(running), len(bad)))
    print("порог молчания: %d ТОРГОВЫХ дней (выходные не считаются простоем)" % a.days)
    print()
    order = {"БРОШЕНА": 0, "УПАЛ": 1, "МОЛЧИТ": 2, "МАГИЯ ДВАЖДЫ": 3,
             "БЕЗ ПАСПОРТА": 4, "НЕ ВОСКРЕСНЕТ": 5}
    for r in sorted(rows, key=lambda x: (order.get(x["verdict"], 9), x["bot"])):
        print("  %-12s %-30s %s" % (r["verdict"], r["bot"], r["why"]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
